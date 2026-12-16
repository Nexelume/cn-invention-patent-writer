"""Convert an ASSESS event into historical library runs without I/O.

The caller chooses a direction and validates the exploration record. Neither
attachment paths nor destinations are obtained from the supplied record.
"""
import argparse
from datetime import date
from urllib.parse import urlsplit


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _join(*parts):
    return " ｜ ".join(part for part in parts if part)


def _day(value):
    value = _text(value)
    try:
        return value if date.fromisoformat(value).isoformat() == value else ""
    except ValueError:
        return ""


def _url(value):
    value = _text(value)
    try:
        parts = urlsplit(value)
        if (parts.scheme in ("https", "http") and parts.hostname
                and parts.username is None and "\\" not in value
                and not any(c.isspace() or ord(c) < 32 for c in value)):
            return value
    except ValueError:
        pass
    return ""


def _source(ref, matrix, features, route):
    # Explicit allowlist. In particular, never copy a file, action or trust flag.
    source = {k: _text(ref.get(k)) for k in
              ("publication_id", "title", "category", "family")}
    source["url"] = _url(ref.get("url"))
    if not source["url"] and not source["publication_id"]:
        raise ValueError("ASSESS 来源缺少可用的公开链接和文献标识")
    rid = _text(ref.get("id"))
    source["read"] = "HISTORICAL"
    source["origin"] = _join("ASSESS", route, rid)
    source["title"] = source["title"] or source["publication_id"] or source["url"]
    published = _text(ref.get("publication_date"))
    source["publication_date"] = _day(published)
    notes, locations = [], []
    if published and not source["publication_date"]:
        notes.append("原记录公开日期待核 " + published)
    column = matrix.get(rid, {}) if rid else {}
    for fid, cell in column.items():
        if not isinstance(cell, dict):
            continue
        locator = _text(cell.get("locator"))
        evidence = _text(cell.get("evidence"))
        finding = _text(cell.get("finding"))
        if locator:
            locations.append(f"[{fid}] {locator}")
        if evidence or finding:
            notes.append(_join(f"[{fid}]", features.get(fid), finding, evidence))
    source["summary"] = "；".join(notes) or "仅导入历史书目信息，待核原文"
    source["locator"] = "；".join(locations)
    return source


def from_assessment(event):
    """Return one run per executed query and separate unattributed references."""
    if not isinstance(event, dict) or event.get("kind") != "ASSESS":
        raise ValueError("需要一个 ASSESS 事件")
    ev = event.get("evidence")
    if not isinstance(ev, dict):
        raise ValueError("ASSESS 事件缺少 evidence")
    route = _text(event.get("route_id"))
    matrix = ev.get("matrix") or {}
    features = {_text(f.get("id")): _text(f.get("description"))
                for f in ev.get("features") or []}
    pending = [_source(ref, matrix, features, route) for ref in ev.get("references") or []]
    context = _join("历史 ASSESS", route, _text(ev.get("scope")),
                    _text(ev.get("combination_limits")))
    runs, gaps = [], []
    for category, item in (ev.get("coverage") or {}).items():
        status = _text(item.get("status"))
        raw_date = _text(item.get("date"))
        day = _day(raw_date)
        database = _text(item.get("database")) or "ASSESS"
        limits = _join(category, status, _text(item.get("language")),
                       _text(item.get("scope")), _text(item.get("limits")),
                       "原检索日期待核 " + raw_date if raw_date and not day else "")
        queries = item.get("queries") or []
        if not isinstance(queries, list):
            raise ValueError("coverage.queries 必须是原检索式列表")
        queries = list(dict.fromkeys(q for q in queries if _text(q)))
        if status not in {"REVIEWED", "PARTIAL", "NO_HITS"} or not queries:
            gaps.append(_join(database, limits))
            continue
        matches = []
        if len(queries) == 1 and status != "NO_HITS":
            matches = [s for s in pending if s["category"] == category]
            pending = [s for s in pending if s["category"] != category]
        # Coverage relates publications to a category, never to each of several queries.
        result = {"REVIEWED": "OK" if matches else "IMPORT",
                  "PARTIAL": "PARTIAL", "NO_HITS": "NO_HITS"}[status]
        for query in queries:
            runs.append(dict(database=database, date=day, query=query, status=result,
                             limits=_join(context, limits), sources=matches.copy()))
    if pending:
        runs.append(dict(database="ASSESS", date="", query="", status="IMPORT",
                         limits=_join(context, "历史来源与具体检索式未建立对应关系"),
                         sources=pending))
    if gaps and runs:
        runs[0]["limits"] = _join(runs[0]["limits"], "未计入已执行检索", *gaps)
    return runs


def _self_test():
    from copy import deepcopy

    ref = dict(id="R", publication_id="CN123A", category="CN_PATENT", title="示例",
               url="file:///private", read="FULL", file="x", action="run", publication_date="未知")
    coverage = {
        "CN_PATENT": dict(status="REVIEWED", queries=["原式 A", "原式 B"],
                          database="库", date="2024-02-29", limits="限定范围"),
        "PAPER": dict(status="NO_HITS", queries=["term"], date="2023-02-29"),
        "STANDARD": dict(status="NOT_RUN", queries=["planned"]),
        "PRODUCT": dict(status="UNAVAILABLE", queries=["inaccessible"]),
        "INTERNATIONAL_PATENT": dict(status="PARTIAL", queries=["x"])}
    event = dict(kind="ASSESS", route_id="r1", evidence=dict(
        coverage=coverage, references=[ref],
        matrix={"R": {"F1": dict(locator="权项 2", finding="EXPLICIT", evidence="证据摘记")}}))
    before = deepcopy(event)
    runs = from_assessment(event)
    assert event == before
    assert [r["query"] for r in runs] == ["原式 A", "原式 B", "term", "x", ""]
    assert [r["status"] for r in runs] == ["IMPORT", "IMPORT", "NO_HITS", "PARTIAL", "IMPORT"]
    assert not any(r["sources"] for r in runs[:-1])
    assert runs[0]["date"] == "2024-02-29" and runs[2]["date"] == ""
    source, = runs[-1]["sources"]
    assert source["url"] == "" and source["publication_id"] == "CN123A"
    assert source["read"] == "HISTORICAL" and not {"file", "action"} & source.keys()
    assert "权项 2" in source["locator"] and "证据摘记" in source["summary"]
    coverage["CN_PATENT"]["queries"].pop()
    assert from_assessment(event)[0]["status"] == "OK"
    metadata, = from_assessment(dict(kind="ASSESS", evidence=dict(references=[ref])))
    assert metadata["status"] == "IMPORT" and not metadata["date"]
    assert from_assessment(dict(kind="ASSESS", evidence={})) == []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", required=True)
    parser.parse_args()
    _self_test()
    print("ASSESS 历史导入自检通过")
