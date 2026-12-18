"""Compare two dedicated patent delivery directories without rewriting any material."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_form
import patent_conclusions as memory
import patent_library as library
from patent_vsdx import inspect_vsdx

VERSION = re.compile(r"(?i)v\d+(?:\.\d+)+(?!\d)")
TEXT = {".txt", ".md", ".tex", ".svg", ".docx"}
FIG = {".png", ".jpg", ".jpeg", ".emf", ".wmf"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def policies(key):
    if not key:
        return []
    return [dict(id=r["id"], **r["wording"]) for r in
            memory.lookup(library.ROOT.resolve(), key)["matches"] if r.get("wording")]


def expressions(text, rules):
    return sorted({term for rule in rules for term in memory.wording_conflicts(text, rule)})


def _parts(folder):
    # Only inside this release. Never follow links into another project or a history tree.
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("请指定独立交付目录")
    found = {}
    def collect(parent):
        for p in sorted(parent.iterdir()):
            if p.name.startswith((".", "~$")) or p.name.lower() in {"backups", "历史版本", "备份", "__pycache__"}:
                continue
            if p.is_symlink() or getattr(p, "is_junction", lambda: False)() or p.resolve() != p.absolute():
                raise ValueError("交付目录含链接，请核对 " + str(p))
            if p.is_dir():
                collect(p)
            elif p.is_file():
                key = VERSION.sub("V#", p.relative_to(folder).as_posix())
                if key in found:
                    raise ValueError("同一材料有多个版本，请拆分 " + key)
                found[key] = p
    collect(folder.resolve())
    if not found:
        raise ValueError("交付目录为空")
    return found


def _word(p):
    with zipfile.ZipFile(p) as doc:
        root = ET.fromstring(doc.read("word/document.xml"))
        parts = [root] + [ET.fromstring(doc.read(n)) for n in doc.namelist()
            if re.fullmatch(r"word/(?:header\d+|footer\d+|footnotes|endnotes)\.xml", n)]
        text = "\n".join("".join(t.text or "" for t in para.iter() if t.tag in {W+"t", M+"t"})
                         for part in parts for para in part.iter(W+"p"))
        media = {hashlib.sha256(doc.read(n)).hexdigest() for n in doc.namelist() if n.startswith("word/media/")}
        equations = [ET.tostring(m) for m in root.iter(M+"oMath")]
    return text, media, equations


def _normal(text):
    return re.sub(r"\s+", "", re.sub(r"(?m)^\s*\[\d{4}\]", "", text))


_FIGURE = re.compile(r"(?i)^\s*(?:\d+[_. -]+)?(?:附?图|fig(?:ure)?\.?)[_ -]*(\d{1,5})(?!\d)")


def _figure(stem):
    hit = _FIGURE.match(stem)
    return int(hit[1]) if hit and "摘要" not in stem else None


def _captions(path, text):
    """Use patent drawing captions, not arbitrary figure references in reports or citations."""
    if "摘要" in path.stem or not re.search("说明书|申请稿|申请文件|合并稿|^附图$|manuscript", path.stem, re.I):
        return set()
    caption = r"(?m)^\s*(?:#+\s*)?(?:\[\d{4}\]\s*)?图\s*(\d{1,5})(?=\s|[示为是表给描显所：:、.．-]|$)"
    return {int(n) for n in re.findall(caption, text)}


def _drawings(a, b, after, expected, changed_sources, rules, required, failures, review):
    pages, reports = {}, {}
    for key, p in b.items():
        if p.suffix.lower() != ".vsdx":
            continue
        rel = p.relative_to(after).as_posix()
        doc = inspect_vsdx(p)
        reports[rel] = [{k:v for k,v in page.items() if k != "text"} for page in doc["pages"]]
        failures.extend(f"{rel} {msg}" for msg in doc["errors"])
        review.extend(f"{rel} {msg}" for msg in doc["warnings"])
        if doc["errors"]:
            continue
        old = a.get(key)
        identical = old is not None and old.read_bytes() == p.read_bytes()
        single = _figure(p.stem) if len(doc["pages"]) == 1 else None
        seen = set()
        for page in doc["pages"]:
            number = _figure(page["name"])
            location = f"{rel} / {page['name']}"
            for term in expressions(page["name"] + "\n" + page["text"], rules):
                review.append(f"旧称「{term}」{location}，核对图中文字")
            if single is not None and number is not None and number != single:
                failures.append("Visio 文件名与页名图号冲突 " + location)
                continue
            number = number or single
            if not number:
                review.append("请确认 Visio 页对应的图号 " + location)
                continue
            if number in seen:
                failures.append("同一 Visio 文件内图号重复 " + location)
            seen.add(number)
            if identical and number in changed_sources:
                review.append("图源或成图已变，Visio 文件未更新 " + location)
            labels = sorted(_normal(t) for t in page["text"].splitlines() if t.strip())
            if number in pages and pages[number][0] != labels:
                failures.append(f"图{number} 的 Visio 各副本文字不一致 {pages[number][1]} / {location}")
            pages[number] = labels, location
    if required:
        for n in sorted(expected - pages.keys()):
            failures.append(f"图{n} 缺少有效的可编辑 VSDX 分件或合册页")
        for key in a.keys() - b.keys():
            if key.lower().endswith(".vsdx"):
                old = inspect_vsdx(a[key])
                nums = {_figure(page["name"]) or _figure(a[key].stem) for page in old["pages"]}
                if not nums or not nums <= pages.keys():
                    review.append("原 Visio 文件缺失或改名，核对图号与交付范围 " + key)
    return dict(required=required, expected=sorted(expected), covered=sorted(pages), files=reports)


def audit(before, after, rules=(), *, wording=False, require_vsdx=True):
    before, after = Path(before).absolute(), Path(after).absolute()
    if before.resolve() == after.resolve() or before.resolve() in after.resolve().parents or after.resolve() in before.resolve().parents:
        raise ValueError("两版交付目录必须独立")
    a, b = _parts(before), _parts(after)
    failures, review, changed, figures, documents, main, split = [], [], [], {}, {}, [], {}
    retired_removed = []
    expected, changed_sources = set(), set()
    drawing_without_captions = False
    for k in sorted(a.keys()-b.keys()):
        if not k.lower().endswith(".vsdx"):
            failures.append("缺少原交付件或已改名，核对对应关系 " + k)
    for k,p in b.items():
        rel = p.relative_to(after).as_posix()
        old, ext = a.get(k), p.suffix.lower()
        different = not old or old.read_bytes() != p.read_bytes()
        if different:
            changed.append(rel)
        if ext == ".vsdx":
            continue
        number = _figure(p.stem)
        if number and ext in FIG | {".tex", ".svg", ".pdf"}:
            expected.add(number)
            if old and different:
                changed_sources.add(number)
        if ext in FIG:
            if different:
                figures[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            continue
        if ext not in TEXT:
            review.append("未读取该格式 " + rel)
            continue
        try:
            if ext == ".docx":
                text, media, eq = _word(p)
                prev, oldmedia, oldeq = _word(old) if old else ("", set(), [])
                documents[rel] = (oldmedia, media)
                if old and eq != oldeq:
                    (failures if wording else review).append(f"原生公式结构变化 {rel} ({len(oldeq)}→{len(eq)})")
                if media != oldmedia:
                    review.append("需目视核对更新的嵌图 " + rel)
                if re.search("申请稿|合并稿|申请文件",p.stem):
                    sections = check_form.find_sections(check_form.read_text(str(p))[0])
                    if sections:
                        main.append((rel, sections))
                    else:
                        review.append("未定位合并稿分区 " + rel)
                kind = re.fullmatch(r"(?:\d+[_ -]*)?(权利要求书|说明书|说明书摘要|摘要)(?:[_ -]*[vV][\d.]+)?",p.stem)
                if kind:
                    role = {"权利要求书":"claims","说明书":"spec"}.get(kind[1],"abstract")
                    split[rel] = (role,check_form.read_text(str(p))[0])
            else:
                text = p.read_text("utf-8-sig")
                prev = old.read_text("utf-8-sig") if old else ""
        except (UnicodeError, OSError, ValueError, zipfile.BadZipFile, ET.ParseError, KeyError, SystemExit) as exc:
            failures.append(f"无法核对 {rel} {exc}")
            continue
        if ext in {".docx", ".txt", ".md"}:
            ids = _captions(p, text)
            expected.update(ids)
            if ext == ".docx" and "说明书附图" in p.stem and media and not ids:
                drawing_without_captions = True
        for term in expressions(text, rules):
            lines = [str(i) for i,t in enumerate(text.splitlines(),1) if term in t]
            review.append(f"旧称「{term}」{rel}，提取段落 {','.join(lines[:6]) or '跨行'}，核对是否为引文或历史说明")
        if old and not expressions(text, rules) and expressions(prev, rules):
            retired_removed.append(rel)
        if different and ext in {".tex",".svg"}:
            review.append("图源或排版源有变更，核对成图 " + rel)
            if ext == ".tex" and old and re.match(r"(?i)fig(?:ure)?[-_]?\d+|图\d+",p.stem):
                same = [k2 for k2,q in b.items() if q.parent == p.parent and q.stem == p.stem and q.suffix.lower() in FIG]
                if same and all(b[j].relative_to(after).as_posix() not in figures for j in same):
                    review.append("图源已变，成图未变 " + rel)
    for name, digest in figures.items():
        old = a.get(VERSION.sub("V#", name))
        if old:
            oldhash = hashlib.sha256(old.read_bytes()).hexdigest()
            for doc,(previous, current) in documents.items():
                if oldhash in previous and digest not in current:
                    failures.append(f"附图未同步或重新编码，需核对 {name} → {doc}")
        review.append("需目视核对图中文字与计算顺序 " + name)
    if len(main)==1:
        for file,(role,text) in split.items():
            if _normal(main[0][1].get(role,"")) != _normal(text):
                failures.append("合稿与分件文字不一致 " + file)
    elif split:
        review.append("未唯一定位合并稿，不能自动比对分件")
    if not rules:
        review.append("未提供本案的历史用语，请人工核对")
    vsdx = _drawings(a, b, after, expected, changed_sources, rules, require_vsdx, failures, review)
    if require_vsdx and drawing_without_captions:
        if not vsdx["files"] and not expected:
            failures.append("说明书附图含图片但无可编辑 VSDX")
        review.append("说明书附图含未识别图号的图片，人工核对图号及源页")
    return dict(status="different" if failures else "review" if review else "matched",
                files=len(b), changed=changed, retired_removed=retired_removed, differences=failures, manual=review, vsdx=vsdx,
                limits="仅核对文件、旧称、可解析的合稿分件、原生公式、嵌图及 Visio 结构。图形布局、逻辑、技术等义与证据须人工复核。")


def self_test():
    if not __debug__:
        raise RuntimeError("验证须开启断言")
    with tempfile.TemporaryDirectory() as tmp:
        a,b = (Path(tmp).resolve()/n for n in ("a","b"))
        for d in (a,b):
            d.mkdir()
            (d/"交底书.md").write_text("旧式命名",encoding="utf8")
        policy = [{"retired":["旧式命名"]}]
        assert audit(a,b,policy)["status"] == "review"
        (b/"交底书.md").write_text("按区域求和",encoding="utf8")
        assert audit(a,b,policy)["status"] == "matched"
        (a/"图注.md").write_text("图注",encoding="utf8")
        assert audit(a,b,policy)["status"] == "different"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",type=Path,required=True)
    parser.add_argument("--draft",type=Path,required=True)
    parser.add_argument("--direction")
    parser.add_argument("--retired",action="append",default=[])
    parser.add_argument("--wording",action="store_true")
    parser.add_argument("--no-vsdx", action="store_true", help="仅在委托明确不要求图源时跳过缺件检查，已有 VSDX 仍核查")
    args = parser.parse_args()
    rules = policies(args.direction)
    if args.retired:
        rules.append(dict(retired=args.retired))
    result = audit(args.base,args.draft,rules,wording=args.wording,require_vsdx=not args.no_vsdx)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return {"different":2,"review":1,"matched":0}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
