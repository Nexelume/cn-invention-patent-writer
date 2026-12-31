"""临时目录内模拟本地 Codex 逐次启动钩子。运行 python -I -B -X utf8 test_supervisor.py"""
from __future__ import annotations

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
from patent_enroll import enroll, hook_config

ORIGINAL = """# 一种纸片定位装置

## 说明书摘要
本发明属于包装机械领域。挡块限定纸片位置，压板压紧纸片。

## 权利要求书
1. 一种纸片定位装置，其特征在于，包括挡块和朝向所述挡块移动的压板。

## 说明书
一种纸片定位装置
### 技术领域
本发明涉及包装机械。
### 背景技术
纸片折叠时容易偏移。
### 发明内容
挡块限定纸片位置，压板压紧纸片。
### 附图说明
本例无附图。
### 具体实施方式
实施例一
压板朝向挡块移动，把纸片压紧在挡块上。
挡块的上缘设有向压板延伸的凸缘，凸缘限制纸片上翘。
"""
REVISION = ORIGINAL.replace("把纸片", "将纸片")
DELIVERY = "请修改并交付专利说明书。"
DECISION = "本专利的权利要求中禁止出现“油槽”。"

# 仅对应上述一处介词改写。新增检查项必须逐条复核，不能根据检查数量自动填通过。
REVIEW = [
    ("mechanism", "背景技术与实施例一", "挡块限制纸片移动，去掉压板则无法将纸片压紧。"),
    ("coverage", "两稿权利要求书第1项", "新旧两稿均有一个独立装置项，压板移动方向和限定不变。"),
    ("evidence", "摘要与说明书发明内容", "文本描述预期定位作用，未引用实测数据，本例不作创造性判断。"),
    ("prose", "实施例一「将纸片压紧在挡块上」", "动作主体为压板，纸片是受力对象，挡块与摘要同名。"),
    ("claim.1", "权利要求1和说明书实施例一", "独立项不引用其他权项，挡块与压板的相对移动见实施例。"),
    ("formula", "说明书及权利要求1全文", "文字只描述定位装置，无公式或数学关系。"),
    ("visuals", "说明书附图说明及全文", "本例无附图，也未引用任何表格。"),
    ("change.1", "两稿实施例一第1句", "介词从“把”改为“将”，压紧的位置仍在挡块上。"),
    ("scope-check", "基准稿和修订稿实施例一", "委托仅修改说明书，未变动摘要和装置独立项。"),
    ("history-check", "初始项目记录共0条", "新建虚构项目无既有决定，仅收到修订说明书的委托。"),
    ("six.form.1", "合稿权利要求1及摘要", "本例未单列术语表，已对照两处的挡块和压板，称谓一致。"),
        ('six.form.2', '合稿权项1和实施例一', '压板与挡块配合定位纸张，纸张位置受机械接触约束。'),
        ('six.form.3', '合稿权项1和实施例一', '压板与挡块配合定位纸张，未见额外驱动电路。'),
        ('six.form.4', '合稿权项1和实施例一', '压板与挡块配合定位纸张，摘要中未增加新的机构。'),
        ('six.layers.reverse', '合稿权项1和实施例一', '压板与挡块配合定位纸张，交付稿与样例动作主体一致。'),
        ('six.support.1.1', '合稿权项1和实施例一', '压板与挡块配合定位纸张，装置用途限定在送纸工序。'),
        ('six.support.1.2', '合稿权项1和实施例一', '压板与挡块配合定位纸张，机械接触限定了送纸路径。'),
        ('six.ladder.1', '合稿权项1和实施例一', '压板与挡块配合定位纸张，独立项未引用其他权项。'),
        ('six.recheck.1', '合稿权项1和实施例一', '压板与挡块配合定位纸张，修改说明未改变限位方向。'),
        ('six.recheck.support', '合稿权项1和实施例一', '压板与挡块配合定位纸张，说明书仍有定位机构的依据。'),
        ('six.prefile.search', '模拟文献第1页和实施例一', '模拟检索仅找到挡块限位，未见压板配合。'),
        ('six.prefile.route.1', '权项1和实施例一的限位动作', '本例保留压板与挡块配合，去掉压板则不能主动压紧纸片。'),
        ("six.scenario", "实施例一的压板接触位置", "在纸张进入压板行程且挡块正常工作时可执行该动作。"),
]


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="专利 hook ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work, self.control = self.root / "修订 工作区", self.root / "独立 监督"
        self.base = self.root / "manuscript.md"
        self.base.write_text(ORIGINAL, encoding="utf8")
        enroll(self.work, self.control, self.base, "纸片定位装置", mode="revision")
        self.draft = self.work / self.base.name
        self.report = self.work / "review.json"
        self.answers = self.work / "answers.json"
        self.ledger = self.control / ".patent-review" / "ledger.json"
        self.session = "A"
        self.turn = "turn-1"
        self.configured_shell = False
        self.assertEqual(self.draft.read_bytes(), self.base.read_bytes())
        self.start()

    def tearDown(self):
        self.assertEqual(self.base.read_text("utf8"), ORIGINAL)

    def event(self, name, **fields):
        payload = dict(hook_event_name=name, session_id=self.session, cwd=str(self.work), **fields)
        if name != "SessionStart":
            payload["turn_id"] = self.turn
        argv = [sys.executable, "-I", "-B", "-X", "utf8", SCRIPTS / "patent_supervisor.py",
                "hook", "--control", self.control, "--event", name]
        if self.configured_shell:
            hooks = load(self.work / ".codex" / "hooks.json")
            self.assertEqual(hooks, hook_config(self.control))
            command = hooks["hooks"][name][0]["hooks"][0]["command"]
            if os.name == "nt":
                encoding = "$OutputEncoding=[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
                argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", encoding + command]
            else:
                argv = ["/bin/sh", "-c", command]
        result = subprocess.run(
            argv,
            cwd=self.work, encoding="utf8", timeout=30, capture_output=True,
            input=json.dumps(payload, ensure_ascii=False),
        )
        self.assertEqual(result.returncode, 0, (name, result.stdout, result.stderr))
        self.assertNotIn("Traceback", result.stderr)
        return json.loads(result.stdout or "{}")

    def start(self):
        info = self.event("SessionStart", source="startup")["hookSpecificOutput"]
        self.assertEqual(info["hookEventName"], "SessionStart")
        self.assertTrue(info["additionalContext"])
        return info["additionalContext"]

    def submit(self, text):
        return self.event("UserPromptSubmit", prompt=text)

    def stop(self, retry=False):
        return self.event("Stop", stop_hook_active=retry, last_assistant_message="已审查通过，正式交付。")

    def receipts(self):
        return sorted((self.control / "releases").glob("*/receipt.json"))

    def supervisor(self, action):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", SCRIPTS / "patent_supervisor.py",
             action, "--control", self.control], cwd=self.work, encoding="utf8",
            capture_output=True, timeout=30,
        )

    def test_current_receipt_is_revalidated(self):
        self.submit(DELIVERY)
        self.draft.write_text(REVISION, encoding="utf8")
        before = {p: p.read_bytes() for p in self.control.rglob("*") if p.is_file()}
        scan = self.supervisor("scan")
        self.assertEqual(scan.returncode, 0, scan.stderr)
        self.assertEqual(before, {p: p.read_bytes() for p in self.control.rglob("*") if p.is_file()})
        self.answer_revision()
        result = self.stop()
        self.assertEqual(len(self.receipts()), 1, result)
        receipt = self.receipts()[0]
        def current():
            proc = self.supervisor("status")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)["current_receipt"]
        self.assertEqual(current(), str(receipt))
        self.draft.write_text(ORIGINAL, encoding="utf8")
        self.assertIsNone(current())
        self.draft.write_text(REVISION, encoding="utf8")
        self.assertEqual(current(), str(receipt))
        receipt.write_text('{"status":"reviewed"}', encoding="utf8")
        self.assertIsNone(current())

    def test_event_chain_and_missing_control_files(self):
        self.session = "no-start"
        self.assertEqual(self.submit(DELIVERY).get("decision"), "block")
        self.draft.write_text(REVISION, encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        self.session = "A"
        self.submit(DELIVERY)
        self.answer_revision()
        hooks = self.work / ".codex" / "hooks.json"
        hooks.write_text("{}", encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        self.assertFalse(self.receipts())
        self.ledger.unlink()
        self.assertNotEqual(self.supervisor("status").returncode, 0)
        self.assertNotEqual(self.supervisor("scan").returncode, 0)
        self.assertFalse(self.ledger.exists())
        self.assertFalse(self.receipts())

    def test_registered_argv_offline(self):
        config = load(self.work / ".codex" / "hooks.json")
        self.assertEqual(config, hook_config(self.control))
        for event in ("SessionStart","UserPromptSubmit","Stop"):
            cmd = config["hooks"][event][0]["hooks"][0]["command"]
            self.assertIn("patent_supervisor.py",cmd)
            self.assertIn("--event",cmd)
            self.assertIn(event,cmd)
        self.start()
        self.submit(DECISION)
        self.assertIn("油槽", load(self.ledger)["events"][0]["decision"])
        self.draft.write_text(REVISION, encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        self.assertFalse(self.receipts())

    @unittest.skipIf(os.environ.get("PATENT_TEST_OFFLINE")=="1", "隔离测试禁用外部终端，另测命令注册及实际 Python 入口")
    def test_registered_commands(self):
        self.session = "shell"
        self.configured_shell = True
        self.start()
        self.submit(DECISION)
        self.assertIn("油槽", load(self.ledger)["events"][0]["decision"])
        self.draft.write_text(REVISION, encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        self.assertFalse(self.receipts())

    def test_capture_deduplicate_inherit_and_isolate(self):
        self.submit(DECISION)
        self.submit(DECISION)
        self.turn = "turn-2"
        self.submit(DECISION)
        events = load(self.ledger)["events"]
        self.assertEqual(len(events), 1)
        self.assertIn(dict(kind="forbid", scope="claims", terms=["油槽"]), events[0]["rules"])
        before = self.ledger.read_bytes()
        self.turn = "turn-3"
        self.submit("请帮忙优化论文摘要，删除虚构排除词甲。")
        self.turn = "turn-4"
        self.submit("仅审查不改稿，不留记录，专利稿全文禁用“虚构排除词乙”。")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.session = "B"
        context = self.start()
        self.assertTrue(any(x in context for x in ("油槽", events[0]["id"], "ledger.json", "review.json")), context)
        for p in self.root.rglob("*"):
            if p.is_file():
                for text in ("虚构排除词甲", "虚构排除词乙", DECISION):
                    self.assertNotIn(text.encode(), p.read_bytes(), str(p))
        self.assertFalse(self.receipts())

    def test_edited_without_calling_workflow(self):
        self.submit(DECISION)
        self.draft.write_text(ORIGINAL.replace("包括挡块", "包括油槽、挡块"), encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        scan = load(self.report)
        self.assertTrue(any(r["status"] == "fail" and r["kind"] == "forbid"
                            for r in scan["regressions"]), scan)
        self.assertNotEqual(self.stop(retry=True).get("decision"), "block")
        self.assertFalse(self.receipts())

    def test_missing_or_forged_review(self):
        self.submit(DELIVERY)
        self.assertEqual(self.stop().get("decision"), "block")
        forged = {"status": "reviewed", "items": [], "answers": [], "blockers": [],
                  "fingerprint": load(self.report)["fingerprint"]}
        for p in (self.answers, self.report):
            p.write_text(json.dumps(forged), encoding="utf8")
        self.assertNotEqual(self.stop(retry=True).get("decision"), "block")
        self.assertFalse(self.receipts())

    def answer_revision(self):
        self.assertEqual(self.draft.read_text("utf8"), REVISION)
        scan = load(self.report)
        self.assertEqual(scan["blockers"], [])
        self.assertCountEqual([i["id"] for i in scan["items"]], [r[0] for r in REVIEW])
        rows = [dict(id=k, verdict="na" if k in ("formula", "visuals") else "pass",
                     evidence=evidence, finding=finding) for k, evidence, finding in REVIEW]
        question = next(x for x in scan["items"] if x["id"] == "six.scenario")
        rows[-1]["scenarios"] = [dict(kind="symbolic", markers=list(question["markers"]),
            scene="折叠纸片时边缘偏移", principle="接触反力限制纸片向挡块方向移动",
            availability="动作开始前纸张位于压板行程内，不依赖后续测量",
            constraints="行程覆盖接触点，纸张受力未屈曲，且挡块不松动",
            chain="压板带动纸片抵靠挡块，凸缘限制上翘", boundary="移去挡块后失去对向支承",
            crosscheck="若纸张已翘起并脱离接触区域，移动压板也不能保证定位",
            conclusion="只说明接触条件下的运动约束，不推断定位精度",
            sources=[dict(ref="draft", role="design", locator="实施例一", quote="压板朝向挡块移动，将纸片压紧在挡块上。")],
            reachable=True, causal=True, consistent=True, values={}, steps=[])]
        # Synthetic paper-feeder fixture only. Exact audit IDs are asserted separately.
        fields = dict(locator="权利要求1的机构名称", inspection="逐字核对实施例一的配合关系", action="保留原稿对纸张限位的表述",
            facts="仅有机械定位描述，无实测精度",invention="通过约束运动路径减少偏移",model="活动件受力移动并接触纸张",rights="保留两部件之间的配合关系",
            support="实施例一给出压板与挡块配合动作",disclosure="送纸动作可按该实例执行",delivery="仅对本例合稿的机械名称作比对",
            feature="送纸时压板与挡块配合完成限位",example="实施例一以纸张为作用对象",step="先接触纸张再完成定位",effect="限制了送纸时的横向偏移",
            inherited="权项一独立，无引用项",difference="限定了活动件与限位件的配合",fallback="加入挡块凸缘，排除没有凸缘的平面挡块",
            scope="截至2024-01-01在模拟库检索挡块 AND 纸张限位",
            source="模拟资料《纸张限位》2023年第1页已核原文，仅公开挡块",
            transfer="同义词定位和相邻折页装置未给出加入压板的动机",
            mechanism="压板移动时与挡块配合压紧纸片，完成限位",
            boundary="纸张离开压板作用范围时限位失效",
            conflict="限位本身易实现，压板与挡块配合缺乏结合动机",
            decision="保留压板会排除其他主动送纸件，本例只评价该配合",
            links="权项一的定位件在实施例一仍有记载",result="修改后没有增加新的定位方向")
        for entry in rows:
            if entry["id"].startswith("six."):
                keys=next(q for q in scan["items"] if q["id"]==entry["id"]).get("review_fields",{}).get("audit",{})
                if keys:entry["audit"]={field:fields[field] for field in keys}
        route = next(row for row in rows if row["id"] == "six.prefile.route.1")
        route["reserve"] = dict(
            inventory="实施例一还记载挡块上缘的凸缘，压板和凸缘同时限位，单独的压辊未列入该实施例。",
            gap="", paths=[dict(
                parent=0, objection="假设模拟文献《纸张限位》第1页的挡块可直接配合常规压板。",
                claim="一种纸片定位装置，其特征在于，包括挡块和朝向所述挡块移动的压板，挡块的上缘设有向压板延伸的凸缘。",
                citations=[dict(locator="实施例一", quote="挡块的上缘设有向压板延伸的凸缘，凸缘限制纸片上翘。",
                                feature="挡块的上缘设有向压板延伸的凸缘")],
                combination="挡块、压板和挡块上缘的凸缘位于实施例一的同一定位装置中。",
                difference="凸缘约束纸片上翘，压板约束纸片沿水平方向移动。",
                retained="采用上缘凸缘的折页定位器", lost="平面挡块夹纸装置",
                bypass="可将压纸辊独立安装在挡块之外。",
                second_objection="普通挡边上的加强筋是否已给出凸缘结构的启示？",
                response="需比较加强筋位置，背向纸面的加强筋无法向压板一侧遮挡纸片上缘。",
                supported=True, distinct=True, useful=True)])
        rows[0]["reading"] = dict(mode="self", problem="折叠时纸片容易偏移",
            choice="挡块限位，只有挡块不能主动压紧", effect="实施例一中压板把纸片压紧在挡块上",
            match="同一上下文自查，动作主体一致，未引入额外效果。")
        rows[4]["scope_review"] = dict(core="压板与挡块配合压紧纸片，移除压板不能主动压紧",
            alternative="改为吸附定位失去挡块和压板配合，不符合本项", support="实施例一压板相对挡块移动",
            prior_art="模拟文献第1页未写压板配合", choice="按已披露的压紧关系保留，未对外部文献作判断")
        data = dict(fingerprint=scan["fingerprint"], answers=rows)
        self.answers.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        return data

    def test_release_and_refuse_stale_answers(self):
        self.submit(DELIVERY)
        self.draft.write_text(REVISION, encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        data = self.answer_revision()
        result = self.stop(retry=True)
        self.assertNotEqual(result.get("decision"), "block", result)
        receipts = self.receipts()
        self.assertEqual(len(receipts), 1, result)
        receipt = load(receipts[0])
        archived = load(receipts[0].parent / "answers.json")
        self.assertEqual(archived["answers"][0]["reading"], data["answers"][0]["reading"])
        self.assertEqual(archived["answers"][4]["scope_review"], data["answers"][4]["scope_review"])
        template = load(self.work / "answers.template.json")
        def reserve_of(record):
            return next(a["reserve"] for a in record["answers"] if a["id"] == "six.prefile.route.1")
        self.assertEqual(reserve_of(archived), reserve_of(data))
        self.assertIn("paths", reserve_of(template))
        self.assertEqual(set(template["answers"][0]["reading"]), set(data["answers"][0]["reading"]))
        self.assertEqual(receipt["fingerprint"], data["fingerprint"])
        self.assertEqual(receipt["status"], "reviewed")
        self.assertTrue(receipt["reserve"]["verified"])
        self.assertTrue(receipt["scenario"]["verified"])
        self.assertEqual(archived["answers"][-1]["scenarios"], data["answers"][-1]["scenarios"])
        self.assertEqual(receipt["reserve"]["grade"], "B")
        reviewed = self.draft.read_bytes()
        self.assertEqual(receipt["draft"][self.draft.name], hashlib.sha256(reviewed).hexdigest())
        snapshot = receipts[0].parent / "draft" / self.draft.name
        self.assertEqual(snapshot.read_bytes(), reviewed)
        self.turn = "turn-2"
        self.submit(DELIVERY)
        self.draft.write_text(REVISION.replace("朝向挡块移动", "背离挡块移动"), encoding="utf8")
        self.answers.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        self.assertEqual(self.stop().get("decision"), "block")
        self.assertNotEqual(load(self.report)["fingerprint"], data["fingerprint"])
        self.assertEqual(self.receipts(), receipts)
        self.assertEqual(snapshot.read_bytes(), reviewed)

    def test_cross_session_mismatch_and_second_authorization(self):
        self.submit(DELIVERY)
        self.draft.write_text(REVISION, encoding="utf8")
        first = self.stop()
        self.assertEqual(first.get("decision"), "block")
        initial = self.answer_revision()
        self.session = "B"
        self.start()
        self.stop()
        self.assertFalse(self.receipts())
        self.session = "A"
        self.turn = "continuation"
        self.submit(first["reason"])
        result = self.stop(retry=True)
        self.assertEqual(len(self.receipts()), 1, result)
        self.turn = "turn-2"
        self.submit(DELIVERY)
        self.assertEqual(self.stop().get("decision"), "block")
        current = self.answer_revision()
        self.assertNotEqual(current["fingerprint"], initial["fingerprint"])
        result = self.stop(retry=True)
        self.assertEqual(len(self.receipts()), 2, result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
