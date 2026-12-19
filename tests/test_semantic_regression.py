"""Paired revision fixtures. Positive tags are prompts, never findings of scope."""

from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_delta as delta


class RevisionSignals(unittest.TestCase):
    def check(self, scope, before, after, *, want=(), avoid=()):
        rows = delta.compare({scope: before}, {scope: after})
        tags = [tag for row in rows for tag in row["tags"]]
        for word in want:
            self.assertTrue(any(word in tag for tag in tags), (word, rows))
        for word in avoid:
            self.assertFalse(any(word in tag for tag in tags), (word, rows))
        return rows

    def test_new_leading_reference_and_dependent_chain(self):
        before = ("1. 一种控制方法，提取特征并向执行器输出控制量。\n"
                  "2. 一种训练方法，提取特征并将梯度回传。\n"
                  "3. 根据权利要求2所述的训练方法，批量更新参数。")
        after = before.replace("一种训练方法，提取特征", "根据权利要求1所述的训练方法，提取特征")
        rows = self.check("claims", before, after, want=("新增项首引用", "从属项继承影响"))
        self.assertEqual(rows[-1]["before"], rows[-1]["after"])
        self.assertIn("权利要求3", rows[-1]["location"])
        self.check("claims", after, before, want=("移除项首引用",), avoid=("新增项首引用",))

    def test_body_reference_is_not_automatically_inheritance(self):
        before = "2. 一种训练方法，提取特征并更新参数。"
        after = "2. 一种训练方法，采用权利要求1所述的特征提取方式并更新参数。"
        self.check("claims", before, after, want=("新增正文引用",), avoid=("新增项首引用",))
        self.check("claims", after, after.replace("权利要求1", "权利要求3"),
                   want=("权利要求引用变化",), avoid=("新增正文引用", "新增项首引用"))

    def test_concrete_implementation_in_independent_claim(self):
        for generic, specific in (("激活函数", "非恒定径向激活函数"),
                                  ("驱动件", "步进电机"), ("连接方式", "激光焊接"),
                                  ("迭代法", "共轭梯度法")):
            with self.subTest(specific=specific):
                a = "1. 一种处理方法，采用" + generic + "。"
                b = a.replace(generic, specific)
                self.check("claims", a, b, want=("独立项新增", specific[:4], "替代方案"))
                self.check("claims", b, a, want=("独立项移除", "说明书支持"))
                for prefix in ("例如采用", "可以采用", "无需采用", "不采用", "采用其他方式或"):
                    self.check("claims", a, b.replace("采用", prefix), avoid=("独立项新增",))
                dep = "2. 根据权利要求1所述的方法，采用"
                self.check("claims", dep + generic, dep + specific, avoid=("独立项新增",))
                self.check("specification", "本例采用" + generic, "本例采用" + specific,
                           avoid=("独立项新增",))

    def test_scope_of_training_or_calibration_settings(self):
        for broad, narrow in (("多个声学场景", "多个房间"), ("多场景", "跨房间"),
                              ("不同的工况", "多个车间")):
            a = "1. 一种方法，在" + broad + "下采集样本。"
            b = a.replace(broad, narrow)
            self.check("claims", a, b, want=("条件具体化", "排除同一场所"))
            self.check("claims", b, a, want=("概括为多场景", "公开依据"))
            self.check("claims", a, a + "例如在" + narrow + "下采样。", avoid=("条件具体化",))
            self.check("specification", "实施例在" + broad, "实施例在" + narrow, avoid=("条件具体化",))
        self.check("claims", "1. 多个场景训练。", "1. 同一房间内多个场景训练。",
                   avoid=("条件具体化", "概括为多场景"))

    def test_direct_reparenting_adds_or_drops_inherited_conditions(self):
        a = ("1. 一种处理方法，提取特征。\n2. 根据权利要求1所述的方法，采用卷积层。\n"
             "3. 根据权利要求2所述的方法，采用径向激活。\n"
             "4. 根据权利要求1所述的方法，取算术平均。\n"
             "5. 根据权利要求4所述的方法，存储结果。")
        b = a.replace("1所述的方法，取", "3所述的方法，取")
        rows = self.check("claims", a, b, want=("新增继承限定涉及权利要求3、2", "从属项继承影响"))
        self.assertEqual(rows[-1]["before"], rows[-1]["after"])
        self.check("claims", b, a, want=("移除继承限定涉及权利要求3、2",))
        self.check("claims", a, a.replace("1所述的方法，取", "1或3所述的方法，取"),
                   want=("不合并择一引用",), avoid=("新增继承限定",))
        self.check("claims", a, a.replace("1所述的方法，取", "5所述的方法，取"),
                   want=("引用链有分支或不完整",), avoid=("新增继承限定",))
        self.check("claims", "1. 一种夹具。\n2. 根据权利要求1所述的夹具，设有夹爪。",
                   "2. 一种夹具。\n3. 根据权利要求2所述的夹具，设有夹爪。",
                   avoid=("新增继承限定", "移除继承限定"))
        self.check("claims", "3. 一种设备，执行权利要求1所述的方法。",
                   "3. 一种设备，执行权利要求2所述的方法。", avoid=("继承限定",))

    def test_words_containing_direction_or_negation(self):
        for noun in ("非恒定径向激活", "非线性复数编码", "搜索方向", "传递函数行向量",
                     "轴向位移", "方向向量", "向量乘积"):
            with self.subTest(noun=noun):
                self.check("claims", "1. 一种方法，处理数据。", f"1. 一种方法，处理{noun}。",
                           avoid=("否定或排除", "数据流向"))
        for term in ("并非线性", "不使用", "禁止", "非零", "非负"):
            self.check("all", "特征保持。", term + "特征保持。", want=("否定或排除",))
        self.check("claims", "1. 由甲向乙供电。", "1. 由乙向甲供电。", want=("数据流向",))
        self.check("claims", "1. 甲向乙发送指令。", "1. 乙向甲发送指令。", want=("数据流向",))

    def test_definition_becomes_explicit_recalculation(self):
        before = "3. 一种求解方法，残差为右端向量减去矩阵与当前解的乘积所得的向量。"
        after = ("3. 一种求解方法，每次迭代包括以下步骤，\n"
                 "（a）用右端向量减去矩阵与当前解的乘积，得到本次残差。")
        self.check("claims", before, after, want=("排除递推",))
        self.check("claims", before, "3. 一种求解方法，每次迭代必须重新计算残差。",
                   want=("排除递推",))
        self.check("specification", "偏差定义为两次测量值之差。", "每轮均需计算偏差。", want=("排除递推",))

    def test_recursive_or_optional_evaluation(self):
        before = "残差为向量与乘积之差。"
        for new in ("每次迭代中，残差为右端向量与矩阵乘积之差。",
                    "每次迭代通过递推关系更新残差。",
                    "每次迭代无需重新计算残差。",
                    "每次迭代可以重新计算残差。",
                    "每次迭代必须重新计算步长，残差可递推更新。",
                    "初始时重新计算残差。"):
            with self.subTest(new=new):
                self.check("specification", before, new, avoid=("排除递推",))

    def test_optional_required_and_negation(self):
        for phrase in ("必须安装", "需要安装", "安装"):
            with self.subTest(phrase=phrase):
                self.check("claims", "1. 一种装置，可以安装夹具。", "1. 一种装置，" + phrase + "夹具。",
                           want=("可选变必要",))
        self.check("claims", "2. 必须安装夹具。", "2. 可以安装夹具。", want=("必要变可选",))
        for new in ("无须安装夹具。", "不需要安装夹具。", "不必安装夹具。", "并非必须安装夹具。"):
            self.check("all", "可以安装夹具。", new, avoid=("可选变必要",))

    def test_binding_and_coverage(self):
        self.check("claims", "1. 用同一组测点拟合与校准。", "1. 用测点拟合与校准。", want=("同一对象",))
        self.check("claims", "1. 仅在初始化时读取参考值。", "1. 在初始化时读取参考值。", want=("仅限",))
        self.check("claims", "1. 仅用甲设计，用乙验证。", "1. 用甲设计，仅用乙验证。", want=("仅限",))
        self.check("claims", "1. 部分位置用于估计，全部位置用于评价。", "1. 全部位置用于估计，部分位置用于评价。",
                   want=("全部与部分",))
        self.check("all", "可用同一组样本。", "还可用同一组样本。", avoid=("同一对象", "全部与部分"))
        self.check("claims", "3. 至少一个分支。", "3. 至少1个分支。", avoid=("全部与部分",))
        self.check("claims", "4. 累加两部分梯度，一部分经甲，另一部分经乙。",
                   "4. 累加经甲和经乙回传的梯度。", avoid=("全部与部分",))

    def test_sequence(self):
        self.check("claims", "2. 先复制，再屏蔽，随后选取。", "2. 先屏蔽，再复制，随后选取。",
                   want=("步骤顺序",))
        self.check("claims", "2. 复制；屏蔽；选取。", "2. 屏蔽，复制，选取。", want=("步骤顺序",))
        self.check("claims", "2. 先复制，再屏蔽。", "2. 先复制，\n再屏蔽。", avoid=("步骤顺序",))

    def test_different_comparisons(self):
        self.check("all", "固定模型，改变布置，比较误差。", "固定布置，改变模型，比较误差。",
                   want=("评价条件",))
        self.check("all", "按房间计算平均误差。", "按样本计算平均误差。", want=("统计口径",))
        self.check("specification", "计算独立监测点的误差。", "计算训练点的误差。", want=("评价条件",))
        self.check("all", "对测试集计算误差。", "对测试集计算平均误差。", avoid=("因果判断",))

    def test_attribution_and_limits(self):
        old = "试验中，误差降低。"
        for new in ("换用夹具导致误差降低。", "误差降低归因于尺寸变化。", "试验证明升温提高了强度。"):
            self.check("all", old, new, want=("因果判断",))
        for new in ("试验中，误差下降。", "无法据此将误差降低归因于尺寸。", "这可能导致误差增加。",
                    "未证明该部件提高精度。", "尚未验证是否由尺寸变化导致。", "换用夹具不会导致误差降低。"):
            with self.subTest(new=new):
                self.check("all", old, new, avoid=("因果判断",))

    def test_no_drift_on_normalized_line_endings(self):
        x = "1. 一种装置，使用同一组测点。\n2. 根据权利要求1所述的装置。"
        self.assertEqual(delta.compare({"claims": x}, {"claims": x.replace("\n", "\r\n")}), [])


if __name__ == "__main__":
    unittest.main()
