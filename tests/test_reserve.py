"""Synthetic pre-filing regressions. No production dossiers or reviewer decisions."""
import copy
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_workflow as wf
import patent_reserve as reserve

BASE = "一种接料装置，其特征在于，包括滑槽与接料盒。"
SPEC = """具体实施方式
[0001] 实施例一
[0002] 滑槽底部安装滚轮，滚轮沿长度方向间隔排列。
[0003] 实施例二
[0004] 滑槽底部固定毛刷。两种安装方式互斥，不可同时启用。
[0005] 接料盒由滑槽供料。"""
ROLLER = "滑槽底部安装滚轮"
SPACING = "滚轮沿长度方向间隔排列"
BRUSH = "滑槽底部固定毛刷"


def questions(docs=None, checks=()):
    args = SimpleNamespace(mode="initial", allow_section=[], mandate="", evidence=[])
    result = []
    wf.six.extend(args, docs or {"claims": "1. " + BASE, "specification": SPEC},
                  [], [], checks, result)
    return result


def rehearsal(feature=ROLLER, parent=0, base=BASE, loc="[0002]"):
    return dict(parent=parent, objection="模拟引证甲第4段的导料盒上增加滑槽属于常规手段。",
                claim=base.rstrip("。")+"，"+feature+"。",
                citations=[dict(locator=loc, quote=feature, feature=feature)],
                combination="滑槽的实施例一在同一装配关系中给出滚轮结构。",
                difference="滚动接触可减轻工件擦伤。", retained="带滚轮的接料装置",
                lost="无滚轮的平底滑槽", bypass="可改用气垫支撑减少接触。",
                second_objection="输送辊是否提示在槽底增设滚轮？",
                response="需比较主动输送和重力导向下两种接触方式的区别。",
                supported=True, distinct=True, useful=True)


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.items = [i for i in questions() if i["id"].startswith(reserve.PREFIX)]
        self.row = dict(id=self.items[0]["id"], verdict="pass",
                        evidence="实施例一与权利要求1", finding="滑槽的滚轮支承工件。",
                        audit=dict(mechanism="滑槽把工件引入接料盒", boundary="无坡度时不能靠重力滑动",
                                   conflict="接料盒已知，槽底结构有区别", support="实施例一给出滚轮安装方式",
                                   decision="仅保留带滚轮的实施方案"),
                        reserve=dict(inventory="槽底有滚轮和毛刷两种互斥方式", gap="", paths=[rehearsal()]))
        self.plan = self.row["reserve"]
        self.path = self.plan["paths"][0]

    def check(self, grade, reason=None):
        # Only probe the route gate. Full delivery is exercised by test_workflow.
        topics = []
        errors = wf.gate.validate(self.items, [self.row], topics=topics)
        self.assertEqual(topics[0]["grade"], grade, errors)
        self.assertEqual(bool(errors), grade in "CD", errors)
        if reason:
            self.assertIn(reason, str(errors))

    def test_single_and_sequential(self):
        self.check("B")
        self.plan["paths"].append(rehearsal(SPACING, 1, self.path["claim"]))
        self.check("A")
        self.plan["paths"][1]["claim"] = BASE + SPACING
        self.check("C", "保留原项")

    def test_parallel_and_conflict(self):
        other = rehearsal(BRUSH, loc="实施例二")
        other.update(retained="配有毛刷的接料槽", lost="光滑槽底的接料槽",
                     difference="刷毛缓冲下滑工件", combination="毛刷固定在实施例二的同一滑槽底部")
        self.plan["paths"].append(other)
        self.check("A")
        other.update(parent=1, claim=self.path["claim"]+BRUSH)
        self.check("C", "互斥")

    def test_missing_no_fallback_or_denial(self):
        self.row["audit"]["decision"] = "无可行退守且不作收窄。"
        self.check("C", "矛盾")
        self.plan.update(paths=[], gap="上位机构和两种槽底结构均已被文献公开")
        self.check("D", "没有可用")
        del self.row["reserve"]
        self.check("C", "reserve")

    def test_reused_claim_and_duplicate(self):
        self.plan["paths"] = [rehearsal("接料盒", loc="[0005]")]
        self.check("C", "重复上位")
        self.plan["paths"] = [self.path, copy.deepcopy(self.path)]
        self.check("C", "重复路径")

    def test_wrong_location_or_factual_gaps(self):
        c = self.path["citations"][0]
        for loc in ["[9999]", "实施例九", "实施例二", "第4段"]:
            c["locator"] = loc
            self.check("C")
        c["locator"] = "第2段"
        self.check("B")
        c["quote"] = "滑槽中的滚轮由齿轮驱动"
        self.check("C", "唯一命中")
        c["quote"] = SPACING
        self.check("C", "未包含")

    def test_signed_and_negative_context(self):
        for clause, cut in [("槽底不得安装滚轮","安装滚轮"), ("温度为-20℃","20℃"),
                            ("长度至少100毫米","100毫米"), ("长度为100毫米","00毫米")]:
            self.items = [q for q in questions({"claims":"1. "+BASE, "specification":"实施例一\n"+clause})
                          if q["id"].startswith(reserve.PREFIX)]
            self.plan["paths"] = [rehearsal(cut,loc="实施例一")]
            self.check("C", "截去")
            self.plan["paths"] = [rehearsal(clause,loc="实施例一")]
            self.check("B")

    def test_original_feature_and_same_sentence_exclusion(self):
        base = BASE.rstrip("。")+"，"+ROLLER+"。"
        for source, locator in [(SPEC, "实施例二"), ("实施例一\n"+ROLLER+"，或者"+BRUSH+"，两种互斥。", "实施例一")]:
            self.items = [q for q in questions({"claims":"1. "+base, "specification":source})
                          if q["id"].startswith(reserve.PREFIX)]
            self.plan["paths"] = [rehearsal(BRUSH, base=base, loc=locator)]
            self.check("C", "互斥")

    def test_no_template_or_invented_extension(self):
        template = wf.gate.answer_template(self.items[0])
        self.assertEqual(set(template["reserve"]["paths"][0]), set(self.path))
        self.path["claim"] += "滚轮轴心固定有温度计"
        self.check("C", "无出处")

    def test_no_confidence_by_declaration(self):
        for name in reserve.CHECKS:
            for value in ["true", False, 1, None]:
                self.path[name] = value
                self.check("C", name)
            self.path[name] = True
        self.path["second_objection"] = self.path["objection"]
        self.check("C", "照抄")

    def test_bad_inputs_and_stale_sources(self):
        for value in [None, {"claim": 0}, dict(self.path, citations=[None]),
                      dict(self.path, parent=True), dict(self.path, parent=1),
                      dict(self.path, response=[]), dict(self.path, lost="待核")]:
            self.plan.update(paths=[value])
            self.check("C")
        self.items = json.loads(json.dumps(self.items))
        self.plan.update(paths=[self.path])
        self.check("C", "重新扫描")

    def test_partial_and_disclosure(self):
        for docs in ({"claims": "1. "+BASE}, {"specification": SPEC}):
            self.assertEqual(reserve.summary(questions(docs))["stage"], "partial")
        self.items = [q for q in questions({"all": SPEC}, [{}]) if q["id"].startswith(reserve.PREFIX)]
        self.check("B")
        result = reserve.summary(self.items, [{"grade": "B"}])
        self.assertEqual(result["stage"], "disclosure")
        self.assertFalse(result["verified"])

    def test_weakest_topic_and_global_block(self):
        items = questions({"claims":"1. "+BASE+"\n2. 一种送料方法，其特征在于，按批次送料。", "specification":SPEC})
        routes = [i for i in items if i["id"].startswith(reserve.PREFIX)]
        self.assertEqual([i["subject"] for i in routes], ["1","2"])
        report = dict(items=routes, fingerprint="test", blockers=[])
        data = dict(fingerprint="test", answers=[self.row])
        result = wf.verify(report, data)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reserve"]["grade"], "C")
        other = copy.deepcopy(self.row)
        other["id"] = routes[1]["id"]
        other["reserve"].update(gap="新颖点已经由模拟甲文献全部公开", paths=[])
        data["answers"].append(other)
        self.assertEqual(wf.verify(report,data)["reserve"]["grade"], "D")
        self.assertFalse(reserve.summary(routes, [{"grade":"A"}], blocked=True)["verified"])


if __name__ == "__main__":
    unittest.main()
