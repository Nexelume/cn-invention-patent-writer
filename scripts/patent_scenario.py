"""Bind a first-principles review to this draft and its actual supporting files."""
from __future__ import annotations

import hashlib
import re
from collections import Counter

import patent_arithmetic as arithmetic
import patent_checks as checks
import patent_citations as citations
import patent_quantities as quantities

ID = "six.scenario"
NOTES = {
    "scene": "实际对象、任务、设备及工况来源，区分拟实施和已发生",
    "principle": "最小物理或信息关系、变量含义及成立前提",
    "availability": "决策时可取得的输入、取得方式、时基与误差",
    "constraints": "量纲、量级、可达范围、时延或资源约束及其依据",
    "chain": "输入经何种操作作用于对象，输出如何影响所述结果",
    "boundary": "改变或移除关键前提，指出失效原因和效果边界",
    "crosscheck": "用独立估算、反推或极限工况交叉核对，列出人工核对项",
    "conclusion": "在何条件下可成立，哪些效果不得外推",
}
FLAGS = ("reachable", "causal", "consistent")
_CUE = re.compile(r"算例|举例|实施例|应用场景|使用场景|实际场景|工况|具体实施方式|实例[一二三四五六七八九十\d]")
_RESULT = {
    "measured": re.compile(r"实测(?=.{0,22}\d)|实测(?:值|数据|结果|表明|为|得到|达到|显示|发现|耗时)|经(?:实测|测试|试验|实验)|"
                           r"(?:测试|实验|试验)(?:结果(?:为|表明|显示|如下)|表明|显示)|(?:现场|连续|累计)运行(?:了|(?=\s*\d))|无漏检|零误报"),
    "simulation": re.compile(r"仿真(?:值|数据|表明|显示|得到|结果|(?=.{0,18}\d))|模拟结果表明"),
}
_CALC = re.compile(r"算例|代入|计算(?:得|结果|可知)|求得|推算|折合|换算(?:得|为)|由此得|据此算出")
_WITHIN = re.compile(r"(\d+(?:\.\d+)?\s*(?:毫秒|微秒|秒|分钟|小时|ms|μs|us|ns|s|min|h))\s*(?:之|以)?内(?!部)")
_BUDGET = re.compile(r"预算|不得超过|不超过|不得低于|不低于|必须小于|须在.{1,16}内|上限|下限|时限|截止时间|≤|≥|[<>]=")
_NEGATIVE = re.compile(r"未(?:经|做|作|进行|提供|给出|开展|获得|报告|声称)|无(?:需|任何)?|非|不(?:是|含|作|宣称|代表|涉及)|"
                       r"拟(?:进行|开展)?|计划|目标|预期|仅为|尚无|没有|未|不含|要求|需用|需经")
_UNSUPPORTED = re.compile(r"随意假设|随便取|为方便(?:计算|说明)假设|任意编造|虚构(?:案例|场景|数据|数值)|"
                          r"臆造|数据为杜撰|凭空设定|仅为凑数")
_RECORD = {
    "measured": re.compile(r"实测|实验记录|试验记录|测试记录|测量记录|采集记录|测量值|实车测试|measured|measurement|test log", re.I),
    "simulation": re.compile(r"仿真|模拟运行|simulat(?:ed|ion)|solver log", re.I),
}


class Question(dict):
    """Only the active scan holds source text. Never serialize evidence files into a checklist."""
    def __init__(self, markers, documents, files):
        super().__init__(id=ID, allow_na=False, markers=markers, fields=NOTES,
                         references=["draft", *files],
                         prompt="从第一性原理逐例核对真实工况、输入可得性和因果时序。"
                         "清点漏识别的正文、图表与分支，按 references/scenario-review.md 填写 scenarios。"
                         "同一工况可合并行号。数字须有原始依据或可复算，记录缺口时填 fail。")
        self.text = {"draft": "\n".join(documents.values()), **files}


def _positive(pattern, line):
    return any(not _NEGATIVE.search(line[max(0, m.start()-5):m.start()])
               for m in pattern.finditer(line))


_DISCLAIM = re.compile(r"仅(?:为|作|供)|示意(?:数值|数据)|虚构|编造|模拟实测|未实测|未(?:作|做|进行|开展|实际)?(?:测试|测量|仿真|验证)|"
                       r"尚无(?:实测|数据|记录)|待(?:测|仿真|验证)|(?:验收|设计|性能)目标|计划|预计|预期|假设|拟定|"
                       r"synthetic|illustrative|not measured|hypothetical|placeholder", re.I)


def _unreliable(text, quote):
    # Include surrounding qualifiers even if the submitted quote cuts them off.
    pos = text.index(quote)
    left, right = text[:pos], text[pos + len(quote):]
    head = re.split(r"[。；！？\n]", left)[-1]
    tail = re.split(r"[。；！？\n]", right, maxsplit=1)[0]
    return _DISCLAIM.search(head[-80:] + quote + tail[:80]) or re.search(
        r"(?:仅为示例|虚构|编造|未实测|尚无数据|假设数据|并非实测)[^\n]{0,30}\n?\s*$", left[-70:])


def _bounds(line):
    """Bind an explicit bound to its magnitude and direction where visible on this line."""
    for m in _WITHIN.finditer(line):
        for pair in quantities.tokens(m[1]):
            yield (*pair, "<", False)
    for match in _BUDGET.finditer(line):
        following = re.split(r"[，。；,;]", line[match.end():], maxsplit=1)[0]
        pairs = quantities.tokens(following)
        direction = ">" if match[0] in {"下限", "不低于", "不得低于", "≥", ">="} else "<"
        if len(pairs) == 1:
            yield (*next(iter(pairs)), direction, match[0] == "必须小于")


def _budget_errors(markers, values, steps):
    if not any(m["budget"] for m in markers):
        return []
    targets = {tuple(b) for m in markers for b in m["bounds"]}
    outcomes = [s for s in steps if s["value"] != "true"]
    if not outcomes:
        return ["请先计算受约束的最终结果，再与真实边界比较"]
    result = outcomes[-1]["name"]
    seen = set()
    for step in steps:
        if step["value"] != "true":
            continue
        match = re.fullmatch(r"\s*(\w+)\s*([<>]=?)\s*(\w+)\s*", step["expr"])
        if not match:
            continue
        a, op, b = match.groups()
        if b == result:
            a, b, op = b, a, (">" if op[0] == "<" else "<") + op[1:]
        if a == result and b in values:
            seen.add((*_pair(values[b]), op[0], len(op) == 1))
    if not seen or any(target not in seen and not (not target[3] and (*target[:3], True) in seen)
                       for target in targets):
        return ["请以最终计算量和原文限值作同向比较，不能用局部量、无关参数或反向不等式代替"]
    return []


def _sources(args, docs):
    originals = {re.sub(r"\s+", "", t) for t in docs.values()}
    originals.add(re.sub(r"\s+", "", "\n".join(docs.values())))
    raw = [args.draft] if args.draft.is_file() else list(args.draft.iterdir())
    versions = {hashlib.sha256(p.read_bytes()).digest() for p in raw
                if p.is_file() and p.stat().st_size <= 16*1024*1024 and p.suffix.lower() in {".txt", ".md", ".docx"}}
    files = {}
    for index, path in enumerate(args.evidence, 1):
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 16*1024*1024:
            continue
        if any(path.samefile(p) for p in raw):
            continue
        ext = path.suffix.lower()
        if ext == ".docx":
            try:
                text = "\n".join(checks.read_documents(path, scenario_tables=True)[0].values())
            except ValueError:
                continue
        elif ext in {".txt", ".md", ".csv", ".tsv", ".json", ".log"}:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeError:
                continue
        else:
            continue
        if (text.strip() and "\x00" not in text and re.sub(r"\s+", "", text) not in originals
                and hashlib.sha256(path.read_bytes()).digest() not in versions):
            files[f"evidence_{index}"] = text
    return files


def question(args, docs, disclosures, warnings):
    if args.mode not in {"initial", "review", "revision"}:
        return None
    if args.draft.is_dir() or args.draft.suffix.lower() == ".docx":
        docs, limits = checks.read_documents(args.draft, scenario_tables=True)
        warnings.extend(m for m in limits if m not in warnings)
    markers = {}
    for scope, text in docs.items():
        if args.allow_section and scope not in args.allow_section and "all" not in args.allow_section:
            continue
        by_line = quantities.by_line(text)
        for i, line in enumerate(text.splitlines(), 1):
            numbers = by_line.get(i, set())
            results = [key for key, rx in _RESULT.items() if _positive(rx, line)]
            if not (numbers or results or _CUE.search(line) or _UNSUPPORTED.search(line)
                    or ("|" in line and re.search(r"\d", line))):
                continue
            markers[f"{scope}:{i}"] = dict(excerpt=line.strip()[:100], quantities=sorted(numbers),
                results=results, budget=bool(_BUDGET.search(line) or _WITHIN.search(line)),
                calculation=bool(_CALC.search(line)),
                bounds=list(_bounds(line)), invented=_positive(_UNSUPPORTED, line))
    if not markers:
        if args.allow_section or not (docs.get("specification") or disclosures or "发明内容" in docs.get("all", "")):
            return None
        markers["main"] = dict(excerpt="按全文核对核心应用场景", quantities=[], results=[],
                               budget=False, bounds=[], calculation=False, invented=False)
    return Question(markers, docs, _sources(args, docs))


def summary(items, verified=False):
    count = sum(len(t["markers"]) for t in items if t["id"] == ID)
    return dict(positions=count, verified=bool(count and verified))


def checked(rows):
    def keep(data, fields):
        return {k: data[k] for k in fields if k in data}
    return [dict(keep(row, ["markers", "kind", *NOTES, *FLAGS]),
                 sources=[keep(s, ("ref", "role", "locator", "quote")) for s in row["sources"]],
                 values={k: keep(v, ("value", "unit", "source")) for k, v in row.get("values", {}).items()},
                 steps=[keep(s, ("name", "expr", "value", "unit")) for s in row.get("steps", [])])
            for row in rows]


def template(item):
    return [dict(markers=list(item["markers"]), kind="", sources=[], values={}, steps=[],
                 **dict.fromkeys(NOTES, ""), **dict.fromkeys(FLAGS))]


def _read_sources(item, sources, problems):
    cited, roles = {}, set()
    if not isinstance(sources, list) or not sources:
        problems.append("请绑定设计依据或原始记录的具体位置及逐字引文")
        return cited, roles
    for i, row in enumerate(sources, 1):
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                for k in ("ref", "locator", "quote", "role")):
            problems.append(f"来源{i}需填写 ref、locator、quote、role")
            continue
        ref, quote, role = row["ref"], row["quote"], row["role"]
        if ref not in item.text or role not in {"design", "measured", "simulation", "recheck"}:
            problems.append(f"来源{i}未绑定有效文件或来源类别无效")
            continue
        text = item.text[ref]
        errors = citations.citation_errors(text, row["locator"], quote)
        if errors or len(quote.strip()) < 4 or row["locator"].strip() in {"待填", "待核", "无", "同上"}:
            problems.append(f"来源{i} " + ("，".join(errors) or "请保留足以识别场景的上下文"))
            continue
        if ref == "draft":
            if role != "design":
                problems.append("稿件自身不能证明测量、仿真或独立复核")
            continue
        if role in _RECORD and (not _positive(_RECORD[role], quote) or
                _unreliable(text, quote)):
            problems.append(f"来源{i}请给出可识别的原始记录，不得将目标或计划作为结果")
            continue
        if role == "design" and re.search(r"随意假设|任意编造|虚构|凭空设定|为方便计算假设|假设数据|随意取值", quote):
            problems.append(f"来源{i}缺乏实际设计依据")
            continue
        roles.add(role)
        cited[i] = (role, quantities.quoted(text, quote))
    return cited, roles


def _pair(row):
    return row["value"], row["unit"]


def _case(item, case, markers, invalid):
    problems = []
    used = set()
    for key, label in NOTES.items():
        s = case.get(key)
        if not isinstance(s, str) or invalid(s) or s.strip() in used or s.strip() == label:
            problems.append(f"{key} 请具体说明{label}")
        elif _positive(_UNSUPPORTED, s):
            problems.append(f"{key} 不得用编造的场景或输入通过复核")
        else:
            used.add(s.strip())
    for flag in FLAGS:
        if case.get(flag) is not True:
            problems.append(f"{flag} 未确认工况可达、因果顺序或约束一致，须先处理问题")
    if any(m["invented"] for m in markers):
        problems.append("正文提示算例或场景为任意编造，请先核实并修正")
    kind = case.get("kind")
    if kind not in ("symbolic", "specified", "calculation", "measured", "simulation", "complex"):
        return problems + ["kind 请选择有依据的场景类型"]
    cited, roles = _read_sources(item, case.get("sources"), problems)
    numbers = {tuple(q) for m in markers for q in m["quantities"]}
    required = {role for m in markers for role in m["results"]}
    if kind in _RECORD:
        required.add(kind)
    if required - roles:
        problems.append("缺少对应实测或仿真原始记录 " + "、".join(sorted(required - roles)))
    if kind == "symbolic" and (numbers or required):
        problems.append("含数值或已验证结果的工况不能按纯符号推演放行")
    if kind != "symbolic" and not cited:
        problems.append("缺少 --evidence 外部原始依据，稿件不能自证")
    if kind == "complex" and ("recheck" not in roles or not roles.intersection({"design", "measured", "simulation"})):
        problems.append("复杂计算须绑定输入原件和独立复核记录")
    elif kind == "complex":
        originals = {item.text[case["sources"][i-1]["ref"]] for i, (k, _) in cited.items() if k != "recheck"}
        if any(item.text[case["sources"][i-1]["ref"]] in originals for i, (k, _) in cited.items() if k == "recheck"):
            problems.append("独立复核记录不能复用同一原始文件")
    # A multi-parameter timing claim cannot be waved through by citing the target as a setting.
    if kind == "specified" and len(numbers) > 1 and any(m["budget"] for m in markers):
        problems.append("多参数工况涉及限值，需核对实际量与限值的关系，不能仅按单项规格放行")
    if numbers and any(m["calculation"] for m in markers) and kind not in ("calculation", "complex"):
        problems.append("数值算例需提交逐步复算，复杂模型另附复核记录")
    values, steps = case.get("values", {}), case.get("steps", [])
    supported = set()
    if kind == "calculation":
        defects = arithmetic.errors(values, steps)
        if defects:
            return problems + defects
        for name, value in values.items():
            n = value.get("source")
            if type(n) is not int or n not in cited or cited[n][0] == "recheck" or _pair(value) not in cited[n][1]:
                problems.append(f"输入 {name} 未与指定来源的原值和单位对应")
            else:
                supported.add(_pair(value))
        computed = {_pair(s) for s in steps if s["value"] != "true"}
        if numbers and not numbers.intersection(computed) and not (
                numbers <= supported and any(s["value"] == "true" for s in steps)):
            problems.append("请将复算结果对应到稿中算例")
        supported.update(computed)
        problems.extend(_budget_errors(markers, values, steps))
    else:
        if steps != [] or values != {}:
            problems.append("有复算步骤请按 calculation 核验")
        supported.update(q for role, pairs in cited.values() if role != "recheck" or kind == "complex" for q in pairs)
    for role in required:
        actual = {q for label, pairs in cited.values() if label == role for q in pairs}
        if any(role in m["results"] and {tuple(q) for q in m["quantities"]} - actual for m in markers):
            problems.append(f"{role} 结果行须逐个量值对应同类原始记录，分开核对设计条件和其他结果")
    if numbers - supported:
        problems.append("原文量值缺少来源或复算结果 " +
                        "、".join(f"{v} {u}" for v, u in sorted(numbers - supported)))
    return problems


def errors(item, answer, invalid):
    if not isinstance(item, Question):
        return ["请重新扫描原稿及证据文件，不能用保存的清单代替"]
    cases = answer.get("scenarios")
    if not isinstance(cases, list) or not cases:
        return ["缺少 scenarios 逐例核对记录"]
    seen = Counter()
    issues = []
    for i, case in enumerate(cases, 1):
        refs = case.get("markers") if isinstance(case, dict) else None
        if not isinstance(refs, list) or not refs or not all(isinstance(k, str) and k in item["markers"] for k in refs):
            issues.append(f"场景{i}缺少本轮有效的正文位置")
            continue
        seen.update(refs)
        rows = [item["markers"][k] for k in refs]
        issues.extend(f"场景{i} {e}" for e in _case(item, case, rows, invalid))
    for key in item["markers"]:
        if seen[key] != 1:
            issues.append(f"{key} 未核或重复分配，请逐例核查")
    return issues
