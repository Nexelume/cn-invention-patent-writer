#!/usr/bin/env python3
"""Read candidate deliverables and check literal rules from active decisions.

The caller must surface the warnings alongside results. A literal match says
nothing about technical equivalence, drawings, or the scope of protection.
"""
from __future__ import annotations

from bisect import bisect_right
from pathlib import Path
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
import zlib

# Load the sibling parser even when the interpreter runs with -I.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_form
finally:
    sys.path.pop(0)


_LABEL = {"claims": "权利要求书", "specification": "说明书", "abstract": "说明书摘要",
          "all": "未分区文字"}
_DRAWINGS = {"说明书附图": "说明书附图", "附图": "说明书附图", "摘要附图": "摘要附图",
             "说明书摘要附图": "摘要附图"}
_NAMES = {"claims": "claims", "claim": "claims", "spec": "specification",
          "specification": "specification", "abstract": "abstract"}
for _key, _headings in check_form.SECTION_HEADINGS.items():
    _NAMES.update(dict.fromkeys(_headings, _NAMES[_key]))


def _file_scope(path: Path) -> str | None:
    """Only whole filename components count, e.g. 01_说明书摘要 or spec-v2."""
    stem = unicodedata.normalize("NFKC", path.stem).casefold()
    stem = re.sub(r"^\d+[、._ -]*", "", stem)
    tokens = re.split(r"[\s_.、()\-]+", stem)
    scopes = {_DRAWINGS[t] for t in tokens if t in _DRAWINGS}
    scopes.update(_NAMES[t] for t in tokens if t in _NAMES)
    if len(scopes) > 1:
        raise ValueError(f"{path.name} 的文件名对应多个分件，请明确版本及范围")
    return next(iter(scopes), None)


def _partition(path: Path, text: str, hint: str | None) -> dict[str, str]:
    """Use check_form's section boundaries and keep all unassigned text."""
    lines = text.splitlines()
    seen = set()
    for i, line in enumerate(lines):
        title = re.sub(r"\s+", "", check_form.heading_text(line)).casefold()
        title = re.sub(r"^\d+[、.．]", "", title)
        title = re.sub(r"[（(](?:草案|草稿|送审稿|初稿|定稿)[)）]$", "", title)
        key = _NAMES.get(title)
        if key:
            if key in seen:
                raise ValueError(f"{path.name} 中重复出现{_LABEL[key]}标题，请核对分件")
            seen.add(key)
            # Preserve Markdown heading depth when normalizing aliases.
            prefix = re.match(r"^\s*#{1,6}", line)
            lines[i] = (prefix[0] + " " if prefix else "") + _LABEL[key]
    if not seen:
        covers = {"", "封面", "申请文件", "发明专利申请文件", "专利申请文件", *_DRAWINGS}
        if hint not in _DRAWINGS and all(check_form.heading_text(line) in covers
                                         or re.match(r"^\s*#{1,6}\s", line) for line in lines):
            raise ValueError(f"{path.name} 仅有封面或标题，未识别出正文")
        return {hint or "all": text.strip()}
    if hint and seen != {hint}:
        raise ValueError(f"{path.name} 的文件名与正文分件标题冲突，请核对")
    remaining: list[str] = []
    parts = check_form.find_sections("\n".join(lines), remaining)
    result = {_NAMES[k]: v for k, v in parts.items()}
    for key in sorted(seen):
        if not result.get(key):
            raise ValueError(f"{path.name} 的{_LABEL[key]}标题下未识别出正文")
    rest = "\n".join(remaining).strip()
    if rest:
        result["all"] = rest
    return result


def _word_table_view(text, tables, *, scenario_tables, limits):
    """Reuse read_word's original spans. Never infer cells from adjacent numbers."""
    lines = text.split("\n")
    spans = sorted(tables, key=lambda row: (row[0], -row[1]))
    last = 0
    out = []
    for i, (start, end, rows) in enumerate(spans):
        if start < last:  # The outer table already includes the nested paragraphs.
            continue
        out.extend(lines[last:start])
        last = end
        source = lines[start:end]
        if not scenario_tables:
            # A cell saying "说明书" must not start a new filing document.
            for line in source:
                title = re.sub(r"\s+", "", check_form.heading_text(line)).casefold()
                out.append("| " + line + " |" if title in _NAMES else line)
            continue
        # The row metadata alone loses superscripts, alternate content and breaks.
        # Credit its structure only when it agrees with the actual reader output.
        flat = [cell for row in rows for cell in row]
        if (not flat or not any(flat) or len({len(row) for row in rows}) != 1
                or any("|" in cell for cell in flat)
                or (i+1 < len(spans) and spans[i+1][0] < end)
                or flat != [line.strip() for line in source]):
            limits.append(f"第{i+1}个表格的行列、单位及数值对应关系")
            out.extend("| " + line + " |" if line.strip() else line for line in source)
        else:
            out.extend("| " + " | ".join(row) + " |" for row in rows)
    out.extend(lines[last:])
    return "\n".join(out)


def _read_file(path: Path, *, scenario_tables=False) -> tuple[str, list[str]]:
    """Return readable text plus limitations that cannot be resolved by text search."""
    text, meta = check_form.read_text(str(path))
    limits = []
    if meta["kind"] == "docx":
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
            names = z.namelist()
        tags = {node.tag.rsplit("}", 1)[-1] for node in root.iter()}
        if not root.tag.endswith("}document") or "body" not in tags:
            raise ValueError("缺少有效的 Word 正文结构")
        if meta.get("tables"):
            text = _word_table_view(text, meta["tables"], scenario_tables=scenario_tables, limits=limits)
            if scenario_tables and tags & {"gridSpan", "hMerge", "vMerge", "gridBefore", "gridAfter"}:
                limits.append("表格合并或省略单元格后的列对应关系")
        if meta["revision"] or tags & {"ins", "del", "moveFrom", "moveTo"}:
            limits.append("修订或批注及其最终可见文字")
        if meta["images"] or meta["media"] or tags & {"drawing", "pict", "object", "txbxContent"}:
            limits.append("图片、文本框或嵌入对象")
        if tags & {"oMath", "oMathPara", "f", "rad", "sSub", "sSup"}:
            limits.append("公式对象、上下标及等价运算")
        if tags & {"fldSimple", "instrText", "altChunk", "sym", "vanish"}:
            limits.append("域、外部内容、特殊符号或隐藏文字")
        if any(re.match(r"word/(?:header|footer|footnotes|endnotes|comments|embeddings|charts|diagrams)",
                        n) for n in names):
            limits.append("正文之外的页眉页脚、注释或其他部件")
    else:
        if re.search(r"!\[|<img\b|<svg\b", text, re.I):
            limits.append("图片及其内部文字")
        if re.search(r"\$\$|\$[^$\n]+\$|\\[\[(]|\\begin\{|<math\b", text, re.I):
            limits.append("公式排版及等价运算")
    if not text.strip() or "\x00" in text:
        extra = "，需另查" + "、".join(limits) if limits else ""
        raise ValueError("正文为空或含二进制字符" + extra)
    return text, [f"{path.name} 的{item}需人工核验" for item in limits]


def read_documents(path: Path, *, scenario_tables=False) -> tuple[dict[str, str], list[str]]:
    """Read one draft or direct files in a delivery directory, never recursively.

    The 'all' key contains only otherwise unassigned text. A rule scoped to
    'all' searches every key. No usable input or ambiguous parts raise ValueError.
    Set scenario_tables only for the scenario audit's row-oriented Word view.
    It does not replace the source for original quotations, scope or version diffs.
    """
    path = Path(path)
    if not path.is_file() and not path.is_dir():
        raise ValueError(f"找不到可读的文件或目录 {path}")
    files = sorted(path.iterdir(), key=lambda f: (f.name.casefold(), f.name)) if path.is_dir() else [path]
    docs: dict[str, str] = {}
    owners: dict[str, str] = {}
    drawings: dict[str, str] = {}
    warnings: list[str] = []
    for f in files:
        if f.is_symlink() or not f.is_file() or f.suffix.lower() not in {".md", ".txt", ".docx"}:
            warnings.append(f"{f.name} 未读取，仅支持直属 MD、TXT、DOCX 正文，请人工核验")
            continue
        hint = _file_scope(f)
        if hint in _DRAWINGS:
            if hint in owners:
                raise ValueError(f"{owners[hint]} 和 {f.name} 均为{hint}，请排除重复或歧义")
            owners[hint] = f.name
        try:
            text, limits = _read_file(f, scenario_tables=scenario_tables)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error,
                EOFError, LookupError, ET.ParseError, SystemExit) as exc:
            # check_form.read_text raises SystemExit for a missing document.xml.
            warnings.append(f"{f.name} 无法读取，请人工核验（{exc}）")
            continue
        warnings.extend(limits)
        parts = _partition(f, text, hint)
        if hint in _DRAWINGS:
            drawings[hint] = parts[hint]
            continue
        if set(parts) == {"all"} and len(files) > 1:
            warnings.append(f"{f.name} 未识别出分件，仅纳入全文检查，请人工核验范围")
        for key, body in parts.items():
            if key in owners:
                raise ValueError(f"{owners[key]} 和 {f.name} 均含{_LABEL[key]}，请排除重复或歧义")
            docs[key] = body
            owners[key] = f.name
    if not docs:
        raise ValueError("没有可检查的正文，附图不能代替正文，请提供 UTF-8 的 MD/TXT 或 DOCX 文件。"
                         + "。".join(warnings))
    # Retain captions verbatim. Locate them in warnings so a synthetic heading
    # cannot satisfy a required term. A form feed separates distinct documents.
    for label, caption in drawings.items():
        start = len(docs.get("all", "").splitlines()) + 1
        end = start + len(caption.splitlines()) - 1
        docs["all"] = (docs["all"] + "\f" if "all" in docs else "") + caption
        span = str(start) if start == end else f"{start}至{end}"
        warnings.append(f"{owners[label]}（{label}）可读文字纳入未分区文字第{span}行，"
                        "图内标注及连接关系需人工核验")
    return docs, warnings


# Fold width, whitespace and case, but preserve distinctions such as x² vs x2.
_WIDTH = {cp: unicodedata.normalize("NFKC", chr(cp)) for cp in range(0xFF01, 0xFFF0)}


def _normalize(text: str) -> str:
    return "".join(unicodedata.normalize("NFC", text.translate(_WIDTH)).casefold().split())


def _index(text: str) -> tuple[str, list[int]]:
    """Keep offsets into normalized text so a soft-wrapped term has a location."""
    lines = []
    offsets = []
    length = 0
    for line in text.splitlines(keepends=True):
        offsets.append(length)
        lines.append(_normalize(line) + ("\x00" if line.endswith("\f") else ""))
        length += len(lines[-1])
    return "".join(lines), offsets


def regress(documents: dict[str, str], events: list[dict]) -> list[dict]:
    """One finding per active rule in input order. Each terms list is an OR."""
    indexed = {key: _index(documents[key]) for key in _LABEL if documents.get(key, "").strip()}
    if not indexed or documents.keys() - _LABEL.keys():
        raise ValueError("缺少有效正文或存在未知分件")
    rows = []
    for event in events:
        for n, rule in enumerate(event["rules"], 1):
            scope, kind = rule.get("scope", "all"), rule["kind"]
            if scope not in _LABEL or kind not in {"manual", "forbid", "require"}:
                raise ValueError(f"{event['id']} 第 {n} 条的范围或规则类型无效")
            row = dict(decision_id=event["id"], rule_index=n, kind=kind, scope=scope)
            rows.append(row)
            if kind == "manual":
                row.update(status="manual", detail=rule["check"])
                continue
            terms = rule["terms"]
            if not isinstance(terms, list) or not terms or any(not _normalize(t) for t in terms):
                raise ValueError(f"{event['id']} 第 {n} 条缺少查找词")
            if scope != "all" and scope not in indexed:
                row.update(status="manual", detail=f"未定位到{_LABEL[scope]}正文，请人工核验")
                continue
            hits = []
            for key, (body, offsets) in indexed.items():
                if scope not in ("all", key):
                    continue
                for term in terms:
                    at = body.find(_normalize(term))
                    if at >= 0:
                        hits.append(f"{_LABEL[key]}正文第{bisect_right(offsets, at)}行「{term}」")
            target = "全部已提取文字" if scope == "all" else _LABEL[scope]
            detail = ("各词首次命中" + "、".join(hits) if hits
                      else f"{target}未检出以下任一词「{'、'.join(terms)}」")
            passed = bool(hits) == (kind == "require")
            row.update(status="pass" if passed else "fail", detail=detail)
    return rows


def self_test() -> int:
    """Exercise file handling only in a disposable directory."""
    from tempfile import TemporaryDirectory

    def rejected(path: Path, reason: str) -> None:
        try:
            read_documents(path)
        except ValueError as exc:
            assert reason in str(exc), str(exc)
        else:
            raise AssertionError(f"错误输入未拦截 {path.name}")

    with TemporaryDirectory() as temp:
        base = Path(temp)
        rejected(base, "没有可检查")
        draft = base / "合稿.md"
        rejected(draft, "找不到")
        draft.write_text(" ", encoding="utf-8")
        rejected(draft, "正文为空")
        draft.write_text("# 待替换旧称\n## 一、权 利 要 求 书\n1. 控制器\n\n采用ＰＷ Ｍ调\n制。\n"
                         "## 二、说明书\n技术领域\n电力电子。x²\n## 摘要\n用于降压。\n"
                         "## 摘要附图\n图1 旧换算表", encoding="utf-8-sig")
        docs, warnings = read_documents(draft)
        assert not warnings and set(docs) == set(_LABEL)
        assert "旧称" in docs["all"] and "旧换算表" in docs["all"]
        events = [dict(id="D1", decision="保留调制方式，去掉旧例", source="测试", rules=[
            dict(kind="require", terms=["脉宽调制", "pwm调制"], scope="claims"),
            dict(kind="forbid", terms=["旧表", "旧 换算表"]),
            dict(kind="forbid", terms=["旧称"], scope="abstract"),
            dict(kind="require", terms=["x2"], scope="specification"),
            dict(kind="manual", check="降压路径是否完整？"),
        ])]
        rows = regress(docs, events)
        assert [r["status"] for r in rows] == ["pass", "fail", "pass", "fail", "manual"]
        assert "第3行" in rows[0]["detail"] and rows[-1]["detail"] == "降压路径是否完整？"
        assert regress({"all": "降压"}, events)[2]["status"] == "manual"
        draft.write_text("权利要求书\n第一稿\n权利要求书\n第二稿", encoding="utf-8")
        rejected(draft, "重复")
        draft.write_text("说明书摘要\n", encoding="utf-8")
        rejected(draft, "未识别出正文")

        parts = base / "分件"
        parts.mkdir()
        docx = parts / "01_权利要求书.docx"
        docx.write_bytes(b"bad")
        rejected(docx, "无法读取")
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("word/other.xml", "")
        rejected(docx, "document.xml")
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="urn:w" xmlns:m="urn:m"><w:body>'
                       '<w:p><w:r><w:t>一种止动</w:t><w:t>支架。</w:t></w:r></w:p>'
                       '<w:p><m:oMath><m:r><m:t>x</m:t></m:r></m:oMath><w:drawing/></w:p>'
                       '</w:body></w:document>')
        (parts / "spec.txt").write_text("止动件插入凹槽。", encoding="utf-8")
        (parts / "说明书摘要.md").write_text("一种锁紧装置。", encoding="utf-8")
        (parts / "图.pdf").write_bytes(b"")
        (parts / "装配图.png").write_bytes(b"")
        (parts / "坏件.txt").write_bytes(b"\xff")
        (parts / "03_说明书附图.txt").write_text("图1 止动件", encoding="utf-8")
        (parts / "05_摘要附图.md").write_text("图1 旧支架", encoding="utf-8")
        docs, warnings = read_documents(parts)
        assert "止动支架" in docs["claims"] and "凹槽" in docs["specification"]
        assert "锁紧装置" in docs["abstract"]
        assert docs["all"].splitlines() == ["图1 止动件", "图1 旧支架"]
        assert all(s in "\n".join(warnings) for s in ["说明书附图", "摘要附图"])
        matches = regress(docs, [dict(id="D2", rules=[
            dict(kind="forbid", terms=["旧支架"]), dict(kind="require", terms=["止动件图1"])])])
        assert [m["status"] for m in matches] == ["fail", "fail"]
        rejected(parts / "05_摘要附图.md", "没有可检查")
        assert all(s in "\n".join(warnings) for s in ["公式", "图片", "图.pdf", "装配图.png", "坏件.txt"])
        claim = parts / "claims.txt"
        claim.write_text("另一版", encoding="utf-8")
        rejected(parts, "重复")
        claim.write_text("说明书\n运输设备", encoding="utf-8")
        rejected(claim, "冲突")
        attachments = base / "附图"
        attachments.mkdir()
        (attachments / "摘要附图.md").write_text("图2", encoding="utf-8")
        (attachments / "封面.md").write_text("# 发明专利申请文件", encoding="utf-8")
        rejected(attachments, "未识别出正文")
        (attachments / "封面.md").write_text("说明书\n轨道", encoding="utf-8")
        (attachments / "摘要附图_v2.txt").write_text("图3", encoding="utf-8")
        rejected(attachments, "重复")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] != ["--self-test"]:
        raise SystemExit("仅支持 --self-test，正文检查请调用 read_documents 和 regress")
    self_test()
    print("[self-test] patent_checks OK")
