"""Read Word body text and notation for review, without rendering or editing the file."""
from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile

# Work with namespace URIs, not the (application-dependent) XML prefixes.
_MATH = {"http://schemas.openxmlformats.org/officeDocument/2006/math",
         "http://purl.oclc.org/ooxml/officeDocument/math", "urn:m"}


def _tag(el):
    return el.tag.rsplit("}", 1)[-1]


def _child(el, name):
    return next((c for c in el if _tag(c) == name), None)


def _value(el, path, default=""):
    for tag in path.split("/"):
        el = _child(el, tag)
        if el is None:
            return default
    return next((v for k, v in el.attrib.items() if k.rsplit("}", 1)[-1] == "val"), default)


def _script(mark, text):
    if not text:
        return ""
    return mark + (text if len(text) == 1 and text.isalnum() else "{" + text + "}")


def _math(el, limits):
    """Linear notation for search and comparison. Do not infer algebraic equality."""
    if el is None:
        return ""
    key = _tag(el)
    if key in {"t", "delText"}:
        return el.text or ""
    if key.endswith("Pr") or key in {"proofErr", "bookmarkStart", "bookmarkEnd"}:
        return ""
    part = lambda tag: _math(_child(el, tag), limits)
    if key in {"sSub", "sSup", "sSubSup", "sPre"}:
        scripts = _script("_", part("sub")) + _script("^", part("sup"))
        return scripts + part("e") if key == "sPre" else part("e") + scripts
    if key == "f":
        num, den = part("num"), part("den")
        if not num or not den:
            limits.add("分数缺少分子或分母")
        if _value(el, "fPr/type") == "noBar":
            return "stack(" + num + "," + den + ")"
        return "(" + num + ")/(" + den + ")"
    if key == "rad":
        degree = part("deg")
        return ("root[" + degree + "]" if degree else "sqrt") + "(" + part("e") + ")"
    if key == "d":
        args = [_math(c, limits) for c in el if _tag(c) == "e"]
        return (_value(el, "dPr/begChr", "(") + _value(el, "dPr/sepChr", "|").join(args)
                + _value(el, "dPr/endChr", ")"))
    if key in {"bar", "acc"}:
        decoration = ("underline" if _value(el, "barPr/pos") == "bot" else "overline")
        if key == "acc":
            decoration = _value(el, "accPr/chr", "hat")
        return decoration + "(" + part("e") + ")"
    if key == "nary":
        return (_value(el, "naryPr/chr", "∫") + _script("_", part("sub"))
                + _script("^", part("sup")) + "(" + part("e") + ")")
    if key in {"limLow", "limUpp"}:
        return part("e") + _script("_" if key == "limLow" else "^", part("lim"))
    if key in {"m", "mr", "eqArr"}:
        return "[" + ("," if key == "mr" else ";").join(
            _math(c, limits) for c in el if _tag(c) in {"mr", "e"}) + "]"
    if key not in {"oMath", "oMathPara", "r", "e", "num", "den", "sub", "sup", "lim",
                   "deg", "func", "fName", "box", "ins", "del"}:
        limits.add(key)
    return "".join(_math(c, limits) for c in el)


def read_word(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        try:
            data = z.read("word/document.xml")
        except KeyError as exc:
            raise ValueError("缺少 word/document.xml") from exc
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"word/document.xml 无法解析：{exc}") from exc
    body = _child(root, "body")
    if body is None or _tag(root) != "document":
        raise ValueError("缺少有效的 Word 正文结构")
    parts, images, limits = [], [], set()
    revision = False
    line, equations, scripts = 0, 0, 0

    def add(value):
        nonlocal line
        if value:
            parts.append(value)
            line += value.count("\n")

    def visit(el):
        nonlocal revision, equations, scripts
        key = _tag(el)
        if key == "AlternateContent":
            choice = _child(el, "Choice")
            if choice is None:
                choice = _child(el, "Fallback")
            if choice is not None:
                visit(choice)
            return
        if key in {"ins", "del", "moveFrom", "moveTo", "commentReference", "commentRangeStart"}:
            revision = True
        if key == "oMath" and el.tag[1:].partition("}")[0] in _MATH:
            equations += 1
            add(_math(el, limits))
            return
        if key == "r":
            mark = {"subscript": "_", "superscript": "^"}.get(_value(el, "rPr/vertAlign"))
            if mark:
                value = "".join(c.text or "" for c in el if _tag(c) in {"t", "delText"})
                if value:
                    scripts += 1
                    add(_script(mark, value))
                for c in el:
                    if _tag(c) not in {"t", "delText", "rPr"}:
                        visit(c)
                return
        if key in {"drawing", "pict", "object"}:
            images.append(line)
        if key in {"t", "delText"}:
            add(el.text)
        elif key in {"br", "cr"}:
            add("\n")
        elif key == "tab":
            add("\t")
        elif key not in {"rPr", "pPr", "instrText", "delInstrText"}:
            for child in el:
                visit(child)
            if key == "p":
                add("\n")

    visit(body)
    return "".join(parts), dict(kind="docx", revision=revision, images=len(images),
        image_lines=images, media=[n for n in names if n.startswith("word/media/")],
        equations=equations, script_runs=scripts, formula_limits=sorted(limits))

