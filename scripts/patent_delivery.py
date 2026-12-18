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


def audit(before, after, rules=(), *, wording=False):
    before, after = Path(before).absolute(), Path(after).absolute()
    if before.resolve() == after.resolve() or before.resolve() in after.resolve().parents or after.resolve() in before.resolve().parents:
        raise ValueError("两版交付目录必须独立")
    a, b = _parts(before), _parts(after)
    failures, review, changed, figures, documents, main, split = [], [], [], {}, {}, [], {}
    retired_removed = []
    for k in sorted(a.keys()-b.keys()):
        failures.append("缺少原交付件或已改名，核对对应关系 " + k)
    for k,p in b.items():
        rel = p.relative_to(after).as_posix()
        old, ext = a.get(k), p.suffix.lower()
        different = not old or old.read_bytes() != p.read_bytes()
        if different:
            changed.append(rel)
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
    return dict(status="different" if failures else "review" if review else "matched",
                files=len(b), changed=changed, retired_removed=retired_removed, differences=failures, manual=review,
                limits="仅核对文件对应、已知旧称、可解析的合稿分件及原生公式和嵌图差异。图片内容、技术等义与证据须人工复核。")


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
    args = parser.parse_args()
    rules = policies(args.direction)
    if args.retired:
        rules.append(dict(retired=args.retired))
    result = audit(args.base,args.draft,rules,wording=args.wording)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return {"different":2,"review":1,"matched":0}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
