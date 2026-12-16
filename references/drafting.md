# Drafting technical disclosures and claim strategies

Use this reference for invention selection, application splitting, technical disclosure documents, claims, embodiments, algorithms, interfaces, or numerical parameters.

## Select the inventive spine

Write the invention in one sentence:

> Under [technical condition], apply [necessary structure or operation] to [technical object] via [mechanism], producing [direct technical effect].

If this sentence contains several “and independently also” branches, test whether separate applications are warranted. Each split direction must have its own complete input–mechanism–output–effect chain and its own closest-prior-art comparison.

## Problem and innovation matrix

Retain the template's problem labels exactly when the user requests it. Populate each row as:

- problem: a specific design constraint or a technical deficiency of the actual baseline. Attribute a deficiency to a publication only when verified.
- innovation: the distinguishing technical means that resolves that deficiency;
- effect: the result directly caused by that means;
- evidence status: measured, calculated, proposed, configured, acceptance criterion, or unknown.

The main problem and main innovation must cover the independent-claim spine. Secondary rows should normally become dependent claims, optional embodiments, or fallback positions.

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

When actual production evidence is unavailable, choose concrete implementable values only if the user asks for a completed embodiment. Label them as exemplary configuration or acceptance criteria, not as achieved results. Explain the role and failure behavior of the parameter.

Never write an unverified target as a historical outcome. For example:

- acceptable: “系统验收标准为自动处置率不低于75%”；
- unacceptable without evidence: “现场应用后自动处置率达到75%”。

按[技术效果与证据核对](evidence.md)记录每项效果的依据及适用条件。旧稿中的数据要回到实际实施版本核对，再判断能否沿用。

## Embodiment sufficiency

An embodiment may describe a concrete proposed implementation before any software, prototype, trained model or experiment exists. Explain how the technical steps or structures cooperate and why the result follows under the stated conditions. Use a design walkthrough, established principle or derivation when appropriate. Record engineering maturity separately and describe predicted effects as predictions. For a scheme or effect that can only be established through experiments, identify the necessary evidence and the affected scope using [legal-baseline.md](legal-baseline.md).

给出至少一条从输入、部件或材料到技术结果的可实施路径。沿上述各适用环节写明输入来源、所需时空对应关系、各操作的输出及后续用途。若设计包含冲突处理、失败回退、校准或反馈，写明触发条件与具体处理。区分允许的替代方式和实际用于产生所列数据的方式。

For mechanical, electronic or material inventions, use applicable details such as component geometry and connections, tolerances, operating limits, composition, process order, processing windows and measurement conditions. Add software or feedback details where they are part of the design.

涉及公式时定义符号、单位和适用条件。涉及约束求解时交代可行域、判定条件及材料支持的异常处理。按[公式取舍与技术公开复核](formula-review.md)检查关键关系、边界及改写后的技术含义。

## Walk through the mechanism

按[技术机制核查](mechanism-review.md)选取能够区分不同实现的输入或工况，检查关键特征是否实际参与所述效果。

For an ordered rule, record its inputs, the conditions in evaluation order, whether a match terminates processing, tie or failure behavior and the output. Step through a normal case and a conflicting, boundary or failure case that could change the result. For a mechanical or material invention, use a relevant physical or process limit. Compare the result against the embodiment, claim outline, figures and stated effect. If interpretations produce different outputs, record each and keep the affected design open pending confirmation. In a read-only audit, cite the conflicting passages and show the expected result under the stated rule.

Distinguish an effect guaranteed by the structure within stated preconditions, a calculated example, a predicted effect and a measured outcome. For a worked example without observations, use traceable inputs, label them as synthetic and show how the output follows.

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
