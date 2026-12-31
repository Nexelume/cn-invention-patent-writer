"""Synthetic cases only. Exercise the production checklist and review gate."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_form
import patent_gate as gate
import patent_six as six


CLAIMS = """1. 一种送料方法，其特征在于，推板沿导轨送纸。
2. 如权利要求1所述的方法，其特征在于，以滚轮取代推板。
3. 一种送料装置，其特征在于，快速移动时调用根据权利要求1所述的方法。
4. 按照权利要求3所述的装置，其特征在于，具有挡块。"""


def questions(mode="review", sections=(), claims=CLAIMS):
    args = SimpleNamespace(mode=mode, allow_section=sections, mandate="", evidence=[])
    items = []
    specification = "实施例一\n推板沿导轨送纸。送纸前用弹片压住纸张尾缘，弹片随推板前进。"
    six.extend(args, {"claims": claims, "specification": specification}, [], [], [], items)
    return {i["id"]: i for i in items if i["id"].startswith("six.prefile.")}


def form(claims):
    report = check_form.Report()
    check_form.check_claims(claims, {"kind": "txt"}, None, report, scan_terms=False)
    return {key.split()[0]: status for status, key, *_ in report.rows}


class PreflightTests(unittest.TestCase):
    def test_claim_headers(self):
        for lead in ("如", "根据", "依照", "按照", "依据", "依", "按", "基于", ""):
            with self.subTest(lead=lead):
                valid = CLAIMS.replace("如权利要求1", lead + "权利要求1")
                self.assertEqual(form(valid)["C10"], "PASS")
                self.assertEqual(form(valid.replace("要求1", "要求4"))["C10"], "FAIL")
                self.assertIn("2→1", questions(claims=valid)["six.prefile.inherit.2"]["prompt"])

    def test_chains(self):
        base = CLAIMS + "\n5. 如权利要求1或权利要求2所述的方法，其特征在于，具有挡块。"
        self.assertEqual(form(base)["C11"], "PASS")
        self.assertEqual(form(base.replace("或", "和"))["C11"], "WARN")
        self.assertEqual(form(base + "\n6. 依权利要求3至5中任一项所述的方法，其特征在于，加装外壳。")["C12"], "FAIL")
        for check in ("C10", "C11", "C12"):
            self.assertEqual(form(base.replace("1或权利要求2", "若干"))[check], "SKIP")

    def test_scope(self):
        for mode in ("initial", "revision", "review"):
            items = questions(mode)
            self.assertEqual(set(items), {"six.prefile.search", "six.prefile.route.1",
                                          "six.prefile.route.2", "six.prefile.inherit.2"})
            self.assertIn("主题 3", items["six.prefile.route.2"]["prompt"])
            self.assertIn("快速", items["six.prefile.route.2"]["prompt"])
        self.assertFalse(questions("wording"))
        self.assertFalse(questions("formula"))
        self.assertFalse(questions("revision", ["specification"]))

    def test_search(self):
        item = questions()["six.prefile.search"]
        notes = dict(scope="截至2024年，测试库检索式 推板 AND 导轨；另一库未做检索。",
                     source="《送纸》2022年第2页已核原文，附录只有摘要。",
                     transfer="相邻折纸机使用导轨但缺少主动推送的动机")
        entry = dict(id=item["id"], verdict="pass", evidence="模拟资料第2页",
                     finding="导轨常见，未见驱动推板的关系。", audit=notes)
        self.assertFalse(gate.validate([item], [entry]))
        self.assertTrue(gate.validate([item], [dict(entry, verdict="na")]))
        for field, value in (("scope", "2024年"), ("scope", "截至 2024 年未做检索。"),
                             ("source", "第1页只有摘要"), ("source", "《送纸》第1页只读了摘要"),
                             ("transfer", "未做组合分析"), ("transfer", "都已考虑")):
            with self.subTest(field=field, value=value):
                bad = dict(entry, audit={**notes, field: value})
                self.assertTrue(any("audit." + field in e for e in gate.validate([item], [bad])))

    def test_implementation(self):
        item = questions()["six.prefile.route.1"]
        notes = dict(boundary="纸张离开导轨时无法实施", decision="保留推板排除滚轮送纸",
                     mechanism="推板沿导轨移动以限位", conflict="限位已知，推板与导轨配合仍有区别",
                     support="实施例一记载导轨与推板的配合方向")
        reserve = dict(
            inventory="实施例一给出弹片压纸与推板送纸的时序，滚轮替换仅作继承冲突测试。",
            gap="", paths=[dict(
                parent=0, objection="模拟文献《送纸》第2页的导轨若与推板组合，能否使原方案显而易见？",
                claim="一种送料方法，其特征在于，推板沿导轨送纸，送纸前用弹片压住纸张尾缘。",
                citations=[dict(locator="实施例一", quote="送纸前用弹片压住纸张尾缘，弹片随推板前进。",
                                feature="送纸前用弹片压住纸张尾缘")],
                combination="实施例一中弹片跟随送纸推板运动，压纸与送纸属于同一动作序列。",
                difference="推板开始前进前先限制纸张尾缘的翘起。",
                retained="弹片预压式推板送纸工艺", lost="直接推动纸张的送料流程",
                bypass="改用真空吸附固定尾缘可避开弹片限定。",
                second_objection="折纸机的弹片能否提供预压纸张尾缘的启示？",
                response="核对折纸处的弹片作用阶段，折叠时压纸不能直接说明推送前预压。",
                supported=True, distinct=True, useful=True)])
        entry = dict(id=item["id"], verdict="pass", evidence="实施例一", finding="导轨限定了推板的运动方向。",
                     audit=notes, reserve=reserve)
        self.assertFalse(gate.validate([item], [entry]))
        for field, value in (("boundary", "送纸无法实施"), ("decision", "需发明人补充"), ("mechanism", "")):
            self.assertTrue(gate.validate([item], [dict(entry, audit={**notes, field: value})]))
