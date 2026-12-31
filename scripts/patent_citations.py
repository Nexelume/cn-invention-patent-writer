"""Source-bound, conservative checks for one proposed patent amendment.

Check numbered anchors and exact quotations mechanically. A clean result still
requires reading the source for technical support and compatibility.
"""
from __future__ import annotations

import re

_NUM = r"(?:\d{1,8}|[零〇一二三四五六七八九十百千]{1,12})"
_PARA = rf"(?:[［【\[]\s*(\d{{1,8}})\s*[\]】］]|第\s*({_NUM})\s*段)"
_EXAMPLE = rf"实施例\s*({_NUM})"
# Avoid treating references in running prose as the start of a new example.
_HEAD = r"(?m)(?:^|(?<=[。；]))[ \t#*]*"
_ANCHORS = (
    ("段号", re.compile(_PARA), re.compile(_HEAD + _PARA)),
    ("实施例", re.compile(_EXAMPLE), re.compile(
        _HEAD + r"(?:[［【\[]\s*\d+\s*[\]】］][ \t]*)?(?:具体)?" + _EXAMPLE +
        r"(?![\d零〇一二三四五六七八九十百千与和或及至中所的]|、实施例|参见|相同|不同)")),
)
_DIGITS = "零一二三四五六七八九"


def _number(mark):
    token = next(s for s in mark.groups() if s).replace("〇", "零")
    if token.isdecimal():
        return int(token)
    if not re.search("[十百千]", token):
        return int("".join(str(_DIGITS.index(c)) for c in token))
    value = digit = 0
    for ch in token:
        if ch in _DIGITS:
            digit = _DIGITS.index(ch)
        else:
            value += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[ch]
            digit = 0
    return value + digit


def _blocks(source, marker):
    starts = [(m.start(), _number(m)) for m in marker.finditer(source)]
    return [(n, start, end) for (start, n), (end, _) in
            zip(starts, starts[1:] + [(len(source), None)])]


def _check_locations(text, locator, span):
    for name, ref, marker in _ANCHORS:
        refs = list(ref.finditer(locator))
        if not refs:
            continue
        blocks = _blocks(text, marker)
        actual = {n for n, _, _ in blocks}
        selected = {_number(m) for m in refs}
        for n in sorted(selected - actual):
            yield f"原文未找到{name}{n}，请核实编号或改用章节名和唯一引文"
        for a, b in zip(refs, refs[1:]):
            if locator[a.end():b.start()].strip() in ("至", "到", "-", "—", "–", "~", "～"):
                selected.update(n for n in actual if _number(a) <= n <= _number(b))
        if span and selected & actual:
            for n, start, end in blocks:
                if start < span[1] and end > span[0] and n not in selected:
                    yield f"引文位于{name}{n}，与填写的位置不符"
                    break
            else:
                if not any(start <= span[0] < end for _, start, end in blocks):
                    yield f"引文不在所列{name}内"


def locator_errors(text: str, locator: str) -> list[str]:
    """Check explicit paragraph/example numbers. Other labels need human review."""
    # A sentence count following an example is sometimes written without punctuation.
    locator = re.sub(r"(实施例[一二三四五六七八九])([一二三四五六七八九]句)", r"\1，\2", locator)
    return list(_check_locations(text, locator, None))


def citation_errors(text: str, locator: str, quote: str) -> list[str]:
    """Check an unambiguous, verbatim extract in the cited block(s)."""
    if not (isinstance(locator, str) and locator.strip()):
        return ["缺少原文位置"]
    if not (isinstance(quote, str) and quote.strip()):
        return ["缺少原文引文"]
    quote = quote.replace("\r\n", "\n").replace("\r", "\n")
    pos = text.find(quote)
    if pos < 0 or text.find(quote, pos + 1) >= 0:
        return ["引文应在原文中逐字且唯一命中，请核实版本或补充前后文"]
    return list(_check_locations(text, locator, (pos, pos + len(quote))))


def feature_errors(text: str, quote: str, feature: str) -> list[str]:
    """Do not credit an affirmative substring cut out of a negative or numeric bound."""
    if feature not in quote or quote.count(feature) != 1:
        return ["引文未包含唯一的逐字新增限定，请补足上下文"]
    if text.count(quote) != 1:
        return []  # citation_errors reports the failed quotation
    start = text.index(quote) + quote.index(feature)
    left = text[max(0, start-36):start].rstrip()
    right = text[start+len(feature):start+len(feature)+12].lstrip()
    if re.search(r"(?:不|未|无须|禁止|严禁|不得|不应|不能|不可|无需|不宜|避免|排除|不允许|不采用|并非|取消|省略)(?:再|直接|单独|同时|设置|采用|使用)*$", left):
        return ["新增限定截去了否定或排除条件，请保留完整语义"]
    if feature[0].isdigit() and re.search(r"[\d+＋\-－−±.<>≤≥≠～~]", left[-1:]):
        return ["新增限定截去了数值、符号或边界"]
    if feature[0].isdigit() and re.search(r"(?:大于|小于|超过|低于|高于|至少|至多|不满|负|不少于|不多于)$", left):
        return ["新增限定截去了比较条件"]
    if (feature[-1].isdigit() and re.match(r"[\d.%％～~]", right)) or re.match(r"以上|以下|以内|以外|及以上|及以下", right):
        return ["新增限定截去了数值后缀或边界"]
    return []


_JOINT = re.compile(r"同时|一并|联合(?:使用|开启|采用)|并用|同步开启|共同(?:使用|开启|采用)|同开")
_ALTERNATIVE = re.compile(r"择一|二选一|交替|轮流|分时|互斥|任一|或")
_CONFLICT = re.compile(
    r"(?<!不)(?<!并非)(?<!不是)(?<!非)(?:互斥|互相排斥|相互排斥)|"
    r"(?:不能|不可|不得|禁止|无法|不允许|严禁|不)(?:同时|一并|共同|并用|兼用|并存|组合)|"
    r"(?:仅能|只能|仅可|必须)(?:择一|二选一)")


def combination_errors(text: str, quotes: list[str], proposal: str, *,
                       conjunctive: bool = False, features=None) -> list[str]:
    """Check one proposal. Set conjunctive for cumulative mandatory features."""
    if not conjunctive and not any(
            _JOINT.search(c) and not _ALTERNATIVE.search(c) and not _CONFLICT.search(c)
            for c in re.split(r"[。；;\n]", proposal)):
        return []
    # Two cited alternatives can be mutually exclusive even in a single sentence.
    parts = features if features is not None else quotes
    for sentence in re.split(r"[。；;\n]", text):
        if not _CONFLICT.search(sentence):
            continue
        branches = re.split(r"或者|或是|或|二选一|择一|、", sentence)
        matched = {i for i, branch in enumerate(branches)
                   if any(f and f in branch for f in parts)}
        if len(matched) >= 2:
            return ["同句中明示互斥的备选特征不能作为共同限定"]
    selected = set()
    examples = _blocks(text, _ANCHORS[1][2])
    for quote in quotes:
        if not quote or text.count(quote) != 1:
            continue
        pos = text.index(quote)
        selected.update(i for i, (_, start, end) in enumerate(examples)
                        if start < pos + len(quote) and end > pos)
    if len(selected) < 2:
        return []
    cited = {examples[i][0] for i in selected}
    for clause in re.finditer(r"[^。；\n]+", text):
        if not _CONFLICT.search(clause[0]):
            continue
        named = {_number(m) for m in _ANCHORS[1][1].finditer(clause[0])}
        if len(named) >= 2:
            if len(named) == 2 and named <= cited:
                a, b = sorted(named)
                return [f"原文对实施例{a}与实施例{b}明示互斥，请核实拟并用限定"]
            continue
        # For unnumbered caveats, restrict the alert to adjacent cited examples.
        for i in selected:
            if i + 1 not in selected:
                continue
            a, start, _ = examples[i]
            b, _, end = examples[i + 1]
            if start <= clause.start() < end:
                return [f"实施例{a}与实施例{b}附近含互斥限定，拟修改方案要求并用，请核对组合依据"]
    return []
