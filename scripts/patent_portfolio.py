"""按现有资料库方向键管理并行专利任务。只读命令不建文件、不刷新进度。"""
from __future__ import annotations

import argparse
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patent_library as lib
from patent_library import require, packed, sha
from portfolio_view import render

DB = "专利进度.sqlite3"
BOARD = "专利总看板.html"
OPEN = ("active", "blocked")
ACTIONS = {"track": "登记", "advance": "实质推进", "review": "核对资料", "block": "受阻",
           "unblock": "解除阻碍", "pause": "暂缓", "resume": "恢复", "merge": "合并",
           "drop": "放弃", "finish": "完成", "plan": "调整下一步", "decide": "记录决定"}
EXPLICIT = {"pause": "paused", "drop": "dropped", "merge": "merged", "finish": "done", "resume": "active"}
COMMON = {"key", "base", "event", "detail", "evidence"}
EXTRA = {"track": {"group", "title", "goal", "core", "stage", "next", "needs", "done"},
         "advance": {"next", "stage", "needs", "seen"}, "review": {"seen"},
         "plan": {"next", "needs"}, "block": {"blocker", "needs", "next"},
         "unblock": {"next", "needs"}, "decide": {"user_ref", "goal", "core", "next", "stage", "needs"},
         **{k: {"user_ref"} for k in EXPLICIT}}
EXTRA["merge"].add("target")
EXTRA["advance"].update(("pending_step", "standby", "conclusions"))
EXTRA["plan"].update(("pending_step", "standby"))
EXTRA["decide"].add("pending_step")


def today():
    return dt.date.today().isoformat()


def connect(root, write=False):
    path = lib.safe_child(root, DB)
    con = sqlite3.connect(path.as_uri() + ("?mode=rwc" if write else "?mode=ro"),
                          uri=True, timeout=45)
    con.execute("PRAGMA trusted_schema=OFF")
    return con


def ensure_tables(con):
    con.execute("CREATE TABLE IF NOT EXISTS events(key TEXT,rev INTEGER,payload TEXT,"
                "digest TEXT, PRIMARY KEY(key,rev))")
    con.execute("CREATE TABLE IF NOT EXISTS notices(token TEXT PRIMARY KEY,key TEXT,day TEXT)")


def catalogue(root):
    """核对批次摘要，不读取正文。坏库保留提示，不遮住同组其他任务。"""
    books = {}
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not (child/lib.DB).is_file():
                continue
            try:
                d = lib.folder(root, child.name)
                with closing(lib.connect(d)) as conn:
                    conn.execute("BEGIN")
                    title, sources, runs = lib.load(d, conn)
                    stamps = [r[0] for r in conn.execute("SELECT digest FROM runs ORDER BY rowid")]
                    books[d.name] = dict(lib.summary(d, title, sources, runs),
                                         stamp=sha(packed(stamps).encode()))
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
                books[child.name] = dict(key=child.name, title=child.name, error=str(exc))
    return books


def snapshots(con):
    result = {}
    for key, rev, payload, digest in con.execute(
            "SELECT key,rev,payload,digest FROM events ORDER BY rowid"):
        prior = result.get(key, {})
        require(rev == prior.get("revision", 0) + 1 and sha(payload.encode()) == digest,
                "进度记录不连续或校验失败 " + key)
        entry = json.loads(payload)
        item, note = entry["item"], entry["note"]
        require(item["key"] == key and item["revision"] == rev and
                entry["parent"] == prior.get("_digest", ""), "进度记录版本不符 " + key)
        history = prior.get("history", [])
        history.append(note)
        result[key] = dict(item, history=history, _digest=digest)
    return result


def observed(books, members):
    return {key: books[key]["stamp"] for key in members if key in books and "stamp" in books[key]}


def report(records, books, day):
    rows = []
    for k, raw in records.items():
        r = {name: value for name, value in raw.items() if not name.startswith("_")}
        members = sorted(key for key, rec in records.items() if rec["group"] == r["group"])
        r["related"] = [key for key in members if key != k]
        r["observed"] = observed(books, members)
        r["index"] = k + "/" + lib.INDEX if k in r["observed"] else ""
        r.setdefault("pending_step", "")
        r.setdefault("standby", "")
        r["wake"] = bool(r["standby"] and k in r["observed"]
                         and raw.get("_watch") != r["observed"][k])
        r["unreviewed"] = {m:stamp for m,stamp in r["observed"].items()
                           if raw["_seen"].get(m) != stamp}
        changes = []
        for other in members:
            if other not in r["observed"]:
                changes.append(other + " 资料库缺失或校验异常，需复核")
            elif raw["_seen"].get(other) != r["observed"][other]:
                changes.append(other + " " + ("资料有变化" if other in raw["_seen"] else "新关联方向")
                               + "，待核对对本方向的影响")
        since = r["last_progress"] or r["opened"]
        days = (dt.date.fromisoformat(day) - dt.date.fromisoformat(since)).days
        if days < 0:
            changes.append("记录晚于当前日期，请核对本机时间")
        age = max(days, 0)
        alert = "none"
        if r["state"] in OPEN:
            alert = "overdue" if age >= 7 else "watch" if age >= 3 else "none"
        rows.append(dict(r, age=age, alert=alert, changes=changes))
    rows.sort(key=lambda x: (x["state"] not in OPEN, x["alert"] == "none", -x["age"],
                             not x["changes"], x["state"] == "blocked"))
    untracked = [dict(key=k, title=b["title"]) for k, b in books.items() if k not in records]
    return dict(as_of=day, items=rows, untracked=untracked,
                errors={k:b["error"] for k,b in books.items() if "error" in b})


def status(root, books=None):
    records = {}
    has_db = lib.safe_child(root, DB).is_file()
    if has_db:
        with closing(connect(root)) as con:
            records = snapshots(con)
    data = report(records, catalogue(root) if books is None else books, today())
    # 技术结论只附在读出的视图上，不写入发明人决定、进度快照或资料批次。
    if has_db:
        import patent_conclusions as conclusions
        try:
            by_key = conclusions.summaries(root)
            for row in data["items"] + data["untracked"]:
                if by_key.get(row["key"]):
                    row["conclusions"] = by_key[row["key"]]
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError) as exc:
            data["conclusions_error"] = f"未能恢复技术结论，不能据此判为新问题。{exc}"
    return data


def memory_fields(row):
    return {k:row[k] for k in ("conclusions","conclusions_error") if k in row}


def brief(data):
    items = data["items"]
    active = [r for r in items if r["state"] in OPEN]
    return dict(as_of=data["as_of"], open=len(active),
                blocked=[r["key"] for r in active if r["state"] == "blocked"],
                watch=[r["key"] for r in active if r["alert"] == "watch"],
                overdue=[r["key"] for r in active if r["alert"] == "overdue"],
                work=[{k:r[k] for k in ("key", "group", "title", "state", "stage", "revision",
                                        "last_progress", "age", "alert", "changes", "blocker",
                                        "next", "needs", "pending_step", "standby", "wake")}
                      | memory_fields(r) for r in active],
                inactive=[dict(key=r["key"], state=r["state"]) for r in items if r["state"] not in OPEN],
                untracked=[r["key"] for r in data["untracked"]], errors=data["errors"], **memory_fields(data))


def action_key(value):
    return "".join(c for c in lib.norm(value) if c.isalnum())


def dispatch(r, day):
    """所有入口共享相同边界。旧版待确认项默认仍然等待。"""
    if r["state"] not in OPEN:
        return "skipped", "已暂缓或归档"
    if not r["index"]:
        return "waiting", "资料库不可用"
    if (r["last_progress"] or r["opened"]) > day:
        return "waiting", "日期异常，需核对"
    if r["state"] == "blocked":
        return "waiting", r["blocker"] or "待解除阻碍"
    held = r.get("pending_step", "")
    if r["needs"] and (not held or action_key(held) == action_key(r["next"])):
        return "waiting", r["needs"]
    if r.get("standby") and not r.get("wake"):
        return "standby", r["standby"]
    return "ready", ""


def plan(data, group=None):
    live = [r for r in data["items"] if r["state"] in OPEN and (not group or r["group"] == group)]
    def task(r):
        flow, why = dispatch(r, data["as_of"])
        return dict(key=r["key"], base=r["revision"], flow=flow, reason=why, **memory_fields(r), **{k:r[k] for k in
                    ("group","title","goal","core","stage","done","evidence","decision","next","needs",
                     "blocker","alert","changes","observed","related","pending_step","standby","wake")})
    jobs, waiting = [], []
    for r in live:
        job = task(r)
        (jobs if job["flow"] == "ready" else waiting).append(job)
    pairs = [[a["key"], b["key"]] for i,a in enumerate(live) for b in live[i+1:] if a["group"] == b["group"]]
    return dict(as_of=data["as_of"], ready=jobs, waiting=waiting, compare=pairs,
                priority=jobs[0]["key"] if jobs else "", errors=data["errors"], **memory_fields(data))


def validate(raw):
    require(isinstance(raw, dict), "每条记录需为 JSON 对象")
    op = raw.get("event", "")
    require(op in ACTIONS, "不支持的进度操作")
    require(COMMON <= set(raw) <= COMMON | EXTRA[op], "缺字段或存在不允许的字段 " + op)
    require(type(raw["base"]) is int and raw["base"] >= 0, "须提供整数版本 base")
    data = dict(raw)
    if "conclusions" in data:
        require(isinstance(data["conclusions"], list) and data["conclusions"], "技术结论须为非空数组")
    for k in data.keys() - {"base", "seen", "conclusions"}:
        v = data[k]
        require(isinstance(v, str) and len(v) <= 3000 and "\x00" not in v, "字段无效 " + k)
        data[k] = v.strip()
        require(data[k] or k in ("needs","done"), "缺少有效内容 " + k)
    required = {"track": {"group","goal","core","stage","next"}, "advance": {"next"},
                "plan": {"next"}, "block": {"blocker"}, "review": {"seen"}}
    require(required.get(op,set()) <= data.keys(), "操作缺必要字段 " + op)
    if op in EXPLICIT or op == "decide":
        require(data.get("user_ref"), "请提供发明人明确决定的依据")
    if "seen" in data:
        require(isinstance(data["seen"], dict) and data["seen"], "需要实际复核过的资料批次标识")
    return data


def change(data, records, groups, books, day):
    k, op = data["key"], data["event"]
    old = records.get(k, {})
    require(old.get("revision", 0) == data["base"], f"{k} 版本已变化，请重新读取并核对差异")
    require((op == "track") == (not old), "方向尚未登记或已存在 " + k)
    group = groups[k]
    members = [key for key, g in groups.items() if g == group]
    stamps = observed(books, members)
    detail, evidence = data["detail"], data["evidence"]
    if op == "track":
        require(k in stamps, "请先核对并建立对应资料库 " + k)
        r = dict(key=k, title=data.get("title", books[k]["title"]), group=group, opened=day,
                 last_progress="", state="active", needs="", blocker="", decision="", done="",
                 target="", evidence=evidence, _seen=stamps)
    else:
        r = {n:v for n,v in old.items() if n not in ("history","_digest")}
        if op == "resume":
            require(r["state"] not in OPEN, "方向仍在推进中")
        elif r["state"] not in OPEN:
            require(r["state"] == "paused" and op in ("drop", "merge", "finish"), "须先明确恢复方向")
    if "seen" in data:
        seen = data["seen"]
        require(all(key in stamps and stamps[key] == token for key, token in seen.items()),
                "资料批次已变化或不属于本组，需重新核对")
        r["_seen"] = dict(r["_seen"], **seen)
    if op == "advance":
        require(k in stamps, "本方向资料库异常，先核实")
        require(not any(n["event"] == ACTIONS[op] and lib.norm(n["detail"]) == lib.norm(detail)
                        and lib.norm(n["evidence"]) == lib.norm(evidence) for n in old["history"]),
                "已有相同进展及依据，不能刷新推进日期")
        r.update(last_progress=day, done=detail, evidence=evidence)
    elif op == "block":
        r.update(state="blocked", blocker=data["blocker"])
    elif op == "unblock":
        require(r["state"] == "blocked", "本方向没有待解除的阻碍")
        r.update(state="active", blocker="", needs="")
    elif op in EXPLICIT:
        if op == "merge":
            dest = data.get("target")
            require(dest != k and dest in records and records[dest]["state"] in OPEN, "合并目标须为其他活动方向")
            r["target"] = dest
        if op == "resume":
            if r["blocker"]:
                r["state"] = "blocked"
            else:
                r["state"] = "active"
            r["target"] = ""
        else:
            r["state"] = EXPLICIT[op]
    if op == "decide" or op in EXPLICIT:
        r["decision"] = detail + "（" + data["user_ref"] + "）"
    for name in ("goal","core","stage","next","needs","done"):
        if name in data:
            r[name] = data[name]
    if op in ("advance","plan","block","unblock","decide"):
        r.pop("standby", None)
        r.pop("_watch", None)
    if "standby" in data:
        r["standby"] = data["standby"]
        require(k in stamps, "本方向资料库不可用，无法登记等待新来源")
        r["_watch"] = stamps[k]
    if op == "review" and r.get("standby") and k in data["seen"]:
        r["_watch"] = stamps[k]
    if "needs" in data or op in ("block", "unblock"):
        r.pop("pending_step", None)
    if "pending_step" in data:
        require(r.get("needs"), "暂停的步骤须关联一项明确的待确认问题")
        require(not old.get("needs") or op == "decide" or old.get("pending_step") == data["pending_step"],
                "不得把已有待确认事项自行改为部分等待")
        r["pending_step"] = data["pending_step"]
    r["revision"] = data["base"] + 1
    note = dict(date=day, event=ACTIONS[op], detail=detail, evidence=evidence)
    if op == "advance":
        note.update(task=old["next"], source_stamp=stamps[k])
    if "user_ref" in data:
        note["evidence"] += " · " + data["user_ref"]
    if op == "merge":
        note["detail"] += " → " + r["target"]
    return r, note


def publish(root, con):
    data = report(snapshots(con), catalogue(root), today())
    target = lib.safe_child(root, BOARD)
    view = render(data).encode("utf8")
    if not target.exists() or target.read_bytes() != view:
        lib.atomic(target, view)
    return str(target)


def refresh(root):
    """把可重建的页面与进度提交分开。读取最新快照时持有写锁，避免并行写回旧版。"""
    require(lib.safe_child(root, DB).is_file(), "尚无方向进度")
    with closing(connect(root, True)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        return publish(root, con)


def apply(root, batch, *, prepare=None, expected_stamps=None):
    updates = [validate(d) for d in (batch if isinstance(batch, list) else [batch])]
    require(updates and root.is_dir(), "请提供非空进度记录并先建方向库")
    for d in updates:
        lib.folder(root, d["key"])
    require(len({d["key"] for d in updates}) == len(updates), "同一批每个方向只能更新一次")
    day = today()
    with closing(connect(root, True)) as con, con:
        ensure_tables(con)
        con.execute("BEGIN IMMEDIATE")
        records = snapshots(con)
        books = catalogue(root)
        if expected_stamps is not None:
            require(observed(books, expected_stamps) == expected_stamps,
                    "当前资料在提交期间已变化，请核对变化后重新处理")
        groups = {k:r["group"] for k,r in records.items()}
        groups.update({d["key"]:d["group"] for d in updates if d["event"] == "track"})
        changed = {}
        saved = {}
        for d in updates:
            k = d["key"]
            require(k in groups, "未跟踪的方向 " + k)
            item, note = change(d, records, groups, books, day)
            payload = packed(dict(parent=records.get(k,{}).get("_digest",""), item=item, note=note))
            con.execute("INSERT INTO events VALUES(?,?,?,?)",
                        (k, item["revision"], payload, sha(payload.encode())))
            if "conclusions" in d:
                import patent_conclusions as conclusions
                saved[k] = conclusions.append_batch(con, k, d["conclusions"])
            # 在本批次写入后检查新增提问。已有待决事项照旧，不自动撤回或覆盖。
            if d.get("needs") and d["needs"] != records.get(k, {}).get("needs"):
                import patent_conclusions as conclusions
                rows = conclusions.current(conclusions.histories(con,k).get(k,{}))
                for hit in conclusions.match(rows,d["needs"]):
                    if hit["match"] == "exact" and hit["state"] in conclusions.SETTLED:
                        raise ValueError(f"{k}/{hit['id']} 已有结论，不能再次列为待决问题。"
                                         "请沿用原结论，有新依据时按条件重开。")
            records[k] = item
            changed[k] = item["revision"]
        for d in updates:
            if d["event"] == "merge":
                require(records[d["target"]]["state"] in OPEN, "本次合并目标也将退出活动列表，请先核对")
        if prepare is not None:
            prepare(day)  # 版本核对完成后，在同一写锁内保存证据，失败则回滚进度。
        con.commit()
    result = dict(committed=changed)
    if saved:
        result["conclusions"] = saved
    try:
        result["board"] = refresh(root)
    except (ValueError, OSError, sqlite3.Error) as exc:
        result["warning"] = f"进度已保存，页面刷新失败。请修复后运行 render，不要重复提交。{exc}"
    return result


def reminders(data):
    """只读。调度器可按 token 去重，缺席后仍能补上最近一周的提醒。"""
    return [dict(key=r["key"], title=r["title"], age=r["age"], last_progress=r["last_progress"],
                 opened=r["opened"], next=r["next"], blocker=r["blocker"], needs=r["needs"],
                 token=f"{r['key']}/{r['last_progress'] or r['opened']}/{r['age']//7}")
            for r in data["items"] if r["alert"] == "overdue"]


def pending(con, day):
    data = report(snapshots(con), {}, day)
    cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=7)).isoformat()
    recent = {k for k, in con.execute("SELECT DISTINCT key FROM notices WHERE day>?", (cutoff,))}
    return [row for row in reminders(data) if row["key"] not in recent]


def notice(root, tokens=None):
    """提醒回执与工作进度分开。二次检查状态，拒绝过期或重复的提醒。"""
    day = today()
    if not lib.safe_child(root, DB).is_file():
        require(not tokens, "没有待确认的提醒")
        return dict(as_of=day, due=[], tracked=False)
    with closing(connect(root, bool(tokens))) as con, con:
        con.execute("BEGIN IMMEDIATE" if tokens else "BEGIN")
        due = pending(con, day)
        if not tokens:
            return dict(as_of=day, due=due, tracked=True)
        names = {r["token"]:r["key"] for r in due}
        require(len(tokens) == len(set(tokens)) and set(tokens) <= names.keys(),
                "提醒已处理或不再适用，请刷新")
        con.executemany("INSERT INTO notices VALUES(?,?,?)", [(t, names[t], day) for t in tokens])
        return dict(acknowledged=tokens)


def self_test():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        assert not status(root)["items"] and not list(root.iterdir())
        for k in ("a", "b", "c"):
            lib.save(lib.folder(root, k), [], k)
        with patch(__name__+".today", return_value="2026-01-01"):
            apply(root, [dict(event="track", key=k, base=0, group="g", stage="探索", goal="目标",
                              core="候选机制", next="逐项核对", detail="登记", evidence="原稿")
                         for k in ("a","b","c")])
        with patch(__name__+".today", return_value="2026-01-03"):
            apply(root, dict(key="b",event="advance",base=1,next="继续核实",detail="核过权一",evidence="表1"))
            apply(root, dict(key="c",event="block",base=1,blocker="缺信号",detail="暂缺",evidence="记录1"))
            assert all(r["alert"] == "none" for r in status(root)["items"])
        with patch(__name__+".today", return_value="2026-01-04"):
            assert set(brief(status(root))["watch"]) == {"a","c"}
        with patch(__name__+".today", return_value="2026-01-07"):
            assert not reminders(status(root))
        with patch(__name__+".today", return_value="2026-01-08"):
            view = status(root)
            assert {r["key"] for r in reminders(view)} == {"a","c"}
            assert len(plan(view)["ready"]) == 2 and len(plan(view)["compare"]) == 3
            assert (root/BOARD).is_file() and plan(view)["waiting"][0]["key"] == "c"
            assert status(root) == view
            tokens = [x["token"] for x in notice(root)["due"]]
            assert len(tokens) == 2
            notice(root, tokens)
            assert not notice(root)["due"] and status(root) == view
        with patch(__name__+".today", return_value="2026-01-14"):
            assert [x["key"] for x in notice(root)["due"]] == ["b"]
        with patch(__name__+".today", return_value="2026-01-15"):
            assert len(notice(root)["due"]) == 3
    print("进度恢复、分组、独立阻塞、3 天标记、7 天提醒通过")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=lib.ROOT)
    sub = p.add_subparsers(required=True, dest="cmd")
    for op in ("status","brief","remind","render"):
        sub.add_parser(op)
    sub.add_parser("ack").add_argument("tokens", nargs="+")
    sub.add_parser("plan").add_argument("--group")
    sub.add_parser("history").add_argument("key")
    sub.add_parser("apply").add_argument("input", nargs="?", default="-", help="JSON 文件或标准输入")
    a = p.parse_args()
    root = a.root.resolve()
    if a.cmd == "apply":
        raw = sys.stdin.read().lstrip("\ufeff") if a.input == "-" else Path(a.input).read_text("utf-8-sig")
        return apply(root, json.loads(raw))
    if a.cmd == "render":
        return dict(board=refresh(root))
    if a.cmd in ("remind","ack"):
        return notice(root, getattr(a, "tokens", None))
    data = status(root)
    if a.cmd == "history":
        for item in data["items"]:
            if item["key"] == a.key:
                return dict(item, **memory_fields(data))
        raise ValueError("方向未登记 " + a.key)
    if a.cmd == "plan":
        return plan(data, a.group)
    return brief(data) if a.cmd == "brief" else data


if __name__ == "__main__":
    try:
        output = main()
        if output is not None:
            print(json.dumps(output, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        sys.exit(f"专利进度操作未完成。{exc}")
