"""Pre-filing rehearsals. Check reproducible evidence, leave substance to reviewers."""
from __future__ import annotations

import re
import unicodedata

from patent_citations import citation_errors, combination_errors, feature_errors, locator_errors

PREFIX = "six.prefile.route."
FIELDS = {
    "objection": "模拟驳回，定位最强文献和组合理由",
    "claim": "保留原独立项并逐条追加限定的完整试写文本，交底阶段写内部技术路径",
    "combination": "原文为什么支持这些特征同时成立",
    "difference": "收窄后相对引证尚存的区别和作用",
    "retained": "仍覆盖的目标产品或实施路径",
    "lost": "不再覆盖的实例及代价",
    "bypass": "可能的绕开方式及实际价值",
    "second_objection": "假设新增限定也遭质疑，写进一步驳回理由",
    "response": "再次答辩依据或下一步可退范围与限制",
}
CHECKS = ("supported", "distinct", "useful")
NEGATIVE = re.compile(
    r"(?:没有|无|不存在|缺乏|缺少|找不到|未找到|未见)(?:任何|实际|真实|可行|有效|可用|可保留|可支持|可供|有价值的|的)*"
    r"(?:退守|退路|后备|保护价值|保留区别|可保区别|收窄方案|组合依据)|"
    r"无法退守|不能同时成立|不具备保护价值|不能支持该组合")


class BoundItem(dict):
    """A question whose references can be checked against the fresh specification."""
    def __init__(self, item, source, **kwargs):
        super().__init__(item, **kwargs)
        self.source = source


class Route(BoundItem):
    """Keep the trusted scan text in memory, never accept a source from an answer."""
    def __init__(self, item, subject, original, source, stage):
        super().__init__(item, source, subject=subject, original=original, stage=stage)


def template():
    path = dict.fromkeys(FIELDS, "")
    path.update(parent=0, citations=[dict(locator="", quote="", feature="")])
    path.update(dict.fromkeys(CHECKS, None))
    return dict(inventory="", gap="", paths=[path])


def compact(s):
    # Keep signs, digits, negations, unit symbols and equation structure intact.
    return re.sub(r"[\s，,。；;、]+", "", unicodedata.normalize("NFKC", s))


def _string(obj, key):
    val = obj.get(key)
    return val.strip() if isinstance(val, str) else ""


def _path(row, n, item, prior, signatures, invalid):
    errors = []
    if not isinstance(row, dict) or set(row) != {*FIELDS, *CHECKS, "parent", "citations"}:
        return ["请按答卷模板逐项填写路径"], None
    parent = row["parent"]
    if type(parent) is not int or not 0 <= parent < n or (parent and prior[parent-1] is None):
        return ["parent 应为 0 或前面一条有效路径的序号"], None
    base, inherited = prior[parent-1] if parent else (item["original"], [])
    for k, label in FIELDS.items():
        if invalid(_string(row, k)):
            errors.append(f"{k} 需核实并填写{label}")
    for k in CHECKS:
        if row[k] is not True:
            errors.append(f"{k} 未确认，不能计作有效路径")
    if len({compact(_string(row, k)) for k in FIELDS}) != len(FIELDS):
        errors.append("不同分析字段不能照抄同一段文字")
    if compact(_string(row, "objection")) == compact(_string(row, "second_objection")):
        errors.append("进一步质疑不能照抄第一轮")
    if compact(_string(row, "lost")) == compact(_string(row, "retained")):
        errors.append("请区分保留和排除的实现")
    if NEGATIVE.search("。".join(_string(row, k) for k in ("combination", "difference", "retained"))):
        errors.append("实质判断与可用路径冲突")
    cites = row["citations"]
    if not isinstance(cites, list) or not cites:
        return errors + ["缺少逐限定的引文和原文定位"], None
    claim = _string(row, "claim")
    fragments = list(inherited)
    expected = compact(base)
    for i, cite in enumerate(cites, 1):
        if not isinstance(cite, dict) or set(cite) != {"locator", "quote", "feature"}:
            errors.append(f"引文{i}字段不完整")
            continue
        loc, quote, feature = (_string(cite, k) for k in ("locator", "quote", "feature"))
        added = compact(feature)
        if not loc or not quote or len(added) < 2 or not re.search(r"\w", added):
            errors.append(f"引文{i}需填位置、逐字引文及实质新增限定")
            continue
        quote = quote.replace("\r\n", "\n").replace("\r", "\n")
        errors.extend(citation_errors(item.source, loc, quote))
        errors.extend(feature_errors(item.source, quote, feature))
        if added in expected:
            errors.append(f"引文{i}重复上位限定，不能作为退守")
        fragments.append((feature, quote))
        expected += added
    if not base and item["stage"] == "disclosure":
        if not expected or not compact(claim).endswith(expected) or compact(claim) == expected:
            errors.append("交底路径须明确共同机制及追加限定")
    elif not base or compact(claim) != expected:
        errors.append("试写需保留原项并按引文顺序追加限定，不得删除原特征或夹入无出处的新内容")
    # Include unambiguous clauses from the original independent claim, not just additions.
    core = [s for s in re.split(r"[,，。；;:：]", item["original"])
            if len(s) >= 4 and not s.startswith(("一种", "其特征")) and item.source.count(s) == 1]
    errors.extend(combination_errors(item.source, core + [q for _, q in fragments], claim,
                                     conjunctive=True, features=core + [f for f, _ in fragments]))
    signature = tuple(sorted(compact(f) for f, _ in fragments))
    if signature in signatures or compact(claim) in signatures:
        errors.append("重复路径不能计入第二条退守")
    if errors:
        return errors, None
    signatures.update((signature, compact(claim)))
    return [], (claim, fragments)


def evaluate(item, answer, invalid):
    """Return the evidence grade for one topic and defects blocking its use."""
    result = dict(id=item["id"], subject=item.get("subject"), grade="C", paths=0)
    if not isinstance(item, Route) or not item.source:
        return result, ["须从本轮原稿重新扫描，不能用答卷或导出的清单替代"]
    if not isinstance(answer, dict):
        return result, ["缺少退守预演记录"]
    errors = []
    audit = answer.get("audit")
    support = _string(audit, "support") if isinstance(audit, dict) else ""
    decision = _string(audit, "decision") if isinstance(audit, dict) else ""
    errors.extend(locator_errors(item.source, support))
    errors.extend(locator_errors(item.source, _string(answer, "evidence")))
    plan = answer.get("reserve")
    if not isinstance(plan, dict) or set(plan) != {"inventory", "gap", "paths"}:
        return result, errors + ["缺少完整 reserve 对象，请按新模板预演"]
    if invalid(_string(plan, "inventory")):
        errors.append("inventory 应说明技术储备、替代实现与组合条件")
    paths = plan["paths"]
    if not isinstance(paths, list) or not isinstance(plan["gap"], str):
        return result, errors + ["paths 应为数组，gap 应为字符串"]
    if not paths:
        if len(compact(plan["gap"])) >= 4 and not invalid(plan["gap"]):
            result["grade"] = "D"
        return result, errors + ["没有可用退守路径，列明原因和需补充的技术事实"]
    if plan["gap"].strip() or NEGATIVE.search("。".join(
            [support, decision, _string(answer, "finding"), _string(plan, "inventory")])):
        errors.append("记录仍有缺口或声明无退守，与可用路径矛盾")
    prior, signatures = [], set()
    for n, path in enumerate(paths, 1):
        issues, bound = _path(path, n, item, prior, signatures, invalid)
        errors.extend(f"路径{n} {msg}" for msg in issues)
        prior.append(bound)
    if answer.get("verdict") != "pass":
        errors.append("主审未确认本主题通过")
    if not errors:
        result.update(grade="A" if len(paths) > 1 else "B", paths=len(paths))
    return result, errors


def summary(items, topics=(), *, blocked=False):
    stages = {q.get("stage") for q in items if q["id"].startswith(PREFIX)}
    stage = next(iter(stages)) if len(stages) == 1 else "partial"
    grade = max((r["grade"] for r in topics), default=None)
    return dict(stage=stage, grade=grade, topics=list(topics),
                verified=stage == "application" and grade in ("A", "B") and not blocked)
