"""Regression for the drafting and review path. Real historical inputs are read only."""
from pathlib import Path
import hashlib
import subprocess
import sys
import unittest

BASE = Path(__file__).resolve().parent
SCRIPTS = BASE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import patent_checks as checks
import patent_delta as delta
import patent_gate as gate

BODY = {"all": "背景技术\n薄片遇振后移位。\n发明内容\n夹具限制薄片滑移。\n具体实施方式\n表1 载荷试验。"}
NOTES = dict(mode="self", problem="振动使薄片偏离定位点", choice="夹持限制滑移，托架只能承重",
             effect="发明内容中夹具约束薄片运动", match="测试同一上下文自查，核对定位作用并保留边界")
TABLE = dict(kind="result", question="振动能否改变薄片位置", comparison="同载荷下比较夹持与自然放置",
             tradeoff="偏移减小，表面压痕未测", limit="本次载荷不能代表极端冲击")


def item(code):
    return next(q for q in gate.checklist(BODY, [], []) if q["id"] == code)


def row(code, **extra):
    return dict(id=code, evidence="实施例一和表1", finding="夹持减少薄片在振动下的相对滑移。", verdict="pass", **extra)


class WritingTests(unittest.TestCase):
    def test_brief_only(self):
        text = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8",
                    str(SCRIPTS / "patent_gate.py"), "--reader-brief"], encoding="utf8")
        self.assertEqual(text.strip(), gate.READER_BRIEF)
        self.assertNotIn("薄片", text)
        self.assertNotIn("fingerprint", text)

    def test_reader_notes(self):
        q = item("mechanism")
        self.assertEqual(gate.answer_template(q)["reading"], dict.fromkeys(NOTES, ""))
        for mode in ("self", "independent"):
            self.assertFalse(gate.validate([q], [row("mechanism", reading=dict(NOTES, mode=mode))]))
        for bad in [None, [], dict(NOTES, mode="pass"), dict(NOTES, effect="明显改善"),
                    dict(NOTES, effect=NOTES["choice"]), dict(NOTES, match="待填写")]:
            self.assertTrue(gate.validate([q], [row("mechanism", reading=bad)]))
        for key in NOTES:
            notes = {k: v for k, v in NOTES.items() if k != key}
            self.assertTrue(gate.validate([q], [row("mechanism", reading=notes)]), key)

    def test_results_and_descriptions(self):
        q = item("table.1")
        r = row("table.1", table_review=TABLE)
        self.assertFalse(gate.validate([q], [r]))
        self.assertEqual(gate.checked_answer(q, r), r)
        for key in TABLE:
            notes = {k: v for k, v in TABLE.items() if k != key}
            self.assertTrue(gate.validate([q], [row("table.1", table_review=notes)]), key)
        desc = dict(kind="description", question="列出部件编号和安装位置")
        example = row("table.1", status="override", table_review=dict(desc, limit=42, extra="discard"))
        self.assertFalse(gate.validate([q], [example]))
        self.assertEqual(gate.checked_answer(q, example), row("table.1", table_review=desc))

    def test_no_unneeded_experiment_or_long_report(self):
        fragment = {"all": "表1 夹具编号"}
        for docs, mode in ((BODY, "wording"), (BODY, "formula"), (fragment, "review")):
            self.assertFalse(any("review_fields" in q for q in gate.checklist(docs, [], [], mode=mode)))
        short = {"all": BODY["all"].split("表1")[0]}
        for mode in ("initial", "revision", "review"):
            qs = gate.checklist(short, [], [], mode=mode)
            self.assertEqual([q["id"] for q in qs if "review_fields" in q], ["mechanism"])

    def test_changes_prompt_not_automatic_failure(self):
        old = {"all": "压板限位，从而减小偏移，但夹紧力增加。"}
        changes = delta.compare(old, {"all": "压板限位。"})
        qs = gate.checklist(BODY, [], changes)
        cue = next(q for q in qs if q["id"] == "change.1")
        self.assertIn("效果边界", cue["prompt"])
        self.assertNotIn("blocker", cue)
        self.assertFalse(delta.compare(old, old))
        spaces = delta.compare(old, {"all": "压板限位， 从而减小偏移，但夹紧力增加。"})
        self.assertFalse(any("技术价值" in tag for x in spaces for tag in x["tags"]))


if __name__ == "__main__":
    unittest.main()
