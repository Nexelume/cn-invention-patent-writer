# Deliverable matrix and completion gates

Use this reference to route the requested output and prevent partial delivery from being presented as a complete package.

| Request | Minimum output | Required audit |
|---|---|---|
| Innovation Discovery (broad direction, known problem or existing idea) | opportunity map, source-based problems, comparison of distinct routes, boundary notes, 0–3 recommended directions, exclusions and returns, minimal next check | compare L1/L2 before implementation; keep public evidence, hypotheses and applicant facts separate |
| Patent Validation (grounded technical route) | current opportunity record, coverage and one-column-per-publication matrix, combination and baseline checks, technical validation, independent review and unified candidate card with A–D grade | apply [candidate validation](candidate-validation.md); keep incomplete or invalidated handoffs pending; validation does not authorize drafting |
| Candidate dashboard | standalone HTML showing current invention points, background, closest solution, specific deficiency, problem, expected effects and patent differences | verify the record and source locators; retain baselines and prior decisions in the record |
| Concept outline | confirmed technical problem, grounded candidate mechanism, expected effect, open design choices | source traceability and unresolved choices |
| Patent-point mining | grounded candidate cards, ranking only where alternatives exist, evidence gaps, split recommendation where applicable | problem and material check; no unsupported novelty claim |
| Prior-art search | source register, queries, feature matrix, exact citations, limitations | bibliographic and passage verification |
| Technical disclosure | title, field, background, problem, solution, effects and implementable embodiment, plus figures, alternatives or protection suggestions as requested or useful | compare [mechanism](mechanism-review.md) and embodiments, [evidence](evidence.md), pending facts and decisions |
| Claims | actual independent and dependent claim language with corresponding claim types where supported | [bidirectional coverage](claim-coverage.md), alternative dependencies, unity and scope |
| Full application package | actual claims, specification, abstract, applicable drawings and abstract figure, plus requested forms or confirmed filing data. Supply editable Visio sources separately unless the requested format excludes them | inventory and formal checks for each component, cross-document consistency |
| Office-action preparation | cited-reference feature map, response positions, amendments, evidence | distinguish novelty from inventive step |
| DOCX delivery | template-preserving editable files and change record | structural and visual QA where possible |
| Audit only | findings, severity, evidence, recommended corrections | no silent file mutation |

创作交底书、申请稿或改变技术主线时，按[资料核对](project-intake.md#problem-and-material-check)检查依据。由探索转入起草的方案另核[交接条件](idea-discovery.md#handoff-to-drafting)。资料不足时说明受影响的内容及最小缺项，继续完成有依据的部分。只有委托包含探索时才转入探索，不用其他交付物替换用户要求的工作。

## 可编辑附图源文件

- 成套申请材料有附图或受托制图时，先从说明书附图说明、正文及实际附图列出本版图号与子图。没有附图、仅审查或明确仅交付 Word 等限定格式时，不额外制图。后续明确补图源时按新委托执行。
- 按图号在独立图源目录默认每图交付一个 `.vsdx`，文件名含图号和简短图名。可另附多页合册，每页按图号命名。按委托仅交合册时逐页核对。摘要附图复用所选说明书附图的同一图源，不重复编号。保留 Word 分件、原有绘图源文件及成图。
- 修订时从实际图号核对增删和变更，联查独立文件、合册、成图、嵌图、摘要附图与说明书中的引用。沿用上一版未变的图时也核实对应关系。只补可编辑图源时保持已确认的正文和图意不变。若交付压缩包，重新打开包内文件核实每一图，不能只查工作目录。
- 按[附图核验](docx-delivery.md)检查。缺源、图号遗漏、整页贴图或新旧图意不一致时，修复后再称已交齐可编辑图源。若工具受限，交付可完成部分并列明缺项和未核范围。

## 多轮修订与验收

完整任务按[项目决策与审查流程](revision-workflow.md)执行。每次扫描只核对传入的稿件，合稿与实际分件分别检查。决策记录中的规则失败不能由人工答卷覆盖。带完整性校验的答卷也不能替代原件核对。

1. **定基准。** 标出本轮使用的原稿版本、已确认的[决定](technical-decisions.md)、待解决问题和不改项。涉及已提交的申请时，另列最初提交材料。改稿差异对照本轮原稿，增删、概括或重组的公开依据另回查最初材料中相应特征及其组合。后续实验或新决定单列，缺原件时明确未核。
2. **按授权改。** 逐项记录问题位置、获准操作及修改去向。纯表达修改核对[技术等义](prose.md)，公式精简核对[逐式去向](formula-review.md)，实质改动复核[保护路径](claim-coverage.md)与[效果依据](evidence.md)。必要联动超出指定范围时保留原件，单列依赖关系与影响。
3. **双向验收。** 从要求查落实，从差异查授权。意外增删、被排除方案变相回流、可选变必选、并列变串行、预期变实测等均需复核。撤回本轮无依据的改动，保留用户已有修改。不能确认时保留争议原文并标出未决处。
4. **查实际交付件。** 复查受影响的权项引用、实施例条件、结果来源、公式、图中箭头与编号、摘要和分件。逐项确认合稿与分件一致，数量一致不足以判定。只交付局部时不宣称全稿通过。工作记录与正文分开，不额外输出用户没要的附件。

## Closure report

Report the protection assessment (technical distinction, search limits, sufficiency and support) separately from engineering maturity (design, software, prototype, training and experiment status). A working disclosure may be complete as the requested design document while development is pending. Identify a necessary disclosure detail or evidence gap precisely when it prevents an affected final claim or filing conclusion.

For disclosures, identify protection suggestions and pending decisions as working material. For filing-oriented text, keep drafting notes outside the intended filing version and list missing mandatory components in the closure report. A list of figure descriptions records intended drawings. When drawings are requested, verify the drawing files themselves.

For a complete package, state requested deliverables, delivered files or sections, checks actually run, checks not run and why, unresolved evidence or legal uncertainty, and the next actionable step. “Drafted” is not “complete” unless the requested gates passed.

For full drafting or revision, record internally and summarize when relevant: the field of art and classification used, the size of the term table, which terms were sourced from standards or literature, and any remaining `【术语待核】`. See [terminology.md](terminology.md). Filing-oriented deliverables also report the formal-checklist items that could not be checked. See [formal-checklist.md](formal-checklist.md).

## 成套修订的文件联查

从基准版拟出受影响文件，再同实际新版目录比对。只比较两个独立交付目录，不传含历史稿、工作区或其他发明的上级目录。先从同案决定恢复表达要求，按本次授权修改。运行以下只读命令，按实际路径替换参数。

```text
python -I -B -X utf8 scripts/patent_delivery.py --base 旧交付目录 --draft 新交付目录 --direction 方向键 --wording
```

仅改表达时加 `--wording` 核对原生公式结构。没有登记方向时省略 `--direction`，可重复提供 `--retired 旧称`。局部审查仍按局部范围执行。程序按相对路径配对，忽略文件名中的版本号，列出缺失、旧称、常规合稿与分件差异和附图引用变化。缺失或重命名件须明确对应关系，独立版本目录无共同命名规则时人工配对。

退出码 2 表示差异或输入错误，1 表示有人工核查项，0 只表示已覆盖的机械检查一致。图内文字、原文引证、非标准模板、表格数据来源、图号及叙述语义均需核原件。逐项定位、确认或修复后再报同步范围。禁止按修改时间、单一稿件、无旧词或文件数量断言整套同步。
