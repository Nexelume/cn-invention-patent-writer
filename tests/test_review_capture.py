"""普通答卷保存与下一会话恢复的端到端回归。仅在临时库运行。"""
import io
import json
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_library as lib
import patent_workflow as flow


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.db = self.root / "library"
        self.db.mkdir()
        setting = patch.object(lib, "ROOT", self.db)
        setting.start()
        self.addCleanup(setting.stop)
        for name in ("sorter", "other"):
            lib.save(lib.folder(self.db, name), [], name)
        self.project = self.root / "project"
        self.project.mkdir()
        flow.ledger.create(self.project, "送纸机构")
        self.draft = self.root / "稿件.md"
        self.draft.write_text("推板沿导轨移动，把纸推入纸盒。", "utf8")
        self.draft_args = ["--mode", "initial", "--draft", str(self.draft)]
        self.key = ["--direction", "sorter"]
        self.answerfile = self.root / "答卷.json"
        report = self.cli("scan", *self.draft_args)
        text = [
            ("mechanism", "稿件第1句", "导轨限定移动路线，推板将纸推入盒内，移除推板则缺少推纸部件。"),
            ("coverage", "现稿第1行", "未委托权利要求核对，现稿仅含送纸原理。"),
            ("evidence", "稿件第1行", "只说明推纸入盒用途，没有实测效率比较。"),
            ("prose", "现稿「推板沿导轨移动」", "推板为动作主体，导轨仅约束运动方向。"),
            ("formula", "正文第1句", "全文未涉及公式和计算步骤。"),
            ("visuals", "原稿全文1行", "本例无附图，正文也未引用表格。"),
            ("scope-check", "委托与现稿第1行", "本次只起草送纸原理，未改动权项。"),
            ("history-check", "本项目0条决定", "初次立项，没有已确认的历史决定。"),
            ("form-check", "合稿第1句", "未提供术语表，正文术语与装置名一致。"),
        ]
        self.rows = [dict(id=i, verdict="na" if i in ("coverage", "formula", "visuals") else "pass",
                          evidence=e, finding=f) for i, e, f in text]
        self.meta = dict(question="送纸机构如何将纸张推入纸盒？", scope="推板式送纸机构",
                         aliases=["导轨与推板的分工", "推板怎样推动纸张入盒"],
                         state="RESOLVED", base=0, revisit="仅在推纸部件或传动方案改变时复核")
        self.rows[0]["conclusion"] = self.meta
        self.payload = dict(fingerprint=report["fingerprint"], answers=self.rows)

    def cli(self, action, *args, code=0):
        output = io.StringIO()
        with redirect_stdout(output):
            rc = flow.main([action, "--project", str(self.project), *args])
        self.assertEqual(rc, code, output.getvalue())
        return json.loads(output.getvalue())

    def verify(self, *args, code=0, direction=True):
        self.answerfile.write_text(json.dumps(self.payload, ensure_ascii=False), "utf8")
        return self.cli("verify", *self.draft_args, "--answers", str(self.answerfile),
                        *(self.key if direction else []), *args, code=code)

    def db_snapshot(self):
        return {file: file.read_bytes() for file in self.db.rglob("*") if file.is_file()}

    def test_verified_ordinary_capture_and_restore(self):
        old = self.db_snapshot()
        readonly = self.verify()
        self.assertEqual(readonly["conclusions"]["matches"], [])
        self.assertEqual(self.db_snapshot(), old)
        result = self.verify("--remember")
        self.assertIn("remembered", result)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(len(result["conclusions"]["matches"]), 1)
        record = result["conclusions"]["matches"][0]
        self.assertEqual(record["answer"], self.rows[0]["finding"])
        self.assertIn("mechanism", record["evidence"])
        self.assertIn(self.payload["fingerprint"][:12], record["evidence"])
        self.assertIn(self.rows[0]["evidence"], record["evidence"])
        after = self.db_snapshot()
        same = self.cli("scan", *self.draft_args, *self.key)
        self.assertEqual(same["fingerprint"], readonly["fingerprint"])
        self.assertEqual(same["conclusions"]["matches"], [record])
        self.assertEqual(self.cli("status", "--direction", "other")["conclusions"]["matches"], [])
        import patent_conclusions
        importlib.reload(patent_conclusions)
        status = self.cli("status", "--history", *self.key)
        self.assertEqual(status["conclusions"]["matches"], [record])
        self.assertEqual(status["active"], [])
        self.assertEqual(status["events"], [])
        self.assertEqual(self.db_snapshot(), after)

    def test_unmarked_stale_or_failed(self):
        old = self.db_snapshot()
        del self.rows[0]["conclusion"]
        self.assertNotIn("remembered", self.verify("--remember"))
        self.rows[0]["conclusion"] = self.meta
        self.rows[2]["verdict"] = "fail"
        self.assertNotIn("remembered", self.verify("--remember", code=1))
        self.rows[2]["verdict"] = "pass"
        self.draft.write_text("改为送料辊输纸。", "utf8")
        self.assertNotIn("remembered", self.verify("--remember", code=1))
        self.assertEqual(self.db_snapshot(), old)

    def test_no_implicit_override_or_trigger(self):
        old = self.db_snapshot()
        for invalid in [dict(base=1), dict(base=False), dict(state="REOPENED"),
                        dict(answer="覆盖原结论"), dict(replaces="D1"), dict(evidence="新证据")]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.rows[2]["conclusion"] = dict(self.meta, **invalid)
                self.verify("--remember")
        del self.rows[2]["conclusion"]
        self.rows[1]["conclusion"] = self.meta
        with self.assertRaises(ValueError):
            self.verify("--remember")
        self.assertEqual(self.db_snapshot(), old)

    def test_scope_restrictions(self):
        old = self.db_snapshot()
        with self.assertRaises(ValueError):
            self.verify("--remember", direction=False)
        with self.assertRaises(ValueError):
            self.verify("--remember", "--mode", "review")
        with self.assertRaises(ValueError):
            self.verify("--remember", "--out", str(self.draft))
        hooks = self.root / ".codex" / "hooks.json"
        hooks.parent.mkdir()
        hooks.write_text('{"command": "patent_supervisor.py hook"}', "utf8")
        with self.assertRaises(ValueError):
            self.verify("--remember")
        hooks.unlink()
        (self.project / ".patent-review" / "supervision.json").write_text("{}", "utf8")
        with self.assertRaises(ValueError):
            self.verify("--remember")
        self.assertEqual(self.db_snapshot(), old)


if __name__ == "__main__":
    def local_only(event, args):
        if event.startswith(("socket.", "subprocess.", "os.system")):
            raise RuntimeError("回归测试仅允许进程内本地操作")

    sys.addaudithook(local_only)
    unittest.main(verbosity=2)
