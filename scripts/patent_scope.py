"""Read-only claim review. Index complete claims, including unchanged clauses.

Each edge is a possible route to inspect. Text matches do not determine
coverage, support, technical necessity or equivalence.
"""
from __future__ import annotations

from collections import Counter
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from patent_delta import _REF, _RANGE, _DEPEND

FIELDS = {
    "core": "省略测试：只移除此限定，说明书提出的问题能否解决，哪一效果保留或消失",
    "alternative": "替代测试：只换一种实现，在相同条件下核对技术效果、受阻原句与可用分支",
    "prior_art": "创造性测试：与已核最接近方案比较，指出删后剩余区别、效果及是否需从属退守，未核时说明缺口",
    "support": "支持性测试：定位说明书原文，举出拟概括后覆盖的边界实现并核对可实施性",
    "choice": "区分技术必要性与现有技术区别，说明保留、下移或待核理由及证据边界",
}
# Candidate cues only. The complete text must also be read without these cues.
_CUES = (
    ("实现路径", r"非线性复数编码|维数相同|取共轭后|逐点编码|加权求和|取幅值|内圈|外圈|固定半径|固定步长|固定阈值|双线性插值|滑动平均|脉冲宽度调制|热压成型|超声焊接"),
    ("具体实现", r"(?:(?:非恒定)?径向|非恒定|非?线性|门控)激活|激活函数|无偏置|逐分量(?:相乘|取幅值)|增益随.{1,12}幅值.{0,5}变化|共轭(?:相乘|乘积)|"
              r"算术平均|等权(?:重|求和)?|正交分解|乔列斯基|共轭梯度|卷积层|全连接层|"
              r"螺纹连接|焊接|铆接|步进电机|气缸|液压缸|不锈钢|铝合金|激光焊|真空干燥"),
    ("数量或工况", r"(?:固定|恰好|仅限|限定为|具体为)|(?:[0-9]+(?:\.[0-9]+)?|[两三四五六七八九十]+)"
                r"(?:层|轮|步|次迭代|毫秒|摄氏度|毫米|个房间|个测点|个传感器|路通道)|"
                r"(?:多[个种]?|不同|跨)(?:房间|厂房|试验台|生产线|实验室)"),
    ("绑定或顺序", r"同一(?:组|个|批|次|套|目标|房间|时刻|权重)|相同(?:的)?(?:权重|参数|系数)|"
                 r"(?:每次|各次)迭代.{0,14}(?:重新|显式)|(?:显式|预先|首先|先)(?:构造|构建|形成|分配|计算)"),
)
_CUES = [(label, re.compile(pattern)) for label, pattern in _CUES]
_LIMIT = 64


def _body(lines, markers):
    # Reuse the main reader's headings and multiline claim boundaries.
    starts = {n for _, n, _, _ in markers}
    for scope, n, number, _ in markers:
        text = []
        for pos, line, heading in lines[scope][n-1:]:
            if pos > n and (pos in starts or heading):
                break
            if line:
                text.append((pos, line))
        raw = re.sub(r"\s+", "", "".join(x for _, x in text))
        num = re.escape(number)
        raw = re.sub(rf"^(?:(?:第?权利要求|第){num}(?:项(?:权利要求)?)?[:.、)]?|"
                     rf"\({num}\)|{num}[.:、)]?)", "", raw, count=1)
        yield n, number, text, raw


def _refs(raw, valid):
    lead = _DEPEND.match(raw)
    parents, calls, issues = [], [], []
    for ref in _REF.finditer(raw):
        group = parents if lead and lead.end() == ref.start() else calls
        for u, v in _RANGE.findall(ref[0].replace("权利要求", "").replace("第", "")):
            low, high = int(u), int(v or u)
            if high < low:
                issues.append("倒置引用 " + ref[0])
                continue
            if high == low:
                group.append(str(low))
            else:
                hits = sorted(x for x in valid if low <= x <= high)
                group.extend(map(str, hits))
                if len(hits) != high - low + 1:
                    issues.append("引用范围缺项 " + ref[0])
    return list(dict.fromkeys(parents)), list(dict.fromkeys(calls)), issues


def _routes(start, index):
    # Do not turn alternatives into a conjunction or enumerate an exponential tree.
    pending = [(start,)]
    paths, warnings = [], []
    while pending and len(paths) < _LIMIT:
        route = pending.pop()
        tail = route[-1]
        if tail in route[:-1]:
            warnings.append("循环引用 " + "→".join(route))
        elif tail not in index:
            warnings.append("引用缺失或重号 " + tail)
        elif len(route) > _LIMIT:
            warnings.append("深层引用需人工展开")
        else:
            parents = index[tail]["parents"]
            if parents:
                room = _LIMIT - len(pending)
                if len(parents) > room:
                    warnings.append("分支过多，需人工展开全部路径")
                pending.extend(route + (p,) for p in reversed(parents[:room]))
                continue
        paths.append(list(route))
    if pending:
        warnings.append("路径未全部列出，需人工展开")
    return paths, warnings


def analyse(lines, markers):
    result = {}
    for scope in dict.fromkeys(c[0] for c in markers):
        starts = [c for c in markers if c[0] == scope]
        counts = Counter(c[2] for c in starts)
        valid = {int(k) for k in counts if len(k) <= 6}
        records = []
        for n, number, parts, raw in _body(lines, starts):
            parents, calls, issues = _refs(raw, valid)
            if counts[number] > 1:
                issues.append("重号 " + number)
            for link in parents + calls:
                if link not in counts:
                    issues.append("引用缺项 " + link)
                elif len(number) <= 6 and int(link) >= int(number):
                    issues.append("非在先引用 " + link)
            cues = []
            seen = set()
            for pos, line in parts:
                for category, pattern in _CUES:
                    for m in pattern.finditer(line):
                        if m[0] not in seen:
                            cues.append(dict(category=category, text=m[0], line=pos))
                            seen.add(m[0])
            records.append(dict(number=number, source=scope, line=n, parents=parents,
                                body_refs=calls, issues=issues, cues=cues,
                                role="dependent" if parents else "independent"))
        index = {row["number"]:row for row in records if counts[row["number"]] == 1}
        # Compare only explicit implementation cues, never merge alternative routes.
        owners = {}
        for row in records:
            if row["role"] == "independent" and counts[row["number"]] == 1:
                for cue in row["cues"]:
                    if cue["category"] in ("具体实现", "实现路径"):
                        owners.setdefault(cue["text"], []).append(row["number"])
        for row in records:
            row["shared_cues"] = {c["text"]: [n for n in owners[c["text"]] if n != row["number"]]
                for c in row["cues"] if row["number"] in owners.get(c["text"], ())
                and len(owners[c["text"]]) > 1}
            paths, warnings = _routes(row["number"], index)
            row["paths"] = paths
            row["issues"] = list(dict.fromkeys(row["issues"] + warnings))
            # Keep each inherited feature tied to its own source, across all branches.
            inherited = dict.fromkeys(parent for route in paths for parent in route[1:])
            row["inherited"] = {k:index[k]["cues"] for k in inherited
                                if k in index and index[k]["cues"]}
            result[scope, row["line"]] = row
    return result


def prompt(row):
    def phrases(cues):
        return "、".join(f"「{q['text']}」(行{q['line']})" for q in cues[:5])
    parts = []
    if row["role"] == "independent":
        parts.append("按独立主题候选复核，包括原文未改部分。逐项完成省略测试、替代测试、创造性测试和支持性测试。可替代不等于可以删除。")
        if row.get("shared_cues"):
            pairs = ["「" + t + "」亦见权" + "、".join(ns)
                     for t, ns in list(row["shared_cues"].items())[:4]]
            parts.append("，".join(pairs) + "。逐项核对必要性和对照实验共用步骤，假设替代方案不自动入稿。")
        if row["cues"]:
            parts.append("先查 " + phrases(row["cues"]) + "。")
    else:
        parts.append("逐路核对 " + "、".join("→".join(path) for path in row["paths"][:6]) + "。")
        for parent, cues in list(row["inherited"].items())[:3]:
            parts.append(f"权{parent}涉及{phrases(cues)}，本分支是否需要一并继承？")
    if row["body_refs"]:
        parts.append("正文提及权" + "、".join(row["body_refs"]) + "，另核调用的步骤及阶段，不自动视为从属引用。")
    if row["issues"]:
        parts.append("核对 " + "、".join(row["issues"][:4]) + "。")
    return "".join(parts)


def scan(docs):
    import patent_gate as gate
    lines = {k:list(gate._lines(v)) for k, v in docs.items() if k in ("claims", "all")}
    markers = [c for key, rows in lines.items() for c in gate._claims(key, rows)]
    return list(analyse(lines, markers).values())


def self_test():
    if not __debug__:
        raise RuntimeError("请启用断言")
    sample = {"claims": "1.一种送料装置，设有推板。\n2.根据权利要求1所述的装置，\n由气缸驱动推板。\n"
              "3.根据权利要求1或2所述的装置，设有导轨。\n4.一种控制器，执行权利要求1至3所述的操作。"}
    rows = scan(sample)
    assert rows[2]["paths"] == [["3", "1"], ["3", "2", "1"]]
    assert rows[2]["inherited"]["2"][0]["line"] == 3
    assert rows[3]["role"] == "independent" and rows[3]["body_refs"] == ["1", "2", "3"]
    assert "气缸" in prompt(rows[2])
    a, b, c = scan({"claims":"1.一种控制方法，逐点进行非线性复数编码。\n2.根据权利要求1所述的方法，采用非线性复数编码。\n3.一种训练方法，采用非线性复数编码。"})
    assert a["shared_cues"] == {"非线性复数编码":["3"]} and not b["shared_cues"]
    assert "亦见权1" in prompt(c) and "不自动入稿" in prompt(c)
    u, v, w = scan({"claims":"1.一种控制方法，预测参数。\n2.根据权利要求1所述的方法，采用加权求和。\n3.一种训练方法，采用加权求和。"})
    assert not any(x["shared_cues"] for x in (u,v,w))
    assert scan({"claims":"1.一种装置，采用热压成型。\n2.一种制备方法，采用热压成型。"})[1]["shared_cues"] == {"热压成型":["1"]}
    assert scan({"specification": "1.实施例。" }) == []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--draft", type=Path, help="权利要求、合稿或分件目录")
    action.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("patent_scope self-test OK")
        return 0
    from patent_checks import read_documents
    docs, warnings = read_documents(args.draft)
    rows = scan(docs)
    if not rows:
        warnings.append("未识别权利要求，不能据此判断范围")
    print(json.dumps(dict(claims=rows, warnings=warnings,
          limits="仅列候选引用与原文线索，分支分开阅读。须核对原文、预期方案及公开依据，未命中不表示没有问题。"),
          ensure_ascii=False, indent=2))
    return 0 if rows else 2


if __name__ == "__main__":
    raise SystemExit(main())
