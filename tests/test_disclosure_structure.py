"""Portable nine-part disclosure checks. Real patent materials are not fixtures."""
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
## 四、本发明所要解决的技术问题
在连续测距时如何避免手动调节造成的间距偏差。
## 五、本发明的技术方案
### 5.1 应用场景与总体思路
在纸盒定位时根据间距驱动挡块。
### 5.2 系统框图及总体架构
图1 间距调节器系统框图
```mermaid
flowchart LR
 A[测距头] --> B[驱动器] --> C[挡块]
```
### 5.3 各模块的功能及关联关系
测距头将间距发送给驱动器，驱动器根据误差移动挡块。
### 5.4 方法执行流程
先读取距离，再输出位移。
### 5.5 核心技术原理及实现方法
根据偏差的方向确定挡块移动方向。
### 5.6 关键参数、公式及约束条件
误差阈值根据测距精度确定。
## 六、具体实施方式
### 6.1 具体实施例
先安装测距头，再根据偏差驱动挡块，到位后停止。
### 6.2 其他实施例
改变测距头安装位置，保持测量方向。
### 6.3 可替代技术方案
用光学探头替换接触探头，保持距离输出接口。
### 6.4 替代方案的适用条件及差异
在表面反光条件下，光学测距误差可能增大。
## 七、本发明的有益效果
### 7.1 技术措施与作用机理
通过反馈使驱动器随间距变化调整位移。
### 7.2 相对于现有技术的技术效果
相比手动调节，预期减少重复定位。
## 八、本发明的技术关键点及欲保护点
核心是根据测距反馈驱动挡块调节间距，探头类型为可选实现。
## 九、附图及附图说明
图1为间距调节器系统框图。
"""


def statuses(text, kind="disclosure", layout=None):
    rep = form.Report()
    form.check_all(text, {"kind": "text"}, None, None, rep, kind, layout)
    return {item.split()[0]: level for level, item, *_ in rep.rows if item.startswith("D")}


class DisclosureStructure(unittest.TestCase):
    def test_layers(self):
        form.test_placement()

    def test_installed_word(self):
        form.test_disclosure_layout()

    def test_md_and_auto(self):
        for kind in ("disclosure", "auto"):
            self.assertEqual(statuses(DRAFT, kind), {f"D{i}": "PASS" for i in range(1,20)})

    def test_missing_duplicate_empty_and_out_of_order(self):
        for text in (DRAFT.replace("九、附图及附图说明", "简述"),
                     DRAFT + "\n## 九、附图及附图说明\n正文。",
                     DRAFT + "\n## 十、其他事项\n正文。",
                     DRAFT.replace("间距调节器", ""),
                     DRAFT.replace("本发明的有益效果", "#").replace("本发明的技术关键点及欲保护点", "本发明的有益效果").replace("七、#", "六、本发明的技术关键点及欲保护点")):
            self.assertEqual(statuses(text)["D1"], "FAIL")

    def test_limitation_cannot_be_a_heading_or_claim_in_table_alone(self):
        self.assertEqual(statuses(DRAFT.replace("手动调节时难以连续测量间距。", ""))["D2"], "WARN")

    def test_empty_misplaced_wrong_kind_and_incomplete_table(self):
        for text in (DRAFT.replace(TABLE, ""), DRAFT.replace(TABLE, "") + TABLE,
                     DRAFT.replace("已公开的做法", "平均误差"),
                     DRAFT.replace("通过位移反馈调节间距", ""),
                     DRAFT.replace(TABLE, TABLE.rsplit("\n", 1)[0])):
            self.assertEqual(statuses(text)["D3"], "FAIL")

    def test_invention_sections_are_scoped(self):
        for text in (DRAFT.replace("方法执行流程", "流程"),
                     DRAFT.replace("根据偏差的方向确定挡块移动方向。", ""),
                     DRAFT.replace("核心技术原理及实现方法", "方法执行流程"),
                     DRAFT.replace("### 5.4 方法执行流程", "") + "\n### 方法执行流程\n装配。"):
            self.assertEqual(statuses(text)["D13"], "FAIL")

    def test_custom_old_and_formal(self):
        old = "发明构思稿\n部件说明"
        self.assertNotIn("FAIL", statuses(old, "auto").values())
        self.assertEqual(statuses(old, layout="review")["D1"], "WARN")
        self.assertNotIn("FAIL", statuses(old, layout="review").values())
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
