"""用临时虚构合稿测试命令行。运行 python -I -B -X utf8 test_workflow.py"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "patent_workflow.py"


def manuscript(title, field, problem, abstract, claims, example):
    return (f"# {title}\n\n## 说明书摘要\n本发明属于{field}领域。{abstract}\n\n## 权利要求书\n"
            f"1. {title}，其特征在于，{claims}\n\n## 说明书\n{title}\n"
            f"### 技术领域\n本发明涉及{field}。\n### 背景技术\n{problem}\n"
            f"### 发明内容\n{abstract}\n### 附图说明\n本例无附图。\n"
            f"### 具体实施方式\n实施例一\n{example}\n")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix="patent test ")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.base = self.root / "基准稿.md"
        self.draft = self.root / "修订稿.md"
        self.revision = ("--mode", "revision", "--base", self.base, "--draft", self.draft)

    def cli(self, command, *args, reject=False):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", ENTRY, command,
             "--project", self.project, *args],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=30,
        )
        message = f"{command} ({result.returncode})\n{result.stderr}\n{result.stdout[:1000]}"
        self.assertNotIn("Traceback", result.stderr)
        if reject:
            self.assertEqual(result.returncode, 1 if command == "verify" else 2, message)
        elif command == "scan":
            self.assertIn(result.returncode, (0, 1), message)
        else:
            self.assertEqual(result.returncode, 0, message)
        return result.stdout

    def init(self, title, folder="甲项目"):
        self.project = self.root / folder
        self.project.mkdir()
        self.cli("init", "--title", title)

    def record(self, event, reject=False):
        path = self.root / "决定.json"
        path.write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
        self.cli("record", "--event", path, reject=reject)
        path.unlink()  # 后续命令只能依赖已持久化的决定。

    def scan(self, old, new):
        self.base.write_text(old, encoding="utf-8")
        self.draft.write_text(new, encoding="utf-8")
        report = json.loads(self.cli("scan", *self.revision))
        self.assertTrue(report["fingerprint"])
        items = report["items"]
        self.assertTrue(items)
        self.assertTrue(all(i["id"] and i["prompt"] for i in items))
        self.assertEqual(len(items), len({i["id"] for i in items}))
        return report

    def verify(self, report, answers, reject=False):
        path = self.root / "答卷.json"
        data = {"fingerprint": report["fingerprint"], "answers": answers}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = json.loads(self.cli("verify", *self.revision, "--answers", path, reject=reject))
        self.assertEqual(result["status"], "blocked" if reject else "reviewed")
        self.assertEqual(bool(result["blockers"]), reject)

    def test_textile_regressions_and_body_changes(self):
        title = "一种织物送进装置"
        self.init(title)
        self.record(dict(id="D1", decision="权项保留导向辊，摘要删除旧称，压辊为可选部件。",
                         source="模拟评审第2条", rules=[
                             dict(kind="require", terms=["导向辊"], scope="claims"),
                             dict(kind="forbid", terms=["老式卷轴"], scope="abstract"),
                             dict(kind="manual", check="不装压辊时能否独立送进织物？")]))
        self.assertIn("D1", self.cli("status"))
        old = manuscript(title, "纺织机械", "织物在送进时容易偏斜。", "卷轴带动织物。", "包括卷轴和导向辊。",
                         "导向辊支承织物，可选地安装压辊。\n送进速度提高了2.5%。")
        new = old.replace("卷轴带动", "老式卷轴带动", 1).replace("和导向辊", "")
        new = new.replace("可选地", "必须").replace("提高", "降低")
        report = self.scan(old, new)
        self.assertCountEqual([(r["decision_id"], r["kind"], r["status"])
                               for r in report["regressions"]],
                              [("D1", "require", "fail"), ("D1", "forbid", "fail"),
                               ("D1", "manual", "manual")])
        self.assertEqual(len(report["blockers"]), 2, report["blockers"])
        self.assertTrue(any("不装压辊" in item["prompt"] for item in report["items"]))
        for before, after, tag in [("可选地", "必须", "可选变必要"),
                                   ("提高了2.5%", "降低了2.5%", "数值方向翻转")]:
            with self.subTest(change=before):
                self.assertTrue(any(c["scope"] == "specification" and c["location"]
                                    and any(tag in label for label in c["tags"])
                                    and before in c["before"] and after in c["after"]
                                    for c in report["changes"]), report["changes"])

    def test_coating_scope_and_regression(self):
        title = "一种薄膜输送方法"
        self.init(title)
        self.record(dict(id="F1", decision="弃用接触式探针及原有名称。", source="模拟会议纪要第4条",
                         rules=[dict(kind="forbid", terms=["接触式探针", "触针量具"])]))
        old = manuscript(title, "涂布工艺", "薄膜卷绕时会偏移。", "通过导向轮调整薄膜的位置。",
                         "采用导向轮调整薄膜的位置。\n2. 根据权利要求1所述的方法，其特征在于，采用双轮。",
                         "还可采用测距仪。\n薄膜偏移量比原方案低1.8毫米。")
        terms = self.root / "terms.tsv"
        terms.write_text("中文术语\t禁用词\n导向轮\t导转元件\n", encoding="utf8")
        self.revision = ("--mode", "wording", "--base", self.base, "--draft", self.draft,
                         "--terms", terms)
        self.assertFalse(self.scan(old, old.replace("薄膜的位置", "薄膜位置"))["blockers"])
        for a, b, reason in [
            ("低1.8", "高1.8", "方向反转"),
            ("测距仪。", "测距仪。试验表明两部件产生协同效果。", "验证或归因"),
            ("测距仪。", "测距仪。全线统一使用接触式 探针。", "F1"),
            ("测距仪。", "测距仪。任何工况必须采用单一轮型。", "强制性"),
            ("还可采用", "必须采用", "可选与必要"),
            ("导向轮", "导转元件", "T4"),
            ("根据权利要求1", "根据权利要求8", "C10"),
        ]:
            with self.subTest(reason=reason):
                result = self.scan(old, old.replace(a, b, 1))
                self.assertEqual(result["status"], "blocked")
                self.assertTrue(any(reason in msg for msg in result["blockers"]), result["blockers"])
        self.revision += ("--allow-section", "specification")
        result = self.scan(old, old.replace("采用双轮", "采用单轮"))
        self.assertTrue(any("授权之外" in msg for msg in result["blockers"]))

    def test_irrigation_decision_replacement(self):
        title = "一种滴灌控制方法"
        self.init(title)
        old = manuscript(title, "农田灌溉", "单次供水过量会淹苗。",
                         "根据土壤含水率启停滴灌。", "采集含水率并启闭阀门。",
                         "按定时器设置开启阀门。")
        new = old.replace("定时器设置", "含水率阈值")
        event = dict(id="D1", decision="保留定时器。", source="模拟记录第1条",
                     rules=[dict(kind="require", terms=["定时器"])])
        self.record(event)
        original = json.loads(self.cli("status", "--history"))
        first = self.scan(old, new)
        self.assertEqual(first["regressions"][0]["status"], "fail")
        replacement = dict(id="D2", decision="取消定时器。", source="模拟记录第2条",
                           rules=[dict(kind="forbid", terms=["定时器"])], replaces="D1")
        self.record(dict(replacement, replaces="D999"), reject=True)
        self.record(dict(event, decision="改用雨量计。"), reject=True)
        self.assertEqual(json.loads(self.cli("status", "--history")), original)
        self.record(replacement)
        status = json.loads(self.cli("status", "--history"))
        self.assertEqual([r["id"] for r in status["events"]], ["D1", "D2"])
        self.assertEqual([r["id"] for r in status["active"]], ["D2"])
        second = self.scan(old, new)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        self.assertEqual([(r["decision_id"], r["status"]) for r in second["regressions"]],
                         [("D2", "pass")])

    def test_sorting_answers_and_project_isolation(self):
        title = "一种纸张分拣装置"
        self.init(title)
        old = manuscript(title, "纸张输送", "纸张偏移时难以入盒。",
                         "推板将纸张推入纸盒。", "包括纸盒和沿导轨向所述纸盒移动的推板。",
                         "推板沿导轨移动，把纸张推入纸盒。推板两端设有朝向纸盒的侧翼，侧翼约束纸张两侧边缘。")
        new = old.replace("把纸张", "将纸张")
        report = self.scan(old, new)
        self.assertFalse(report["blockers"])
        rows = [
            ("mechanism", "实施例一与背景技术", "导轨限定推板行程，推板把纸送入盒内，移除推板则无法推纸。"),
            ("coverage", "两稿权利要求书第1项", "两稿均仅有纸张分拣装置独立项，未增删保护分支。"),
            ("evidence", "说明书发明内容、摘要末句", "仅说明推纸入盒的用途，没有效率比较或实测结论。"),
            ("prose", "实施例一「将纸张推入纸盒」", "动作主体仍为推板，术语与摘要中的纸盒一致。"),
            ("claim.1", "权利要求1、具体实施方式", "独立项无引用，纸盒、推板及导轨的配合见实施例一。"),
            ("formula", "合稿全文含权利要求1", "全文仅描述移动关系，无公式或计算步骤。"),
            ("visuals", "说明书附图说明及全文", "本例无附图，正文也未引用表格。"),
            ("change.1", "两稿实施例一第1句", "仅将介词“把”改为“将”，不改变推板的运动方向。"),
            ("scope-check", "基准稿与修订稿的实施例一", "修订仅涉及送纸句的措辞，未改动独立项和摘要。"),
            ("history-check", "甲项目初始记录共0条", "新项目没有已确认的历史决定，本轮仅核对这两份合稿。"),
            ("six.form.1", "合稿权利要求1及摘要", "本例无独立术语表，逐处对照推板和纸盒的命名，均一致。"),
        ('six.form.2', '合稿权项1和实施例一', '推板与导轨配合定位纸张，纸张位置受机械接触约束。'),
        ('six.form.3', '合稿权项1和实施例一', '推板与导轨配合定位纸张，未见额外驱动电路。'),
        ('six.form.4', '合稿权项1和实施例一', '推板与导轨配合定位纸张，摘要中未增加新的机构。'),
        ('six.layers.reverse', '合稿权项1和实施例一', '推板与导轨配合定位纸张，交付稿与样例动作主体一致。'),
        ('six.support.1.1', '合稿权项1和实施例一', '推板与导轨配合定位纸张，装置用途限定在送纸工序。'),
        ('six.support.1.2', '合稿权项1和实施例一', '推板与导轨配合定位纸张，机械接触限定了送纸路径。'),
        ('six.ladder.1', '合稿权项1和实施例一', '推板与导轨配合定位纸张，独立项未引用其他权项。'),
        ('six.recheck.1', '合稿权项1和实施例一', '推板与导轨配合定位纸张，修改说明未改变限位方向。'),
        ('six.recheck.support', '合稿权项1和实施例一', '推板与导轨配合定位纸张，说明书仍有定位机构的依据。'),
        ('six.prefile.search', '模拟文献第1页和实施例一', '模拟检索仅找到导轨限位，未见推板配合。'),
        ('six.prefile.route.1', '权项1和实施例一的限位动作', '本例保留推板与导轨配合，去掉推板则不能主动推送纸张。'),
        ("six.scenario", "实施例一的推板接触位置", "在纸张进入推板行程且导轨正常工作时可执行该动作。"),
        ]
        answers = [dict(id=k, verdict="na" if k in ("formula", "visuals") else "pass",
                        evidence=e, finding=f) for k, e, f in rows]
        question = next(x for x in report["items"] if x["id"] == "six.scenario")
        answers[-1]["scenarios"] = [dict(kind="symbolic", markers=list(question["markers"]),
            scene="装盒时纸张在盒口前偏移", principle="接触力推动纸张，导轨限定推板方向",
            availability="动作开始前纸张位于推板行程内，不依赖后续测量",
            constraints="行程覆盖接触点，纸张受力未屈曲，且导轨不松动",
            chain="推板前移推动纸张，侧翼约束侧向偏移", boundary="移去推板后导轨自身不能主动送纸",
            crosscheck="若纸张已翘起并脱离接触区域，移动推板也不能保证定位",
            conclusion="只说明接触条件下的运动约束，不推断定位精度",
            sources=[dict(ref="draft", role="design", locator="实施例一", quote="推板沿导轨移动，将纸张推入纸盒。")],
            reachable=True, causal=True, consistent=True, values={}, steps=[])]
        # Synthetic paper-feeder fixture only. Exact audit IDs are asserted separately.
        fields = dict(locator="权利要求1的机构名称", inspection="逐字核对实施例一的配合关系", action="保留原稿对纸张限位的表述",
            facts="仅有机械定位描述，无实测精度",invention="通过约束运动路径减少偏移",model="活动件受力移动并接触纸张",rights="保留两部件之间的配合关系",
            support="实施例一给出推板与导轨配合动作",disclosure="送纸动作可按该实例执行",delivery="仅对本例合稿的机械名称作比对",
            feature="送纸时推板与导轨配合完成限位",example="实施例一以纸张为作用对象",step="先接触纸张再完成定位",effect="限制了送纸时的横向偏移",
            inherited="权项一独立，无引用项",difference="限定了活动件与限位件的配合",fallback="可进一步限定推板两端的侧翼，排除平板结构",
            scope="截至2024-01-01在模拟库检索导轨 AND 纸张限位",
            source="模拟资料《纸张限位》2023年第1页已核原文，仅公开导轨",
            transfer="同义词定位和相邻折页装置未给出加入推板的动机",
            mechanism="推板移动时与导轨配合推送纸张，完成限位",
            boundary="纸张离开推板作用范围时限位失效",
            conflict="限位本身易实现，推板与导轨配合缺乏结合动机",
            decision="保留推板会排除其他主动送纸件，本例只评价该配合",
            links="权项一的定位件在实施例一仍有记载",result="修改后没有增加新的定位方向")
        for entry in answers:
            if entry["id"].startswith("six."):
                keys=next(q for q in report["items"] if q["id"]==entry["id"]).get("review_fields",{}).get("audit",{})
                if keys:entry["audit"]={field:fields[field] for field in keys}
        route = next(a for a in answers if a["id"] == "six.prefile.route.1")
        route["reserve"] = dict(
            inventory="实施例一给出随推板移动的侧翼，未将独立固定挡边作为等效结构。",
            gap="", paths=[dict(
                parent=0, objection="模拟文献《纸张限位》第1页的导轨若与常规推板结合，如何区别？",
                claim="一种纸张分拣装置，其特征在于，包括纸盒和沿导轨向所述纸盒移动的推板，推板两端设有朝向纸盒的侧翼。",
                citations=[dict(locator="实施例一", quote="推板两端设有朝向纸盒的侧翼，侧翼约束纸张两侧边缘。",
                                feature="推板两端设有朝向纸盒的侧翼")],
                combination="实施例一在同一沿导轨运动的推板两端设置侧翼。",
                difference="侧翼随推板前进，约束纸张相对推板的横向移动。",
                retained="两侧带有侧翼的推板式分拣装置", lost="两端平直的普通推板设备",
                bypass="用两个固定挡边替代随动侧翼即可避开新增结构。",
                second_objection="折页机上用于限位的挡边能否直接移用？",
                response="固定挡边约束整条送纸通道，装在推板上的侧翼只随纸张移动，需说明迁移动机。",
                supported=True, distinct=True, useful=True)])
        answers[0]["reading"] = dict(mode="self", problem="纸张偏移时难以进入纸盒",
            choice="导轨限定推板方向，单独使用导轨没有推力", effect="实施例一中推板沿导轨将纸张推入纸盒",
            match="同一上下文自查，推纸路径一致，未说明提速效果。")
        answers[4]["scope_review"] = dict(core="导轨限定推板运动，去掉推板失去送纸力",
            alternative="替换推板为滚轮仍能送纸，但权1写有推板", support="实施例一仅给出推板沿导轨的配合",
            prior_art="模拟资料第1页仅有导轨，删掉推板后难以区分", choice="无滚轮分支依据，保留推板，本次不判断创造性")
        self.assertCountEqual([r[0] for r in rows], [item["id"] for item in report["items"]])
        self.verify(report, answers)
        reserve = route["reserve"]
        path = reserve["paths"][0]
        wrong = dict(path["citations"][0], locator="实施例九")
        for reason, invalid in [
                ("无退路却填通过", dict(reserve, paths=[], gap="全部替代结构均落入模拟文献的组合。")),
                ("引文属实但位置虚构", dict(reserve, paths=[dict(path, citations=[wrong])]))]:
            with self.subTest(reason=reason):
                bad = [dict(a, reserve=invalid) if a is route else a for a in answers]
                self.verify(report, bad, reject=True)
        for key, bad in [("漏审", answers[1:]), ("重复", answers + answers[:1]),
                         ("套话", [dict(a, verdict="pass", finding=f"该项{n}已经检查清楚。")
                                   for n, a in enumerate(answers)]),
                         ("未解决", [dict(answers[0], verdict="fail")] + answers[1:]),
                         ("无依据", [dict(answers[0], evidence=" ")] + answers[1:])]:
            with self.subTest(reason=key):
                self.verify(report, bad, reject=True)
        for key, before, after in [("基准改动", old.replace("沿", "顺着"), new),
                                   ("修订改动", old, new.replace("沿", "顺着"))]:
            with self.subTest(reason=key):
                self.assertNotEqual(self.scan(before, after)["fingerprint"], report["fingerprint"])
                self.verify(report, answers, reject=True)
        self.scan(old, new)
        self.record(dict(id="D1", decision="纸盒须保留。", source="模拟补充记录第1条",
                         rules=[dict(kind="require", terms=["纸盒"], scope="claims")]))
        self.verify(report, answers, reject=True)
        self.init(title, "乙项目")
        other = self.scan(old, new)
        self.assertEqual(other["regressions"], [])
        self.assertNotEqual(other["fingerprint"], report["fingerprint"])
        self.verify(report, answers, reject=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
