"""Offline integration tests. Run python -I -B -X utf8 test_portfolio.py."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
USER_REF = "测试项目发明人指示，第 3 条"


def event(key, kind, base, **fields):
    row = dict(key=key, base=base, event=kind, detail=f"{key} 的{kind}记录",
               evidence=f"核对表 {key} 第 {base + 1} 项")
    row.update(fields)
    return row


def track(key, group="optics"):
    return event(key, "track", 0, group=group, goal="降低溢光", core="分区配光",
                 stage="探索", next="核实邻区照度")


def advance(key, base=1, detail=None):
    return event(key, "advance", base, detail=detail or f"已核实 {key} 的照度测点",
                 next="逐项比对公开特征")


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="portfolio ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "空白 资料库"
        self.board = self.root / "专利总看板.html"

    def invoke(self, *args, data=None, library=False):
        script = "patent_library.py" if library else "patent_portfolio.py"
        return subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS / script),
             "--root", str(self.root), *args],
            input=json.dumps(data, ensure_ascii=False) if data is not None else "",
            capture_output=True, encoding="utf8", timeout=30,
        )

    def cli(self, *args, reject=False, **kwargs):
        result = self.invoke(*args, **kwargs)
        if reject:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            if args[0] == "status":
                return json.loads(result.stdout)

    def init(self, *keys):
        for key in keys:
            self.cli("init", key, f"研究方向 {key}", library=True)

    def items(self):
        rows = self.cli("status")["items"]
        items = {r["key"]: r for r in rows}
        self.assertEqual(len(items), len(rows))
        return items

    def snapshot(self):
        return {p.relative_to(self.root): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest())
                for p in self.root.rglob("*") if p.is_file()}

    def test_read_only_recall_and_untracked_library(self):
        self.assertEqual(self.items(), {})
        self.assertFalse(self.root.exists())
        self.init("a", "b")
        before = self.snapshot()
        self.assertEqual({r["key"] for r in self.cli("status")["untracked"]}, {"a", "b"})
        self.assertEqual(self.snapshot(), before)
        self.cli("apply", data=track("a"))
        self.assertTrue(self.board.is_file())
        before = self.snapshot()
        report = self.cli("status")
        self.assertEqual([r["key"] for r in report["untracked"]], ["b"])
        self.assertEqual([r["key"] for r in report["items"]], ["a"])
        row = report["items"][0]
        self.assertEqual((row["revision"], row["state"], row["last_progress"]), (1, "active", ""))
        self.assertEqual(self.snapshot(), before)

    def test_no_phantom_progress_or_partial_batch(self):
        self.init("a", "b")
        self.cli("apply", data=[track("a"), track("b")])
        before = self.items()
        board = self.board.read_bytes()
        for bad in ([], {}, event("a", "delete", 1), track("a"),
                    dict(advance("a"), evidence="  "), dict(advance("a"), next=""),
                    [advance("a"), advance("b", 0)]):
            with self.subTest(bad=bad):
                self.cli("apply", data=bad, reject=True)
        self.assertEqual(self.items(), before)
        self.assertEqual(self.board.read_bytes(), board)
        change = advance("a")
        day = dt.date.today().isoformat()
        self.cli("apply", data=change)
        self.cli("apply", data=dict(change, base=2), reject=True)
        rows = self.items()
        self.assertEqual(rows["a"]["revision"], 2)
        self.assertIn(rows["a"]["last_progress"], (day, dt.date.today().isoformat()))
        self.assertEqual(rows["b"]["revision"], 1)
        self.assertFalse(rows["b"]["last_progress"])

    def test_parallel_writers_and_stale_same_direction(self):
        self.init("a", "b")
        self.cli("apply", data=[track("a"), track("b")])
        with ThreadPoolExecutor(max_workers=2) as pool:
            def submit(row):
                return self.invoke("apply", data=row)

            for result in pool.map(submit, [advance("a"), advance("b")]):
                self.assertEqual(result.returncode, 0, result.stderr)
            rows = self.items()
            self.assertEqual({k: r["revision"] for k, r in rows.items()}, {"a": 2, "b": 2})
            page = self.board.read_text("utf8")
            for key in rows:
                self.assertIn(advance(key)["detail"], page)
            choices = [advance("a", 2, detail) for detail in ("已比对结构", "已核实公开日期")]
            attempts = list(pool.map(submit, choices))
        self.assertEqual(sum(r.returncode == 0 for r in attempts), 1, [r.stderr for r in attempts])
        winner = next(i for i, r in enumerate(attempts) if r.returncode == 0)
        rows = self.items()
        self.assertEqual(rows["a"]["revision"], 3)
        history = {entry["detail"] for entry in rows["a"]["history"]}
        self.assertIn(choices[winner]["detail"], history)
        self.assertNotIn(choices[1 - winner]["detail"], history)
        self.assertEqual(rows["b"]["revision"], 2)

    def test_blocking_is_local_and_does_not_reset_elapsed_time(self):
        self.init("a", "b")
        self.cli("apply", data=[track("a"), track("b")])
        self.cli("apply", data=event("a", "block", 1, blocker="缺样机", needs="确认样机时间"))
        self.cli("apply", data=advance("b"))
        rows = self.items()
        self.assertEqual((rows["a"]["state"], rows["a"]["last_progress"]), ("blocked", ""))
        self.assertEqual(rows["a"]["needs"], "确认样机时间")
        self.assertEqual((rows["b"]["state"], rows["b"]["revision"]), ("active", 2))

    def test_archive_requires_user_and_keeps_history(self):
        self.init("a", "b", "c", "d", "e")
        self.cli("apply", data=[track(k) for k in "abcde"])
        changes = [event("a", "pause", 1), event("b", "drop", 1),
                   event("c", "finish", 1), event("d", "merge", 1, target="e")]
        for change in changes:
            self.cli("apply", data=change, reject=True)
        for target in ("d", "nonexistent"):
            self.cli("apply", data=dict(changes[-1], target=target, user_ref=USER_REF), reject=True)
        self.cli("apply", data=[dict(change, user_ref=USER_REF) for change in changes])
        rows = self.items()
        self.assertEqual({k: r["state"] for k, r in rows.items()},
                         dict(a="paused", b="dropped", c="done", d="merged", e="active"))
        for key in "abcd":
            self.assertEqual(rows[key]["alert"], "none")
            self.assertIn(track(key)["detail"], [h["detail"] for h in rows[key]["history"]])
            self.cli("apply", data=advance(key, 2), reject=True)
        self.cli("apply", data=event("a", "resume", 2), reject=True)
        self.cli("apply", data=event("a", "resume", 2, user_ref=USER_REF))
        self.assertEqual(self.items()["a"]["state"], "active")

    def test_new_source_flags_only_the_affected_group(self):
        self.init("a", "b", "c")
        self.cli("apply", data=[track("a"), track("b"), track("c", "other")])
        self.assertFalse(any(row["changes"] for row in self.items().values()))
        source = dict(title="分区照明", category="PAPER", read="LEAD",
                      summary="待核原文", url="https://example.org/light")
        batch = dict(status="OK", query="配光", database="离线样本", sources=[source])
        self.cli("save", "a", library=True, data=batch)
        rows = self.items()
        self.assertTrue(rows["a"]["changes"])
        self.assertTrue(rows["b"]["changes"])
        self.assertFalse(rows["c"]["changes"])
        self.assertTrue(all(r["revision"] == 1 and not r["last_progress"] for r in rows.values()))
        self.assertEqual(self.items(), rows)

    def test_review_clears_only_the_observed_batch_and_one_direction(self):
        self.init("a", "b")
        self.cli("apply", data=[track("a"), track("b")])
        batch = dict(status="NO_HITS", query="样例", database="离线", limits="范围内未找到")
        self.cli("save", "a", library=True, data=batch)
        first = self.items()
        self.assertIn("资料有变化", self.board.read_text("utf8"))
        review = event("b","review",1,seen={"a":first["b"]["observed"]["a"]})
        self.cli("save", "a", library=True, data=dict(batch, query="另一个样例"))
        self.cli("apply", data=review, reject=True)
        review["seen"]["a"] = self.items()["b"]["observed"]["a"]
        self.cli("apply", data=review)
        rows = self.items()
        self.assertTrue(rows["a"]["changes"])
        self.assertFalse(rows["b"]["changes"])
        self.assertEqual(rows["b"]["last_progress"], "")

    def test_fresh_process_plan_with_blocked_and_unrelated_directions(self):
        self.init("a", "b", "c", "d")
        self.cli("apply", data=[track("a"), track("b"), track("c"), track("d","other")])
        self.cli("apply", data=event("c","block",1,blocker="缺样机"))
        before = self.snapshot()
        agenda = json.loads(self.invoke("plan","--group","optics").stdout)
        self.assertEqual({r["key"] for r in agenda["ready"]}, {"a","b"})
        self.assertEqual([r["key"] for r in agenda["waiting"]], ["c"])
        self.assertEqual(len(agenda["compare"]), 3)
        overview = json.loads(self.invoke("list",library=True).stdout)["portfolio"]
        self.assertEqual(overview["open"], 4)
        self.assertEqual(overview["blocked"], ["c"])
        self.assertEqual(json.loads(self.invoke("remind").stdout)["due"], [])
        self.cli("ack","a/2026-01-01/1",reject=True)
        self.assertEqual(before, self.snapshot())

    def test_bad_sibling_library_does_not_drop_other_directions(self):
        self.init("a","b")
        self.cli("apply", data=[track("a"),track("b")])
        (self.root/"b"/"资料.sqlite3").write_bytes(b"corrupted test fixture")
        self.assertIn("b", self.cli("status")["errors"])
        agenda = json.loads(self.invoke("plan").stdout)
        self.assertEqual([r["key"] for r in agenda["ready"]],["a"])
        self.assertEqual([r["key"] for r in agenda["waiting"]],["b"])
        self.cli("apply", data=advance("a"))
        self.assertEqual(self.items()["a"]["revision"],2)

    def test_untrusted_dashboard_content(self):
        payload = '</script><script>demoAttack()</script><img src=x onerror=demoAttack()>'
        self.cli("init", "a", "样例" + payload, library=True)
        self.cli("apply", data=dict(track("a"), goal="安全性" + payload))
        page = self.board.read_text("utf8")
        self.assertIn("demoAttack", page)
        self.assertNotIn("<script>demoAttack()", page)
        self.assertNotIn("<img src=x", page)


if __name__ == "__main__":
    unittest.main()
