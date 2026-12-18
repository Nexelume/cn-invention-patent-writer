"""Local cues for paired algorithm descriptions. Silence never proves equivalence."""
from __future__ import annotations

import re
from math import isclose


_REDUCE = re.compile(
    r"(?P<equal>(?<![非不])等权(?:重)?(?:加权)?(?:平均|求和|相加)?|算术平均|取均值|权重均相同)"
    r"|(?P<weighted>加权(?:求和|平均|相加|和)|按权重(?:求和|相加))"
    r"|(?P<sum>求和|相加|累加)|(?P<abs>取(?:其)?(?:幅值|绝对值|模长))")
_SEQUENCE = re.compile(r"(?:之?后|再|然后|接着|随后|最后|并)")
_BASIS = re.compile(r"(?P<local>分组|组内|区内|本区|本组|逐组|逐区|按组|按区|"
                    r"(?:每|各)(?:一?个|一)?(?:分组|组|区域|区|声区|通道|批次|样本))"
                    r"|(?P<global>全局|整体|全体|全部|所有|跨组|跨区|统一)"
                    r"|(?P<active>启用|有效)|(?P<candidate>候选)")
_SCALE = re.compile(r"归一化|求和|之和|总数|数(?:量)?的倒数|(?:测点|采样点|控制点|样本|像素|通道)数")
_ROLE = re.compile(r"(特征|方程|损失|残差|采样|控制点|匹配|测量)(?:提取|聚合|构造|计算)?"
                   r"(?:时)?(?:所用的|使用的?|采用的?|的)?权重")
_SHARE = re.compile(r"共用|共享|同一(?:组|个)?权重|相同的?权重|权重(?:相同|一致)")
_NEG = re.compile(r"不(?!同|等|变|均)|无需|禁止|并非|避免|而非|是否")
_STAGE = re.compile(r"特征|方程|损失|残差")
_SYMBOL = re.compile(r"权重(?:为|取)?([A-Za-zα-ωΑ-Ω](?:_?[A-Za-z0-9]+)?)$")


def _signals(text):
    kinds, order, basis, roles = set(), set(), set(), set()
    bindings = {}
    for line in re.split(r"[。；;！？]", text):
        if _NEG.search(line):
            continue
        prev = None
        for op in _REDUCE.finditer(line):
            kinds.add(op.lastgroup)
            if prev and (prev.lastgroup == "abs") != (op.lastgroup == "abs"):
                gap = line[prev.end():op.start()]
                if len(gap) <= 30 and _SEQUENCE.search(gap) and not re.search("或|之前|以前", gap):
                    order.add("abs-first" if prev.lastgroup == "abs" else "sum-first")
            prev = op
        for clause in re.split("[，,]", line):
            for scale in _SCALE.finditer(clause):
                window = clause[max(0, scale.start() - 24):scale.start()]
                context = {m.lastgroup for m in _BASIS.finditer(window)}
                if "local" in context and not re.search("跨组|跨区|全局", window):
                    context.discard("global")  # “组内全部样本”仍是局部计算
                basis.update(context)
            stages = set(_STAGE.findall(clause))
            if "特征" in stages and len(stages) >= 2 and _SHARE.search(clause):
                roles.add("共用")
            if len(stages) == 1:
                bindings.setdefault(stages.pop(), set()).update(_SYMBOL.findall(clause))
        roles.update(_ROLE.findall(line))
    # A mere renaming of two distinct variables must not signal reuse.
    if len(bindings.get("特征", ())) == 1:
        for stage, symbols in bindings.items():
            if stage != "特征" and len(symbols) == 1 and symbols == bindings["特征"]:
                roles.add("共用")
    return kinds, order, basis, roles


def _contrast(values, weights):
    """Identity transform, normalized weights. A witness, not an experiment."""
    if not values or len(values) != len(weights) or not isclose(sum(weights), 1):
        raise ValueError("示例需要等长的输入和归一化权重")
    return (abs(sum(x * a for x, a in zip(values, weights))),
            abs(sum(values) / len(values)), sum(abs(x) * a for x, a in zip(values, weights)))


def _swapped(old, new, x, y):
    """Adding an illustration alongside the general case is not a replacement."""
    return (x in old - new and y in new - old) or (y in old - new and x in new - old)


def compare_operations(before: str, after: str) -> list[str]:
    """Check aligned units, including the reverse direction and alternative paths."""
    a, b = (re.sub(r"\s+", "", s) for s in (before, after))
    if not a or not b or a == b:
        return []
    ka, oa, ba, ra = _signals(a)
    kb, ob, bb, rb = _signals(b)
    tags = []
    if _swapped(ka, kb, "weighted", "equal"):
        tags.append("一般加权与等权运算互换，非均匀权重的实现是否仍可选待复核")
    if _swapped(oa, ob, "abs-first", "sum-first"):
        tags.append("取幅值与求和次序变化，复数或异号输入的相消关系待复核")
    if _swapped(ba, bb, "local", "global") or _swapped(ba, bb, "active", "candidate"):
        tags.append("求和分组或归一化基准变化，核对分母包含的对象")
    if ("共用" in ra ^ rb and "权重" in a and "权重" in b) or (
            ra and rb and "特征" in ra ^ rb and (ra | rb) - {"共用", "特征"}):
        tags.append("权重用途或共用关系可能变化，令不同用途的权重不等后复核")
    return tags


def self_test():
    if not __debug__:
        raise RuntimeError("请勿使用优化模式跳过断言")
    z = (complex(1), complex(-1))
    different = _contrast(z, (0.75, 0.25))
    assert different == (0.5, 0, 1)
    assert _contrast(z, (0.5, 0.5))[0] != different[0]
    assert _contrast((2j, -2j), (0.25, 0.75)) == (1, 0, 2)
    base = "对各接收通道的复数响应加权求和，再取幅值。"
    for a, b, label in (
        (base, "对各接收通道的复数响应取算术平均，再取幅值。", "等权"),
        (base, "对各接收通道的复数响应先取幅值后加权求和。", "取幅值"),
        ("对组内像素归一化", "对全部像素归一化", "归一化"),
        ("除以启用测点总数", "除以候选测点总数", "归一化"),
        ("本区启用控制点数的倒数", "本区所有候选控制点数的倒数", "归一化"),
        ("提取特征使用特征权重，构造方程使用方程权重", "提取特征和构造方程共用同一组权重", "权重用途"),
        ("提取特征用权重u，方程用权重v", "提取特征用权重u，方程用权重u", "权重用途"),
        ("按特征权重求和", "按测量权重求和", "权重用途"),
    ):
        for old, new in ((a, b), (b, a)):
            assert any(label in t for t in compare_operations(old, new)), (old, new)
    for x, y in (
        (base, "各接收通道的复数响应先加权相加，随后取幅值。"),
        (base, base + "其中一种方式采用等权平均。"),
        (base, "对各接收通道的复数响应加权求和，避免先取幅值再求和。"),
        ("按特征权重求和", "按特征聚合权重求和"),
        ("对各组分别归一化", "在每组内归一化"),
        ("对组内全部样本归一化", "对本组所有样本归一化"),
        ("用同一权重提取特征，另求方程的解", "加权提取特征，再求方程的解"),
        ("提取特征用权重u，方程用权重v", "提取特征用权重α，方程用权重β"),
        ("装配第一支架", "装配第二支架"),
    ):
        assert not compare_operations(x, y), (x, y)
