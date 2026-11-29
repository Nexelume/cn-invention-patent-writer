#!/usr/bin/env python3
"""Render a standalone Chinese HTML dashboard from a patent opportunity record."""

import argparse
from html import escape
import json
import os
from pathlib import Path
from string import Template
from tempfile import NamedTemporaryFile
import sys
from urllib.parse import quote, urlsplit

from check_discovery import validate


FINDINGS = {
    "EXPLICIT": "明示公开", "IMPLICIT": "隐含公开",
    "NOT_FOUND": "在所查位置未找到", "UNCERTAIN": "不确定",
}
TEST_STATUS = {
    "PLANNED": "计划验证", "INCONCLUSIVE": "试验未能区分",
    "SUPPORTED": "试验支持", "REFUTED": "试验推翻",
    "SIMPLE_SUFFICIENT": "简单方案已足够",
}
AXES = {"novelty": "新颖性", "inventive_step": "创造性", "effect": "技术效果", "feasibility": "实施可行性"}
REVIEW_POINTS = {
    **AXES, "problem": "技术问题", "necessity": "机制必要性",
    "implementation": "实施细节", "transfer": "跨领域迁移", "protection": "保护范围",
}
REVIEW_OUTCOME = {"REJECT": "淘汰", "BLOCK": "暂缓", "REVISE": "继续修改", "CLEAR": "通过本轮反查"}
AXIS_STATUS = {"SUPPORTED": "有依据", "OPEN": "待核", "BLOCKED": "受阻", "DEFEATED": "被证据推翻"}
STAGE = {
    "OPPORTUNITY_MAP": "正在补充机会和技术问题。",
    "ROUTE_COMPARISON": "正在重新比较技术路线。",
}
TEMPLATE = Path(__file__).resolve().with_name("candidate-dashboard.html")


def collect(record):
    problems, routes, previous_routes = {}, {}, {}
    assessments, handoffs = {}, {}
    for event in record["events"]:
        kind = event["kind"].strip()
        if kind == "MAP":
            problems = {
                problem["id"].strip(): problem
                for opportunity in event["opportunities"]
                for problem in opportunity["problems"]
            }
        elif kind == "ROUTES":
            routes = {route["id"].strip(): route for route in event["routes"]}
            for retained in event.get("carry", []):
                rid = retained["route_id"].strip()
                changes = {key: retained[key] for key in ("problem_id", "decision", "decision_basis")}
                routes[rid] = {**previous_routes[rid], **changes}
            previous_routes.update(routes)
        elif kind == "RETURN":
            routes, assessments, handoffs = {}, {}, {}
        elif kind == "VALIDATE":
            handoffs[event["route_id"].strip()] = event
        elif kind == "ASSESS":
            assessments[event["route_id"].strip()] = event
    return routes, problems, assessments, handoffs


def fields(*pairs):
    terms = []
    for label, value in pairs:
        if isinstance(value, str) and value.strip():
            terms.append(f"<dt>{escape(label)}</dt><dd>{escape(value)}</dd>")
    return "<dl>" + "".join(terms) + "</dl>" if terms else ""


def items(values):
    return "<ul>" + "".join(f"<li>{escape(value)}</li>" for value in values) + "</ul>" if values else ""


def web_link(label, url):
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return escape(label)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return escape(label)
    return f'<a href="{escape(url.strip())}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def evidence_panel(assessment):
    evidence = assessment["evidence"]
    closest = assessment["candidate"]["closest"]
    features = {feature["id"].strip(): feature["description"] for feature in evidence["features"]}
    sources = sorted(evidence["references"], key=lambda source: source["id"].strip() != closest)
    sections = []
    for source in sources:
        sid = source["id"].strip()
        title = web_link(source["title"], source["url"])
        read = {"FULL": "已核原文", "PARTIAL": "仅核部分", "UNAVAILABLE": "原文不可得"}[source["read"].strip()]
        caption = f'{escape(sid)} · {escape(source["publication_id"])} · {read}'
        if sid == closest:
            caption += " · 最接近"
        findings = []
        for key, cell in evidence["matrix"][sid].items():
            heading = f'{key} · {FINDINGS[cell["finding"].strip()]}'
            findings.append(fields((heading, features[key]), ("原文位置", cell["locator"]), ("判断依据", cell["evidence"])))
        sections.append(f'<details class="source"><summary>{caption}</summary><div>{title}'
                        f'{fields(("单篇对照", evidence["single"][sid]["basis"]))}{"".join(findings)}</div></details>')
    return "".join(sections)


def assessment_panel(event):
    candidate, test = event["candidate"], event["technology"]
    protection = [feature["description"] for feature in event["evidence"]["features"]
                  if feature["id"] in candidate["claim_core"]]
    parts = [
        fields(("最小实施方案", candidate["minimum_implementation"]),
               ("下一步", candidate["next_action"])),
        "<h3>实施步骤</h3>" + items(candidate["steps"]),
    ]
    if protection:
        parts.append("<h3>拟保护特征</h3>" + items(protection))
    if candidate["unknowns"]:
        parts.append("<h3>待确认</h3>" + items(candidate["unknowns"]))
    parts.append("<h3>最小验证</h3>" + fields(
        ("验证状态", TEST_STATUS[test["result_status"].strip()]),
        ("假设", test["hypothesis"]), ("简单基线", test["simple"]["method"]),
        ("评价指标", test["metric"]), ("失败条件", test["falsifier"]),
        ("记录结果", test.get("observation")), ("结果出处", test.get("result_source")),
    ))
    assessments = []
    for key, axis in event["axes"].items():
        label = AXES[key] + " · " + AXIS_STATUS[axis["status"].strip()]
        assessments.append(f'<li><strong>{label}</strong><p>{escape(axis["basis"])}</p>'
                           f'<p class="muted">{escape(axis["locator"])}</p></li>')
    parts.append('<details class="source"><summary>评估依据与位置</summary><ul class="axes">'
                 + "".join(assessments) + "</ul></details>")
    if event.get("review"):
        review = event["review"]["review"]
        finding_list = "".join(
            fields((REVIEW_POINTS[key], finding["basis"]), ("依据位置", finding["locator"]))
            for key, finding in review["points"].items()
        )
        outcome = REVIEW_OUTCOME[review["disposition"].strip()]
        parts.append(f'<details class="source"><summary>独立反查 · {outcome}</summary>'
                     f'<div>{finding_list}</div></details>')
    else:
        parts.append(fields(("独立反查待完成", event["review_pending_reason"])))
    return "".join(parts)


def candidate_panel(route, problem, assessment, handoff, expanded):
    candidate = assessment["candidate"] if assessment else {}
    summary = route.get("candidate_summary")
    summary = {key: value for key, value in summary.items()
               if isinstance(value, str) and value.strip()} if isinstance(summary, dict) else {}
    route_title = route.get("title")
    title = candidate.get("title") or (route_title if isinstance(route_title, str) else "") or route["mechanism"]
    existing = summary.get("closest_existing_solution")
    if assessment and candidate["closest"]:
        source = next(item for item in assessment["evidence"]["references"]
                      if item["id"].strip() == candidate["closest"])
        basis = assessment["evidence"]["single"][candidate["closest"]]["basis"]
        existing = f'{source["publication_id"]}《{source["title"]}》。{basis}'
    effect = summary.get("expected_benefit") or candidate.get("effect_cause") or route["hypothesis"]
    difference = (candidate.get("difference") or summary.get("patent_difference")
                  or (handoff and handoff["remaining_difference"]))
    brief = fields(
        ("背景", summary.get("background") or problem["condition"]),
        ("最接近的现有方案", existing or "待核对最接近的公开方案。"),
        ("存在的具体技术缺陷", summary.get("technical_shortcoming") or candidate.get("known_limit")
         or problem.get("existing_limit") or problem["bottleneck"]),
        ("本专利要解决什么技术问题？", candidate.get("problem") or summary.get("technical_problem") or problem["problem"]),
        ("发明方案", candidate.get("mechanism") or route["mechanism"]),
        ("有益效果（预期）", effect),
        ("与现有专利区别", difference or "待逐特征查新，尚无足够证据确认区别。"),
        ("当前判断", route["decision_basis"]),
    )

    technical = fields(("问题依据", problem.get("evidence_basis"))) + items(problem["sources"])
    for source in route.get("supporting_sources", []):
        technical += "<p>" + web_link(source["title"], source["url"]) + "</p>"
        technical += fields(("核对位置", source["locator"]))
    if assessment:
        technical += assessment_panel(assessment) + evidence_panel(assessment)
    else:
        technical += fields(("建议验证", route.get("implementation")))
    if handoff:
        technical += fields(("组合风险", handoff["combination_risk"]),
                            ("验证建议", handoff["minimum_test"]), ("失败条件", handoff["falsifier"]))
        technical += items(handoff["sources"])
    opened = " open" if expanded else ""
    return (
        f'<details class="candidate"{opened}><summary><strong>{escape(title)}</strong></summary>'
        f'<div class="body">{brief}<details class="source"><summary>技术依据与验证</summary>'
        f'<div>{technical}</div></details></div></details>'
    )


def render(record, result, record_path, output_path):
    routes, problems, assessments, handoffs = collect(record)
    candidates = [
        rid for rid, route in routes.items()
        if route["decision"].strip() != "REJECT" and route.get("purpose") != "BASELINE"
        and result.get("candidate_grades", {}).get(rid) != "D"
    ]
    candidates.sort(key=lambda rid: rid not in result["recommended"])
    try:
        relative = os.path.relpath(record_path, output_path.parent)
        record_href = quote(Path(relative).as_posix())
    except ValueError:
        record_href = record_path.as_uri()
    cards = [
        candidate_panel(routes[rid], problems[routes[rid]["problem_id"].strip()],
                        assessments.get(rid), handoffs.get(rid), expanded=index == 0)
        for index, rid in enumerate(candidates)
    ]
    if not cards:
        stage = STAGE.get(result["next_stage"], "机会档案中暂无可展示的候选发明点。")
        cards.append(f'<p class="empty">{stage}</p>')
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    return template.substitute(record_href=escape(record_href), cards="".join(cards))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="Opportunity record JSON")
    parser.add_argument("--output", required=True, type=Path, help="Destination .html file")
    parser.add_argument("--replace", action="store_true", help="Refresh an existing dashboard")
    args = parser.parse_args()
    try:
        record_path = args.record.resolve()
        output_path = args.output.resolve()
        if output_path.suffix.lower() != ".html" or output_path == record_path:
            raise ValueError("Use a separate .html output file")
        record = json.loads(record_path.read_text(encoding="utf-8-sig"))
        page = render(record, validate(record), record_path, output_path)
        if args.replace and output_path.exists():
            with output_path.open(encoding="utf-8") as existing:
                if existing.readline().strip() != "<!doctype html><!-- patent-candidate-dashboard -->":
                    raise ValueError("Only an existing candidate dashboard can be replaced")
            stream = NamedTemporaryFile(dir=output_path.parent, mode="w", encoding="utf-8",
                                        newline="\n", delete=False)
            temporary = Path(stream.name)
            try:
                with stream:
                    stream.write(page)
                temporary.replace(output_path)
            finally:
                temporary.unlink(missing_ok=True)
        else:
            with output_path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(page)
    except (OSError, ValueError) as exc:
        print(f"Dashboard could not be generated: {exc}", file=sys.stderr)
        return 1
    print(output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
