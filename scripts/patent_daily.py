"""在用户指定的专利范围内派发工作、登记可回查的成果，生成每日和周末摘要。"""
from __future__ import annotations

import argparse
from contextlib import closing
import datetime as dt
import json
import re
from pathlib import Path
import sys
import tempfile
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patent_library as lib
import patent_portfolio as portfolio
from patent_library import require


def scope(root, keys):
    require(keys and len(keys) == len(set(keys)), "请明确选择方向，不能使用重复键")
    for key in keys:
        lib.folder(root, key)
    require(lib.safe_child(root, portfolio.DB).is_file(), "未找到本机进度库，不能推定工作已完成")
    data = portfolio.status(root)
    data["items"] = [r for r in data["items"] if r["key"] in keys]
    for r in data["items"]:
        for name in ("observed","unreviewed"):
            r[name] = {k:v for k,v in r[name].items() if k in keys}
        r["changes"] = [s for s in r["changes"] if s.split(" ",1)[0] in keys or " " not in s]
    found = {r["key"] for r in data["items"]}
    data["errors"] = {k:v for k,v in data["errors"].items() if k in keys}
    for k in set(keys) - found:
        data["errors"][k] = "指定方向未登记，请核对路径和方向键"
    return data


def start(data):
    day = data["as_of"]
    result = dict(as_of=day, ready=[], waiting=[], standby=[], skipped=[], reviews=[],
                  compare=portfolio.plan(data)["compare"], errors=data["errors"], **portfolio.memory_fields(data))
    for r in data["items"]:
        flow, why = portfolio.dispatch(r,day)
        job = dict(key=r["key"], title=r["title"], base=r["revision"], day=day,
                   state=r["state"], next=r["next"], alert=r["alert"], age=r["age"],
                   **portfolio.memory_fields(r))
        if flow in ("ready","standby") and r["unreviewed"]:
            result["reviews"].append(dict(job, unreviewed=r["unreviewed"]))
        if flow == "ready":
            result[flow].append(dict(job, **{k:r[k] for k in
                ("goal","core","stage","done","decision","evidence","changes","observed",
                 "needs","pending_step","wake")}))
        else:
            result[flow].append(dict(job, reason=why, blocker=r["blocker"], needs=r["needs"],
                                     pending_step=r["pending_step"]))
    return result


def check(data):
    jobs = start(data)
    return dict(as_of=jobs["as_of"], clear=not (jobs["ready"] or jobs["reviews"] or jobs["errors"]),
                remaining=[dict(key=j["key"], base=j["base"], next=j["next"]) for j in jobs["ready"]],
                reviews=jobs["reviews"], errors=jobs["errors"])


def brief(data):
    date = dt.date.fromisoformat(data["as_of"])
    monday = (date - dt.timedelta(days=date.weekday())).isoformat()
    out = dict(as_of=data["as_of"], items=[], decisions=[], watch=[], diagnose=[],
               weekly=date.weekday()==4, week_start=monday, errors=data["errors"])
    for r in data["items"]:
        active = r["state"] in portfolio.OPEN
        week = [dict(date=n["date"], result=n["detail"], evidence=n["evidence"])
                for n in r["history"] if n["event"]==portfolio.ACTIONS["advance"]
                and monday <= n["date"] <= data["as_of"]]
        if not active and not (out["weekly"] and week):
            continue
        row = {k:r[k] for k in ("key","title","age","opened","last_progress","state","stage","alert")}
        row["today"] = [w for w in week if w["date"] == data["as_of"]]
        if out["weekly"]:
            row["week"] = week
        out["items"].append(row)
        if not active:
            continue
        flow, why = portfolio.dispatch(r,data["as_of"])
        row.update(next=r["next"], blocker=r["blocker"], changes=r["changes"],
                   flow=flow, reason=why, pending_step=r["pending_step"])
        if r["needs"]:
            out["decisions"].append(dict(key=r["key"], question=r["needs"]))
        if r["alert"] != "none":
            out["diagnose" if r["alert"]=="overdue" else "watch"].append(r["key"])
    return out


def line(value):
    require(isinstance(value,str) and 0 < len(value.strip()) <= 3000 and "\x00" not in value,
            "缺少有效文字或内容过长")
    return value.strip()


def references(d, refs):
    require(isinstance(refs, list) and refs, "每项成果须有本方向可核实的参考材料及位置")
    with closing(lib.connect(d)) as con:
        _, sources, _ = lib.load(d, con)
    citations = []
    for ref in refs:
        require(isinstance(ref,dict) and set(ref)=={"source","where"}, "资料需含 source 和 where")
        name, location = line(ref["source"]), line(ref["where"])
        hit = [s for s in sources if name in (s["publication_id"],s["title"])]
        require(len(hit)==1, "请核对本方向的题名、版本或公开号 " + name)
        source = hit[0]
        require(source["files"] and all(lib.intact(d,f) for f in source["files"]),
                "来源缺本地原文或文件已变化 " + name)
        citations.append(f"- {source['title']}，{location}\n  " + "、".join(source["files"]))
    return "\n".join(citations)


def verify_seen(row, seen):
    require(isinstance(seen,dict) and seen and
            all(row["unreviewed"].get(k)==s and isinstance(s,str) for k,s in seen.items()),
            "只能核对选定方向内当前待复核的资料批次")


def read_job(root, keys, record):
    key = record["key"]
    require(key in keys, "未获本方向推进权限")
    data = scope(root,keys)
    day = data["as_of"]
    require(record.get("day",day)==day, "任务已跨日，请重新核对")
    r = next((i for i in data["items"] if i["key"]==key),None)
    require(r, "方向未登记")
    require(type(record["base"]) is int and record["base"]==r["revision"], "版本改变，请重新读取")
    return r,day


def review(root,keys,record):
    required = {"key","base","seen","detail","evidence"}
    require(isinstance(record,dict) and required <= set(record) <= required | {"day"},
            "核对需有批次标识、实际影响和依据")
    row,day = read_job(root,keys,record)
    require(portfolio.dispatch(row,day)[0] in ("ready","standby"), "此方向不可自动核对")
    verify_seen(row,record["seen"])
    return portfolio.apply(root,dict(event="review", **{k:record[k] for k in required}))


def submit(root, keys, record, *, blocked=False):
    require(isinstance(record,dict), "每次仅处理一个方向")
    common = {"key","base","detail","next"}
    mandatory = common | ({"blocker","evidence"} if blocked else {"findings","limits","refs"})
    extra = {"day","needs"} if blocked else {"day","needs","stage","pending_step","standby","seen","conclusions"}
    require(mandatory <= set(record) <= mandatory | extra, "字段缺失或超出委托范围")
    key = record["key"]
    r,day = read_job(root,keys,record)
    flow,why = portfolio.dispatch(r,day)
    require(flow=="ready", why)
    change = {k:record[k] for k in common}
    for field in ("detail","next","needs","stage","blocker","evidence","standby","pending_step"):
        if field in record:
            change[field] = line(record[field])
    require(not r["needs"] or not ({"needs","pending_step"} & set(record)),
            "未决问题只能由用户决定，不能自动替换或清空")
    require("pending_step" not in record or "needs" in record, "请说明依赖哪个决定")
    for name in ("needs","blocker","next","standby","pending_step"):
        if name in change:
            value = portfolio.action_key(change[name])
            require(value and not re.fullmatch(
                r"(?:等待|等候|等|请)?(?:用户|发明人|我|你|您)?(?:是否|回复|确认|说|同意|批准|决定)*"
                r"(?:继续|继续做|继续推进|继续工作|继续执行|继续下一步|下一步|continue|goahead)(?:吗|后继续)?",value),
                "常规接续不需要许可，请写明具体工作或真实依赖")
    if "seen" in record:
        verify_seen(r,record["seen"])
        change["seen"] = record["seen"]
    if blocked:
        return portfolio.apply(root,dict(change,event="block"),
                               expected_stamps={key:r["observed"][key]})
    attempted = {portfolio.action_key(r["next"])}
    attempted.update(portfolio.action_key(n["task"]) for n in r["history"]
                     if n.get("task") and n.get("source_stamp")==r["observed"][key])
    require(portfolio.action_key(change["next"]) not in attempted,
            "同一批资料的下一步指向已处理的工作，需核对成果和停止条件")
    d = lib.folder(root,key)
    cites = references(d,record["refs"])
    findings, limits = line(record["findings"]), line(record["limits"])
    # 同一正文换日期、标题或附件不能再次计为新工作。
    fingerprint = lib.sha(lib.norm(findings).encode("utf8"))
    require(not any(n["event"] == portfolio.ACTIONS["advance"] and
                    (fingerprint in n["evidence"] or lib.norm(n["detail"]) == lib.norm(change["detail"]))
                    for n in r["history"]), "此前已登记该成果")
    path = lib.safe_child(d,"工作记录")
    file = lib.safe_child(path, f"{day}_{fingerprint}.md")
    note = "\n\n".join([f"# {r['title']} · {day}", "内部分析，供核对。技术建议尚待发明人决定。",
                       "## 本轮进展",change["detail"],"## 分析",findings,"## 证据边界",limits,
                       "## 核对位置",cites,"## 下一步",change["next"]])
    if change.get("needs") or r["needs"]:
        note += "\n\n## 待确认\n\n"+change.get("needs",r["needs"])
        held = change.get("pending_step",r["pending_step"])
        if held:
            note += "\n\n依赖这项决定的步骤为“"+held+"”。"
    if "standby" in change:
        note += "\n\n## 等待新资料\n\n"+change["standby"]
    payload = (note+"\n").encode("utf8")

    def save_note(transaction_day):
        require(transaction_day == day, "提交已跨日，重新核对")
        path.mkdir(exist_ok=True)
        if file.exists():
            require(file.read_bytes()==payload, "同名分析记录已存在，不允许覆盖")
        else:
            lib.atomic(file, payload)
        require(file.read_bytes()==payload, "工作记录回读失败")

    change.update(event="advance", evidence=file.as_posix()+" · SHA256 "+lib.sha(payload))
    if "conclusions" in record:
        change["conclusions"] = record["conclusions"]
    result = portfolio.apply(root,change,prepare=save_note,
                             expected_stamps={key:r["observed"][key]})
    return dict(result,artifact=str(file), resume="start")


def self_test():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        d = lib.folder(root,"fixture")
        file = root/"paper.txt"
        file.write_text("第一节",encoding="utf8")
        lib.save(d,dict(status="OK",database="离线",query="样本",sources=[
            dict(category="PAPER",title="样本",url="https://example.org/test",file=str(file),
                 read="PARTIAL",locator="第1节",summary="样本")]),"示例")
        keys = ["fixture"]
        def at(day):
            return patch.object(portfolio,"today",return_value=day)
        with at("2026-01-02"):
            portfolio.apply(root,dict(key="fixture",group="test",base=0,event="track",detail="登记",
                                      goal="目标",core="机制",stage="核查",next="核对",evidence="测试"))
        with at("2026-01-05"):
            assert brief(scope(root,keys))["watch"]==keys
        with at("2026-01-09"):
            initial = brief(scope(root,keys))
            assert initial["weekly"] and initial["diagnose"]==keys
            record = dict(key="fixture",base=1,detail="已核原文",findings="核对样本的第一节",
                          limits="仅限样本",next="核对图一",refs=[dict(source="样本",where="第一节")])
            entry = dict(id="Q001",base=0,question="两段控制是否都需要传感器",
                         aliases=["测量设备是必要配置吗"],scope="样机运行阶段",
                         state="EVIDENCE_LIMITED",answer="只能确认第一段用到传感器",
                         evidence="样机第4图",revisit="取得第二段控制框图")
            for fields in (dict(conclusions=[entry,{}]),
                           dict(conclusions=[entry],needs=entry["aliases"][0]+"？")):
                try:
                    submit(root,keys,dict(record,**fields))
                except ValueError as exc:
                    if "needs" in fields:
                        assert entry["id"] in str(exc)
                else:
                    raise AssertionError("结论批次无效或追问刚解决的问题时需回滚进度")
            old, = scope(root,keys)["items"]
            assert old["revision"] == 1 and "conclusions" not in old and not (d/"工作记录").exists()
            receipt = submit(root,keys,dict(record,conclusions=[entry]))
            assert receipt["conclusions"]["fixture"][0]["id"] == entry["id"]
            job, = start(scope(root,keys))["ready"]
            assert job["base"] == 2 and job["next"] == "核对图一"
            assert job["conclusions"][0]["state"] == entry["state"] and not job["decision"]
            view = portfolio.status(root)
            assert portfolio.plan(view)["ready"][0]["conclusions"] == job["conclusions"]
            assert portfolio.brief(view)["work"][0]["conclusions"] == job["conclusions"]
            hit = lib.find(d,entry["aliases"][0])
            assert not hit["matches"] and hit["conclusions"]["matches"][0]["id"] == entry["id"]
            try:
                portfolio.apply(root,dict(key="fixture",base=2,event="plan",detail="重排任务",evidence="核对问题",
                                          next="确定测点",needs=entry["question"]))
            except ValueError as exc:
                assert entry["id"] in str(exc)
            else:
                raise AssertionError("不得把已有答案的原问题再次列为待决")
            assert portfolio.status(root) == view
            assert not check(scope(root,keys))["clear"]
            submit(root,keys,dict(record,base=2,detail="核过图一",findings="图一与第一节核对",
                                  next="新版本到达后逐项复核",standby="本版核对完成"))
            assert check(scope(root,keys))["clear"]
            after = brief(scope(root,keys))
            assert after["items"][0]["week"] == after["items"][0]["today"] and not after["diagnose"]
            try:
                submit(root,keys,dict(record,base=3,detail="重复改写"))
            except ValueError:
                pass
            else:
                raise AssertionError("资料不变时应等待")
        with at("2026-01-12"):
            assert len(start(scope(root,keys))["standby"])==1
            lib.save(d,dict(status="NO_HITS",database="离线",query="补查样本",limits="仅样本"))
            assert start(scope(root,keys))["ready"][0]["base"]==3
            try:
                submit(root,keys,dict(record,base=3,detail="重复改写",next="核实新图"))
            except ValueError:
                pass
            else:
                raise AssertionError("不可重复登记同一分析")
        with at("2026-01-16"):
            assert not brief(scope(root,keys))["items"][0]["week"]
            other = lib.folder(root,"other")
            lib.save(other,[],"另案")
            portfolio.apply(root,dict(key="other",group="test",base=0,event="track",detail="登记",
                                      goal="目标",core="机制",stage="核查",next="核对",evidence="测试"))
            assert "conclusions" not in lib.find(other,entry["question"])
            assert "conclusions" not in start(scope(root,["other"]))["ready"][0]
            assert start(scope(root,keys))["ready"][0]["conclusions"] == job["conclusions"]
    print("同日接续、停滞、跨周、资料变化与防重复核验通过")


def main():
    if sys.argv[1:]==["--self-test"]:
        return self_test()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=lib.ROOT)
    parser.add_argument("--keys",required=True,help="用户选定的方向键，用半角逗号分开")
    parser.add_argument("command",choices=("start","submit","wait","review","check","report"))
    parser.add_argument("input",nargs="?",default="-")
    args = parser.parse_args()
    root = args.root.resolve()
    keys = [x.strip() for x in args.keys.split(",")]
    if args.command in ("submit","wait","review"):
        raw = sys.stdin.read().lstrip("\ufeff") if args.input=="-" else Path(args.input).read_text("utf-8-sig")
        if args.command == "review":
            return review(root,keys,json.loads(raw))
        return submit(root,keys,json.loads(raw),blocked=args.command=="wait")
    data = scope(root,keys)
    if args.command=="check":
        return check(data)
    return start(data) if args.command=="start" else brief(data)


if __name__=="__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result,ensure_ascii=False,indent=2))
            if result.get("clear") is False:
                sys.exit(2)
    except (OSError,ValueError,sqlite3.Error,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f"任务未完成。{exc}")
