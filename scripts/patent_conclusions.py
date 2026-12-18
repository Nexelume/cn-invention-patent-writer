"""按专利方向恢复、核对和继承技术结论。仅读写本地专利进度库，不改决定和验收。"""
from __future__ import annotations

import argparse
from contextlib import closing
import datetime as dt
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patent_library as lib
from patent_library import packed, require, sha

# Actions guide the assistant. No record authorizes changing claims or approved decisions.
ACTIONS = {"OPEN": "investigate", "INVESTIGATING": "continue", "RESOLVED": "reuse",
           "REJECTED": "exclude", "EVIDENCE_LIMITED": "limit", "DEFERRED": "hold",
           "REOPENED": "review_delta"}
SETTLED = {"RESOLVED", "REJECTED", "EVIDENCE_LIMITED", "DEFERRED"}
CAUSES = {"new_source", "new_data", "error", "premise_change", "user_request"}
CORE = {"question", "aliases", "scope", "state", "answer", "evidence", "revisit"}
SHORT = ("id", "revision", "state", "question", "scope", "answer", "revisit", "action",
         "wording", "wording_conflicts", "wording_warning")
TABLE = """CREATE TABLE IF NOT EXISTS conclusion_events(
 direction TEXT NOT NULL, qid TEXT NOT NULL, rev INTEGER NOT NULL,
 payload TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(direction,qid,rev))"""


def line(s, field, limit=600, minimum=2):
    require(isinstance(s, str) and minimum <= len(s.strip()) <= limit
            and not re.search(r"[\x00-\x1f]", s.strip())
            and lib.norm(s) not in {"待定","未知","略","同上","待补","待确认","todo","none","n/a","无","暂无"}
            and any(c.isalnum() for c in s), "缺少有效内容或长度不合适 " + field)
    return s.strip()


def normalized(s):
    # Keep signs and numeric comparisons. Do not remove negation or merge opposite claims.
    return re.sub(r"[^\w+\-<>=≤≥%±./]", "", lib.norm(s).strip("。？！?!. "))


def labels(row):
    return [row["question"], *row["aliases"]]


def _term(text):
    return lib.norm(text).replace(" ", "")


def wording_conflicts(text, wording):
    """Flag old expressions for review, never rewrite a technical answer or quoted source."""
    if not wording:
        return []
    body = _term(text)
    return [term for term in wording["retired"] if _term(term) in body]


def validate_wording(value):
    require(isinstance(value, dict) and set(value) == {"version", "source", "preferred", "retired"},
            "表达决定须列出适用版本、依据、当前写法及被替代用语")
    version = line(value["version"], "wording.version", 80, 1)
    source = line(value["source"], "wording.source", 500, 5)
    preferred = line(value["preferred"], "wording.preferred", 500)
    terms = value["retired"]
    require(isinstance(terms, list) and len(terms) <= 40, "retired 应为不超过40项的列表")
    retired = [line(t, "wording.retired", 120) for t in terms]
    unique_terms = set(map(_term, retired))
    require(len(retired) == len(unique_terms) and _term(preferred) not in unique_terms,
            "被替代用语重复或与当前写法相同")
    return dict(version=version, source=source, preferred=preferred, retired=retired)


def _with_wording(row):
    # Keep derived notices out of the immutable payload and digest chain.
    if "wording" not in row:
        return row
    found = wording_conflicts("。".join(row[k] for k in ("question", "scope", "answer")), row["wording"])
    result = dict(row, wording_conflicts=found)
    if found:
        result["wording_warning"] = "原问或结论含历史用语。核对适用版本，按 wording.preferred 表达，保留原技术条件。"
    return result


def score(q, label):
    a, b = normalized(q), normalized(label)
    if not a or not b:
        return 0
    if a == b:
        return 1
    short, long = sorted((a, b), key=len)
    if len(short) >= 3 and short in long:
        if not short.isascii() or re.search(r"(?<![a-z0-9])" + re.escape(short) + r"(?![a-z0-9])", long):
            return .93 if len(short) >= 5 else .79
    if len(short) < 4:
        return 0
    left, right = ({s[i:i+2] for i in range(len(s)-1)} for s in (a, b))
    overlap = len(left & right)
    if overlap < 2:
        return 0
    coverage = overlap / min(len(left), len(right))
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return min(.92, max(ratio, .7*coverage + .3*ratio))


def match(rows, query):
    result = []
    for row in rows:
        if not query:
            result.append(dict(row, match="all"))
            continue
        value, label = max((score(query, text), text) for text in labels(row))
        if value >= .45:
            result.append(dict(row, matched=label, score=round(value, 3),
                               match="exact" if value == 1 else "candidate"))
    return sorted(result, key=lambda r: (-r.get("score", 0), r["id"]))


def guard_distinct(question, rows, notes):
    # A different way of asking the same question may share few words. Compare
    # the canonical form AND all supplied paraphrases, not only the primary title.
    candidates = {}
    for form in labels(question):
        for hit in match(rows, form):
            if hit["score"] >= .78:
                candidates[hit["id"]] = hit
    distinct(notes, candidates.values())


def histories(con, key=None):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='conclusion_events'").fetchone():
        return {}
    sql = "SELECT direction,qid,rev,payload,digest FROM conclusion_events"
    args = ()
    if key is not None:
        sql += " WHERE direction=?"
        args = (key,)
    grouped, parents = {}, {}
    for k, qid, rev, raw, digest in con.execute(sql + " ORDER BY direction,qid,rev", args):
        log = grouped.setdefault(k, {}).setdefault(qid, [])
        err = f"结论历史不连续或校验失败 {k}/{qid}"
        require(sha(raw.encode()) == digest and rev == len(log)+1, err)
        record = json.loads(raw)
        require(record["key"] == k and record["id"] == qid and record["revision"] == rev
                and record["parent"] == parents.get((k,qid), "") and record["state"] in ACTIONS, err)
        record["action"] = ACTIONS[record["state"]]
        parents[k, qid] = digest
        log.append(record)
    return grouped


def read(root, key=None):
    import patent_portfolio as portfolio
    if key is not None:
        lib.folder(root, key)
    if not lib.safe_child(root, portfolio.DB).is_file():
        return {}
    with closing(portfolio.connect(root)) as con:
        con.execute("BEGIN")
        return histories(con, key)


def current(logs):
    return [_with_wording(log[-1]) for log in logs.values()]


def summaries(root):
    return {key: [{name: r[name] for name in SHORT if name in r} for r in current(logs)]
            for key, logs in read(root).items()}


def lookup(root, key, query=""):
    logs = read(root, key).get(key, {})
    rows = current(logs)
    hits = match(rows, query)
    if query:
        # Wording may be shared by distinct questions. Use it for discovery only.
        seen = {hit["id"] for hit in hits}
        for row in rows:
            if row["id"] in seen or "wording" not in row:
                continue
            # A former expression can still find a question after several revisions.
            # Only show the latest instruction, not the superseded one.
            for entry in reversed(logs[row["id"]]):
                if "wording" not in entry:
                    continue
                policy = entry["wording"]
                terms = wording_conflicts(query, policy)
                if terms or _term(query) == _term(policy["preferred"]):
                    hits.append(dict(row, matched=terms[0] if terms else policy["preferred"], match="wording"))
                    break
    return dict(key=key, count=len(rows), matches=hits,
                check_scope=bool(query and hits), no_match_is_not_proof=bool(query and not hits))


def distinct(notes, hits):
    """Keep separate issues with similar vocabulary only after explaining the difference."""
    require(isinstance(notes, dict), "distinct 应按问题编号说明区别")
    for hit in hits:
        qid = hit["id"]
        require(hit["match"] != "exact", f"已有同一问法 {qid}。沿用其编号，条件不同请在问题中明确限定")
        require(qid in notes, f"可能重复 {qid}（{hit['question']}）。先核对适用范围或用 distinct 说明区别")
        line(notes[qid], "distinct."+qid, 240, 6)


def validate_identity(raw):
    require(isinstance(raw, dict), "结论须为对象")
    qid = raw.get("id", "")
    require(isinstance(qid, str) and (not qid or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", qid)),
            "编号应以字母开头")
    require(type(raw.get("base")) is int and raw["base"] >= 0, "base 须为当前整数版本")
    return qid


def prepare(raw, logs):
    qid = validate_identity(raw)
    if not qid:
        require(raw["base"] == 0, "变更既有结论须给出编号")
        qid = "Q" + sha(normalized(line(raw.get("question"), "question")).encode())[:12]
    log = logs.get(qid, [])
    old = log[-1] if log else None
    op = raw.get("op", "record")
    require(raw["base"] == len(log), f"{qid} 已有 {len(log)} 版，先恢复再核对差异")
    if op == "reopen":
        require(set(raw) == {"op","id","base","kind","source","impact"} and old
                and old["state"] in SETTLED, "只能重开已处理的原问题，须注明触发依据及影响")
        require(raw["kind"] in CAUSES, "重开原因不在许可范围")
        source = line(raw["source"], "source", 500, 5)
        impact = line(raw["impact"], "impact", 500, 8)
        require(not any(normalized(source) == normalized(x["evidence"]) or
                        normalized(source) == normalized(x.get("change",{}).get("source","")) for x in log)
                and normalized(source) != normalized(impact), "旧依据或重复触发，须说明实质变化")
        return dict(**{k:old[k] for k in CORE | {"wording"} if k in old and k != "state"}, id=qid, state="REOPENED",
                    previous_state=old["state"], change=dict(kind=raw["kind"], source=source, impact=impact))
    if op == "wording":
        require(old and set(raw) == {"op", "id", "base", "wording"},
                "表达决定只能绑定已有问题，不得同时改写技术结论")
        policy = validate_wording(raw["wording"])
        require(policy != old.get("wording"), "表达决定没有变化")
        row = {k:old[k] for k in CORE | {"change","previous_state","distinct"} if k in old}
        return dict(row, id=qid, wording=policy)
    if op == "alias":
        require(set(raw) == {"op","id","base","aliases"} and old and isinstance(raw["aliases"], list)
                and raw["aliases"], "追加问法须绑定既有问题")
        row = {k:old[k] for k in CORE | {"change","previous_state","distinct"} if k in old}
        row["aliases"] = [*row["aliases"], *raw["aliases"]]
    else:
        require(op == "record" and CORE <= raw.keys() <= CORE | {"id","base","op","distinct","wording"},
                "结论字段不完整，或携带了未支持的字段")
        require(raw["state"] in ACTIONS and raw["state"] != "REOPENED", "状态无效或未走重开流程")
        require(not old or old["state"] not in SETTLED, f"{qid} 仍有效，不得直接改写。新依据先走 reopen")
        require(not old or raw["state"] != "OPEN", "不能回退为未研究")
        row = {k:raw[k] for k in CORE}
        if "wording" in raw:
            require(not old, "已有问题的表达决定请用 wording 事件单独更新")
            row["wording"] = validate_wording(raw["wording"])
        for k, size, low in (("question",240,4),("scope",280,3),("answer",900,6),
                             ("evidence",600,3),("revisit",400,4)):
            row[k] = line(row[k], k, size, low)
        require(isinstance(row["aliases"], list), "aliases 需为列表")
        if old:
            require(row["question"] == old["question"], "同一编号须保留原问题，其他条件请单列新问题")
            row["aliases"] = list(dict.fromkeys([*old["aliases"], *row["aliases"]]))
            require(not all(row[k] == old[k] for k in CORE), "结论没有变化")
        if "distinct" in raw:
            row["distinct"] = raw["distinct"]
    if old and "wording" in old:
        row["wording"] = old["wording"]
    row["id"] = qid
    require(1 <= len(row["aliases"]) <= 40, "至少提供一种等价问法，最多 40 种")
    row["aliases"] = [line(a,"alias",240) for a in row["aliases"]]
    forms = {normalized(x) for x in labels(row)}
    require(len(forms) == len(labels(row)), "别名与原问题或其他别名重复")
    others = [r for r in current(logs) if r["id"] != qid]
    for r in others:
        require(not forms.intersection(map(normalized, labels(r))), "与既有问题或别名重复 "+r["id"])
    if not old:
        notes = row.get("distinct", {})
        guard_distinct(row, others, notes)
        require(all(k in logs and line(v,"distinct",240,6) for k,v in notes.items()), "辨析的编号无效")
    elif "distinct" in raw:
        raise ValueError("distinct 仅用于初次区分相近问题")
    return row


def append_batch(con, key, rows):
    """Called under the same write lock as an optional portfolio advance."""
    require(con.in_transaction, "保存结论须先取得事务锁")
    require(isinstance(rows, list) and rows, "请提交非空结论列表")
    con.execute(TABLE)
    logs = histories(con, key).get(key, {})
    saved = []
    for raw in rows:
        new = prepare(raw, logs)
        log = logs.setdefault(new["id"], [])
        if log:
            prev = {k:v for k,v in log[-1].items() if k != "action"}
            parent = sha(packed(prev).encode())
        else:
            parent = ""
        record = dict(new, key=key, parent=parent, revision=len(log)+1,
                      date=dt.date.today().isoformat(), op=raw.get("op","record"))
        payload = packed(record)
        con.execute("INSERT INTO conclusion_events VALUES(?,?,?,?,?)",
                    (key, new["id"], record["revision"], payload, sha(payload.encode())))
        log.append(dict(record, action=ACTIONS[new["state"]]))
        saved.append({name:record[name] for name in ("id","revision","state","op")})
    return saved


def screen(rows, questions):
    """Only screen proposed assistant follow-ups, never refuse a user question."""
    require(isinstance(questions,list), "questions 应为拟向发明人提出的技术问题列表")
    results = []
    for item in questions:
        if isinstance(item, str):
            item = {"question":item}
        require(isinstance(item,dict) and item.keys() <= {"question","distinct","against"}, "核对问题的字段无效")
        q = line(item.get("question"), "question", 500)
        hits = match(rows,q)
        # A reviewer may identify semantic equivalents that do not share words.
        against = item.get("against", [])
        known = {r["id"]:r for r in rows}
        require(isinstance(against,list) and all(i in known for i in against), "需核对的结论不属于本方向")
        for qid in against:
            if not any(r["id"]==qid for r in hits):
                hits.append(dict(known[qid], match="semantic"))
        notes = item.get("distinct",{})
        require(isinstance(notes,dict) and all(k in {r["id"] for r in hits} and
                line(v,"distinct",240,6) for k,v in notes.items()), "须按匹配编号说明不同前提")
        blocked = [r["id"] for r in hits if r["state"] in SETTLED and
                   (r["match"] == "exact" or r["id"] not in notes)]
        results.append(dict(question=q, blocked_by=blocked, matches=hits))
    return results


def finish(root, key, data, *, preview=False):
    """Validate the whole turn, including any newly captured results, before committing."""
    import patent_portfolio as portfolio
    directory = lib.folder(root, key)
    if isinstance(data,list):
        data = {"conclusions":data}
    require(isinstance(data,dict) and data.keys() <= {"questions","conclusions"}, "提交字段无效")
    rows, questions = data.get("conclusions", []), data.get("questions", [])
    require(isinstance(rows,list) and (rows or questions), "空提交不写入")
    if not rows:
        checks = screen(current(read(root, key).get(key, {})), questions)
        return dict(key=key, clear=not any(c["blocked_by"] for c in checks), checks=checks, saved=[])
    require(preview or lib.safe_child(directory, lib.DB).is_file(), "先建立本方向资料库")
    if preview:
        # A dry run never opens the on-disk database for writing, including on first use.
        con = sqlite3.connect(":memory:")
    else:
        con = portfolio.connect(root, True)
    with closing(con), con:
        if preview and lib.safe_child(root, portfolio.DB).is_file():
            with closing(portfolio.connect(root)) as src:
                src.backup(con)
        con.execute("BEGIN IMMEDIATE")
        portfolio.ensure_tables(con)
        pending = append_batch(con,key,rows)
        logs = histories(con,key).get(key,{})
        checks = screen(current(logs),questions)
        if any(c["blocked_by"] for c in checks):
            con.rollback()
            return dict(key=key,clear=False,checks=checks,saved=[])
        if preview:
            return dict(key=key,clear=True,checks=checks,saved=[],preview=pending)
        # Any exception before leaving the context rolls the whole batch back.
        return dict(key=key,clear=True,checks=checks,saved=pending)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "JSON 出现重复字段")
    return result


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=lib.ROOT)
    sub = parser.add_subparsers(dest="action",required=True)
    for name in ("recall","history","check","finish"):
        cmd = sub.add_parser(name)
        cmd.add_argument("key")
        if name=="recall":
            cmd.add_argument("query",nargs="?",default="")
        elif name=="history":
            cmd.add_argument("id")
        else:
            cmd.add_argument("input",nargs="?",default="-",help="UTF-8 JSON 文件或标准输入")
    a = parser.parse_args()
    root = a.root.resolve()
    if a.action=="recall":
        return lookup(root,a.key,a.query)
    if a.action=="history":
        records = read(root,a.key).get(a.key,{}).get(a.id)
        require(records, "本方向没有该编号")
        return dict(key=a.key,id=a.id,history=records)
    raw = sys.stdin.read() if a.input=="-" else Path(a.input).read_text("utf-8-sig")
    return finish(root,a.key,json.loads(raw.lstrip("\ufeff"),object_pairs_hook=unique),
                  preview=a.action=="check")


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        assert not lookup(root,"a")["matches"] and not list(root.iterdir())
        lib.save(lib.folder(root,"a"), [], "样机")
        row = dict(id="Q1",base=0,question="滑台必须配双导轨吗",aliases=["两条导轨都必需吗"],
                   scope="低载样机",state="EVIDENCE_LIMITED",answer="样机记录没有单导轨对照",
                   evidence="样机表2",revisit="相同载荷下补充实际对照")
        assert finish(root,"a",[row],preview=True)["saved"] == []
        assert not lookup(root,"a")["count"]
        assert finish(root,"a",[row])["saved"][0]["revision"] == 1
        assert not lookup(root,"b")["matches"]
        assert not finish(root,"a",dict(questions=["两条导轨都必需吗？"]))["clear"]
        for bad in [dict(row,base=1),dict(row,id="Q2"),dict(op="reopen",id="Q1",base=1)]:
            try:
                finish(root,"a",[bad])
            except ValueError:
                pass
            else:
                raise AssertionError("未拦截重复或无依据改写")
        trigger = dict(op="reopen",id="Q1",base=1,kind="new_data",source="新样机对照表3",
                       impact="新增同载荷单导轨和双导轨对照")
        finish(root,"a",[trigger,dict(row,base=2,state="RESOLVED",answer="限定载荷下单导轨可用",
                                      evidence="样机对照表3")])
        assert len(read(root,"a")["a"]["Q1"]) == 3
        wording = dict(version="V2", preferred="写明导轨数量及载荷", retired=["单导轨","轨路件"],
                       source="样机第二版用语确认")
        finish(root,"a",[dict(op="wording",id="Q1",base=3,wording=wording)])
        hit = lookup(root,"a","轨路件")["matches"][0]
        assert hit["wording_conflicts"] == ["单导轨"] and hit["wording"] == wording
        assert hit["answer"] == "限定载荷下单导轨可用" and hit["action"] == "reuse"
        assert not lookup(root,"b","轨路件")["matches"]
    return {"self_test":"ok"}


if __name__ == "__main__":
    try:
        output = main()
        print(json.dumps(output,ensure_ascii=False,indent=2))
        if output.get("clear") is False:
            sys.exit(1)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
        sys.exit(f"技术结论操作未完成。{exc}")
