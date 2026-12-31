# Drafting technical disclosures and claim strategies

Use this reference for invention selection, application splitting, technical disclosure documents, claims, embodiments, algorithms, interfaces, or numerical parameters.

技术交底书按[九章结构](disclosure.md)整理全文。下列技术问题、替代方案、证据与保护范围分析分别归入相应章节，不扩充为另一套目录。正式申请文本按申请文件规则编写。

## Select the inventive spine

初稿先复用[实际问题](project-intake.md#problem-and-material-check)与[路线取舍](invention-selection.md)的已有结论。用一句话概括发明主线，写明在什么技术条件下，采取何种操作或结构，如何作用于技术对象，产生什么直接效果。

If this sentence contains several “and independently also” branches, test whether separate applications are warranted. Each split direction must have its own complete input–mechanism–output–effect chain and its own closest-prior-art comparison.

## Problem and innovation matrix

在原有问题与创新点对照中，按实际内容区分核心构思、支撑机制、特定工况下的改进和可替换的实现细节。允许一项手段承担多种作用，无需凑齐层级。用户指定的问题标签保持原样。每行写清具体设计约束或原有做法的局限、区别手段改变的操作或结构、直接效果如何缓解原问题。按[证据状态](evidence.md)区分实测、计算、拟议方案、配置值、验收标准与未知。归于某篇文献的局限须有原文依据。

以实际用途决定篇幅，以[保护范围](claim-coverage.md)确定权项限定。主问题和核心构思应覆盖独立权利要求的主线。一般将可选实现置于从属项、实施例或后备方案。简述的特征仍可能是某条权项的必要限定，不能按叙述层级自动增删或下放。

## 从技术手段写到实际价值

把取舍理由写进申请正文。背景交代原有做法在哪一步受限、造成什么后果。发明内容解释为何选择该手段，沿关键操作写到中间量或状态的变化、最终输出和实际用途。实施例选用能看出该区别的工况，说明作用成立的条件、伴随代价或失效情形。逐项定位正文依据，避免关键解释只出现在内部答卷中。

详述影响实施或效果成立的分工、接口和边界。常规步骤、附加分支和对照方法写到足以理解与复核即可。若删去某项细节会妨碍实施、改变比较结论或遗漏必要限定，则保留。按委托范围修改，权利要求中不插入选择动机或实验评价。

## Claims architecture

按保护对象逐项确定必要特征。对信号处理、算法与控制方法，先指明技术对象、实际可得的输入和数据对应关系，再写清区别操作怎样改变输出及其用途。模型预测参数、求解器计算结果、设备执行动作应各有明确主体。仅在说明书支持相应范围时作功能性概括。

涉及多阶段方案时，按材料选取下列环节。求解可以发生在训练或实际使用中，独立评价可以发生在系统之外。表格顺序不规定操作时序。

| 环节 | 需要说明的关系 | 易引入的错误限定 |
|---|---|---|
| 训练 | 哪些样本用于计算、哪些用于损失，哪些量固定、哪些量更新，保存什么 | 将训练所需的完整数据或反馈写成使用条件 |
| 实际使用 | 当时可得的输入、保存的参数、预测量及去向 | 要求每次使用时重新训练或取得评价标签 |
| 求解 | 输入如何确定问题，哪些参数改变方程，哪些只改变计算过程，怎样得到输出 | 将某种可替换算法、精度或迭代次数写成共同条件 |
| 评价 | 用什么对象、基准和指标评价，是否实际改变后续操作 | 把独立测试写成在线反馈，混用选模数据和测试数据 |

根据[技术决策](technical-decisions.md)区分共同步骤、并列替代路径和附加步骤。只有确实参与技术作用时，才加入对象标识、风险规则、接口、反馈或审计。检查一条路径能否独立实施，再按[权项覆盖核对](claim-coverage.md)检查父项限定是否意外排除另一条路径。

For a device, define the necessary components and their relationships. For a material, define the relevant constituents, ranges or structure. For a process, identify the operations and conditions that produce the stated outcome. Choose the subject matter from the disclosure.

For each proposed independent feature, map `feature → why necessary → disclosure paragraph → implementation step, structure or condition`. Add a figure and reference numeral when a corresponding drawing exists. Resolve missing support before using the feature in final claims. Draft corresponding system, electronic-device and storage-medium claims within the requested scope where the disclosure supports each form. Place optional implementations in supported dependent claims or embodiments.

## Parameters and evidence

Even when a complete embodiment is requested, use a numerical setting only when its source or derivation and its fit to the operating conditions can be checked. Explain how the parameter is set, what it controls and when it fails. If a necessary setting cannot be determined, identify the missing basis.

Keep specifications and observations separate. For an automatic processing rate, check which events count in the numerator and denominator.

- Quote an acceptance threshold only from the applicable specification or a confirmed requirement.
- Report an achieved rate only from corresponding records for the stated period, population and system version.

按[技术效果与证据核对](evidence.md)记录每项效果的依据及适用条件。旧稿中的数据要回到实际实施版本核对，再判断能否沿用。

## Embodiment sufficiency

An embodiment may describe a concrete proposed implementation before any software, prototype, trained model or experiment exists. Explain how the technical steps or structures cooperate and why the result follows under the stated conditions. Use a design walkthrough, established principle or derivation when appropriate. Record engineering maturity separately and describe predicted effects as predictions. For a scheme or effect that can only be established through experiments, identify the necessary evidence and the affected scope using [legal-baseline.md](legal-baseline.md).

给出至少一条从输入、部件或材料到技术结果的可实施路径。沿上述各适用环节写明输入来源、所需时空对应关系、各操作的输出及后续用途。若设计包含冲突处理、失败回退、校准或反馈，写明触发条件与具体处理。区分允许的替代方式和实际用于产生所列数据的方式。

For mechanical, electronic or material inventions, use applicable details such as component geometry and connections, tolerances, operating limits, composition, process order, processing windows and measurement conditions. Add software or feedback details where they are part of the design.

涉及公式时定义符号、单位和适用条件。涉及约束求解时交代可行域、判定条件及材料支持的异常处理。按[公式取舍与技术公开复核](formula-review.md)检查关键关系、边界及改写后的技术含义。

## Walk through the mechanism

按[技术机制核查](mechanism-review.md)选取能够区分不同实现的输入或工况，检查关键特征是否实际参与所述效果。

For an ordered rule, record its inputs, the conditions in evaluation order, whether a match terminates processing, tie or failure behavior and the output. Step through a normal case and a conflicting, boundary or failure case that could change the result. For a mechanical or material invention, use a relevant physical or process limit. Compare the result against the embodiment, claim outline, figures and stated effect. If interpretations produce different outputs, record each and keep the affected design open pending confirmation. In a read-only audit, cite the conflicting passages and show the expected result under the stated rule.

Distinguish an effect guaranteed by the structure within stated preconditions, a calculated example, a predicted effect and a measured outcome. Follow [场景与算例核验](scenario-review.md). Derive feasible conditions from first principles before choosing an example. Trace each input to its source and check that it is available when used. Without supported values, use a conditional derivation or walk through the design in words. Never invent a scenario or data to complete an example.

## Software and algorithmic features

Identify which feature changes a technical operation, such as validation before a database write, a state transition with a defined trigger, resource allocation with a defined input and output, or a device command. Explain which observable checks support the asserted effect. Flag contributions that rest on evaluation, ranking or management rules without a supported technical link. Assess eligibility and scope risks from the actual disclosure and verified official sources. Include hardware or a device control loop only when supported or explicitly confirmed as a proposed design.

For evidence processing, distinguish a valid locator, a relevant text match and an evidentiary link to the assertion. Review a counterexample where the same terms occur but the cited text gives a different or opposing result. Describe a scoring heuristic using its actual definition and assumptions.

## Final audit

Reject or revise language that:

- makes the technical effect broader than the mechanism;
- hides a required feature only in a figure;
- introduces an algorithm or threshold in a claim without descriptive support;
- confuses a customer, contract, or approval rule with a technical mechanism;
- relies on “智能、精准、显著、实时” without a defined operation or metric;
- uses inconsistent names for the same material, event, model output, or action.

## 通用原理、具体实施与结果分析

申请稿与技术交底书均按段落功能起草和复核，合稿、分件、图表和源稿同步。先写清输入、必要关系、操作和输出。更换场景、样本、尺寸或求解器后仍成立的机制，应脱离本次试验独立表述。独立项仅保留经省略、替代、创造性及支持性核对后需要的特征。不可只因带数字就删除必要范围或从属项限定。

背景说明已有技术及其困难。申请稿在发明内容、交底书在方案及原理部分阐明共性机制。将样本划分、布置、批次采样、实现参数和求解次数放在具体实施例并注明适用范围。结果先交代对照条件及观测，再解释可能原因、假设和局限。区分换位置与换方法等不同对照。对特定现象的理论解释随对应结果，支撑方法成立的普适理论保留在原理处。效果概述可引用有依据的结果。无实验不强设结果章节，不虚构数据。允许在同一实施例内分段说明。

提交前对申请合稿、说明书、权利要求和交底书分别运行 check_form.py，核对 L0 至 L7，按所报位置追溯前后文。未定位、未命中仍须人工复核，记录保留理由或移动位置。不要自动删除、增补实验或修改保护范围。

### 版本重排与复核

先从通用原理说明输入、必要关系和输出，再把可替换的网络层、激活、求解精度、插值、损失归一化和数值保护放到具体实施例。原理公式优先，分支公式随分支，结果解释紧随相应对照。明确已测、推导及预期。一次前向覆盖多个频点等能力须附实现条件。独立权项、从属退守和实施例分别判断。L4 仅提示复核，不自动删除必要特征，禁止仅为通过检查而移动内容。

以本项目最近一次明确约定确定一条样本的含义。分开核算采集单位、存储通道、目标复用、数据隔离和统计单位。不同项目不共享具体数量。L5 按当前稿目录或上级的 patent-counts.json 复核，换数据集时核实来源再更新约定。普通项目无约定则人工核对。不可把数据规模改写成另一种实验划分。

修订时用 check_form.py 当前稿 --previous 同类旧稿 分别核对申请稿和交底书。L6 核对编号缺失、重复。L7 根据公式主体对照重排前后，检查仍引用旧号的相同语境及紧邻公式的解释。重新编排须逐处复核正文、表格、图注和源稿，外部文献原编号保持不变。机器未命中不代表语义一致。按委托逐项核对权利要求文字、公式可编辑性、公开内容去向、实验表及结论，注明未验证项。
