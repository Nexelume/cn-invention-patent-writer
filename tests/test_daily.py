"""Offline daily assistant integration checks. Run python -I -B -X utf8 test_daily.py."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import patent_library as library
import patent_portfolio as portfolio


def result_for(key, base=1, **changes):
    row = dict(key=key, base=base, detail=f"已对照 {key} 组的两种照明约束",
               findings="原文的第一个测点约束单灯亮度，第二个测点限制多灯叠加后的照度。"
                        "单灯亮度分别满足限值时，叠加后的照度仍可能超过限值，因此两种约束需要分别核实。",
               limits="只核实本地测试文本，尚未核对其他照明方案。",
               next="在同一组输入下比较两个测点的约束是否同时成立。",
               refs=[dict(source=f"照明测试记录 {key}", where="第 2 页第 1 段")])
    row.update(changes)
    return row


class DailyAssistantTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="daily check ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "临时 资料库"
        tracks = []
        for key in ("a", "b", "c"):
            original = self.root.parent / f"{key}.txt"
            original.write_text(f"记录 {key} 第 2 页第 1 段。第一测点约束单灯亮度，"
                                "第二测点限制多灯叠加后的照度。", encoding="utf8")
            source = dict(title=f"照明测试记录 {key}", category="PAPER",
                          url=f"https://example.org/{key}", file=str(original),
                          summary="两个测点采用不同的光学约束。", read="FULL", locator="第 2 页第 1 段")
            library.save(library.folder(self.root, key),
                         dict(database="离线样例", query=key, status="OK", sources=[source]),
                         f"照明方向 {key}")
            tracks.append(dict(key=key, base=0, event="track", group="同组的三件",
                               detail="登记研究方向", evidence=f"初始档案 {key}",
                               stage="方案核对", core="约束下的配光", goal="减少溢光",
                               next=f"核对测点 {key} 的约束"))
        portfolio.apply(self.root, tracks)

    def invoke(self, command, data=None, keys="a,b"):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS / "patent_daily.py"),
             "--root", str(self.root), "--keys", keys, command],
            input="" if data is None else json.dumps(data, ensure_ascii=False),
            cwd=self.root.parent, env=dict(os.environ, PATENT_LIBRARY_ROOT=str(self.root)),
            capture_output=True, encoding="utf8", timeout=30)

    def cli(self, *args, **kwargs):
        result = self.invoke(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def reject(self, data):
        result = self.invoke("submit", data)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("Traceback", result.stderr + result.stdout)

    def snapshot(self):
        return {f.relative_to(self.root): (f.stat().st_mtime_ns, hashlib.sha256(f.read_bytes()).digest())
                for f in self.root.rglob("*") if f.is_file()}

    def items(self):
        return {r["key"]: r for r in portfolio.status(self.root)["items"]}

    def test_start_and_report_are_read_only_and_respect_selected_scope(self):
        before = self.snapshot()
        agenda = self.cli("start")
        self.assertEqual({r["key"]:r["base"] for r in agenda["ready"]}, {"a":1, "b":1})
        self.assertFalse(agenda["waiting"])
        self.assertNotIn("照明方向 c", json.dumps(self.cli("report"), ensure_ascii=False))
        self.assertEqual(before, self.snapshot())

    def test_blocked_and_archived_cannot_be_advanced_by_automation(self):
        portfolio.apply(self.root, [
            dict(key="a", event="block", base=1, blocker="缺测点配置", needs="确认测点",
                 detail="缺输入", evidence="测点表"),
            dict(key="b", event="finish", base=1, user_ref="测试指示 1",
                 detail="结束方向", evidence="项目记录")])
        before = self.items()
        agenda = self.cli("start", keys="a,b,c")
        self.assertEqual([r["key"] for r in agenda["ready"]], ["c"])
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["a"])
        for key in ("a", "b"):
            self.reject(result_for(key, 2))
        self.assertEqual(self.items(), before)

    def test_unresolved_user_choice_waits_without_blocking_siblings(self):
        portfolio.apply(self.root, dict(key="a", event="plan", base=1, needs="请选择目标约束",
                                        detail="等待选型", next="确认目标", evidence="需求表"))
        agenda = self.cli("start")
        self.assertEqual([r["key"] for r in agenda["ready"]], ["b"])
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["a"])
        self.reject(result_for("a", 2))
        self.assertEqual(self.items()["a"]["revision"], 2)

    def test_wait_requests_a_decision_without_inventing_progress(self):
        record = dict(key="a", base=1, detail="现场记录没有第二测点位置",
                      blocker="缺测点位置", evidence="照明测试记录 a 第 2 页",
                      needs="请确定第二测点位置", next="按指定位置复核约束")
        self.cli("wait", record)
        item = self.items()["a"]
        self.assertEqual((item["revision"], item["state"], item["last_progress"]), (2,"blocked",""))
        report = self.cli("report")
        self.assertEqual(report["decisions"], [dict(key="a", question=record["needs"])])
        self.assertFalse(next(r for r in report["items"] if r["key"] == "a")["today"])
        self.assertEqual([r["key"] for r in self.cli("start")["ready"]], ["b"])

    def test_expired_work_order_requires_reloading(self):
        before = self.snapshot()
        self.reject(result_for("a", day="2000-01-01"))
        self.assertEqual(before, self.snapshot())
        fresh = next(r for r in self.cli("start")["ready"] if r["key"] == "a")
        self.cli("submit", result_for("a", base=fresh["base"], day=fresh["day"]))
        self.assertEqual(self.items()["a"]["last_progress"], fresh["day"])

    def test_independent_steps_continue_same_day_and_survive_restart(self):
        row = result_for("a")
        artifact = Path(self.cli("submit", row)["artifact"])
        self.assertTrue(artifact.is_absolute() and artifact.resolve().is_relative_to(self.root))
        note = artifact.read_text(encoding="utf-8-sig")
        for cell in (row["findings"], row["limits"], row["refs"][0]["where"]):
            self.assertIn(cell, note)
        original = self.snapshot()
        ready = {r["key"]:r for r in self.cli("start")["ready"]}
        self.assertEqual(set(ready), {"a", "b"})
        self.assertEqual((ready["a"]["base"], ready["a"]["next"]), (2, row["next"]))
        report = json.dumps(self.cli("report"), ensure_ascii=False)
        self.assertIn(row["detail"], report)
        self.assertEqual(original, self.snapshot())
        second = result_for("a", ready["a"]["base"], day=ready["a"]["day"],
                            detail="按相同输入核对了两个测点",
                            findings="两灯均取单灯限值时，第二测点的叠加照度可能先达到上限。",
                            next="整理两测点可行域交集。")
        another = Path(self.cli("submit", second)["artifact"])
        self.assertNotEqual(artifact, another)
        self.assertIn(second["findings"], another.read_text(encoding="utf-8-sig"))
        self.assertEqual(artifact.read_text(encoding="utf-8-sig"), note)
        items = self.items()
        self.assertEqual({k:r["revision"] for k,r in items.items()}, {"a":3, "b":1, "c":1})
        self.assertEqual(items["a"]["next"], second["next"])
        self.assertEqual(items["a"]["last_progress"], second["day"])
        report_a = next(r for r in self.cli("report")["items"] if r["key"]=="a")
        self.assertEqual([n["result"] for n in report_a["today"]], [row["detail"],second["detail"]])

    def test_rejects_replays_and_circular_work_without_creating_artifacts(self):
        initial = self.items()["a"]["next"]
        first = result_for("a")
        self.cli("submit", first)
        fresh = result_for("a", 2, detail="另一项分析", findings="这次核对了几何约束。",
                           next="用原文图示核对坐标。")
        before = self.snapshot()
        for invalid in (dict(fresh, base=1), dict(fresh, detail=first["detail"]),
                        dict(fresh, findings=first["findings"]), dict(fresh, next=first["next"]),
                        dict(fresh, next=initial)):
            with self.subTest(invalid=invalid):
                self.reject(invalid)
        self.assertEqual(before, self.snapshot())

    def test_wait_after_progress_does_not_add_another_result(self):
        self.cli("submit", result_for("a"))
        progress_day = self.items()["a"]["last_progress"]
        self.cli("wait", dict(key="a", base=2, detail="剩余步骤均需测点照片",
                              evidence="离线材料清单", blocker="缺测点照片",
                              next="对照照片确认测点所在平面。"))
        item = self.items()["a"]
        self.assertEqual((item["state"], item["revision"], item["last_progress"]),
                         ("blocked", 3, progress_day))
        agenda = self.cli("start")
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["a"])
        self.assertEqual([r["key"] for r in agenda["ready"]], ["b"])
        report_a = next(r for r in self.cli("report")["items"] if r["key"]=="a")
        self.assertEqual(len(report_a["today"]), 1)

    def test_partial_decision_preserved_while_independent_step_continues(self):
        question = "采用哪种亮度上限？"
        pending = "用确认后的亮度上限求解。"
        first = result_for("a", needs=question, pending_step=pending,
                           next="核实测点位置是否一致。")
        self.cli("submit", first)
        agenda = self.cli("start")
        ready = next(r for r in agenda["ready"] if r["key"]=="a")
        self.assertEqual((ready["base"], ready["next"]), (2, first["next"]))
        self.assertIn(question, [r["question"] for r in self.cli("report")["decisions"]])
        second = result_for("a", 2, detail="已核实测点位置", findings="测点与图纸标注位置一致。",
                            next=pending)
        before = self.snapshot()
        for invalid in (dict(second, needs=""), dict(second, needs="请改选其他约束"),
                        dict(second, pending_step="改为另一问题"), dict(second, pending_step="")):
            with self.subTest(invalid=invalid):
                self.reject(invalid)
        self.assertEqual(before, self.snapshot())
        self.cli("submit", second)
        agenda = self.cli("start")
        self.assertEqual([r["key"] for r in agenda["ready"]], ["b"])
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["a"])
        item = self.items()["a"]
        self.assertEqual((item["needs"], item["next"]), (question, pending))
        self.assertIn(question, [r["question"] for r in self.cli("report")["decisions"]])
        self.reject(result_for("a", 3, detail="自选亮度上限", findings="擅自改用某个上限。",
                               next="继续计算亮度。"))

    def test_needs_alone_still_waits_for_user(self):
        self.cli("submit", result_for("a", needs="确认亮度上限"))
        agenda = self.cli("start")
        self.assertEqual([r["key"] for r in agenda["ready"]], ["b"])
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["a"])

    def test_standby_wakes_only_for_new_material_in_own_direction(self):
        first = result_for("a", standby="当前资料已核完，等待新来源。", next="查验下一批测点记录。")
        self.cli("submit", first)
        before = self.items()["a"]
        self.assertEqual(before["state"], "active")
        second = result_for("a", 2, detail="已复核追加测点", findings="追加记录补充了测点高度。",
                            next="按新增高度检查图示。")
        self.assertNotIn("a", [r["key"] for r in self.cli("start")["ready"]])
        self.reject(second)
        for key in ("b", "a"):
            new_file = self.root.parent / f"补充{key}.txt"
            new_file.write_text("测点高度表", encoding="utf8")
            source = dict(title=f"补充记录 {key}", category="PAPER", file=str(new_file),
                          url=f"https://example.org/{key}/height", summary="追加测点高度",
                          read="FULL", locator="表1")
            library.save(library.folder(self.root, key),
                         dict(database="离线样例",query="测点高度",status="OK",sources=[source]))
            ready = {r["key"]:r for r in self.cli("start")["ready"]}
            self.assertEqual("a" in ready, key=="a")
        item = self.items()["a"]
        self.assertEqual((item["revision"], item["last_progress"]), (2,before["last_progress"]))
        second["refs"] = [dict(source="补充记录 a", where="表1")]
        self.cli("submit", second)
        self.assertEqual(self.items()["a"]["revision"], 3)

    def test_no_generic_approval_and_no_false_completion(self):
        for words in ("请回复继续", "是否继续？", "等用户确认继续", "继续推进"):
            self.reject(result_for("a", needs=words))
        self.assertNotEqual(self.invoke("wait", dict(key="a",base=1,detail="等回复",
                            evidence="既有资料",blocker="等待用户回复继续",next="核对权项")).returncode,0)
        check = self.invoke("check")
        self.assertEqual(check.returncode,2)
        self.assertEqual({x["key"] for x in json.loads(check.stdout)["remaining"]},{"a","b"})
        self.cli("submit",result_for("a",standby="等新版材料"))
        self.cli("submit",result_for("b",needs="请确认采用的目标位置"))
        self.assertTrue(self.cli("check")["clear"])
        self.assertEqual([r["key"] for r in portfolio.plan(portfolio.status(self.root))["ready"]],["c"])

    def test_review_only_for_changed_authorized_sources_without_new_progress(self):
        self.cli("submit",result_for("a",standby="等新材料"))
        self.cli("submit",result_for("b",standby="等新材料"))
        for key in ("a","c"):
            library.save(library.folder(self.root,key),dict(status="NO_HITS",database="离线",
                         query="补查",limits="仅限同组样本"))
        work = self.cli("start")
        self.assertEqual([j["key"] for j in work["ready"]],["a"])
        self.assertTrue(all(set(r["unreviewed"]) == {"a"} for r in work["reviews"]))
        before = self.items()
        for key in ("a","b"):
            row = dict(key=key,base=2,detail="已核新增批次，没有新的证据",evidence="样本检索记录")
            for invalid in ("b","c"):
                bad = dict(row,seen={invalid:before[key]["observed"][invalid]})
                self.assertNotEqual(self.invoke("review",bad).returncode,0)
            self.cli("review",dict(row,seen={"a":before[key]["observed"]["a"]}))
            self.assertEqual(before[key]["last_progress"],self.items()[key]["last_progress"])
            self.assertEqual(before[key]["done"],self.items()[key]["done"])
        self.assertTrue(self.cli("check")["clear"])

    def test_approved_decision_releases_the_dependent_step(self):
        self.cli("submit",result_for("a",needs="选择哪个测点",next="读取所选测点记录"))
        self.assertIn("a",[x["key"] for x in portfolio.plan(portfolio.status(self.root))["waiting"]])
        portfolio.apply(self.root,dict(key="a",base=2,event="decide",detail="选定第二测点",
                         evidence="授权记录",user_ref="样例决定 2",needs=""))
        job = next(x for x in self.cli("start")["ready"] if x["key"]=="a")
        self.assertEqual((job["base"],job["needs"],job["pending_step"]),(3,"",""))

    def test_invalid_submissions_cannot_change_progress(self):
        before = self.items()
        for row in (result_for("c"), result_for("a", 0), result_for("a", refs=[]),
                    result_for("a", refs=[dict(source="未登记的资料", where="第 1 页")]),
                    result_for("a", refs=result_for("b")["refs"]),
                    result_for("a", refs=[dict(source="照明测试记录 a", where=" ")]),
                    result_for("a", state="done"), result_for("a", decision="替发明人确认"),
                    result_for("a", event="finish", user_ref="虚构的决定")):
            with self.subTest(row=row):
                self.reject(row)
        self.assertEqual(self.items(), before)

    def test_tampered_attachment_stops_only_its_own_direction(self):
        original, = (self.root / "a" / "原文").glob("*.txt")
        original.write_text("文件被替换", encoding="utf8")
        self.reject(result_for("a"))
        self.cli("submit", result_for("b"))
        self.assertEqual({k:r["revision"] for k,r in self.items().items()}, {"a":1,"b":2,"c":1})

    def test_only_one_concurrent_writer_wins(self):
        choices = [result_for("a", detail=text) for text in ("甲核对了约束", "乙核对了约束")]
        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs = list(workers.map(lambda row: self.invoke("submit", row), choices))
        winners = [i for i, result in enumerate(jobs) if result.returncode == 0]
        self.assertEqual(len(winners), 1, [result.stderr for result in jobs])
        self.assertNotIn("Traceback", jobs[1-winners[0]].stderr)
        self.assertTrue(Path(json.loads(jobs[winners[0]].stdout)["artifact"]).is_file())
        item = self.items()["a"]
        self.assertEqual(item["revision"], 2)
        self.assertEqual(item["done"], choices[winners[0]]["detail"])


if __name__ == "__main__":
    unittest.main()
