# Formal compliance checklist

形式检查只处理可从文件结构与正文识别的项目。另按[修订和专项审查](revision-workflow.md)复查发明人决定、版本差异、证据和保护路径。形式程序退出码为零不代表各专项已完成。

Use this reference whenever the deliverable is a Chinese invention-patent application text or a package intended for filing. Run it as a mechanical checklist, not as prose advice. Each item states its source; items marked `[机]` can use mechanical assistance only within the reported scope, items marked `[人]` require reading the document.

Provision numbers follow [legal-baseline.md](legal-baseline.md) (2023 修订版细则, in force 2024-01-20). Do not carry a number into a filed document without re-verifying it.

## Contents

- [Specification](#specification-说明书--细则第-20-条)
- [Drawings](#drawings-附图--细则第-21-条)
- [Claims](#claims-权利要求书--细则第-22-条至第-25-条)
- [Abstract](#abstract-说明书摘要--细则第-26-条--指南第二部分第二章-24)
- [Package-level](#package-level-申请文件整体--指南第一部分第一章-46)
- [Evidence language](#evidence-language-blacklist-this-skills-own-rule--not-a-statutory-requirement)
- [Reporting](#how-to-report-this-checklist)
- [Running the checker](#running-the-checker)

## Specification (说明书) — 细则第 20 条

| # | Check | How to judge | |
|---|---|---|---|
| S1 | 名称与请求书中的名称完全一致 | string equality between 请求书 name field and 说明书首行名称 | `[机]` |
| S2 | 五个部分齐备且按顺序出现 | 技术领域 → 背景技术 → 发明内容 → 附图说明 → 具体实施方式 | `[机]` |
| S3 | 每一部分前写明标题 | 五个标题逐字存在 | `[机]` |
| S4 | 发明内容同时写明：所要解决的技术问题、技术方案、对照现有技术的有益效果 | 三要素都能定位到具体段落 | `[人]` |
| S5 | 有附图时，附图说明对各幅附图逐幅作简略说明，编号与附图一致 | 图 1..N 一一对应，无缺号、无多余 | `[机]` |
| S6 | 具体实施方式写到本领域技术人员能够实现 | 每个权利要求特征都有对应实现细节 | `[人]` |
| S7 | 不使用"如权利要求……所述的……"一类引用语 | 全文扫描该句式 | `[机]` |
| S8 | 不使用商业性宣传用语 | 扫描并按语境区分宣传与技术表述，例如“最优解”“相位领先” | `[机]` + `[人]` |
| S9 | 含核苷酸或氨基酸序列时，说明书包含符合规定的序列表 | 存在序列即检查独立成节 | `[机]` |
| S10 | 术语全文一致（同一部件、同一量、同一动作只有一种叫法） | 检索禁用词后按对象核对各处用法 | `[机]` + `[人]` |

## Drawings (附图) — 细则第 21 条

| # | Check | How to judge | |
|---|---|---|---|
| F1 | 多幅附图按"图1、图2……"顺序编号排列 | 编号连续、无跳号 | `[机]` |
| F2 | 文中未提及的附图标记不得出现在附图中 | 附图标记集合 ⊆ 正文提及集合 | `[机]` |
| F3 | 附图中未出现的附图标记不得在正文中提及 | 正文提及集合 ⊆ 附图标记集合 | `[机]` |
| F4 | 同一组成部分在全文中使用同一附图标记 | 标记与部件名的映射唯一 | `[机]` |
| F5 | 附图中除必需词语外不含其他注释 | 人工查看：无说明文字、无结论性标注、无表格 | `[人]` |
| F6 | 线条清晰可辨，黑白，背景干净 | 渲染后目视检查 | `[人]` |
| F7 | 版心四周无框线 | 渲染后目视检查 | `[人]` |

**内部交付核对**　可编辑 Visio 图源作为维护材料单独交付，不列为法定提交分件。按[交付范围](deliverable-matrix.md)逐图确认源文件及摘要附图对应关系。图源缺失单列为交付缺项，不据此判定申请文件形式不合格。

## Claims (权利要求书) — 细则第 22 条至第 25 条

| # | Check | How to judge | |
|---|---|---|---|
| C1 | 用阿拉伯数字顺序编号，从 1 开始连续 | 编号序列完整无缺 | `[机]` |
| C2 | 科技术语与说明书完全一致 | 检索禁用词后对照说明书及术语表核实含义和指代 | `[机]` + `[人]` |
| C3 | 无插图 | 无嵌入图片对象 | `[机]` |
| C4 | 除绝对必要外不使用"如说明书……部分所述""如图……所示" | 扫描句式；出现则须说明必要性 | `[机]` |
| C5 | 引用附图中标记时置于括号内 | 形如"所述传感器（1）" | `[机]` |
| C6 | 附图标记不作为限定特征使用 | 人工判断：删除标记后保护范围不应变化 | `[人]` |
| C7 | 独立权利要求包含前序部分与特征部分，特征部分用"其特征是"或类似用语引出 | 定位"其特征在于/其特征是" | `[机]` |
| C8 | 一项发明只有一个独立权利要求，且写在全部从属权利要求之前 | 独权计数 = 1（方法权利要求与对应产品权利要求并存时按同日申请或多独权规则单独判断） | `[机]` + `[人]` |
| C9 | 从属权利要求包含引用部分（引用的权项编号及主题名称）与限定部分 | 形如"根据权利要求 2 所述的方法，其特征在于……" | `[机]` |
| C10 | 从属权利要求只能引用在前的权利要求 | 引用的编号 < 当前编号 | `[机]` |
| C11 | 引用两项以上权利要求的多项从属权利要求只能以择一方式引用 | 形如"根据权利要求 1 或 2 所述"，不得写成"根据权利要求 1 至 4 所述"的并列全取形式 | `[机]` |
| C12 | 多项从属权利要求不得作为另一项多项从属权利要求的基础 | 逐项检查引用链 | `[机]` |
| C13 | 每个技术特征在说明书中有明确记载 | 特征 → 段落映射表 | `[人]` |
| C14 | 独立权利要求不依赖未解释的商务规则、期望结果或纯数学表述 | 人工判断 | `[人]` |
| C15 | 方法、系统、设备、存储介质形式的对应关系只在说明书有支撑时才写入 | 形式与支撑逐一对照 | `[人]` |

C8 note: one independent claim per invention is the default rule; a method claim plus a corresponding apparatus claim in the same application requires a separate look at unity (专利法第三十一条第一款) and at whether the claims still form one inventive concept. Do not apply C8 mechanically to reject a legitimate method-plus-apparatus set — flag it and explain.

## Abstract (说明书摘要) — 细则第 26 条 + 指南第二部分第二章 2.4

| # | Check | How to judge | |
|---|---|---|---|
| A1 | 写明名称与所属技术领域 | 首句可识别 | `[机]` |
| A2 | 清楚反映所要解决的技术问题、技术方案要点、主要用途，且以技术方案为主 | 三要素齐备，方案占比最大 | `[人]` |
| A3 | 文字部分（含标点符号）不超过 300 字 | 字符计数；**注意此项依据在指南 2.4，不在细则** | `[机]` |
| A4 | 不使用标题 | 摘要段首无独立标题行 | `[机]` |
| A5 | 不使用商业性宣传用语 | 同 S8 词表，结合技术含义判断 | `[机]` + `[人]` |
| A6 | 出现的附图标记加括号 | 同 C5 | `[机]` |
| A7 | 有附图时在请求书中指定一幅摘要附图并写明图号 | 请求书图号字段非空且为说明书附图之一 | `[机]` |
| A8 | 摘要附图缩小到 4cm×6cm 仍可分辨细节 | 缩放后目视检查 | `[人]` |

A3 reminder: invoking "细则第 26 条要求 300 字" is a wrong citation. The 300-character rule lives in the guideline; the regulation only prescribes content, chemical formula, abstract figure, and the ban on promotional wording.

## Package-level (申请文件整体) — 指南第一部分第一章 4.6

| # | Check | How to judge | |
|---|---|---|---|
| P1 | 各文件页码分别连续编写 | 说明书、权利要求书、摘要各自从 1 起 | `[机]` |
| P2 | 文字和线条为黑色，背景干净，可复印扫描 | 渲染检查 | `[人]` |
| P3 | 无涂改，行间无加字 | 检查修订痕迹与批注残留 | `[机]` |
| P4 | 无残留占位符、待补充标记、确认清单、起草备注 | 扫描 `【待确认】`、`[待补充]`、`TODO`、`XXX`、`（此处…）` | `[机]` |
| P5 | 文件名、案件名、申请人信息在各文件中一致 | 交叉比对 | `[机]` |

## Evidence language blacklist (this skill's own rule — not a statutory requirement)

These are internal discipline, not legal provisions. Never present them to the user as 法条要求.

Reject any sentence that:

- states a target, design value, simulation result, or paper plan as an achieved industrial outcome ("现场应用后达到…"、"已实现…"、"较现有技术提高 X%" without evidence);
- uses 智能、精准、显著、实时、高效 without a defined operation or measurable metric;
- reports a result without dataset or production period, denominator, exclusions, comparator, version, and protocol;
- blurs measured / calculated / exploratory / training / calibration / historical results into one number;
- attributes an effect to the mechanism when the mechanism does not directly produce it.

无证据的结果应标明待核或在授权范围内撤回。只有原始材料支持时才可按其实际性质写成验收标准、设计参数或拟议目标。见[技术效果与证据](evidence.md)。

## How to report this checklist

Report per section: items checked mechanically (with counts), items checked by reading, items not checkable in this environment and why. A package is not "complete" because the sections exist; it is complete when the requested gates passed and the unrun gates are named. See [deliverable-matrix.md](deliverable-matrix.md) for the closure report.

## Running the checker

`scripts/check_form.py` covers a subset of the `[机]` items. Treat `FAIL` as a failed check, which can include invalid input or a project terminology conflict. Resolve `WARN` by reading the source. List `SKIP` and any unreported checklist items as unchecked until reviewed separately. Apply `PASS` only to the test and scope named. Exit code 0 indicates zero failures and can include warnings and skipped checks.

```bash
python scripts/check_form.py draft.md
python scripts/check_form.py disclosure.md --kind disclosure --term-table terms.tsv
python scripts/check_form.py claims.docx --kind claims --term-table terms.tsv
python scripts/check_form.py spec.txt --kind specification --term-table terms.tsv
python scripts/check_form.py abstract.txt --kind abstract --term-table terms.tsv
python scripts/check_form.py application.docx --kind application --term-table terms.tsv --request-form request.md
python scripts/check_form.py --self-test        # 用内置错误样本验证脚本本身
```

Stdlib only. `.docx` is read through `zipfile`, so paragraph text, revision marks, and embedded graphics are visible without python-docx.

完整交底书用 `--kind disclosure` 检查[九章、第五至七章固定小节及内容线索](disclosure.md)，结构结果只说明本交底书模板符合程度。旧稿只审或局部委托附加 `--disclosure-layout review`，用户另定模板附加 `--disclosure-layout custom` 后逐项核对指定模板。不要将该模板作为法定提交要求。

Auto mode uses the document heading and explicit filing sections. Use `--kind claims`, `--kind specification`, or `--kind abstract` for a standalone filing document without a heading. For a single file containing a complete filing text, use `--kind application` and identifiable headings for the three text components. Check separate files individually and use the delivery inventory for the complete package. In a disclosure, embodiment numbering stays outside the claims checks, and pending notes are reported as drafting warnings. An explicit claims section is checked when present. For ambiguous input, review skipped checks and specify the document type where needed.

### T4 禁用词检查

- 传入 UTF-8（可带 BOM）术语表。使用制表符分隔的 TSV 或英文逗号分隔的 CSV。表头必须有唯一的“中文术语”（或“术语”）列和“禁用/易混词”（或“禁用词”）列，其余列可调整顺序。CSV 字段含英文逗号或换行时用双引号包围。仅在禁用词列内用斜杠、顿号、分号、逗号或换行分隔多个词，空白、短横线、破折号和“无”不计。
- 合稿按权利要求书、说明书、说明书摘要分区检索，另检索标题等其余可提取文字。分件分别运行。交底书按可提取全文检查。检查前确认输入为目标版本的正文，避免将内部术语表、修订记录混入申请稿。行号从对应区段首行算起，按行和词计命中数，最多列出前 20 条。
- 未提供术语表、没有可查禁用词或目标区段无正文时，相应项为 `SKIP`。指定的表格不可读、列数错位、表头错误或无数据行时为 `FAIL`，修复后重查。字面命中按项目约定列为 `FAIL`，逐一排查长词中的子串和引用语境，勿据此断言法律违规。
- 检索限于提取文字中同一行内的连续字串。跨行、空格变体、同义词、图片文字及提取不全的公式另行核对。对照 [术语审查](terminology.md) 和申请稿核实 C2、S10、T3、T5。用词成立、权项支持、技术公开、摘要内容和版面可读性均需另行判断。

## 通用原理、具体实施与结果分析

申请稿与技术交底书均按段落功能起草和复核，合稿、分件、图表和源稿同步。先写清输入、必要关系、操作和输出。更换场景、样本、尺寸或求解器后仍成立的机制，应脱离本次试验独立表述。独立项仅保留经省略、替代、创造性及支持性核对后需要的特征。不可只因带数字就删除必要范围或从属项限定。

背景说明已有技术及其困难。申请稿在发明内容、交底书在方案及原理部分阐明共性机制。将样本划分、布置、批次采样、实现参数和求解次数放在具体实施例并注明适用范围。结果先交代对照条件及观测，再解释可能原因、假设和局限。区分换位置与换方法等不同对照。对特定现象的理论解释随对应结果，支撑方法成立的普适理论保留在原理处。效果概述可引用有依据的结果。无实验不强设结果章节，不虚构数据。允许在同一实施例内分段说明。

提交前对申请合稿、说明书、权利要求和交底书分别运行 check_form.py，核对 L0 至 L7，按所报位置追溯前后文。未定位、未命中仍须人工复核，记录保留理由或移动位置。不要自动删除、增补实验或修改保护范围。

### 版本重排与复核

先从通用原理说明输入、必要关系和输出，再把可替换的网络层、激活、求解精度、插值、损失归一化和数值保护放到具体实施例。原理公式优先，分支公式随分支，结果解释紧随相应对照。明确已测、推导及预期。一次前向覆盖多个频点等能力须附实现条件。独立权项、从属退守和实施例分别判断。L4 仅提示复核，不自动删除必要特征，禁止仅为通过检查而移动内容。

以本项目最近一次明确约定确定一条样本的含义。分开核算采集单位、存储通道、目标复用、数据隔离和统计单位。不同项目不共享具体数量。L5 按当前稿目录或上级的 patent-counts.json 复核，换数据集时核实来源再更新约定。普通项目无约定则人工核对。不可把数据规模改写成另一种实验划分。

修订时用 check_form.py 当前稿 --previous 同类旧稿 分别核对申请稿和交底书。L6 核对编号缺失、重复。L7 根据公式主体对照重排前后，检查仍引用旧号的相同语境及紧邻公式的解释。重新编排须逐处复核正文、表格、图注和源稿，外部文献原编号保持不变。机器未命中不代表语义一致。按委托逐项核对权利要求文字、公式可编辑性、公开内容去向、实验表及结论，注明未验证项。
