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
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from patent_operations import compare_operations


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


def _parents(children):
    parents = defaultdict(set)
    for parent, numbers in children.items():
        for number in numbers:
            parents[number].add(parent)
    return parents


def _inherited_text(number, claims, parents):
    """Return the single chain's texts, ignoring claim renumbering only.

    Stop on a fork, missing parent or cycle. Treating a set of possible
    parents as one cumulative list would create spurious obligations.
    """
    seen, chain = {number}, {}
    while parents.get(number):
        if len(parents[number]) != 1:
            return None
        number = next(iter(parents[number]))
        if number in seen or number not in claims:
            return None
        seen.add(number)
        body = _compact(claims[number].body)
        lead = _DEPEND.match(body)
        ref = _REF.match(body, lead.end()) if lead else None
        chain[body[ref.end():] if ref else body] = number
    return chain


def _changed_inheritance(x, y, previous, current, parents_a, parents_b):
    if not (x and y and x.kind == y.kind == "claim"):
        return
    a, b = parents_a.get(x.number), parents_b.get(y.number)
    if not a or not b or a == b:
        return
    old = _inherited_text(x.number, previous, parents_a)
    new = _inherited_text(y.number, current, parents_b)
    if old is None or new is None:
        yield "引用链有分支或不完整，逐条核对继承条件，不合并择一引用"
        return
    for label, source, other in (("新稿新增", new, old), ("新稿移除", old, new)):
        numbers = [str(n) for body, n in source.items() if body not in other]
        if numbers:
            refs = "、".join(numbers[:4]) + ("等" if len(numbers) > 4 else "")
            yield f"{label}继承限定涉及权利要求{refs}，核对是否意外绑定或丢失实施条件"


_OPTIONAL = re.compile(r"(?<![不仅只])(?:可选(?:地)?|优选(?:地)?|还可(?:以)?|可以|能够选择|任选|"
                       r"可(?=采用|包括|设|选|通过|使用|添加|增加|进行|进一步|为|由|省略|执行|计算|更新))")
_MUST = re.compile(r"不可缺少|(?<![不无非])(?:必须|必需|必要|应当|(?<![必需])须|仅能|只能|仅可|只可|需要|"
                   r"应(?=采用|包括|设|使用|进行|为|执行|计算|更新))")
# The character 向 inside 方向, 径向 or 向量 does not indicate a transfer.
_FLOW = re.compile(r"(?:[由从][^，,；;。]{1,32}?(?:(?<!得)到|至(?!少|多))|"
                   r"(?<![方径轴横纵切法正反斜单双多各周取趋朝指走导偏侧定])向(?!量|性|心)|"
                   r"传至|送至|发送给|写入|读取|输入|输出|接收|发送|传输|"
                   r"传递(?!函数)|流向(?!量)|反馈|传给|返回|上传|下载|供给|导入|导出|传入|传出|->|→|←|⇒|↔)")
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
    ("否定或排除变化", r"不得|无需|禁止|不|未|无|并非|非(?!线性|恒定|均匀|对称)|排除|除外|免于|删去"),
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


# These are triage cues. A shorter or relocated explanation can still be sufficient.
_REASON = re.compile(r"由于|因此|因而|从而|之所以|原因在于|为避免|以便|使得|有助于|难以|仍可|无需|取决于|否则|若改用|若去除")
_LIMIT = re.compile(r"仅在|仅适用|限于|不能据此|不足以|无法单独|不能单独|不能证明|未评价|未验证|不代表|不保证|不一定|代价|但(?:是)?|反而|与此同时|相应增加|权衡")

# These prompts supplement the lexical diff. Never convert a positive match
# into a legal conclusion, or a negative match into an equivalence finding.
_IDENTITY = re.compile(r"同一(?:个|组|批|套)?|同组|同批|同套|不同(?:的)?(?:组|批|套|对象)")
_ONLY = re.compile(r"(?<!不)(?:仅仅|仅|只(?=在|将|对|用|取|允许|能|可|包括|采用|选|由|使用|处理)|限于)")
# Cardinality is already covered by the numeric/threshold checks. Restrict this
# signal to a population or subset, not “两部分梯度，一部分经…，另一部分经…”.
_COVERAGE = re.compile(r"全部|所有|任意|(?<![两二三四五六七八九十\d])部分(?!经|为|通过|来自)")
_DEFINITION = re.compile(r"([\u4e00-\u9fff]{2,12}?|[a-zA-Z](?:_\w{1,4}?)?)(?:定义为|等于|为|[=＝])"
                         r"(?=[^。；;]{0,80}(?:减去|之差|之和|乘积|之比|[+×÷−*/-]))")
_REPEAT = re.compile(r"每(?:一)?(?:次|轮|步)|逐(?:次|轮|步)")
_RECOMPUTE = re.compile(r"(?:重新|显式|从头|必须|均需|都要|直接)(?:重新|显式)?(?:计算|求取|求解)"
                        r"|(?:用|将|以)[^，,。；;]{1,42}(?:减去|相减|相加|求和|相乘)[^。；;]{0,45}?(?:得到|计算出)")
_HEDGE = re.compile(r"不能|无法|不应|未能|不可|不足以|难以|并非|不宜|尚未|未证明|不代表|"
                    r"并不|否认|[不未](?:会|曾|能|必)?(?:导致|造成|归因于|证明)|是否|未确定|未证实|"
                    r"可能|推测|假设|或许|未必|不一定|有望|预计")
_CAUSE = re.compile(r"归因于|导致|造成|原因是|原因在于|由[^，,。；;]{1,24}?(?:决定|引起|所致)|"
                    r"证明[^，,。；;]{0,22}?(?:提高|提升|降低|改善|减小|增加|减少|增强|有效)")
_EVALUATION = re.compile(r"对照|比较|相比|评价|验证|测试|实验|试验|实测|仿真|平均|误差|精度|结果")
_BASIS = re.compile(r"(?:固定|保持|仅改变|仅更换|仅调整|相同的?|同一(?:组)?|不同的?|在)[^，,。；;]{0,26}?"
                    r"(?:不变|一致|条件下|配置|布置|位置|数据集|模型|方法|样本|工况|预算|能量|功率|负载|阵列|参数)"
                    r"|(?:独立)?(?:训练|测试|验证|设计|评价|监测|标定|采样|对照)(?:集|组|点|位置|样本|房间)"
                    r"|(?:逐|按)(?:场景|样本|频点|位置|工况|房间)|(?:总体|加权|算术)平均")


# Illustrative cues across domains, never a list of mandatory or dispensable
# features. Compare only independent claims and only non-example clauses.
_IMPLEMENTATION = re.compile(
    r"(?:(?:非?恒定|分段)(?:径向)?|径向)激活|(?:高斯误差线性单元|整流线性单元|ReLU|GELU|Softplus)|"
    r"(?:卷积|循环|全连接|图卷积)(?:神经网络|层)|(?:乔列斯基|Cholesky|LU|QR)分解|"
    r"(?:预条件)?共轭梯度法|(?:电容式|电阻式|压电式|光电式)传感器|"
    r"(?:步进|伺服)电机|气缸|液压缸|螺栓连接|激光焊接|热压成型", re.I)
_SETTING = re.compile(r"(?:多个|多种|不同(?:的)?|至少(?:两|2)个|跨|多)(?:声学|训练|应用|工作|测试)?"
                      r"(场景|环境|工况|房间|车间|厂房|车厢|舱室|场地)")
_EXAMPLE = re.compile(r"例如|譬如|比如|示例|举例|可选|优选|任选|不限于|不要求|无需|不必|"
                      r"不采用|不使用|未采用|未使用|不包括|除外|或")


def _implementation_cues(text):
    details, settings = set(), set()
    for clause in re.split(r"[，,。；;！？]", text):
        if _EXAMPLE.search(clause) or _OPTIONAL.search(clause):
            continue
        details.update(m[0].lower() for m in _IMPLEMENTATION.finditer(clause))
        settings.update(_SETTING.findall(clause))
    return details, settings


def _implementation_changes(a, b):
    if _DEPEND.match(a) or _DEPEND.match(b):
        return
    old, before = _implementation_cues(a)
    new, after = _implementation_cues(b)
    if new - old:
        cue = "、".join(sorted(new - old)[:3])
        yield f"独立项新增或替换具体实现（{cue}），核对必要性及是否排除替代方案"
    if old - new:
        cue = "、".join(sorted(old - new)[:3])
        yield f"独立项移除或替换具体实现（{cue}），核对说明书支持和区别特征"
    generic = {"场景", "工况", "环境"}
    if (before - after) & generic and (after - before) - generic:
        yield "多场景条件具体化为多处场所，核对是否排除同一场所的不同工况"
    if (after - before) & generic and (before - after) - generic:
        yield "多处场所概括为多场景，核对同一场所多工况的公开依据"


def _potential_recomputation(before, after):
    """Look for the *defined quantity* being evaluated afresh at every step."""
    if not _REPEAT.search(after) or not _RECOMPUTE.search(after):
        return False
    targets = {m[1][-2:] for m in _DEFINITION.finditer(before)}

    def explicit(text, target):
        for op in _RECOMPUTE.finditer(text):
            prior = text[max(0, op.start() - 150):op.start()]
            if not _REPEAT.search(prior) or re.search(r"无需|不必|不要求|不需要|可选|可以|不允许|可$", prior[-18:]):
                continue
            if target in re.split(r"[，,。；;]", text[op.end():op.end() + 12])[0]:
                return True
        return False

    return any(explicit(after, t) and not explicit(before, t) for t in targets)


def _causal(text):
    # A caution such as “无法据此单独归因于……” is not an attribution.
    return any(_CAUSE.search(clause) and not _HEDGE.search(clause)
               for clause in re.split(r"[，,。；;！？]", text))


def _semantic_prompts(a, b, claim):
    """Compare paired units only. A deletion alone cannot establish a transition."""
    if not a or not b:
        return
    yield from compare_operations(a, b)
    def asserted(expr, value):
        return any(not re.search(r"未|并非|不代表|不能|难以|不可|无法|尚无|没有|不宜|是否|不等于|不说明",
                                 value[max(0, m.start()-10):m.start()+1]) for m in re.finditer(expr, value))
    universal = r"(?:全部|所有|任何|任一|每(?:个|一|种))(?:的)?(?:工况|配置|样本|环境|场景|条件|布置|房间|频点|测试组)"
    if (re.search("平均|均值|总体", a) and not asserted(universal, a)
            and asserted(universal, b) and re.search("均|都|一律|皆|始终|全部|无一例外", b)
            and (_EVALUATION.search(a) or _EFFECT.search(b))):
        yield "由平均结果推广至全部样本，须核对逐样本证据"
    verified = r"(?:实测|实验|试验|仿真|测试)(?:数据|结果)?(?:已|充分|直接)?(?:表明|证实|证明|验证)"
    if (re.search("可解释|可能|理论|推测|预计|预期|有望|推导|假设", a)
            and not asserted(verified, a) and asserted(verified, b)):
        yield "由机理解释或预期改为验证结论，核对原始证据与归因条件"
    if claim:
        yield from _implementation_changes(a, b)
        # A call in the middle is not automatically a dependency.
        start_a, start_b = bool(_DEPEND.match(a)), bool(_DEPEND.match(b))
        if start_a != start_b:
            yield ("新增项首引用，独立保护路径待复核" if start_b else
                   "移除项首引用，原继承限定待复核")
        elif not start_a and not _REF.search(a) and _REF.search(b):
            yield "新增正文引用，原有特征是否完整待复核"
    if _potential_recomputation(a, b):
        yield "数学定义改为逐次计算，是否排除递推实现待复核"
    for pattern, label in ((_IDENTITY, "同一对象或分组约束"),
                           (_ONLY, "仅限条件或作用对象"),
                           (_COVERAGE, "全部与部分的适用范围")):
        if (pattern.findall(a) != pattern.findall(b) or
                (pattern.search(a) and pattern.sub("", a) == pattern.sub("", b) and a != b)):
            yield label + "变化待复核"
    if (_EVALUATION.search(a) or _EVALUATION.search(b)) and _BASIS.findall(a) != _BASIS.findall(b):
        yield "评价条件、对象或统计口径变化待复核"
    if not _causal(a) and _causal(b) and (_EVALUATION.search(a) or _EFFECT.search(a)):
        yield "由观察结果转为因果判断，独立对照依据待复核"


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
    tags.extend(_semantic_prompts(a, b, claim))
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
    if a and b and opt > 0 and (must > 0 or _OPTIONAL.sub("", a) == b):
        tags.append("可选变必要待复核")
    elif a and b and opt < 0 and (must < 0 or _OPTIONAL.sub("", b) == a):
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
    if len(_REASON.findall(a)) > len(_REASON.findall(b)):
        tags.append("技术价值说明缩减待复核")
    if _segments(a, _LIMIT) and _segments(a, _LIMIT) != _segments(b, _LIMIT):
        tags.append("技术价值适用边界或代价变化待复核")
    if _segments(a, _FORM) != _segments(b, _FORM):
        tags.append("公式或符号变化待复核")
    parts_a, parts_b = ([p for p in re.split("[，,；;。、]", s) if p] for s in (a, b))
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
        parents_a, parents_b = _parents(graph_a), _parents(graph_b)
        old_impact, old_calls = _impacts(graph_a, calls_a, changed)
        new_impact, new_calls = _impacts(graph_b, calls_b, changed)
        affected = old_impact.keys() | new_impact.keys() | old_calls.keys() | new_calls.keys()
        for number in sorted(affected - changed):
            changes.append((previous.get(number), current.get(number), False))
        for x, y, moved in changes:
            tags = [] if x and y and x.raw == y.raw else _tags(x, y, moved)
            tags[:0] = _changed_inheritance(x, y, previous, current, parents_a, parents_b)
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

    check("限位块抵住滑台，从而减小偏移。", "限位块抵住滑台。", "技术价值说明")
    check("行程变短，但夹紧力下降。", "行程变短。", "技术价值适用边界")
    assert compare({"all": "不加热"}, {"all": "不加热"}) == []
    assert compare({"all": "甲\r\n乙"}, {"all": "甲\n乙"}) == []
    check("还可设置止动件", "必须设置止动件", "可选变必要")
    check("1. 一种训练方法。", "1. 根据权利要求2所述的训练方法。", "独立保护路径")
    check("残差为右端向量与矩阵乘积之差。", "每轮都重新计算残差。", "排除递推")
    check("在测试集上误差下降。", "在训练集上误差下降。", "评价条件")
    check("实测误差降低。", "调整参数导致误差降低。", "因果判断")
    check("由甲向乙发送数据", "由乙向甲发送数据", "方向")
    check("1. 一种驱动装置，采用驱动件。", "1. 一种驱动装置，采用气缸。", "替代方案")
    check("1. 一种训练方法，用多个场景训练。", "1. 一种训练方法，用多个房间训练。", "同一场所")
    a = "1. 一种控制方法，进行编码。\n2. 根据权利要求1所述的方法，采用卷积层。\n3. 根据权利要求1所述的方法，计算平均值。"
    check(a, a.replace("1所述的方法，计算", "2所述的方法，计算"), "新增继承限定")
    tags = compare({"claims": "1. 一种处理方法，采用激活函数。"},
                   {"claims": "1. 一种处理方法，采用非恒定径向激活函数。"})[0]["tags"]
    assert not any("流向" in t or "否定" in t for t in tags), tags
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
