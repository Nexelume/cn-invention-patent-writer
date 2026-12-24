#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_form.py — formal compliance checker for Chinese invention-patent drafts.

Implements selected machine-checkable items of references/formal-checklist.md.
Stdlib only: no python-docx, no lxml. Reads .md/.txt directly, .docx via zipfile.

Verdicts
  FAIL  a failed check, including invalid input or a project glossary conflict
  WARN  suspicious, needs human confirmation (the rule has a legal exception)
  SKIP  not checkable with the available input — always named in the report
  PASS  checked and clean

Usage
  python check_form.py draft.md
  python check_form.py handoff.docx --kind disclosure
  python check_form.py application.docx --kind application --term-table terms.tsv --request-form request.md
  python check_form.py --self-test

Exit code: 0 no FAIL, 1 has FAIL, 2 usage error.

Provision numbers follow references/legal-baseline.md (2023 修订版细则, 2024-01-20).
The evidence-language blacklist is this skill's own rule, not a statutory requirement.
"""
from __future__ import annotations

import argparse
import hashlib, json
import csv
from pathlib import Path
import os
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from patent_docx import read_word
    import patent_layers as layers
    import test_patent_layers
finally:
    sys.path.pop(0)

# ---------------------------------------------------------------- rule tables

# 商业性宣传用语：clear cases vs borderline
PROMO_CLEAR = ["最好", "革命性", "颠覆性", "填补空白",
               "国际先进", "国内领先", "世界第一", "独一无二", "完美", "极致"]
PROMO_BORDER = ["最佳", "最优", "领先", "优异", "卓越", "高效", "智能", "精准", "强大", "先进", "新颖"]

# 本技能自有证据纪律（非法律规定）：出现即提示人工确认上下文
EVIDENCE_BLACK = ["显著提高", "显著提升", "大幅提高", "大幅提升", "明显改善",
                  "已实现", "已达到", "现场应用后", "量产验证", "客户验证"]

# 残留占位符
PLACEHOLDERS = re.compile(
    r"【(?:待确认|待补充|待核|术语待核|条号待核)(?:[:：][^】\n]*)?】"
    r"|\[待补充\]|\b(?:TODO|TBD|XXX)\b|[（(]此处|待填写|待提供"
)

SPEC_PARTS = ["技术领域", "背景技术", "发明内容", "附图说明", "具体实施方式"]
LEGACY_PARTS = ["发明名称", "技术领域", "背景技术", "发明内容", "关键保护点", "技术优势", "附图说明"]
DISCLOSURE_PARTS = "发明名称 技术领域 背景技术 本发明所要解决的技术问题 本发明的技术方案 具体实施方式 本发明的有益效果 本发明的技术关键点及欲保护点 附图及附图说明".split()

CN_NUM = "一二三四五六七八九十"
DOCUMENT_KINDS = {
    "application": "成套申请文本", "specification": "说明书", "claims": "权利要求书",
    "abstract": "说明书摘要", "disclosure": "技术交底书／构思稿", "unknown": "未识别",
}
SECTION_HEADINGS = {
    "abstract": ("说明书摘要", "摘要"), "claims": ("权利要求书", "权利要求"), "spec": ("说明书",),
}
CLAIM_NUMBER = re.compile(r"(?m)^[ \t]*(\d+)[ \t]*[.、．)）](?!\d)[ \t]*")


# ---------------------------------------------------------------- readers

def read_text(path: str) -> tuple[str, dict]:
    """Return (plain text, metadata). Supports .docx and plain text."""
    meta: dict = {"kind": "text", "revision": False, "images": 0, "media": []}
    low = str(path).lower()
    if low.endswith(".docx"):
        text, meta = read_word(path)
    else:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    meta["chars"] = len(text)
    return text, meta


def read_term_table(path: str) -> tuple[list[str], list[str]]:
    """Read named columns in a UTF-8 TSV or CSV. Reject ambiguous layouts."""
    allowed, forbidden = [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        first = next((line for line in f if line.strip() and not line.lstrip().startswith("#")), None)
        if first is None:
            raise ValueError("术语表为空")
        f.seek(0)
        reader = csv.reader(f, delimiter="\t" if "\t" in first else ",", strict=True)
        header = None
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()) or row[0].lstrip().startswith("#"):
                continue
            if header is None:
                header = [c.strip() for c in row]
                terms = [i for i, c in enumerate(header) if c in ("中文术语", "术语")]
                bans = [i for i, c in enumerate(header)
                        if c in ("禁用/易混词", "禁用／易混词", "禁用词", "禁用词/易混词")]
                if len(terms) != 1 or len(bans) != 1:
                    raise ValueError("表头应各含一列「中文术语」和「禁用/易混词」或「禁用词」")
                term_col, ban_col = terms[0], bans[0]
                continue
            if len(row) != len(header):
                raise ValueError(f"第{reader.line_num}行列数为{len(row)}，表头为{len(header)}列")
            term = row[term_col].strip()
            if not term or row == header:
                raise ValueError(f"第{reader.line_num}行术语为空或表头重复")
            allowed.append(term)
            for word in re.split(r"[/、;；,，\r\n]", row[ban_col]):
                if word.strip() not in ("", "-", "—", "无"):
                    forbidden.append(word.strip())
    if not allowed:
        raise ValueError("缺少术语数据行")
    return allowed, list(dict.fromkeys(forbidden))


# ---------------------------------------------------------------- structure

def heading_text(line: str) -> str:
    heading = re.sub(r"^\s*#{1,6}\s*", "", line.lstrip("\ufeff")).strip().strip("*").strip()
    heading = re.sub(rf"^[{CN_NUM}]+[、.．]\s*", "", heading)
    return heading.rstrip(":：").strip()


def find_sections(text: str, remaining: list[str] | None = None,
                  spans: dict[str, range] | None = None) -> dict[str, str]:
    """Read only explicit filing-text sections from mixed documents."""
    lines = text.splitlines()
    headings = [re.sub(r"[（(](?:草案|草稿|送审稿|初稿)[)）]$", "", heading_text(line)).strip()
                for line in lines]
    section_names = {name: key for key, names in SECTION_HEADINGS.items() for name in names}
    sections: dict[str, str] = {}
    covered = set()
    for start, title in enumerate(headings):
        key = section_names.get(title)
        if key is None or key in sections:
            continue
        markdown_level = len(lines[start].lstrip()) - len(lines[start].lstrip().lstrip("#"))
        end = start + 1
        while end < len(lines):
            next_heading = headings[end]
            marker = re.match(r"^\s*(#{1,6})\s+", lines[end])
            if key == "spec" and (next_heading in SPEC_PARTS or next_heading.startswith("实施例")):
                end += 1
                continue
            if next_heading in section_names or re.fullmatch(
                    r"附图|说明书附图|摘要附图|请求书|术语表|待确认(?:事项|清单)|实施例\s*\d+.*",
                    next_heading):
                break
            if marker and markdown_level and len(marker[1]) <= markdown_level:
                break
            if key != "spec" and (next_heading in SPEC_PARTS
                                  or re.match(rf"^\s*[{CN_NUM}]+[、.．]", lines[end])):
                break
            end += 1
        if spans is not None:
            spans[key] = range(start, end)
        sections[key] = "\n".join(lines[start + 1:end]).strip()
        if remaining is not None:
            covered.update(range(start, end))
    if remaining is not None:
        remaining.extend(line for i, line in enumerate(lines) if i not in covered)
    return sections


def document_kind(text: str, sections: dict[str, str]) -> str:
    headings = [heading_text(line.lstrip("\ufeff")) for line in text.splitlines()]
    opening = [heading for heading in headings if heading][:5]
    if any(re.fullmatch(r"(?:发明专利|专利|发明)?技术交底书(?:[（(].*[)）])?|发明构思稿|专利构思稿",
                        heading) for heading in opening):
        return "disclosure"
    if set(DISCLOSURE_PARTS[3:5]).issubset({_disclosure_heading(x) for x in headings}):
        return "disclosure"
    if len(sections) >= 2 or "发明专利申请文件" in opening:
        return "application"
    if sections:
        return {"spec": "specification", "claims": "claims", "abstract": "abstract"}[next(iter(sections))]
    if len(set(headings).intersection(SPEC_PARTS)) >= 3 and "技术领域" in opening:
        return "specification"
    return "unknown"


def extract_claims(block: str) -> tuple[list[int], dict[int, str]]:
    """Split a known claims block and retain sequence and duplicate numbers."""
    markers = list(CLAIM_NUMBER.finditer(block))
    numbers = [int(marker[1]) for marker in markers]
    claims = {}
    for index, (number, marker) in enumerate(zip(numbers, markers)):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(block)
        claims[number] = block[marker.end():end].strip()
    return numbers, claims


def figure_numbers(text: str) -> list[int]:
    nums = set()
    for m in re.finditer(r"图\s*(\d+)", text):
        nums.add(int(m.group(1)))
    return sorted(nums)


# ---------------------------------------------------------------- report

class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []  # status, item, detail, basis

    def add(self, status: str, item: str, detail: str = "", basis: str = "") -> None:
        self.rows.append((status, item, detail, basis))

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r[0] == status)

    def render(self, meta: dict) -> str:
        icon = {"FAIL": "✗ 未通过", "WARN": "! 待确认", "SKIP": "- 未检查", "PASS": "✓ 通过"}
        out = []
        out.append("=" * 74)
        out.append("中国发明专利形式合规检查（check_form.py）")
        out.append("=" * 74)
        out.append(f"输入：{meta.get('path','')}  类型：{meta.get('kind','')}  字符数：{meta.get('chars',0)}")
        out.append(f"文档类型：{DOCUMENT_KINDS[meta['document_kind']]}")
        if "display_blocks" in meta:
            out.append(f"Word 正文独立列式 {meta['display_blocks']} 处，行内数学对象 {meta['inline_math']} 个，"
                       f"上下标文本片段 {meta['script_runs']} 个。")
            if meta.get("unplaced_math"):
                out.append(f"另有 {meta['unplaced_math']} 个数学对象需人工定位。")
            if meta.get("document_kind") == "application":
                for key, label in (("claims", "权利要求书"), ("spec", "说明书"), ("abstract", "摘要")):
                    if key in meta.get("section_math", {}):
                        d, i = meta["section_math"][key]
                        out.append(f"  {label}独立列式 {d} 处，行内数学对象 {i} 个。")
        out.append(f"内置检查参考 2023 版细则和指南。程序未核验现行规定，不作法律结论。")
        out.append("")
        for status in ("FAIL", "WARN", "SKIP", "PASS"):
            rows = [r for r in self.rows if r[0] == status]
            if not rows:
                continue
            out.append(f"—— {icon[status]}（{len(rows)}）" + " " + "-" * 40)
            for _, item, detail, basis in rows:
                out.append(f"  {item}")
                if detail:
                    for ln in str(detail).split("\n"):
                        out.append(f"      {ln}")
                if basis and status in ("FAIL", "WARN"):
                    out.append(f"      依据：{basis}")
            out.append("")
        out.append("-" * 74)
        out.append(f"合计：未通过 {self.count('FAIL')}，待确认 {self.count('WARN')}，"
                   f"未检查 {self.count('SKIP')}，通过 {self.count('PASS')}")
        if self.count("SKIP"):
            out.append("在交付说明中列出未检查的项目和原因。")
        out.append("本报告只核查形式。完整审查请用 patent_workflow.py 复核项目决定、版本变化和各专项记录。")
        return "\n".join(out)


# ---------------------------------------------------------------- checks

def check_terms(blocks: dict[str, str | None], term_table: str | None, rep: Report) -> None:
    """Scan literal terms once per text section, never claim semantic consistency."""
    rep.add("SKIP", "C2/S10/T3/T5 术语一致性",
            "禁用词检索只覆盖提取到的正文。跨文件用词、同义表达和图中文字另行复核。")
    if not term_table:
        rep.add("SKIP", "T4 禁用词", "未提供术语表（--term-table）")
        return
    try:
        allowed, forbidden = read_term_table(term_table)
    except (OSError, ValueError, csv.Error) as exc:
        rep.add("FAIL", "T4 术语表无法用于检查", str(exc), "输入文件或表格格式错误")
        return
    if not forbidden:
        rep.add("SKIP", "T4 禁用词", f"术语表含{len(allowed)}条记录，未列出禁用词")
        return
    counts = f"术语表{len(allowed)}条，去重后禁用词{len(forbidden)}个"
    for label, body in blocks.items():
        item = f"T4 {label}禁用词"
        if not body or not body.strip():
            rep.add("SKIP", item, "没有可检查的正文")
            continue
        hits = [f"第{i}行「{w}」" for i, line in enumerate(body.splitlines(), 1)
                for w in forbidden if w in line]
        if hits:
            rep.add("FAIL", item, counts + f"，区段内命中{len(hits)}条（按行和词计）\n"
                    + "\n".join(hits[:20]), "项目术语表。逐项核对上下文及长词内的子串。")
        else:
            rep.add("PASS", item + "未检出", counts)


def _disclosure_heading(raw: str) -> str:
    """Accept numbered or unnumbered Word and Markdown headings, not prose substrings."""
    title = re.sub(r"\s+", "", heading_text(raw))
    return re.sub(rf"^(?:第[{CN_NUM}\d]+[章节]|[（(][{CN_NUM}\d]+[)）]|"
                  rf"(?:[{CN_NUM}]+|\d+(?:[.．]\d+)?))[、.．:：)）]?", "", title)


def _markdown_tables(lines: list[str]):
    """Yield half-open line spans and data cells, excluding the alignment row."""
    def cells(line):
        return [s.strip() for s in line.strip().strip("|").split("|")]
    for i in range(1, len(lines) - 1):
        separator = cells(lines[i])
        if len(separator) < 3 or not all(re.fullmatch(r":?-{3,}:?", c) for c in separator):
            continue
        rows = [cells(lines[i - 1])]
        j = i + 1
        while j < len(lines) and "|" in lines[j]:
            rows.append(cells(lines[j]))
            j += 1
        yield i - 1, j, rows


def _comparison_table(rows: list[list[str]]) -> bool:
    if len(rows) < 2 or len(rows[0]) < 3:
        return False
    # Accept combined or separate limitation and distinction columns.
    meanings = (r"来源|文献|出处|公开号|专利号|现有技术|对比文件|技术路线",
                r"公开|做法|内容|已有方案|现有方案|主要方法|技术方案|原理|技术手段",
                r"区别|差异|不同|改进|本发明|本申请|本方案|本专利")
    headers = [re.sub(r"\s+", "", h) for h in rows[0]]
    columns = [[i for i, h in enumerate(headers) if re.search(expr, h)] for expr in meanings]
    return (any(len({a, b, c}) == 3 for a in columns[0] for b in columns[1] for c in columns[2])
            and all(len(row) == len(headers) and all(row) for row in rows[1:]))


SUBTITLES = {
    "5.1":"应用场景与总体思路","5.2":"系统框图及总体架构","5.3":"各模块的功能及关联关系",
    "5.4":"方法执行流程","5.5":"核心技术原理及实现方法","5.6":"关键参数、公式及约束条件",
    "6.1":"具体实施例","6.2":"其他实施例","6.3":"可替代技术方案","6.4":"替代方案的适用条件及差异",
    "7.1":"技术措施与作用机理","7.2":"相对于现有技术的技术效果"}
OPTIONAL={"5.2","5.3","5.4","5.6","6.2","6.3","6.4"}

def subsection(line):
    label=heading_text(line).replace("．",".").replace(" ","").replace("\u3000","")
    match=re.fullmatch(r"([567]\.\d+)[、.:：]?(.*)",label)
    if match and match[1] in SUBTITLES and match[2]==SUBTITLES[match[1]]:
        return match[1]
    return next((k for k,v in SUBTITLES.items() if v==label),None)

def read_review(path,record):
    digest=hashlib.sha256(Path(path).read_bytes()).hexdigest()
    data=json.loads(Path(record).read_text(encoding="utf-8-sig"))
    if not isinstance(data,dict) or data.get("sha256")!=digest:
        raise ValueError("内部记录与本次稿件不一致")
    omit=data.get("omit",{})
    if not isinstance(omit,dict) or not set(omit)<=OPTIONAL or (("6.3" in omit)!=("6.4" in omit)):
        raise ValueError("不适用小节编号错误，6.3与6.4须成对记录")
    for key,why in omit.items():
        if not isinstance(why,str) or len(why.strip())<8 or re.search("待补|没时间|来不及|尚未绘制|暂未写|未完成|TODO",why):
            raise ValueError(key+" 需写明技术上不适用的具体理由")
    fig=data.get("figure",{})
    if not isinstance(fig,dict):raise ValueError("figure 格式不符")
    if fig:
        if not isinstance(fig.get("file"),str) or not re.fullmatch(r"\d+",str(fig.get("number",""))):
            raise ValueError("独立图件必须注明图号和文件")
        file=Path(record).resolve().parent/fig["file"]
        if not usable_graph(file) or "5.2" in omit:raise ValueError("图件不可用或与5.2例外冲突")
    return {"omit":omit,"number":str(fig.get("number",""))}

def usable_graph(file):
    try:
        if file.suffix.lower() not in (".png",".jpg",".jpeg",".svg",".pdf",".vsdx",".emf",".webp"):return False
        with file.open("rb") as stream: head=stream.read(2048)
        return (head.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8",b"%PDF")) or b"<svg" in head or
                head[40:44]==b" EMF" or head[8:12]==b"WEBP" or (file.suffix.lower()==".vsdx" and zipfile.is_zipfile(file)))
    except OSError:return False

def check_subsections(lines,inside,meta,in_table,tables,result,hint,rep):
    omit=meta.get("review",{}).get("omit",{})
    sections={}; spans={}; defects=[]; used=[]
    for ch in [5,6,7]:
        region=inside(DISCLOSURE_PARTS[ch-1])
        found=[(i,subsection(lines[i])) for i in region if i not in in_table and subsection(lines[i])]
        for j,(i,k) in enumerate(found):
            used.append(k)
            if int(k[0])!=ch: defects.append(k+"章节位置错误")
            if k in sections: defects.append(k+"重复")
            if k in omit: defects.append(k+"已出现，移除对应例外")
            end=found[j+1][0] if j+1<len(found) else region.stop
            spans[k]=range(i+1,end)
            entries=[]
            for pos in spans[k]:
                raw=lines[pos].strip()
                if pos in in_table or re.match(r"^#{1,6}\s|^!\[|^"+r"\d+\.\d+\s+[^。；，]+$",raw):continue
                if re.fullmatch(r"[-—….\s]*|[【（\[]?(?:待补充?|待填写|待定|略|TODO|不适用|暂无|无|同上|见上文|待完善|占位符|XXX)[】）\]。]*",raw,re.I):continue
                entries.append(raw)
            for start,stop,rows in tables:
                if start in spans[k] and stop<=end:
                    entries.extend(" ".join(row) for row in rows[1:] if any(row))
            sections[k]="\n".join(entries).strip()
            if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]",sections[k]):defects.append(k+"缺正文")
    required=[k for k in SUBTITLES if k not in omit]
    defects.extend("缺"+k+" "+SUBTITLES[k] for k in required if k not in sections)
    if used!=sorted(used):defects.append("小节顺序错误")
    for k,why in omit.items():rep.add("WARN","例外复核 "+k,why,"人工核实技术理由")
    result("D13 固定小节、位置与正文",not defects,"；".join(defects))
    def read(k):return sections.get(k,"")
    def need(k,pattern,msg):
        return "" if k in omit or re.search(pattern,read(k)) else k+" "+msg
    hint(14,"应用场景与总体构思",[
        need("5.1","当|在|场景|条件|针对|面向|用于","说明使用对象和触发场景"),
        need("5.1","采用|通过|根据|将|利用|引入|基于|改变","说明改变的技术关系"),
        need("5.4","再|随后|接着|步骤|之后|依次|输出|最后","核对操作次序"),
        need("5.5","使|根据|因|通过|改变|从而|基于","解释作用机理"),
        need("5.6","阈值|范围|约束|根据|满足|确定|取值|上限|下限|条件","交代取值依据或边界")])
    if "5.2" in omit:
        rep.add("SKIP","D15 系统框图",omit["5.2"])
    else:
        nums=set(re.findall(r"图\s*(\d+)",read("5.2")))
        region=inside(DISCLOSURE_PARTS[8])
        labels={n for i in region for n in re.findall(r"图\s*(\d+)",lines[i]) if re.search("框图|系统结构|总体架构|系统架构|组成示意|模块连接",lines[i])}
        matched=nums&labels
        external=meta.get("review",{}).get("number") in matched
        where=set(spans.get("5.2",[]))|set(region)
        embedded=any(i in where for i in meta.get("image_lines",[]))
        md="\n".join(lines[i] for i in sorted(where))
        links=re.findall(r"!\[[^\]]*\]\(([^)\n]+)\)",md)
        linked=any(usable_graph(Path(meta.get("path","")).parent/u.strip(" <>")) for u in links if not re.match(r"^(?:[a-z]+:|[/\\])",u,re.I))
        diagram=bool(re.search(r"\x60{3}mermaid\s+(?:graph|flowchart)\s+[^~]*?-->[^\n]+\s*[\s\S]*?\x60{3}",md))
        result("D15 系统框图实物线索与同号图名",bool(matched) and (external or embedded or linked or diagram),
               ("5.2与第九章缺同号系统框图图名。" if not matched else "")+
               ("需嵌入图、有效本地图片、图源或内部记录中的独立图件。" if not (external or embedded or linked or diagram) else ""))
        if embedded or diagram or linked or external:
            rep.add("WARN","框图人工核实","核实图形确为该系统框图、箭头与5.3一致、图源可用且渲染清晰。")
    hint(16,"模块关联",[
        need("5.3","连接|传递|发送|输出|传给|反馈|送至|输入|驱动|耦合|传输|传入|传至","未识别模块间传递或连接"),
        need("5.3","接收|基于|根据|用于|用以|利用|驱动|作为|据此|配合","核对下游如何使用")])
    hint(17,"独立实施例",[
        need("6.1","初始|首先|设定|配置|设置|采集|读取|选取|输入|安装","给出初始条件"),
        need("6.1","根据|随后|计算|接着|再|当|比较|基于","说明中间操作"),
        need("6.1","输出|得到|形成|停止|驱动|判定|写入|完成|用于","给出可核对结果"),
        need("6.2","不同|改为|改用|变化|另|相对|相比|调整|保持|更换","对照主例写出差异"),
        "核对实施例是否复制方案或主例" if read("6.1") and read("6.1") in [read("5.4"),read("5.5"),read("6.2")] else ""])
    if "6.3" in omit:rep.add("SKIP","D18 替代方案",omit["6.3"])
    else:hint(18,"替换关系及边界",[
        need("6.3","替换|改用|代替|替代|取代|换成|改为","交代原环节和替代手段"),
        need("6.3","保持|仍|不变|接口|沿用|相同","交代不变关系"),
        need("6.4","当|若|在|适用|前提|条件","交代适用条件"),
        need("6.4","代价|增加|降低|差异|相比|减少|增大|损失|更高|更低|受限|限制|牺牲","说明差异和代价"),
        "6.3和6.4内容相同" if read("6.3")==read("6.4") else ""])
    hint(19,"措施机理与效果比较",[
        need("7.1","通过|由于|使|因此|从而|导致|因为","解释从措施到中间状态的因果关系"),
        need("7.2","相比|相较|较之|相对|对照|比较|基线|原有|传统|现有","说明与第三章哪项技术对比"),
        need("7.2","预期|推导|预计|实测|仿真|试验|有望|理论|可望|实验","区分推导与验证"),
        "两节内容相同" if read("7.1")==read("7.2") else ""])



def check_disclosure(text: str, meta: dict, rep: Report, layout: str) -> None:
    """Check the house format only. A missing section is not a statutory defect."""
    if layout == "custom":
        rep.add("SKIP", "D1–D19 交底书默认结构", "另有指定模板，按来稿模板逐项人工核对")
        return

    def result(label, ok, detail):
        rep.add("PASS" if ok else ("WARN" if layout == "review" else "FAIL"), label,
                "" if ok else detail, "技术交底书默认结构，非申请文件法定格式")

    lines = text.split("\n")
    word = meta["kind"] == "docx"
    tables = meta.get("tables", []) if word else list(_markdown_tables(lines))
    in_table = {i for start, end, _ in tables for i in range(start, end)}
    titles = {i: _disclosure_heading(s) for i, s in enumerate(lines) if i not in in_table}
    top = [i for i, title in titles.items() if title in DISCLOSURE_PARTS]
    # Include extra chapters carrying the same explicit top-level marker.
    if top:
        marker = re.match(r"^\s*(#{1,6})\s+", lines[top[0]])
        if marker:
            level = re.compile(r"^\s*" + marker[1] + r"\s+")
        else:
            level = re.compile(rf"^\s*[{CN_NUM}]+、")
        if all(level.match(lines[i]) for i in top):
            top = [i for i in titles if i >= top[0] and (i in top or level.match(lines[i]))]

    ends = dict(zip(top, top[1:] + [len(lines)]))
    starts = {titles[i]: i for i in top}

    def inside(name):
        first = starts.get(name, -1)
        return range(first + 1, ends.get(first, 0))

    def prose(i):
        line = lines[i].strip()
        if i in in_table or subsection(line) or re.match(r"^(?:#+\s|[0-9]+[.．]\d+\s|[（(][一二三四五六七八九十]+[）)])",line) and not re.search("[，。；]",line):
            return ""
        if re.fullmatch(r"[-*…—. 　]*|[（【\[]?(?:待补充?|待填写|待完善|略|TODO|待定|占位)[）】\]。]*",line,re.I):
            return ""
        return line
    def content(start, end):
        return any(prose(i) for i in range(start+1,end)) or any(start<a and b<=end and len(r)>1 and any(any(row) for row in r[1:]) for a,b,r in tables)
    legacy = layout=="review" and all(x in titles.values() for x in LEGACY_PARTS)
    if legacy:
        rep.add("WARN","历史七章稿","本次仅审原文。全文升级时分离技术问题、共性方案、实施路径及保护点。")

    empty = [titles[i] for i in top if not content(i, ends[i])]
    result("D1 交底书九章顺序及正文", [titles[i] for i in top] == DISCLOSURE_PARTS and not empty,
           "依次单列且填写" + "、".join(DISCLOSURE_PARTS) + "。检出 " +
           ("、".join(titles[i] for i in top) or "无") + ("。缺正文 " + "、".join(empty) if empty else ""))
    bg = inside("背景技术")
    background = [prose(i) for i in bg if prose(i)
                  and not re.fullmatch(r"现有技术(?:及其|的)?(?:不足|局限|缺陷)|(?:现有技术)?对比表", titles[i])]
    limitation = r"不足|局限|缺陷|问题|难以|不能|无法|不易|欠缺|受限|依赖|仍需|未能|缺乏|代价|受制|偏差|下降"
    rep.add("PASS" if any(re.search(limitation, line) for line in background) else "WARN",
            "D2 背景的限制条件及后果", "" if any(re.search(limitation, line) for line in background) else "回读第三章，核对已有动作、受限条件与后果。")
    result("D3 背景技术内现有技术对比表",
           any(start in bg and end <= bg.stop and _comparison_table(rows) for start, end, rows in tables),
           "在背景技术内插入" + ("原生 Word 表" if word else "Markdown 表") +
           "，分列来源、已公开的做法、与本发明的区别，至少填写一条完整记录。")
    if legacy:
        rep.add("SKIP","D4–D19 历史稿","保留原章节，人工按内容核对问题、方案、实施例、效果、保护点及图示。")
        return
    body = [""] + ["\n".join(prose(i) for i in inside(k) if prose(i)) for k in DISCLOSURE_PARTS]
    def hint(n,title,issues):
        issues=[x for x in issues if x]
        rep.add("WARN" if issues else "PASS",f"D{n} {title}","。".join(issues),"文字线索，仍需人工核实")
    def need(n,pattern,message):
        return "" if re.search(pattern,body[n]) else message
    hint(4,"第四章 问题及成因",[
        need(4,r"在|当|受|条件|工况|约束|有限|同时","补充受限工况"),
        need(4,r"由于|因|导致|使得|造成|制约|难以|引起|受限|无法","解释困难由何产生"),
        "问题中可能预设了解法" if re.search(r"本发明采用|通过引入|通过采用",body[4]) else ""])
    hint(5,"第五章 措施与接口",[
        need(5,r"输入|采集|获取|接收|读取|测量|连接|装配|原料|配置|设有","说明输入来源或结构关系"),
        need(5,r"根据|基于|控制|计算|连接|混合|比较|调节|求解|转换|配合|处理","指出改变的操作或关系"),
        need(5,r"输出|得到|驱动|传递|用于|送至|生成|形成|产生|带动|实现","说明操作结果及下游用途")])
    hint(6,"第六章 实施路径",[
        need(6,r"初始|首先|步骤|选取|将|设定|设置|安装|采集|接收|读取|输入|取出","给出起始条件和操作"),
        need(6,r"然后|随后|再|根据|基于|接着|依次|经|当|若|步骤二|S2","说明中间量或部件如何参与下一步"),
        need(6,r"得到|形成|输出|测得|完成|停止|驱动|送至|达到|产生|记录|用于|写入","给出可核对的终点"),
        "替代实现需说明保持哪些条件或接口" if re.search("替换|替代|改用",body[6]) and not re.search("保持|仍|不变|前提|适用|条件|接口",body[6]) else ""])
    hint(7,"第七章 效果及边界",[
        need(7,r"由于|通过|使|因|从而|避免|基于|减少了|因此","解释措施如何产生效果"),
        need(7,r"预期|推导|可望|有望|在|当|仿真|实测|试验|理论|预计|能够","区分作用条件和证据性质")])
    hint(8,"第八章 保护层次",[
        need(8,r"必要|共同|核心|不可缺|必须|关键|保护","指出共同保留的关系"),
        need(8,r"关系|配合|依赖|依据|根据|用于|基于|连接|传递|结合|若|使|将","说明特征之间如何配合"),
        "第六章出现选项，请核对其是否被写成必需" if re.search("替代|可选|替换|改用",body[6]) and not re.search("可选|替代|替换|分支|不限|并非必要",body[8]) else ""])
    def figures(x): return set(re.findall(r"图\s*(\d+[a-zA-Z]?)",x))
    refs=figures(body[5]+body[6])
    figs=figures(body[9])
    hint(9,"第九章 图文对应",[
        "正文引用未在图说明找到 "+",".join(sorted(refs-figs)) if refs-figs else "",
        "第五、六章未引用 "+",".join(sorted(figs-refs)) if figs-refs else "",
        "" if figs else need(9,"无图|无需附图|未附图|不涉及附图|暂未|拟绘","说明图号或无图原因"),
        "请确认图源是否另附" if word and figs and not meta.get("images") else ""])
    norm=lambda x: re.sub(r"[\W_]+","",x)
    repeated=[f"{a}与{b}" for a in range(3,9) for b in range(a+1,10) if norm(body[a]) and norm(body[a])==norm(body[b])]
    result("D10 章节正文独立性",not repeated,"请分开写第"+"、".join(repeated)+"章")
    def words(x):
        return {v[i:i+2] for v in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+",x) for i in range(len(v)-1)}-set("本发 发明 技术 通过 进行 采用 方法 系统 方案 根据 得到 实施 所述 问题 能够".split())
    hint(11,"跨章对象对应", [f"第{a}与{b}章缺少共同词段，请核对技术对象" for a,b in ((3,4),(4,5),(5,6),(4,7),(5,8),(6,8)) if not words(body[a])&words(body[b])])
    gaps=[str(k) for k in range(1,10) if re.search(r"待填写|待补充|请补[：:]|TODO|待完善|占位符|XXX",body[k],re.I)]
    issues=["检查第"+",".join(gaps)+"章占位文本"] if gaps else []
    if re.search(r"\d\s*(?:[%％]|dB|倍|毫秒|ms|分贝)|实测|实验表明|测试表明",body[7],re.I):
        for pattern,msg in [(r"相比|相较|相对|对照|基线|较之|由.+至","比较对象"),(r"在|条件|工况|样本","测试条件"),(r"见表|见图|报告|记录|数据集|来源|附录|第六章|表\s*\d","可定位出处")]:
            if not re.search(pattern,body[7]):issues.append("第七章量化或验证结论需核对"+msg)
    hint(12,"占位与验证依据",issues)
    check_subsections(lines,inside,meta,in_table,tables,result,hint,rep)



# Content placement is a drafting review, not an automatic legal decision.
def check_placement(text, kind, rep):
    if kind not in {"application","specification","claims","abstract","disclosure"}:
        return
    role = {"claims":"权利要求","abstract":"摘要"}.get(kind,"")
    title = role
    dependent = False
    hits = set()
    seen = False
    for n, raw in enumerate(text.splitlines(),1):
        h = re.sub(r"^(?:第[一二三四五六七八九十\d]+章\s*|\d+(?:\.\d+)*[、.．\s]+)", "", heading_text(raw))
        line = re.sub(r"\s+", "", raw.strip("*# "))
        if not line:
            continue
        if len(h)<48 and not re.search(r"[。；，！？]",h):
            for pattern, label in [
                (r"权利要求书$","权利要求"),(r"(?:说明书)?摘要$","摘要"),
                (r"(?:说明书)?附图$|附图及附图说明|附图说明|参考文献|现有技术对比","跳过"),
                (r"实验结果|仿真结果|试验结果|结果分析|对比结果|技术效果分析|相对于现有技术的技术效果","结果"),
                (r"具体实施|实施例|实施方式|实施流程示例|验证例|实验设置|仿真设置|测试条件|对比例|替代方案","实施"),
                (r"背景技术|技术背景|现有技术$|技术领域|技术问题","背景"),
                (r"(?:本发明的)?有益效果|技术优势|技术措施与作用机理","效果"),
                (r"发明内容|(?:本发明的)?技术方案|方法执行流程|应用场景与总体思路|系统框图及总体架构|关键参数、公式|核心技术|总体架构|系统架构|技术原理|技术关键|关键保护点|欲保护点|技术实现|发明目的|解决方案","原理"),
                (r"说明书$","")]:
                if re.match(pattern,h):
                    role,title=label,h
                    break
        if role in ("","跳过"):
            continue
        seen=True
        if role=="结果":
            continue
        if role=="背景" and re.search(r"现有文献|已有研究|文献\[|对比文件|CN\d{6}|US\d{6}",line):
            continue
        tag=re.search(r"\[\d{4}\]",line)
        def warn(code, issue, action):
            key=(code,title)
            if key in hits:
                return
            hits.add(key)
            loc=tag.group() if tag else f"第{n}行"
            rep.add("WARN",code+" "+issue,f"{title} {loc}「{line[:72]}」{action}")
        if role=="权利要求" and re.match(r"^\d+[.、．]",line):
            dependent=bool(re.match(r"^\d+[.、．](?:根据|如|按照|依照)权利要求",line))
        for label,term in layers.detail_hits(role,line,dependent):
            key=("L4",n,label)
            if key not in hits:
                hits.add(key)
                loc=tag.group() if tag else f"第{n}行"
                rep.add("WARN","L4 "+label+"的适用层次",f"{title} {loc} 命中「{term}」。核对替代后原理是否仍成立。必要限定保留，分支注明适用条件，示例细节归入实施例或结果对比。")
        setup = re.search(
            r"(?:训练.{0,10}验证.{0,10}测试|训练集|验证集|测试集|样本划分).{0,30}\d+|"
            r"每(?:个)?批(?:次)?.{0,14}(?:抽取|随机选|采样)|"
            r"(?:内圈|外圈|每圈|内外圈|采样半径|测点间距).{0,10}\d+(?:\.\d+)?(?:点|个|米|厘米|毫米|mm|cm)|"
            r"(?:初始学习率|训练轮数|批大小|批量大小|随机种子|测试样本数|仿真次数|样机数量|试验次数|重复试验|训练迭代次数).{0,8}\d|"
            r"(?:本例|本次|本实验|本试验|本仿真).{0,15}\d+(?:个|台|组|次|轮|只|路|通道|件|批|点)",line)
        metric=re.search(r"(?:提高|降低|缩短|减少|上升|增加|下降|改善|提升|降至|达到)(?:了|约|分别|平均|为)*[−+-]?\d+(?:\.\d+)?(?:%|％|分贝|dB|秒|毫秒|个百分点|倍|ms)",line)
        explanation=re.search(r"(?:这组结果|上述结果|上述差异|该现象|本例.{0,8}差异).{0,24}(?:归因|由于|原因|解释|所致|相符)|(?:向外|向内|外推|外圈|内圈).{0,45}(?:推算|高阶|测量误差.{0,8}放大)|高阶.{0,15}内圈.{0,20}外圈",line)
        if role!="实施" and setup and not metric:
            warn("L1","疑似将实施条件写入通用表述","核对是否为可替换的样本、参数或布置。非必要设置移至具体实施例，保留必要约束及其依据。")
        if not (setup and metric) and (metric or explanation) and (role!="实施" or (explanation and not metric and not re.search(r"结果表明|表\d|测得|相比",line))):
            warn("L2","核对结果与解释的位置","将本案观测及其解释放在相应对照之后，注明条件和局限。核实是否属于必要机理、已有技术或有依据的效果摘要。")
        if setup and metric and role!="实施":
            warn("L3","设置与结果混写","核对设置、对照与分析能否分辨。允许在结果中简述比较条件。")
    if not seen:
        rep.add("SKIP","L0 内容分层","未定位章节，请人工检查原理、实施和结果的边界。")
    elif not hits:
        rep.add("PASS","L0 内容分层","未命中预设错位模式，仍需复核必要特征和证据边界。")


def test_placement():
    for kind in ("application","disclosure","specification"):
        for heading,body,code in [
            ("背景技术","有些高阶分量在内圈很弱、在外圈较强。","L2"),
            ("核心技术原理","每批抽取1种亮区配置，内圈8点。","L1"),
            ("发明内容","训练、验证及测试数据分别为160、20、20个房间。","L1"),
            ("技术方案","初始学习率为0.001，误差降低3%。","L3"),
            ("具体实施方式","[0075]由内圈向外推算时测量误差容易被放大。","L2"),
            ("技术方案","仿真结果表明误差降低1.2分贝。","L2"),
            ("具体实施例","每批抽取1种亮区配置，内圈8点。",None),
            ("结果分析","有些高阶分量在内圈很弱、在外圈较强。",None),
            ("发明内容","根据两项系数求解，每区至少启用1个控制点。",None),
            ("技术方案","使用启用点设计，全部候选点计算误差。",None),
            ("背景技术","已有研究报告误差降低20%。",None)]:
            r=Report()
            check_placement("## "+heading+"\n"+body,kind,r)
            assert [x[1].split()[0] for x in r.rows if x[0]=="WARN"]==([code] if code else []),(kind,body,r.rows)
    r=Report()
    check_placement("1. 一种方法，每批抽取1种配置。","claims",r)
    assert r.count("WARN")==1
    print("L0-L3 placement: 34 checks PASS")

def check_all(text: str, meta: dict, term_table: str | None,
              request_form: str | None, rep: Report, kind: str = "auto",
              disclosure_layout: str | None = None) -> None:
    remaining: list[str] = []
    spans: dict[str, range] = {}
    sections = find_sections(text, remaining, spans)
    if "image_lines" in meta:
        scope = spans.get("claims")
        meta["claim_images"] = sum(scope is None or pos in scope for pos in meta["image_lines"])
    if "math_layout" in meta:
        section_math = {}
        for name, region in spans.items():
            items = [(role, n) for pos, role, n in meta["math_layout"] if pos in region]
            section_math[name] = (sum(role == "display" for role, n in items),
                                  sum(n for role, n in items if role == "inline"))
        meta["section_math"] = section_math
    if meta.get("equations") or meta.get("script_runs"):
        rep.add("SKIP", "Word 公式的数学含义及实际版面",
                "独立列式按段落统计。行内符号、普通上下标不计入独立列式。"
                "核对图片、手打公式、表格、修订痕迹、数学含义和实际版面。")
    if meta.get("formula_limits"):
        rep.add("WARN", "Word 公式中含需回看原件的结构", "、".join(meta["formula_limits"][:8]))
    inferred = document_kind(text, sections)
    selected = inferred if kind == "auto" else kind
    check_placement(text, selected, rep)
    if selected in ("application","specification","disclosure"):
        layers.audit(text,rep,meta.get("path"),meta.get("previous"))
    meta["document_kind"] = selected
    if selected == "disclosure":
        check_disclosure(text, meta, rep, disclosure_layout or ("review" if kind == "auto" else "standard"))
    spec_body = sections.get("spec")
    claim_body = sections.get("claims")
    abstract = sections.get("abstract")
    if not sections and inferred in ("unknown", selected):
        if selected == "specification":
            spec_body = text
        if kind == "claims":
            claim_body = text
        if kind == "abstract":
            abstract = text
    if selected == "unknown":
        rep.add("SKIP", "文档类型", "未定位到正式文件章节，可用 --kind 明确指定检查对象")
    if selected == "application" and kind == "application":
        missing = [label for key, label in (("spec", "说明书"), ("claims", "权利要求书"),
                                            ("abstract", "说明书摘要"))
                   if not sections.get(key)]
        if missing:
            rep.add("FAIL", "成套申请文本缺少可识别的正文", "、".join(missing))

    if spec_body is None:
        rep.add("SKIP", "S/F 说明书与附图形式", "未定位到说明书正文")
    else:
        check_specification(spec_body, request_form, rep)
    if claim_body is None:
        rep.add("SKIP", "C1–C15 权利要求检查", "未定位到权利要求书正文")
    else:
        check_claims(claim_body, meta, term_table, rep, scan_terms=False)
    check_abstract(abstract, rep)
    if selected in ("disclosure", "unknown"):
        blocks = {DOCUMENT_KINDS[selected] + "全文": text}
    else:
        bodies = {"claims": claim_body, "specification": spec_body, "abstract": abstract}
        blocks = {DOCUMENT_KINDS[key]: body for key, body in bodies.items()
                  if body is not None or selected in ("application", key)}
        # Include titles, captions and text missed by heuristic section boundaries.
        if (sections or selected == "application") and any(line.strip() for line in remaining):
            blocks["其他提取文字"] = "\n".join(remaining)
    check_terms(blocks, term_table, rep)
    check_package(text, meta, rep)


def check_specification(spec_body: str, request_form: str | None, rep: Report) -> None:
    if request_form and os.path.exists(request_form):
        rf, _ = read_text(request_form)
        name = re.search(r"发明名称\s*[:：]\s*(.+)", rf)
        first = next((line for line in spec_body.splitlines() if line.strip()), "")
        spec_name = heading_text(first)
        if not name or not spec_name or spec_name in SPEC_PARTS:
            rep.add("SKIP", "S1 名称与请求书一致", "未能定位两份文件的发明名称")
        elif name[1].strip() != spec_name:
            rep.add("WARN", "S1 说明书名称与请求书名称不一致",
                    f"请求书：{name[1].strip()}｜说明书首行：{spec_name}", "细则第20条")
        else:
            rep.add("PASS", "S1 名称一致性（按请求书比对）")
    else:
        rep.add("SKIP", "S1 名称与请求书一致", "未提供可读的请求书（--request-form）")
    text = spec_body
    lines = text.split("\n")

    # ---------- S: 说明书（细则第20条）
    headings = [heading_text(line) for line in lines]
    missing = [p for p in SPEC_PARTS if p not in headings]
    if missing:
        rep.add("FAIL", "S2/S3 说明书五部分不齐备或标题缺失",
                "缺少：" + "、".join(missing), "细则第20条")
    else:
        pos = [headings.index(p) for p in SPEC_PARTS]
        if pos != sorted(pos):
            rep.add("FAIL", "S2 说明书五部分顺序错误",
                    "实际顺序：" + "→".join(
                        p for _, p in sorted(zip(pos, SPEC_PARTS))), "细则第20条")
        else:
            rep.add("PASS", "S2/S3 说明书五部分齐备且顺序正确")

    bad_ref = [f"第{i+1}行：{ln.strip()[:60]}" for i, ln in enumerate(lines)
               if re.search(r"如权利要求.{0,12}所述的", ln)]
    if bad_ref:
        rep.add("FAIL", "S7 说明书使用「如权利要求……所述的……」引用语",
                "\n".join(bad_ref[:5]), "细则第20条第三款")
    else:
        rep.add("PASS", "S7 说明书无被禁引用语")

    hits = [(w, ln.strip()[:60]) for ln in lines for w in PROMO_CLEAR if w in ln]
    if hits:
        rep.add("FAIL", "S8 说明书含商业性宣传用语",
                "\n".join(f"「{w}」 {c}" for w, c in hits[:5]), "细则第20条第三款")
    else:
        rep.add("PASS", "S8 说明书无明确商业宣传用语")
    border = []
    for w in PROMO_BORDER:
        for m in re.finditer(w, text):
            a, b = max(0, m.start() - 14), min(len(text), m.start() + len(w) + 14)
            border.append((w, "…" + text[a:b].replace("\n", " ") + "…"))
    if border:
        rep.add("WARN", "S8 核对词语的技术含义（如最优解、相位领先）及评价依据",
                "\n".join(f"「{w}」 {c}" for w, c in border[:6]))

    if re.search(r"SEQ\s*ID\s*NO", text, re.I):
        if "序列表" not in text:
            rep.add("FAIL", "S9 含序列但说明书未包含序列表",
                    "检出 SEQ ID NO，未找到「序列表」", "细则第20条第四款")
        else:
            rep.add("PASS", "S9 序列与序列表并存")
    else:
        rep.add("SKIP", "S9 序列表", "文中未检出核苷酸/氨基酸序列")

    # ---------- F: 附图（细则第21条）
    figs = figure_numbers(spec_body)
    if figs:
        if figs != list(range(1, len(figs) + 1)):
            rep.add("FAIL", "F1 附图编号不连续", f"检出编号 {figs}", "细则第21条")
        else:
            rep.add("PASS", f"F1 附图编号连续（图1–图{max(figs)}）")
        undeclared = [n for n in figs if not re.search(rf"图\s*{n}\b", spec_body)]
        if undeclared:
            rep.add("WARN", "F1 部分图号未在附图说明中说明", f"图{undeclared}")
    else:
        rep.add("SKIP", "F1 附图编号", "未检出「图N」表述")

    marks = {}
    for m in re.finditer(r"([\u4e00-\u9fa5]{2,10})\s*[（(]\s*(\d{1,3})\s*[)）]", text):
        marks.setdefault(int(m.group(2)), set()).add(m.group(1))
    dup = {k: v for k, v in marks.items() if len(v) > 1}
    if dup:
        rep.add("WARN", "F4 同一附图标记对应多个部件名",
                "\n".join(f"标记{k}：{'、'.join(sorted(v))}" for k, v in list(dup.items())[:5]),
                "细则第21条第二款")
    elif marks:
        rep.add("PASS", f"F4 附图标记与部件名一一对应（{len(marks)} 个标记）")
    else:
        rep.add("SKIP", "F4 附图标记一致性", "未检出形如「传感器（1）」的标记")
    rep.add("SKIP", "F2/F3 附图标记双向一致",
            "需要附图图像本身；文本侧无法确认标记是否实际出现在图中")
    rep.add("SKIP", "F5/F6/F7 附图注释、线条、版心框线", "需渲染后目视检查")

# Match whole numbers only. A bare number after a part name is a review
# candidate, not a verdict. Retain candidates such as “传感器12与支架3连接”.
_BARE_MARK = re.compile(r"([\u4e00-\u9fff]{2,})[ \t]*([0-9]{1,4})(?!\d|[.．]\d|[)）])")
_NON_MARK_PREFIX = re.compile(
    r"(?:权利要求|步骤|工序|图|表|第|编号|序号|等于|大于|小于|至少|至多|"
    r"不超过|不低于|不少于|高于|低于|超过|小于等于|不高于|为|加|减|乘以|除以|"
    r"加上|减去|取值|设定为|设为|取|达到|增加到|降低到)$")
_UNIT = re.compile(
    r"(?:个|只|组|路|种|级|倍|位(?!于)|次|行(?!进|驶)|列|阶|维|项|对(?!准|应|接|齐)|秒|小时|分钟|毫秒|"
    r"千克|克|米|厘米|毫米|微米|分贝|千赫兹|赫兹|摄氏度|伏特|欧姆|"
    r"[%％℃°]|(?:k?Hz|MHz|GHz|dB|mm|cm|m|kg|ms|s|V|mA)(?![a-zA-Z]))")


def bare_figure_marks(text):
    for match in _BARE_MARK.finditer(text):
        prefix, value = match.groups()
        tail = text[match.end():].lstrip(" \t")
        if not int(value) or _NON_MARK_PREFIX.search(prefix) or _UNIT.match(tail):
            continue
        if prefix.endswith(("与", "和", "将")) and re.match(r"相(?:加|减|乘|除)|求和", tail):
            continue
        yield match[0]


def audit_execution(claims, previous, rep):
    """Surface candidate implementation restrictions, not legal judgments."""
    prior = re.split(r"(?m)^\s*(?:说明书|技术领域|具体实施方式)\s*$", previous or "", maxsplit=1)[0]
    old = extract_claims(prior)[1]
    rules = (
        ("AQ1", r"(?:每个|各个|每一|所有)(?:声学)?(?:场景|样本|任务|工况|环境|批次)(?:下|中|内)?的?(?:每种|每一种|各个|所有|全部|每个)[^，。；]{0,10}(?:配置|组合|方案|参数组)|(?:遍历|穷举)(?:全部|所有)[^，。；]{0,12}(?:配置|组合)",
         "全组合遍历", "抽取部分配置是否仍可实现目的？区分选取范围和完整评价范围。"),
        ("AQ2", r"(?:分别|依次|单独|逐一|显式)(?:地)?(?:确定|求得|求取|计算|得到|生成)[^。；]{0,50}(?:梯度|偏导|导数)[^。；]{0,36}(?:相加|求和|累加|加和)",
         "显式拆分计算", "自动微分或融合计算能否保留同一依赖？核对实际递推或重算路径及分步必要性。"))
    def hit(pattern, body):
        text = re.sub(r"\s+", "", body)
        return next((m.group() for m in re.finditer(pattern,text)
                     if not text[:m.start()].endswith(("无需","不必","不要求","无须","不需要"))), None)
    for n,body in claims.items():
        for code,pattern,label,question in rules:
            example = hit(pattern,body)
            if example:
                delta = ("与上一版同号项相比新增或回流，核对编号及历史决定。" if n in old and not hit(pattern,old[n]) else "")
                rep.add("WARN", f"{code} 权利要求{n} 复核{label}", f"「{example}」{delta}{question}")


def check_claims(block: str, meta: dict, term_table: str | None, rep: Report,
                 *, scan_terms: bool = True) -> None:
    numbers, claims = extract_claims(block)
    audit_execution(claims, meta.get("previous"), rep)
    lines = block.splitlines()
    if not claims:
        rep.add("FAIL", "C1 权利要求书未检出权项编号", "已定位权利要求书，请核对权项编号格式")
    else:
        nums = sorted(claims)
        if numbers != list(range(1, len(numbers) + 1)):
            rep.add("FAIL", "C1 权利要求编号顺序错误、不连续或重复",
                    f"检出编号 {numbers}", "细则第22条")
        else:
            rep.add("PASS", f"C1 权利要求编号连续（1–{len(nums)}）")

        if meta["kind"] == "docx" and meta.get("claim_images", meta.get("images", 0)):
            count = meta.get("claim_images", meta.get("images"))
            rep.add("WARN", "C3 需核对权利要求书中的图形对象",
                    f"检出 {count} 个待核图形对象，请检查锚点与实际显示位置", "细则第22条第三款")
        elif meta["kind"] == "docx":
            rep.add("PASS", "C3 权利要求区段未检出嵌入图形对象")
        else:
            imgs = [ln.strip()[:40] for ln in lines if re.search(r"!\[[^\]]*\]\(", ln)]
            if imgs:
                rep.add("WARN", "C3 文本含图片引用，需确认不在权利要求书中",
                        "\n".join(imgs[:3]))
            else:
                rep.add("PASS", "C3 未检出图片引用")

        bad4 = [(n, m.group(0)) for n, b in claims.items()
                for m in re.finditer(r"如说明书.{0,10}?所述|如图\s*\d*\s*所示", b)]
        if bad4:
            rep.add("WARN", "C4 权利要求使用受限引用语（须确属绝对必要）",
                    "\n".join(f"权利要求{n}：{s}" for n, s in bad4[:5]), "细则第22条第三款")
        else:
            rep.add("PASS", "C4 权利要求无受限引用语")

        bare = [(n, label) for n, b in claims.items() for label in bare_figure_marks(b)]
        if bare:
            rep.add("WARN", "C5 疑似附图标记未加括号",
                    "\n".join(f"权利要求{n}：{s}" for n, s in bare[:5]), "细则第22条第四款")
        else:
            rep.add("PASS", "C5 未检出未加括号的部件标记")

        # Only a leading dependency binds inherited limitations. A call to
        # another claim inside a device body is not by itself a dependency.
        lead = re.compile(r"^(?:根据|如|依照|按照|依据|依|按|基于)?权利要求")
        bodies = {n: re.sub(r"\s+", "", b) for n, b in claims.items()}
        indep = [n for n, body in bodies.items() if not lead.match(body)]
        if not indep:
            rep.add("FAIL", "C8 未找到独立权利要求", "全部权项均引用其他权项", "细则第23条")
        elif len(indep) == 1:
            first = min(nums)
            if indep[0] != first:
                rep.add("FAIL", "C8 独立权利要求未写在同一发明的从属权利要求之前",
                        f"独权为权利要求{indep[0]}，首项为{first}", "细则第24条第三款")
            else:
                rep.add("PASS", f"C8 单一独权（权利要求{indep[0]}）且置于从权之前")
            if not re.search(r"其特征(在于|是)", claims[indep[0]]):
                rep.add("WARN", "C7 独权未使用「其特征在于」引出特征部分",
                        "若性质不适于前序+特征写法可另行说明", "细则第24条第二款")
            else:
                rep.add("PASS", "C7 独权含「其特征在于」特征部分")
        else:
            rep.add("WARN", "C8 检出多个独立权利要求",
                    f"独权：{indep}。方法+产品并列时须审查单一性与是否属同一发明构思",
                    "细则第24条第三款；专利法第31条第1款")

        refs: dict[int, list[int]] = {}
        # Parse the leading reference once for C9–C12, including repeated
        # prefixes, number ranges and elective alternatives. Do not expand
        # an invalid range beyond the size of this filing.
        prefix = re.compile(
            r"(?P<numbers>第?\d{1,6}项?(?:(?:至|到|[-~～—–－、,，或和与及]|以及)"
            r"(?:权利要求)?第?\d{1,6}项?)*)"
            r"(?P<choice>中?的?任(?:意)?一项?|之一)?所述")
        parsed = {}
        for n, body in bodies.items():
            start = lead.match(body)
            if not start:
                continue
            m = prefix.match(body, start.end())
            if not m:
                continue
            numbers = re.sub(r"权利要求|第|项", "", m["numbers"])
            parents = []
            for part in re.split(r"以及|[、,，和或与及]", numbers):
                bounds = re.split(r"[-~～—–－至到]", part)
                if len(bounds) == 1:
                    parents.append(int(part))
                elif len(bounds) == 2 and 0 < int(bounds[0]) <= int(bounds[1]) <= len(nums):
                    parents.extend(range(int(bounds[0]), int(bounds[1])+1))
                else:
                    if len(bounds) == 2 and int(bounds[1]) > len(nums):
                        parents.append(int(bounds[1]))
                    else:
                        parents.clear()
                    break
            if parents:
                refs[n] = parents
                parsed[n] = (numbers, m["choice"], body[m.end():])

        unresolved_refs = [n for n in claims if n not in indep and n not in refs]
        bad10 = [(n, x) for n, r in refs.items() for x in r if x >= n or x not in claims]
        if bad10:
            rep.add("FAIL", "C10 从属权利要求引用了非在前或不存在的权项",
                    "\n".join(f"权利要求{n} → 引用权利要求{x}" for n, x in bad10[:6]),
                    "细则第25条第二款")
        elif unresolved_refs:
            rep.add("SKIP", "C10 从属引用未完整解析",
                    f"权利要求 {unresolved_refs} 的引用编号或句式需人工确认")
        else:
            rep.add("PASS", "C10 全部从属权利要求仅引用在前权项")

        bad9 = list(unresolved_refs)
        for n, (_, _, suffix) in parsed.items():
            if not re.match(r"[^。]*?其特征", suffix):
                bad9.append(n)
        if bad9:
            rep.add("WARN", "C9 从权缺少「引用部分 + 限定部分」标准句式",
                    f"权利要求 {bad9}", "细则第25条第一款")
        else:
            rep.add("PASS", "C9 从权句式合于引用部分+限定部分")

        multi = {n: r for n, r in refs.items() if len(r) > 1}
        bad11 = []
        for n, r in multi.items():
            numbers, tail, _ = parsed[n]
            explicit_or = re.fullmatch(r"\d+(?:或\d+)+", numbers)
            if not tail and not explicit_or:
                bad11.append((n, r, tail))
        if bad11:
            rep.add("WARN", "C11 多项从属可能未采用择一引用表述",
                    "\n".join(f"权利要求{n} 引用 {r}（连接词：{t or '无'}）；"
                              f"建议写成「…中任一项所述」" for n, r, t in bad11[:5]),
                    "细则第25条第二款")
        elif unresolved_refs:
            rep.add("SKIP", "C11 从属引用未完整解析", f"权利要求 {unresolved_refs}")
        elif multi:
            rep.add("PASS", f"C11 多项从属均为择一引用（{len(multi)} 项）")
        else:
            rep.add("PASS", "C11 无多项从属权利要求")

        bad12 = []
        for n, r in multi.items():
            for x in r:
                if x in multi and x != n:
                    bad12.append((n, x))
        if bad12:
            rep.add("FAIL", "C12 多项从属权利要求以另一项多项从属权利要求为基础",
                    "\n".join(f"权利要求{n}（多项）→ 权利要求{x}（多项）" for n, x in bad12[:6]),
                    "细则第25条第二款")
        elif unresolved_refs:
            rep.add("SKIP", "C12 从属引用链未完整解析", f"权利要求 {unresolved_refs}")
        else:
            rep.add("PASS", "C12 无多项从属叠加引用")

    if scan_terms:
        check_terms({"权利要求书": block}, term_table, rep)

def check_abstract(abstract: str | None, rep: Report) -> None:
    if not abstract:
        rep.add("SKIP", "A1–A6 说明书摘要", "未定位到「说明书摘要」一节")
    else:
        flat = re.sub(r"\s", "", abstract)
        if len(flat) > 300:
            rep.add("FAIL", "A3 摘要超过 300 字",
                    f"实际 {len(flat)} 字（含标点，上限 300）；超出 {len(flat)-300} 字",
                    "《专利审查指南》第二部分第二章 2.4（不在细则中）")
        else:
            rep.add("PASS", f"A3 摘要 {len(flat)} 字（≤300）")

        if re.search(r"^\s*(摘要|说明书摘要)\s*[:：]", abstract) or abstract.lstrip().startswith("#"):
            rep.add("FAIL", "A4 摘要使用了标题", abstract.strip().split("\n")[0][:40],
                    "指南 2.4（初审 4.5.1）")
        else:
            rep.add("PASS", "A4 摘要未使用标题")

        ah = [w for w in PROMO_CLEAR if w in abstract]
        if ah:
            rep.add("FAIL", "A5 摘要含商业性宣传用语", "、".join(ah), "细则第26条第二款")
        else:
            rep.add("PASS", "A5 摘要无明确商业宣传用语")
        ambiguous = [w for w in PROMO_BORDER if w in abstract]
        if ambiguous:
            rep.add("WARN", "A5 核对词语的技术含义及评价依据", "、".join(ambiguous))

        if not re.search(r"(技术领域|属于.{2,20}领域)", abstract[:80]):
            rep.add("WARN", "A1 摘要首段未写明所属技术领域", abstract[:60])
        else:
            rep.add("PASS", "A1 摘要写明名称与技术领域")

        rep.add("SKIP", "A2 摘要以技术方案为主", "需人工判断技术问题/方案要点/用途的配比")
        rep.add("SKIP", "A7/A8 摘要附图指定与可分辨性",
                "需请求书图号字段与渲染后目视检查")

def check_package(text: str, meta: dict, rep: Report) -> None:
    filing = meta["document_kind"] in ("application", "specification", "claims", "abstract")
    ph = [match[0] for match in PLACEHOLDERS.finditer(text)]
    if ph:
        item = "P4 申请文本残留占位符或待补充标记" if filing else "草稿待确认或待补充项"
        rep.add("FAIL" if filing else "WARN", item, "、".join(dict.fromkeys(ph[:6])))
    elif filing:
        rep.add("PASS", "P4 无残留占位符")

    ev = []
    for w in EVIDENCE_BLACK:
        for m in re.finditer(w, text):
            if re.search(r"(?:不是|并非|尚未)\s*$", text[max(0, m.start() - 8):m.start()]):
                continue
            a, b = max(0, m.start() - 18), min(len(text), m.start() + len(w) + 18)
            ev.append((w, "…" + text[a:b].replace("\n", " ") + "…"))
    if ev:
        rep.add("WARN", "证据语言：疑似把目标/设计值写成已取得的结果",
                "\n".join(f"「{w}」 {c}" for w, c in ev[:8])
                + "\n本项为技能自有证据纪律，非法律规定；改法：改为验收标准或设计参数，并标注证据等级")
    else:
        rep.add("PASS", "证据语言未检出高风险表述")

    if not filing:
        rep.add("SKIP", "P1–P4 申请文件交付检查", "目前按交底书或未识别文档处理")
    elif meta["kind"] == "docx":
        if meta["revision"]:
            rep.add("WARN", "P3 文档含修订痕迹或批注", "检出 w:ins / w:del / 批注引用")
        else:
            rep.add("PASS", "P3 无修订痕迹与批注残留")
        rep.add("SKIP", "P1 页码分文件连续", "需检查各 sectPr 页脚域；建议人工确认")
        rep.add("SKIP", "P2 黑白与线条清晰度", "需渲染后检查")
    else:
        rep.add("SKIP", "P1–P3 页码、黑白、修订痕迹", "非 docx 输入，不适用")


# ---------------------------------------------------------------- self-test

DEMO_BAD = """# 一种示例方法

## 说明书摘要

本发明公开一种基于多通道音频的环境音场景重建方法，属于声学信号处理技术领域。该方法采集多通道音频信号并提取双耳房间冲激响应特征，通过声事件检测网络获得声事件类别与方位，结合房间几何先验反演反射路径，最终渲染出可听化的空间音频场景。该方法显著提高场景还原度，现场应用后还原度达到92%，已实现端到端实时输出，可广泛用于虚拟现实、影视后期与智能座舱等场景，具有精准的空间定位能力与良好的听感一致性表现。相比现有技术，本发明大幅提升了重建效率与主观听感评分，并且在复杂混响环境下依然保持稳定表现，适用于需要高保真空间音频的多种应用场合，可广泛部署于虚拟现实终端、影视后期工作站、智能座舱与远程会议系统等各类需要实时空间音频渲染的产品之中。

## 权利要求书

1. 一种基于多通道音频的环境音场景重建方法，其特征在于，包括：采集音频；渲染场景。

2. 根据权利要求 4 所述的方法，其特征在于，所述冲激响应按倍频程归一化。

3. 根据权利要求 1 至 3 所述的方法，其特征在于，所述网络为卷积循环神经网络。

4. 根据权利要求 3 所述的方法，其特征在于，所述反演采用镜像源法。

5. 根据权利要求 2 所述的方法，其特征在于，参数如说明书第三部分所述。

## 说明书

技术领域

本发明属于声学信号处理技术领域。

背景技术

现有方法还原度不足。

发明内容

本发明解决上述问题。

具体实施方式

【待补充】
"""


def test_terms() -> None:
    import tempfile
    from pathlib import Path

    for kind, code in (("specification", "S8 "), ("abstract", "A5 ")):
        rep = Report()
        check_all("相位领先时在给定约束下求最优解。", {"kind":"text"}, None, None, rep, kind)
        statuses = [s for s, item, _, _ in rep.rows if item.startswith(code)]
        if "WARN" not in statuses or "FAIL" in statuses:
            raise AssertionError(f"{kind} 将技术术语直接判为宣传用语")
    with tempfile.TemporaryDirectory() as temp:
        table = Path(temp) / "terms.tsv"

        def run(body: str, kind: str, path: str | None = str(table)) -> list[tuple[str, str]]:
            rep = Report()
            check_all(body, {"kind": "text"}, path, None, rep, kind)
            return [(status, item) for status, item, _, _ in rep.rows if item.startswith("T4 ")]

        table.write_text("中文术语\t英文对应\t缩写\t定义\t首次出现\t禁用词\t依据来源\n"
                         "基准位置\treference position\t—\t定义，条件,说明\t[0003]\t旧基准、旧称\t材料\n"
                         "测量区\tmeasurement zone\t—\t定义，含逗号\t[0005]\t—\t材料\n",
                         encoding="utf-8-sig")
        if read_term_table(str(table)) != (["基准位置", "测量区"], ["旧基准", "旧称"]):
            raise AssertionError("TSV 定义中的逗号导致列错位")
        for kind in ("claims", "specification", "abstract", "disclosure"):
            if [s for s, _ in run("旧基准", kind)] != ["FAIL"]:
                raise AssertionError(f"{kind} 禁用词漏检")
        if [s for s, _ in run("[0003] 基准位置", "abstract")] != ["PASS"]:
            raise AssertionError("区段编号被误当禁用词")
        body = "旧称\n说明书摘要\n旧称\n权利要求书\n1. 旧称。\n说明书\n技术领域\n旧称"
        hits = run(body, "application")
        if len(hits) != 4 or any(status != "FAIL" for status, _ in hits):
            raise AssertionError("申请文本的分区检查缺漏")
        if run("", "claims")[0][0] != "SKIP" or run("正文", "abstract", None)[0][0] != "SKIP":
            raise AssertionError("空正文或缺少术语表不应通过")
        table = Path(temp) / "terms.csv"
        table.write_text('禁用/易混词,定义,术语\n"旧词,旧写法","甲,乙，丙",新词\n', encoding="utf-8")
        if read_term_table(str(table)) != (["新词"], ["旧词", "旧写法"]):
            raise AssertionError("CSV 列顺序或引号处理错误")
        for invalid in ("", "术语,禁用词\n", "术语,定义\n甲,乙\n", "术语,禁用词\n甲,乙,丙\n"):
            table.write_text(invalid, encoding="utf-8")
            if [s for s, _ in run("正文", "claims", str(table))] != ["FAIL"]:
                raise AssertionError("术语表错误时不应通过")
        table.write_text("术语,禁用词\n甲,无\n", encoding="utf-8")
        if [s for s, _ in run("正文", "claims", str(table))] != ["SKIP"]:
            raise AssertionError("无可查词时不应通过")



def test_word_notation() -> None:
    """Exercise installed copies without an external template or office suite."""
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / "example.docx"
        claim = ('<w:p><w:r><w:t>1.一种装置，其特征在于，至少有1个控制点，'
                 '取值为1时将实数与1相加。</w:t></w:r></w:p>')
        image = '<w:p><w:r><w:drawing/></w:r></w:p>'
        others = ('<w:p><w:r><w:t>说明书</w:t></w:r></w:p>'
                  '<w:p><w:r><w:t>第l个元件，H</w:t></w:r>'
                  '<w:r><w:rPr><w:vertAlign w:val="subscript"/></w:rPr><w:t>Z</w:t></w:r>'
                  '<m:oMath><m:f><m:num><m:r><m:t>x</m:t></m:r></m:num>'
                  '<m:den><m:r><m:t>y</m:t></m:r></m:den></m:f></m:oMath></w:p>')
        for body, expected in ((claim + others + image, "PASS"), (claim + image + others, "WARN")):
            with zipfile.ZipFile(file, "w") as doc:
                doc.writestr("word/document.xml", '<w:document xmlns:w="urn:w" xmlns:m="urn:m">'
                             '<w:body><w:p><w:r><w:t>权利要求书</w:t></w:r></w:p>' +
                             body + '</w:body></w:document>')
            text, meta = read_text(str(file))
            report = Report()
            check_all(text, meta, None, None, report)
            status = {item.split()[0]: s for s, item, *_ in report.rows}
            if ("第l个元件，H_Z(x)/(y)" not in text or status.get("C3") != expected
                    or status.get("C5") != "PASS" or not list(bare_figure_marks("传感器1位于支架2上"))):
                raise AssertionError("Word 公式、图形位置或部件编号的回归样例未通过")


def test_disclosure_layout() -> None:
    """Exercise the installed Word checker without office-suite dependencies."""
    import tempfile

    def para(value):
        return f"<w:p><w:r><w:t>{value}</w:t></w:r></w:p>"

    table = "<w:tbl>" + "".join("<w:tr>" + "".join(
        "<w:tc>" + para(x) + "</w:tc>" for x in row) + "</w:tr>" for row in (
            ("来源与技术路线", "已公开的做法", "现有局限与本发明的区别"),
            ("试验样例", "手动调节止挡", "根据位移反馈自动调节"))) + "</w:tbl>"
    case = ("技术交底书\n一、发明名称\n止挡装置\n二、技术领域\n机械定位。\n三、背景技术\n"
            "手动调节时难以同时测量间隙。\n（二）现有技术对比表\n表对象\n四、本发明所要解决的技术问题\n在测距时因手动调节难以控制间隙。\n"
            "五、本发明的技术方案\n图1中测距件采集间隙，根据间隙驱动止挡。\n六、具体实施方式\n"
            "先安装止挡，随后根据间隙驱动，达到设定位置时停止。\n七、本发明的有益效果\n"
            "通过间隙反馈预期减少手动调节。\n八、本发明的技术关键点及欲保护点\n核心为根据间隙反馈控制止挡。\n"
            "九、附图及附图说明\n图1表示装置。")
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "sample.docx"
        for tin, bad in ((table, False), (para("来源与技术路线 | 已公开的做法 | 本发明的区别"), True)):
            body = "".join(tin if line == "表对象" else para(line) for line in case.splitlines())
            with zipfile.ZipFile(path, "w") as doc:
                doc.writestr("word/document.xml", '<w:document xmlns:w="urn:w"><w:body>' + body +
                             '</w:body></w:document>')
            text, meta = read_text(path)
            rep = Report()
            check_all(text, meta, None, None, rep, "disclosure")
            checked = {item.split()[0]: status for status, item, *_ in rep.rows if item.split()[0] in ("D1","D2","D3","D4")}
            if checked != {"D1": "PASS", "D2": "PASS", "D3": "FAIL" if bad else "PASS", "D4": "PASS"}:
                raise AssertionError(f"交底书 Word 原生表与伪表判别异常 {checked}")


def self_test() -> int:
    test_placement()
    test_patent_layers.test(Report,check_all)
    def aq(text, prior=""):
        report = Report()
        check_all(text,dict(kind="text",previous=prior),None,None,report,"claims")
        return str([r for r in report.rows if r[1].startswith("AQ")])
    all_configs = "1. 一种训练方法，针对每个声学场景下的每种控制点配置训练。"
    split = "1. 一种训练方法，分别确定第一梯度和第二梯度并将二者相加。"
    fused = "1. 一种训练方法，选取当前配置，对全部候选点评价，梯度均包含两条路径的贡献。"
    assert "AQ1" in aq(all_configs)
    assert "AQ2" in aq(split,all_configs)
    assert aq(fused,split) == "[]"
    assert aq("1. 一种方法，无需遍历全部配置，无需分别计算梯度再求和。") == "[]"
    for bad in (all_configs,split,"1. 一种方法，逐一求取各偏导并求和。"):
        assert "新增或回流" in aq(bad,fused)
    rep = Report()
    meta = {"path": "<self-test:bad>", "kind": "text", "chars": len(DEMO_BAD),
            "revision": False, "images": 0}
    check_all(DEMO_BAD, meta, None, None, rep)
    print(rep.render(meta))
    caught = {r[1].split()[0] for r in rep.rows if r[0] in ("FAIL", "WARN")}
    required = ["S2/S3", "C10", "C11", "A3", "P4"]
    missing = [e for e in required if e not in caught]
    print("\n[self-test] 应命中：" + "、".join(required))
    if missing:
        print("[self-test] 失败：以下项未被检出 " + "、".join(missing))
        return 1

    disclosure = (
        "技术交底书\n一、技术领域\n二、背景技术及其缺陷\n三、具体实施方式\n"
        "1. 将止挡安装在支架上。\n2. 施加推力。\n"
        "建议保护布局\n【待确认：止挡材料】\n不是已实现的样机。"
    )
    disclosure_report = Report()
    check_all(disclosure, meta, None, None, disclosure_report)
    if (meta["document_kind"] != "disclosure" or disclosure_report.count("FAIL")
            or not any(status == "SKIP" and item.startswith("C1–C15")
                       for status, item, _, _ in disclosure_report.rows)
            or not any(status == "WARN" and item.startswith("草稿待确认")
                       for status, item, _, _ in disclosure_report.rows)
            or any(item.startswith("证据语言：") for _, item, _, _ in disclosure_report.rows)):
        print("[self-test] 失败：交底书实施步骤、待确认项或否定句处理有误")
        return 1

    claim = "1. 一种止挡装置，其特征在于，包括止挡和支架。"
    mixed_report = Report()
    check_all(f"技术交底书\n一、权利要求书（草案）\n{claim}\n二、实施例\n1. 装配。",
              meta, None, None, mixed_report)
    raw_claim_report = Report()
    check_all(f"{claim}\n{claim}", meta, None, None, raw_claim_report, "claims")
    if (mixed_report.count("FAIL")
            or not any(status == "PASS" and item.startswith("C1 权利要求编号连续")
                       for status, item, _, _ in mixed_report.rows)
            or not any(status == "FAIL" and item.startswith("C1 权利要求编号")
                       for status, item, _, _ in raw_claim_report.rows)):
        print("[self-test] 失败：交底书内的显式权项区段或独立权利要求书编号处理有误")
        return 1

    try:
        test_terms()
        test_word_notation()
        test_disclosure_layout()
    except (AssertionError, OSError, ValueError, csv.Error) as exc:
        print(f"[self-test] 术语或 Word 测试失败：{exc}")
        return 1
    print("[self-test] 通过：正式申请错误、交底书九章内容与原生对比表、章节边界、重复权项、术语表解析、分区禁用词、Word 公式和图形定位")
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="中国发明专利形式合规检查（实现 formal-checklist.md 的机器可判项）")
    ap.add_argument("path", nargs="?", help="待检查的 .md/.txt/.docx")
    ap.add_argument("--kind", choices=("auto", "disclosure", "claims", "specification", "abstract",
                                      "application"), default="auto",
                    help="文档类型。无标题的单件申请文件请显式指定")
    ap.add_argument("--term-table", help="术语表 TSV/CSV（中文术语|英文|缩写|定义|首次出现|禁用词|来源）")
    group=ap.add_mutually_exclusive_group()
    group.add_argument("--init-review",help="建立交底书例外记录，随后仍需运行检查")
    group.add_argument("--review-file",help="读取与本版交底书绑定的记录")
    ap.add_argument("--disclosure-layout", choices=("standard", "review", "custom"),
                    help="交底书结构。显式 --kind disclosure 默认严格检查，自动识别或 review 仅提示，custom 依指定模板另核")
    ap.add_argument("--request-form", help="请求书文本，用于核对发明名称（S1）")
    ap.add_argument("--self-test", action="store_true", help="用内置错误样本自检")
    ap.add_argument("--quiet", action="store_true", help="只输出统计行")
    ap.add_argument("--previous",help="同类上一版原稿，核对公式引用及权项中新出现的遍历和分步限定")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.path:
        ap.print_help()
        return 2
    if not os.path.exists(args.path):
        sys.exit(f"文件不存在：{args.path}")

    try:
        text, meta = read_text(args.path)
        if args.previous:meta["previous"]=read_text(args.previous)[0]
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print(f"无法读取正文，请检查 UTF-8 编码或 DOCX 文件。{exc}", file=sys.stderr)
        return 2
    meta["path"] = args.path
    if args.init_review or args.review_file:
        if args.kind!="disclosure":ap.error("记录仅用于 --kind disclosure")
        try:
            if args.init_review:
                digest=hashlib.sha256(Path(args.path).read_bytes()).hexdigest()
                with open(args.init_review,"x",encoding="utf8") as out:
                    json.dump({"sha256":digest,"omit":{},"figure":{}},out,indent=2)
                print("已建立内部记录，填写后用 --review-file 执行检查。本次未作检查。")
                return 0
            meta["review"]=read_review(args.path,args.review_file)
        except (OSError,ValueError) as exc:ap.error(str(exc))
    rep = Report()
    check_all(text, meta, args.term_table, args.request_form, rep, args.kind, args.disclosure_layout)
    out = rep.render(meta)
    if args.quiet:
        print(f"未通过 {rep.count('FAIL')}，待确认 {rep.count('WARN')}，"
              f"未检查 {rep.count('SKIP')}，通过 {rep.count('PASS')}")
    else:
        print(out)
    return 1 if rep.count("FAIL") else 0


if __name__ == "__main__":
    # Use the same encoding in the terminal and in captured reports.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
