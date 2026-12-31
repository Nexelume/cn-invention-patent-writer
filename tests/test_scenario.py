"""Isolated regression inputs only. No data here are project or field observations."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_workflow as wf
from patent_workflow import gate, scenario


def source(quote, role="design", ref="evidence_1"):
    return dict(ref=ref, role=role, locator="首行", quote=quote)


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        wf.ledger.create(self.root, "临时单元测试")
        self.draft = self.root / "稿件.md"

    def scan(self, text, *files, mode="review"):
        self.draft.write_text(text, encoding="utf8")
        argv = ["scan", "--project", str(self.root), "--draft", str(self.draft), "--mode", mode]
        for i, data in enumerate(files):
            path = self.root / f"e{i}.txt"
            path.write_text(data, encoding="utf8")
            argv.extend(["--evidence", str(path)])
        self.args = wf.parser().parse_args(argv)
        self.report = wf.scan(self.args)
        self.item = next(t for t in self.report["items"] if t["id"] == scenario.ID)
        self.answer = gate.answer_template(self.item)
        self.answer.update(verdict="pass", evidence="正文第1行", finding="仅核对给定信号可用时刻的必要条件。")
        self.row = self.answer["scenarios"][0]
        self.row.update(scene="实时采集从空缓冲启动", principle="采集周期等于采样率的倒数",
            availability="每个采样周期结束交付一个样点，收满一帧才判定",
            constraints="同一采样时钟，采集时间不得超过允许的等待时长",
            chain="按次序收集本帧全部样点后再输出判定",
            boundary="若可预读，空缓冲的时间下界不再适用",
            crosscheck="采集时长乘采样率应回到完整帧的样点总数",
            conclusion="只判断能否收齐，不推断后级动作也已完成",
            reachable=True, causal=True, consistent=True)
        return self.row

    def errors(self):
        return gate.validate([self.item], [self.answer])

    def calculation(self, limit="12", duration="10"):
        spec = f"接口配置为 48 kHz，每帧 480 个采样点，等待预算 {limit} ms。"
        row = self.scan(f"算例：每帧 480 个采样点，采样率 48 kHz，计算得到 {duration} ms，预算 {limit} ms。",
                        spec + "\n此句仅存于原始材料", mode="initial")
        row.update(kind="calculation", sources=[source(spec)],
            values=dict(n=dict(value="480", unit="1", source=1), fs=dict(value="48", unit="kHz", source=1),
                        limit=dict(value=limit, unit="ms", source=1)),
            steps=[dict(name="duration", expr="n/fs", value=duration, unit="ms"),
                   dict(name="within", expr="duration <= limit", value="true", unit="1")])
        return row

    def test_accept_calculation_and_preserve_provenance(self):
        case = self.calculation()
        self.assertEqual(self.errors(), [])
        self.assertNotIn("此句仅存于原始材料", json.dumps(self.report, ensure_ascii=False))
        case["forged"] = True
        checked = gate.checked_answer(self.item, self.answer)["scenarios"][0]
        self.assertNotIn("forged", checked)
        self.assertEqual(checked["sources"], case["sources"])
        self.assertTrue(gate.validate([dict(self.item)], [self.answer]))
        old = self.report["fingerprint"]
        (self.root / "e0.txt").write_text("更换了采样接口", encoding="utf8")
        fresh = wf.scan(self.args)
        self.assertNotEqual(fresh["fingerprint"], old)
        result = wf.verify(fresh, dict(fingerprint=old, answers=[self.answer]))
        self.assertFalse(result["scenario"]["verified"])
        self.assertFalse(result["reserve"]["verified"])

    def test_infeasible_timing_incorrect_result_and_reversed_comparison(self):
        self.calculation(limit="5")
        self.assertIn("比较必须", str(self.errors()))
        self.row["steps"][1]["expr"] = "duration > limit"
        self.assertIn("同向比较", str(self.errors()))
        self.calculation(duration="5")
        self.assertIn("复算数值", str(self.errors()))

    def test_deadline_in_sentence(self):
        constraints = list(scenario._bounds("算例应在 5 ms 内完成同步发光。"))
        self.assertEqual(constraints, [("5", "ms", "<", False)])

    def test_target_is_not_a_result(self):
        spec = "接口为 48 kHz、480 个采样点，设计目标为 5 ms。"
        row = self.scan("混音按 48 kHz 采样，收满 480 个采样点后，可在 5 ms 内发光。", spec)
        row.update(kind="specified", sources=[source(spec)])
        self.assertIn("单项规格", str(self.errors()))
        row.update(kind="calculation",
            values=dict(n=dict(value="480", unit="1", source=1), fs=dict(value="48", unit="kHz", source=1),
                        limit=dict(value="5", unit="ms", source=1)),
            steps=[dict(name="duration", expr="n/fs", value="10", unit="ms"),
                   dict(name="within", expr="duration >= limit", value="true", unit="1")])
        self.assertIn("同向比较", str(self.errors()))
        row["steps"][1]["expr"] = "duration <= limit"
        self.assertIn("比较必须", str(self.errors()))

    def test_no_local_budget_substitution(self):
        spec = "采集用时 10 ms，处理用时 8 ms，预算 12 ms。"
        case = self.scan("算例：采集 10 ms，处理 8 ms，合计 18 ms，不得超过 12 ms。", spec)
        case.update(kind="calculation", sources=[source(spec)],
            values={k: dict(value=v, unit="ms", source=1) for k, v in zip(("a", "b", "limit"), ("10", "8", "12"))},
            steps=[dict(name="total", expr="a+b", value="18", unit="ms"),
                   dict(name="ok", expr="a<=limit", value="true", unit="1")])
        self.assertIn("局部量", str(self.errors()))

    def test_cannot_use_unrelated_source_or_omit_a_marker(self):
        case = self.calculation()
        case["sources"][0]["quote"] = "接口配置为 48 kHz"
        self.assertIn("输入 n", str(self.errors()))
        case["sources"][0]["quote"] = "接口配置为 96 kHz"
        self.assertIn("逐字", str(self.errors()))
        case = self.calculation()
        case["markers"] = []
        self.assertIn("未核", str(self.errors()))
        self.answer["verdict"] = "na"
        self.assertIn("必查项", str(self.errors()))

    def test_paper_design_without_numbers_and_missing_signal(self):
        text = "实施例一\n从音频输入缓冲逐帧读取波形。"
        case = self.scan(text)
        case.update(kind="symbolic", sources=[source("从音频输入缓冲逐帧读取波形", ref="draft")])
        self.assertEqual(self.errors(), [])
        for name in scenario.FLAGS:
            with self.subTest(name=name):
                case[name] = False
                self.assertIn(name, str(self.errors()))
                case[name] = True
        case["availability"] = "待核对鼓轨的来源"
        self.assertIn("availability", str(self.errors()))

    def test_missing_quantity_and_draft_as_own_proof(self):
        draft = "实施例一\n接口采样率为 48 kHz。"
        case = self.scan(draft, draft)
        self.assertEqual(self.item["references"], ["draft"])
        case.update(kind="symbolic", sources=[source("接口采样率为 48 kHz", ref="draft")])
        self.assertIn("纯符号", str(self.errors()))
        case["kind"] = "specified"
        self.assertIn("外部原始依据", str(self.errors()))

    def test_no_borrowed_provenance_or_cropped_disclaimer(self):
        line = "实测延迟 5 ms，功耗 2 W。"
        observed = "测量记录，延迟 5 ms。"
        target = "设计目标功耗 2 W。"
        case = self.scan(line, observed, target)
        case.update(kind="measured", sources=[source(observed, "measured"), source(target, ref="evidence_2")])
        self.assertIn("逐个量值", str(self.errors()))
        case = self.scan(line, "以下仅为示例：" + line + "尚无数据。")
        case.update(kind="measured", sources=[source(line, "measured")])
        self.assertIn("不得将目标", str(self.errors()))
        case = self.scan("样件连续运行 72 小时，无漏检，误报 3 次。", "设计目标：连续运行 72 小时，误报上限 3 次。")
        case.update(kind="specified", sources=[source("连续运行 72 小时，误报上限 3 次")])
        self.assertIn("对应实测", str(self.errors()))

    def test_measurement_and_simulation_need_corresponding_records(self):
        for role, phrase in (("measured", "实测结果"), ("simulation", "仿真结果")):
            record = f"测试台 A 的{phrase}为 5 ms。"
            case = self.scan(f"{phrase}为 5 ms。", record)
            case.update(kind=role, sources=[source(record, role)])
            self.assertEqual(self.errors(), [])
            case["sources"][0]["role"] = "design"
            self.assertIn("对应实测或仿真", str(self.errors()))

    def test_non_linear_needs_separate_records(self):
        original = "同一测点两路信号互不相关，参考声压相同，单独作用的声压级均为 60 dB。"
        replay = "独立复核，均方声压相加，合成声压级为 60 dB 加上 10 log10(2) dB，取整为 63 dB。"
        case = self.scan("算例：合成级为 63 dB。", original, replay)
        case.update(kind="complex", sources=[source(original)])
        self.assertIn("独立复核", str(self.errors()))
        case["sources"].append(source(replay, "recheck", "evidence_2"))
        self.assertEqual(self.errors(), [])

    def test_malformed_records_fail_closed(self):
        row = self.calculation()
        saved = deepcopy(row)
        for key, val in (("sources", [False]), ("steps", [None]), ("kind", {}), ("markers", [[]]),
                         ("scene", 1), ("values", {"f": []}), ("steps", 4)):
            row.update(deepcopy(saved))
            row[key] = val
            self.assertTrue(self.errors(), key)
        self.answer["scenarios"] = [None]
        self.assertTrue(self.errors())

    def test_table_rows_and_unaccounted_quantities(self):
        setting = "接口采样率 48 kHz。"
        case = self.scan("| 采样率(kHz) | 周期(ms) |\n|---|---|\n|48|10|\n|48|5|", setting)
        self.assertEqual(len(self.item["markers"]), 2)
        case.update(kind="specified", sources=[source(setting)])
        self.assertIn("10 ms", str(self.errors()))
        case["markers"].pop()
        self.assertIn("未核", str(self.errors()))


if __name__ == "__main__":
    unittest.main()
