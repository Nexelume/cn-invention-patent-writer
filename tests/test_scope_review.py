"""Coverage checks use fabricated examples. No patent or live install is required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import patent_gate as gate
import patent_scope as scope
import patent_checks as checks
import patent_delta as delta


def claims(text, mode="initial"):
    return [q for q in gate.checklist({"claims": text}, [], [], mode=mode)
            if q["id"].startswith("claim.")]


SAMPLE = ("1.一种夹紧装置，压板由驱动件推动。\n2.根据权利要求1所述的装置，\n驱动件为气缸。\n"
          "3.根据权利要求2所述的装置，设置导轨。")
NOTES = dict(core="压板由驱动件推动，移除驱动件则不能夹紧", alternative="液压缸仍能推动压板，但无法匹配权2的气缸限定",
             support="实施例一与实施例二分别公开气缸和液压缸", prior_art="未核驱动件与最接近压紧装置的区别", choice="驱动件概括有两种实例支持，气缸保留为从属分支，未查新")
ANSWER = dict(id="claim.1", verdict="pass", evidence="实施例一、二与权利要求1",
              finding="两种驱动方式都使压板移动，主项未限气缸。", scope_review=NOTES)


class Review(unittest.TestCase):
    def test_no_diff_required(self):
        text = "1.一种训练方法，包括以下步骤，\n（1）采样，\n（2）在多个房间采用非恒定径向激活。"
        for mode in ["initial", "revision", "review"]:
            q, = claims(text, mode)
            self.assertIn("多个房间", q["prompt"])
            self.assertIn("非恒定径向激活", q["prompt"])
            self.assertIn("scope_review", gate.answer_template(q))
            self.assertNotIn("blocker", q)
            self.assertEqual(q["scope_analysis"]["cues"][0]["line"], 3)

    def test_move_down_and_no_false_restriction(self):
        q1, q2, q3 = claims(SAMPLE)
        self.assertNotIn("气缸", q1["prompt"])
        self.assertNotIn("scope_review", gate.answer_template(q2))
        self.assertIn("气缸", q3["prompt"])
        q3 = claims(SAMPLE.replace("3.根据权利要求2", "3.根据权利要求1"))[2]
        self.assertNotIn("气缸", q3["prompt"])
        self.assertEqual(q3["scope_analysis"]["paths"], [["3", "1"]])

    def test_compound_and_mixed(self):
        text = SAMPLE + "\n4.根据权利要求1至3中任一项所述的装置，设置滑块。\n5.一种控制器，执行权利要求1、3所述步骤。"
        q4, q5 = claims(text)[-2:]
        self.assertEqual(q4["scope_analysis"]["paths"], [["4","1"],["4","2","1"],["4","3","2","1"]])
        self.assertEqual(q5["scope_analysis"]["body_refs"], ["1","3"])
        self.assertEqual(q5["scope_analysis"]["parents"], [])
        self.assertIn("scope_review", gate.answer_template(q5))

    def test_cycles_missing_and_duplicate(self):
        rows = claims("1.根据权利要求2所述的方法。\n2.根据权利要求1所述的方法。\n3.根据权利要求8所述的方法。")
        self.assertIn("循环", rows[1]["prompt"])
        self.assertIn("缺项", rows[2]["prompt"])
        self.assertTrue(all("重号" in q["prompt"] for q in claims("1.甲。\n1.乙。")))

    def test_original_text_no_scope_fields_for_formatting(self):
        for mode in ("wording", "formula"):
            self.assertFalse(any("review_fields" in q for q in claims(SAMPLE, mode)))

    def test_four_checks_and_shared_features(self):
        self.assertEqual(set(scope.FIELDS), {"core","alternative","prior_art","support","choice"})
        scope.self_test()
        for word in ("省略测试","替代测试","创造性测试","支持性测试"):
            self.assertIn(word, scope.prompt(scope.scan({"claims":"1.一种送料装置，设有推板。"})[0]))

    def test_with_and_without_notes(self):
        q = claims(SAMPLE)[0]
        self.assertFalse(gate.validate([q], [ANSWER]))
        self.assertEqual(gate.checked_answer(q, ANSWER), ANSWER)
        for missing in NOTES:
            bad = {k:v for k,v in NOTES.items() if k!=missing}
            self.assertTrue(gate.validate([q], [dict(ANSWER, scope_review=bad)]))
        for bad in (None, dict(NOTES, alternative="已检查"), dict(NOTES, support="足以支持本项"),
                    dict(NOTES, alternative=NOTES["core"]), scope.FIELDS):
            self.assertTrue(gate.validate([q], [dict(ANSWER, scope_review=bad)]))

    def test_decision_retain_core_only_within_case(self):
        event = {"id":"D1", "rules":[dict(kind="require", scope="claims", terms=[term])
                 for term in ("预测两项系数", "求解原方程")]}
        good = "1.一种方法，预测两项系数，再求解原方程。"
        bad = "1.一种方法，输出执行器权重。"
        self.assertEqual([x["status"] for x in checks.regress({"claims":good},[event])], ["pass","pass"])
        self.assertTrue(all(x["status"]!="pass" for x in checks.regress({"claims":bad},[event])))
        self.assertFalse(checks.regress({"claims":bad},[]))

    def test_evidence_vs_expected(self):
        old = {"specification":"减少重复求解，有望缩短滤波器更新时间。"}
        new = {"specification":"减少重复求解，实测缩短滤波器更新时间。"}
        self.assertIn("效果依据", str(delta.compare(old,new)))
        self.assertIn("端到端", next(x for x in gate.checklist(new, [], []) if x["id"]=="evidence")["prompt"])

    def test_cli_is_read_only_from_new_project(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "权利要求书.txt"
            dest.write_text(SAMPLE, encoding="utf8")
            result = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(SCRIPTS/"patent_scope.py"),
                                     "--draft",str(dest)],cwd=work,encoding="utf8",capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)["claims"][2]["paths"], [["3","2","1"]])
            self.assertEqual(list(Path(work).iterdir()), [dest])
            self.assertEqual(dest.read_text("utf8"),SAMPLE)


if __name__ == "__main__":
    unittest.main()
