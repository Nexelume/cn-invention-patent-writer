"""Chinese patent revision triage. Compare text, never infer technical equivalence.

Rows are aligned claims, numbered paragraphs or lines. An unchanged row may
be included for an upstream change, via leading dependency references or
technical calls in the body. The two kinds of links are tracked separately. Tags are review prompts, not conclusions on claim scope.
"""

from collections import defaultdict, deque
from difflib import SequenceMatcher
from itertools import zip_longest
import re
from typing import NamedTuple


_HEAD = re.compile(r"^(?:#{1,6}\s*)?(权利要求书|权利要求|说明书摘要|说明书|摘要|技术领域|"
                   r"背景技术|发明内容|附图说明|具体实施方式)$")
_CLAIM = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:"
                    r"权利要求\s*(\d{1,6})(?!\d)[.．、:：)）]?"
                    r"|(\d{1,6})[.．、)）](?!\d))\s*(?:\*\*)?\s*")
_PARA = re.compile(r"^\s*[\[［【](\d{1,8})[\]］】]\s*")
_REF = re.compile(r"权利要求第?\d{1,6}(?:(?:至|到|[-~～—–－、,，]|以及|或|和|与|及)"
                  r"(?:权利要求)?第?\d{1,6})*(?:中?的?任(?:意)?一项|之一|中任一)?")
_DEPEND = re.compile(r"^(?:根据|如|依照|按照|依据|依|按|基于)?(?=权利要求)")
_CALL = re.compile(r"(?:执行|实现|实施|运行|调用|应用|采用|使用|利用|完成|用于|复现)"
                   r"(?:如|根据|按照|依照|前述|上述|所述|由|在|任一)?$")
_RANGE = re.compile(r"(\d{1,6})(?:[-~～—–－至到](\d{1,6}))?")


class _Block(NamedTuple):
    kind: str
    number: int
    line: int
    raw: str
    body: str

    def where(self):
        if self.kind == "claim":
            return f"权利要求{self.number}（第{self.line}行）"
        if self.kind == "para":
            return f"第{self.number:04d}段（第{self.line}行）"
        return f"第{self.line}行"


def _blocks(scope, text):
    """Keep physical line numbers and join wrapped text under numbered anchors."""
    out = []
    lines = text.splitlines()
    in_claims = scope == "claims"
    pending = None

    def flush(end):
        if pending:
            kind, number, start, offset = pending
            while end > start + 1 and not lines[end - 1].strip():
                end -= 1
            raw = "\n".join(lines[start:end])
            out.append(_Block(kind, number, start + 1, raw, raw[offset:]))

    for i, line in enumerate(lines):
        if not line.strip():
            continue
        heading = _HEAD.fullmatch(line.strip().strip("*").replace(" ", ""))
        claim = _CLAIM.match(line) if scope in ("claims", "all") else None
        para = _PARA.match(line)
        if claim and not in_claims and not (
            claim[1] or re.match(r"一种|一项|根据|如权利要求|按照|依据|权利要求", line[claim.end():])
        ):
            claim = None
        if heading or claim or para or line.startswith("#"):
            flush(i)
            pending = None
        if heading:
            in_claims = heading[1] in ("权利要求书", "权利要求")
        if claim:
            pending = ("claim", int(claim[1] or claim[2]), i, claim.end())
        elif para:
            pending = ("para", int(para[1]), i, para.end())
            in_claims = False
        elif pending is None:
            out.append(_Block("line", 0, i + 1, line, line))
    flush(len(lines))
    return out


def _align(old, new):
    # First match identical bodies, even if renumbered. In a rewritten span,
    # align remaining anchors by number before pairing unnumbered lines.
    def key(b):
        body = b.body.strip()
        if b.kind == "claim":
            # Rewritten references often follow an insertion upstream.
            # Mask them only for alignment, never for the text comparison.
            body = _REF.sub("权利要求", body)
        return b.kind, body

    def anchor(b):
        return b.kind, b.number

    left, right = list(map(key, old)), list(map(key, new))
    moved = set(left) & set(right)
    for op, i, j, k, l in SequenceMatcher(None, left, right).get_opcodes():
        a, b = old[i:j], new[k:l]
        if op == "replace":
            matcher = SequenceMatcher(None, list(map(anchor, a)), list(map(anchor, b)))
            spans = [(a[p:q], b[r:s]) for _, p, q, r, s in matcher.get_opcodes()]
        else:
            spans = [(a, b)]
        for xs, ys in spans:
            for x, y in zip_longest(xs, ys):
                if x and y and x.raw == y.raw:
                    continue
                yield x, y, (not x or not y) and key(x or y) in moved


def _compact(s):
    return re.sub(r"\s+", "", s)


def _dependencies(blocks):
    """Index possible parent → child links. Never interpret a range as a conjunction."""
    claims = {b.number: b for b in blocks if b.kind == "claim"}
    children, calls = defaultdict(set), defaultdict(set)
    for b in blocks:
        if b.kind != "claim":
            continue
        body = _compact(b.body)
        start = _DEPEND.match(body)
        for ref in _REF.finditer(body):
            if start and ref.start() == start.end():
                links = children
            elif _CALL.search(body, max(0, ref.start() - 16), ref.start()):
                links = calls
            else:
                continue
            nums = re.sub(r"权利要求|第", "", ref[0])
            for first, last in _RANGE.findall(nums):
                lo, hi = int(first), int(last or first)
                # Bound work by document size even for invalid huge ranges.
                if lo == hi:
                    links[lo].add(b.number)
                else:
                    for n in claims:
                        if lo <= n <= hi:
                            links[n].add(b.number)
    return claims, children, calls


def _impacts(children, calls, changed):
    # Keep one witness per kind of path. A path that crosses a technical
    # call stays separate from pure inheritance, including downstream.
    queue = deque((n, n, False) for n in sorted(changed))
    inherited, invoked = {}, {}
    while queue:
        parent, root, crossed = queue.popleft()
        for graph, uses_call in ((children, crossed), (calls, True)):
            found = invoked if uses_call else inherited
            for child in sorted(graph.get(parent, ())):
                if child != root and child not in found:
                    found[child] = root
                    if child not in changed:
                        queue.append((child, root, uses_call))
    return inherited, invoked


_OPTIONAL = re.compile(r"可选(?:地)?|优选(?:地)?|还可(?:以)?|可以|能够选择|任选|"
                       r"可(?=采用|包括|设|选|通过|使用|添加|增加|进行|进一步|为|由|省略)")
_MUST = re.compile(r"必须|必需|必要|应当|须|仅能|只能|不可缺少|需要|应(?=采用|包括|设|使用|进行|为)")
_FLOW = re.compile(r"(?:由.{1,32}?(?:到|向|至)|从.{1,32}?(?:到|向|至)|向|传至|送至|发送给|写入|读取|输入|输出|接收|发送|传输|"
                   r"传递|流向|反馈|传给|返回|上传|下载|供给|导入|导出|传入|传出|->|→|←|⇒|↔)")
_STEP = re.compile(r"先|然后|随后|再|接着|最后|之后|之前|依次|先后|同时|并行|串行|顺序|步骤|[ＳS]\d+")
_ACTION = re.compile(r"包括|包含|设置|连接|固定|耦合|安装|设有|配置|采用|使用|通过|执行|生成|"
                     r"计算|获取|采集|检测|处理|确定|控制|调整|调节|驱动|校准|校正|过滤|"
                     r"加热|冷却|混合|涂覆|形成|加入|添加|移除|去除|存储|训练|更新|输入|输出")
_EFFECT = re.compile(r"效果|使得|从而|进而|以便|有利于|得益于|归因于|导致|带来|实现|协同|增益|证明|"
                     r"提高|提升|降低|增加|减少|改善|增强|减小|避免|抑制|消除|保证|确保|优于")
_FORM = re.compile(r"\$|\\(?:\(|\[|frac|sum|sqrt|begin|mathbf|mathrm|alpha|beta|lambda)|"
                   r"[=＝≈≠∑∫∏√∞^_±×÷∂∇∥α-ωΑ-Ω²³]|[A-Za-z0-9)][+*/−-][A-Za-z0-9(]|公式|算式")
_RULES = [
    ("条件或边界变化", r"仅当|当|若|如果|否则|除非|只要|满足|前提|条件|情况下|时(?=[，,。])|"
                  r"之内|范围|阈值|至少|至多|以上|以下|不超过|超过|不低于|不小于|大于|小于|等于|高于|低于|[><≤≥＜＞]"),
    ("否定或排除变化", r"不得|无需|禁止|不|未|无|非|排除|除外|免于|删去"),
    ("并列或择一关系变化", r"和/或|或者|以及|或|及|和|与|并且|且|任一|任意一|之一|分别|共同|组合"),
    ("数值或单位变化", r"[+＋−-]?\d+(?:[.．]\d+)?(?:[eE][+-]?\d+)?(?:[%％‰℃℉°μµΩ·/²³A-Za-z]+|"
                   r"毫秒|秒|分钟|小时|千克|克|毫米|厘米|米|升|度|倍|次|个|层|份)?|"
                   r"[一二三四五六七八九十百千万两]+(?=个|层|组|种|份|倍|次|秒|小时|毫米|厘米)"),
    ("全称或效果强度变化", r"所有|任意|任何|全部|始终|均|一律|必然|一定|完全|绝对|显著|大幅|明显|普遍|总是|唯一|均可|均能"),
    ("效果依据或验证状态变化", r"预计|预期|有望|可能|旨在|理论上|推测|目标为|仿真|模拟|实测|已实现|已验证|验证|实验|试验|证明|表明|测得|结果显示"),
    ("保护主题或适用阶段变化", r"一种[^，,。；：\n]{0,40}?(?:方法|装置|设备|系统|介质|产品|组合物|材料|组件|结构)|"
                        r"训练阶段|训练时|离线|在线|推理阶段|使用阶段|制造阶段"),
]
_RULES = [(name, re.compile(pattern)) for name, pattern in _RULES]
_DIRECTION = re.compile(
    r"(?:(提高|提升|升高|上升|增加|增长|高出?|大于|多出?|[+＋])"
    r"|(降低|下降|减少|减小|下跌|低出?|小于|少了?|[-−－]))"
    r"(?:了|约|近|为|达|至|到|于|至少|超过|大约|将近|出){0,3}(\d+(?:[.．]\d+)?)"
)


def _directions(text):
    return [1 if m[1] else -1 for m in _DIRECTION.finditer(text)]


def _segments(s, pattern):
    return [part for part in re.split(r"[，,；;。！？\n]", s) if pattern.search(part)]


def _tags(x, y, moved):
    a, b = (_compact(t.body) if t else "" for t in (x, y))
    claim = any(t and t.kind == "claim" for t in (x, y))
    tags = []
    if not x or not y:
        tags.append("新增" if y else "删除")
    if moved:
        tags.append("顺序或位置变化待复核")
    if x and y and x.number != y.number:
        tags.append("编号变化")
    if claim:
        tags.append("保护路径待复核")
    if a == b:
        return tags + ["编号、空白或排版变化待复核"]
    if _REF.findall(a) != _REF.findall(b):
        tags.append("权利要求引用变化")
    # Prevent reference numbers from being classified as technical parameters.
    a, b = _REF.sub("", a), _REF.sub("", b)
    if a == b:
        return tags or ["文本变化待复核"]
    old_directions, new_directions = _directions(a), _directions(b)
    if any(u != v for u, v in zip(old_directions, new_directions)):
        tags.append("数值方向翻转待复核")
    elif old_directions != new_directions:
        tags.append("数值比较方向变化待复核")
    opt = len(_OPTIONAL.findall(a)) - len(_OPTIONAL.findall(b))
    must = len(_MUST.findall(b)) - len(_MUST.findall(a))
    if a and b and opt > 0 and must > 0:
        tags.append("可选变必要待复核")
    elif a and b and opt < 0 and must < 0:
        tags.append("必要变可选待复核")
    elif opt or must:
        tags.append("可选性或必要性变化")
    for label, pattern in _RULES:
        if pattern.findall(a) != pattern.findall(b):
            tags.append(label)
    condition = _RULES[0][1]
    if _RULES[0][0] not in tags and _segments(a, condition) != _segments(b, condition):
        tags.append("条件或边界待复核")
    if _segments(a, _FLOW) != _segments(b, _FLOW):
        tags.append("数据流向或传递方向待复核")
    if _segments(a, _EFFECT) != _segments(b, _EFFECT):
        tags.append("效果或归因变化待复核")
    if _segments(a, _FORM) != _segments(b, _FORM):
        tags.append("公式或符号变化待复核")
    parts_a, parts_b = (re.split("[，,；;。、]", s) for s in (a, b))
    if (_STEP.findall(a) != _STEP.findall(b) or
            (parts_a != parts_b and sorted(parts_a) == sorted(parts_b)) or
            (_STEP.search(a) and _segments(a, _STEP) != _segments(b, _STEP))):
        tags.append("步骤顺序或并行关系待复核")
    acts = len(_ACTION.findall(b)) - len(_ACTION.findall(a))
    if acts or (claim and (a in b or b in a)):
        adding = acts > 0 if acts else len(b) > len(a)
        tags.append("疑似新增技术手段或限定" if adding else "疑似删除技术手段或限定")
    elif _ACTION.findall(a) != _ACTION.findall(b):
        tags.append("技术手段替换待复核")
    if not tags or tags in (["保护路径待复核"], ["新增"], ["删除"]):
        tags.append("文本变化待复核")
    return tags


def _row(scope, x, y, tags):
    old = "原" + x.where() if x else "原稿无对应段"
    new = "新" + y.where() if y else "新稿无对应段"
    return dict(scope=scope, location=f"{old} → {new}", before=x.raw if x else "",
                after=y.raw if y else "", tags=tags)


def compare(before: dict[str, str], after: dict[str, str]) -> list[dict]:
    """Compare like-named sections (claims, specification, abstract or all).

    Empty lines and newline conventions are ignored. Reorders may be represented
    as deletion plus insertion. References are syntactic candidates only.
    """
    result = []
    for scope in dict.fromkeys([*before, *after]):
        old, new = before.get(scope, ""), after.get(scope, "")
        if old == new:
            continue
        left, right = _blocks(scope, old), _blocks(scope, new)
        changes = list(_align(left, right))
        changed = {t.number for x, y, _ in changes for t in (x, y) if t and t.kind == "claim"}
        previous, graph_a, calls_a = _dependencies(left)
        current, graph_b, calls_b = _dependencies(right)
        old_impact, old_calls = _impacts(graph_a, calls_a, changed)
        new_impact, new_calls = _impacts(graph_b, calls_b, changed)
        affected = old_impact.keys() | new_impact.keys() | old_calls.keys() | new_calls.keys()
        for number in sorted(affected - changed):
            changes.append((previous.get(number), current.get(number), False))
        for x, y, moved in changes:
            tags = [] if x and y and x.raw == y.raw else _tags(x, y, moved)
            for label, kind, old_map, new_map in (
                ("从属项继承影响待复核", "引用链", old_impact, new_impact),
                ("跨主题引用影响待复核", "调用链", old_calls, new_calls),
            ):
                sources = []
                for name, t, impact in (("原稿", x, old_map), ("新稿", y, new_map)):
                    if t and t.kind == "claim" and t.number in impact:
                        sources.append(f"{name}{kind}涉及变动权利要求{impact[t.number]}")
                if sources:
                    tags.extend([label, *sources])
            result.append(_row(scope, x, y, tags))
    return result


def self_test():
    def check(a, b, expected):
        rows = compare({"all": a}, {"all": b})
        assert any(expected in tag for row in rows for tag in row["tags"]), rows

    assert compare({"all": "不加热"}, {"all": "不加热"}) == []
    assert compare({"all": "甲\r\n乙"}, {"all": "甲\n乙"}) == []
    check("还可设置止动件", "必须设置止动件", "可选变必要")
    check("由甲向乙发送数据", "由乙向甲发送数据", "方向")
    check("若达到阈值，则关闭阀门", "关闭阀门", "条件")
    check("当冷却完成时，停机", "当加热完成时，停机", "条件")
    check("不添加树脂", "添加树脂", "否定")
    check("先固化再冷却", "先冷却再固化", "顺序")
    check("[0012] 保温5 min", "[0012] 保温5 s", "单位")
    check("预期可降低延迟", "实测均降低延迟", "验证")
    check("甲比乙高0.836分贝", "甲比乙低0.836分贝", "数值方向翻转")
    check("能耗下降了约12%", "能耗上升了约12%", "数值方向翻转")
    check("", "充分证明两分支在所有场景具有协同增益", "效果依据")
    check("涂层降低磨损", "润滑剂降低磨损", "归因")
    check("y=x+1", "y=x-1", "公式")
    check("采集图像", "采集图像并执行校正", "新增技术手段")
    check("甲", "乙", "文本变化待复核")
    a = "1. 一种夹具，\n包括底座。\n2. 根据权利要求1所述的夹具，设有卡扣。\n" \
        "3. 如权利要求2所述的夹具，卡扣为金属件。\n4. 一种设备，使用权利要求1的夹具。"
    b = a.replace("底座", "滑动底座")
    rows = compare({"claims": a}, {"claims": b})
    assert len(rows) == 4 and "权利要求3" in rows[2]["location"], rows
    assert rows[2]["before"] == rows[2]["after"] and "从属项继承影响待复核" in rows[2]["tags"]
    assert "跨主题引用影响待复核" in rows[3]["tags"] and "从属项继承影响待复核" not in rows[3]["tags"]
    sample = ("1. 一种方法，读取图像。\n2. 根据权利要求1所述的方法，采用灰度图。\n"
              "3. 一种方法，接收位置信息。\n4. 一种系统，执行权利要求1至3中任一项所述的方法。\n"
              "5. 一种存储介质，其程序实现权利要求2所述的方法。\n"
              "6. 一种设备，用于执行权利要求3所述的方法。\n7. 一种装置，参见权利要求1。")
    effects = compare({"claims": sample}, {"claims": sample.replace("读取图像", "裁剪图像")})
    assert [row["before"][0] for row in effects] == ["1", "2", "4", "5"], effects
    for row in effects[2:]:
        assert "跨主题引用影响待复核" in row["tags"] and "从属项继承影响待复核" not in row["tags"]
    check(a, a.replace("权利要求2", "权利要求1至2中任一项"), "引用变化")
    rows = compare({"claims": a}, {"claims": a.split("\n", 2)[2]})
    assert "删除" in rows[0]["tags"] and rows[1]["tags"][0] == "从属项继承影响待复核"
    check("1. 一种装置\n2. 根据权利要求1所述的装置",
          "1. 一种方法\n2. 一种装置\n3. 根据权利要求2所述的装置", "编号变化")
    rows = compare({"specification": "[0001]甲\n[0003]丙"},
                   {"specification": "[0001]甲\n[0002]乙\n[0003]丙"})
    assert len(rows) == 1 and rows[0]["after"] == "[0002]乙"
    assert all(row["tags"] for row in rows)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["--self-test"]:
        raise SystemExit("Use compare(before, after) or --self-test")
    self_test()
    print("patent_delta self-test PASS")
