from pathlib import Path
import json, tempfile, subprocess, sys, unittest, hashlib, shutil
BASE = Path(__file__).resolve().parent
SRC = BASE.parent
sys.path.insert(0, str(SRC / 'scripts'))
import patent_quality as quality
import patent_workflow as flow
import patent_gate as gate


class Integration(unittest.TestCase):
    def setUp(self):
        obj = tempfile.TemporaryDirectory()
        self.addCleanup(obj.cleanup)
        self.proj = Path(obj.name).resolve()
        self.m = self.proj / "manuscript.md"
        self.m.write_text("1. 一种泵，叶轮与轴连接。", "utf8")
        self.p = self.proj / "泵_V2.4" / "02_修订源稿" / "manuscript.md"
        self.p.parent.mkdir(parents=True)
        self.p.write_text("1. 一种泵，叶轮与转轴连接。", "utf8")
        self.args = ["--project", str(self.proj), "--registered", "V2.4"]
        self.scan = ["--draft", str(self.p), "--base", str(self.m), "--mode", "wording"]
    def test_status_follows_registered_source(self):
        flow.ledger.create(self.proj, "水泵")
        raw = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8",
                str(SRC/"scripts/patent_workflow.py"), "status", *self.args], encoding="utf8")
        parsed = json.loads(raw)
        self.assertEqual(parsed["baseline"]["source"], str(self.p))
        self.assertFalse(parsed["baseline"]["same_content"])
        self.assertEqual(parsed["baseline"]["basis"], "registered")
    def test_cross_revision_scope_and_unknown(self):
        cmd = flow.parser().parse_args(["scan", *self.args, *self.scan])
        out = flow.scan(cmd)
        self.assertIn("传入的基准", str(out["warnings"]))
        cmd.requested = "V2.1"
        other = flow.scan(cmd)
        self.assertIsNone(other["baseline"]["source"])
        self.assertNotEqual(out["fingerprint"], other["fingerprint"])
        self.assertTrue(any("指定的基准" in b for b in other["blockers"]))
        self.assertFalse((self.proj/".patent-review").exists())
    def test_supervised_scan_uses_workspace_not_control(self):
        control = self.proj / "metadata"
        control.mkdir()
        flow.ledger.create(control, "水泵")
        cmd = flow.parser().parse_args(["scan", "--project", str(control), *self.scan])
        cmd.baseline_root = self.proj
        result = flow.scan(cmd)
        self.assertEqual(result["baseline"]["source"], str(self.p))
        self.assertEqual(result["baseline"]["current"], str(self.m))
        self.assertEqual(result["project"]["title"], "水泵")
        self.assertFalse((self.proj / ".patent-review").exists())

    def test_install_drift_and_isolation(self):
        pair = [self.proj/label/"cn-invention-patent-writer" for label in ["a", "b"]]
        for folder in pair:
            shutil.copytree(SRC, folder, ignore=shutil.ignore_patterns("__pycache__", ".git", ".github", "tests", "*.zip", ".venv"))
        self.assertTrue(quality.compare_installs(SRC, pair)["identical"])
        a = pair[0]/"SKILL.md"
        a.write_text("定制", "utf8")
        report = quality.compare_installs(SRC, pair)
        self.assertEqual(report['installations'][0]['changed'], ['SKILL.md'])
        self.assertEqual(report['installations'][1]['state'], "same")
        self.assertEqual(a.read_text('utf8'), '定制')
    def test_real_workflow_smoke(self):
        quality.self_test()
    def test_conditions_and_modality(self):
        tasks = {q["id"]:q["prompt"] for q in gate.checklist({"claims":"1. 一种装置，设有挡板。"}, [], [], mode="wording")}
        self.assertIn("未经委托不补实验", tasks['evidence'])
        self.assertIn("外部意见", tasks["prose"])
        self.assertIn("T23", tasks["claim.1"])
        self.assertIn("形近", tasks["formula"])
        self.assertNotIn("claim.2", tasks)
    def test_numbered_steps_are_not_claims(self):
        def numbers(body):
            return [x["id"] for x in gate.checklist({"claims": body}, [], []) if x["id"].startswith("claim.")]
        self.assertEqual(numbers("1.一种方法，包括\n（1）分组，\n（2）根据权利要求1中的参数计算，\n(3)输出。\n2.根据权利要求1所述的方法。"),["claim.1","claim.2"])
        self.assertEqual(numbers("（1）一种方法。\n（2）根据权利要求1所述的方法。"),["claim.1","claim.2"])
        self.assertEqual(numbers("1.甲\n1.乙"),["claim.1","claim.1#2"])
        self.assertEqual(flow.check_form.extract_claims("1.一种方法，设阈值为\n0.35，随后输出。\n2.根据权利要求1所述的方法。")[0],[1,2])


if __name__ == "__main__":
    unittest.main()
