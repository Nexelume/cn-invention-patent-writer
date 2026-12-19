"""Portable seven-part disclosure checks. Real patent materials are not fixtures."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_form as form

TABLE = """| 来源与技术路线 | 已公开的做法 | 现有局限与本发明的区别 |
| :--- | --- | ---: |
| 示例文献甲 | 手动设定间距 | 通过位移反馈调节间距 |"""
DRAFT = f"""# 发明专利技术交底书
## 一、发明名称
间距调节器
## 二、技术领域
本发明涉及机械定位。
## 三、背景技术
### （一）现有技术及其不足
手动调节时难以连续测量间距。
### （二）现有技术对比表
{TABLE}
## 四、发明内容
### 4.1 方案组成与总体架构
测距头与驱动器连接。
### 2．核心技术原理与算法
把实测间距与给定间距相减。
### （三）实施流程示例
根据偏差移动挡块。
## 五、关键保护点
根据实测偏差调节挡块位置。
## 六、技术优势
减少手动调整。
## 七、附图说明
图1为挡块与测距头的相对位置示意图。
"""


def statuses(text, kind="disclosure", layout=None):
    rep = form.Report()
    form.check_all(text, {"kind": "text"}, None, None, rep, kind, layout)
    return {item.split()[0]: level for level, item, *_ in rep.rows if item.startswith("D")}


class DisclosureStructure(unittest.TestCase):
    def test_installed_word(self):
        form.test_disclosure_layout()

    def test_md_and_auto(self):
        for kind in ("disclosure", "auto"):
            self.assertEqual(statuses(DRAFT, kind), {f"D{i}": "PASS" for i in range(1, 5)})

    def test_missing_duplicate_empty_and_out_of_order(self):
        for text in (DRAFT.replace("七、附图说明", "简述"),
                     DRAFT + "\n## 七、附图说明\n正文。",
                     DRAFT + "\n## 八、其他事项\n正文。",
                     DRAFT.replace("间距调节器", ""),
                     DRAFT.replace("技术优势", "#").replace("关键保护点", "技术优势").replace("六、#", "六、关键保护点")):
            self.assertEqual(statuses(text)["D1"], "FAIL")

    def test_limitation_cannot_be_a_heading_or_claim_in_table_alone(self):
        self.assertEqual(statuses(DRAFT.replace("手动调节时难以连续测量间距。", ""))["D2"], "FAIL")

    def test_empty_misplaced_wrong_kind_and_incomplete_table(self):
        for text in (DRAFT.replace(TABLE, ""), DRAFT.replace(TABLE, "") + TABLE,
                     DRAFT.replace("已公开的做法", "平均误差"),
                     DRAFT.replace("通过位移反馈调节间距", ""),
                     DRAFT.replace(TABLE, TABLE.rsplit("\n", 1)[0])):
            self.assertEqual(statuses(text)["D3"], "FAIL")

    def test_invention_sections_are_scoped(self):
        for text in (DRAFT.replace("实施流程示例", "流程"),
                     DRAFT.replace("把实测间距与给定间距相减。", ""),
                     DRAFT.replace("核心技术原理与算法", "实施流程示例"),
                     DRAFT.replace("### （三）实施流程示例", "") + "\n### 实施流程示例\n装配。"):
            self.assertEqual(statuses(text)["D4"], "FAIL")

    def test_custom_old_and_formal(self):
        old = "发明构思稿\n部件说明"
        self.assertNotIn("FAIL", statuses(old, "auto").values())
        self.assertEqual(set(statuses(old, layout="review").values()), {"WARN"})
        self.assertEqual(set(statuses(old, layout="custom").values()), {"SKIP"})
        self.assertEqual(statuses(form.DEMO_BAD, "application"), {})

    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.md"
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPTS/"check_form.py"),
                   str(path), "--kind", "disclosure", "--quiet"]
            for source, extra, expected in ((DRAFT, [], 0), (DRAFT.replace(TABLE, ""), [], 1),
                                            ("构思稿", ["--disclosure-layout", "review"], 0),
                                            ("校方定制", ["--disclosure-layout", "custom"], 0)):
                path.write_text(source, encoding="utf8")
                result = subprocess.run(cmd + extra, capture_output=True, text=True, encoding="utf8")
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
