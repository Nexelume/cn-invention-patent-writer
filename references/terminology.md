# Terminology discipline

优先使用本领域约定俗成的术语。完整稿先整理术语表，再核对各分件。局部审查只查受委托的用语及直接相关的指代。

Terminology affects whether the description is clear and complete (专利法第二十六条第三款), whether the claims are supported and define their scope clearly and concisely (第二十六条第四款), and whether a later amendment adds matter (第三十三条). Use terms that identify the actual technical object and mechanism.

## 先做一次删名试读

先试写“在什么条件下，对哪些对象执行何种操作，所得结果供谁使用”。删去临时名称后仍能准确复现、指代唯一且不损失区别特征时，直接写动作。若量要跨步骤引用、对接公式或区分不同物理对象，保留规范名称并在首次出现处说明。命名次数只供排查，禁止按字数或出现次数一刀切。

- 区分计算对象、一般运算和特定实现。权重是量，加权求和是操作，权重均取本组有效样本数的倒数才得到算术平均。列举具体实现时保留已公开的其他路径，不用平均代替所有加权方式。
- 涉及多个同名量，逐项核实来源、与什么相乘、在哪一组上归一化、是否跨步骤共用和影响何种输出。两个量在示例中相等不足以合并。不要为了统一词表在正文再造一个术语。
- 已确认的旧称只在对应发明和适用版本处理。原文引证、文献标题及历史记录保留原貌。独立项保留共同操作与必要约束，从属项保留具体实现，说明书解释为何选用及边界。技术内容不明时保留原限定。

## Rule

1. **Name the field first.** In the working notes, identify the field and the classification context if available (IPC/CPC main group, or the closest 分类号 found during prior-art search). The field determines the vocabulary; the vocabulary does not determine the field.
2. **Use the field's own words.** Every technical noun, quantity, operation, and unit must be the term a practitioner in that field would use in a paper, a standard, or a product datasheet — not a general-purpose synonym, not a translation of convenience, not a word borrowed from a neighbouring field.
3. **同一概念在同一层级统一用词。** 对照权利要求、说明书、摘要与附图中同一对象的名称和指代。上位概念与具体实例、不同阶段的对象或作用量分别命名，说明对应关系。避免全局替换改变概括层次、动作主体或保护范围。
4. **No invented terms.** Do not coin a term to make the invention sound novel. If a new technical object lacks an established term, define it descriptively at first use, state its distinguishing operation or structure and use the term consistently.
5. **标明术语疑点。** 在内部工作记录中用 `【术语待核】` 标明位置、歧义及备选依据。只读审查时在答复中指出，不在原稿或提交稿中插入标记。仅在对象范围与作用清楚时使用“模块”“装置”等类名。
6. **Multi-field inventions keep both vocabularies.** For a cross-domain chain (for example acoustics plus machine learning, or mechanics plus control), use each field's own terms and add one sentence at the junction that states how the two vocabularies refer to the same object. Do not flatten one field into the other's words.

## Cross-domain mechanism check

Before treating a concept borrowed from another field as an essential feature, identify the target object or state, the inputs the system actually has or the design specifies, the concrete operation on those inputs, and the output or downstream decision it changes. Walk through one relevant case with and without the operation (or against the existing operation): which observable outcome should differ, and why? A design walkthrough can support an expected effect; report it as proposed unless verified.

If the inputs, action, or downstream consequence cannot be mapped, keep the concept out of the main chain and claims. If the concept is necessary to the proposed chain, leave the chain in exploration until that gap is resolved. A valid term or cited reference does not establish a mechanism's relevance.

## Term sourcing hierarchy

Prefer, in order:

1. National or international standards — GB/T, GB, JJG, ISO, IEC, ITU-T — quoted with the standard number and the clause.
2. Authoritative textbooks, monographs, and review articles in the field.
3. 《专利审查指南》 and granted patents in the same classification, for terms that CNIPA examiners already accept.
4. Official datasheets, manuals, and specifications of the actual equipment, instrument, or software involved.
5. Manufacturer and industry-association glossaries.
6. General dictionaries — last resort, for spelling only, never for scope.

Every non-obvious term in the term table carries the source it came from. A term with no source is a term to confirm.

## Term table (build before drafting)

复用项目术语表。自动检查用 UTF-8 TSV 或标准 CSV，表头至少含“中文术语”和“禁用词”或“禁用/易混词”。CSV 字段含半角逗号、双引号或换行时按 CSV 规范引号转义。不要把 Markdown 表作为 TSV 传入。

| 中文术语 | 英文对应 | 缩写 | 定义（一句话，含单位/量纲） | 首次出现位置 | 禁用/易混词 | 依据来源 |
|---|---|---|---|---|---|---|

Rules for the table:

- Fill the 定义 column with what the term denotes in this invention, not a dictionary definition.
- 将明确禁用的词写入禁用列。多个词用顿号分隔。仅在特定语境易混的词另记适用条件，人工判断。禁用概念与排除的技术方案另查[技术决策](technical-decisions.md)。
- 缩写需要时在各独立阅读的文件首次出现处说明全称和含义。避免无益的缩写，维护权项指代和引用基础。
- Quantities carry units in the table, so that the specification, the claims, and any formula agree.

## Field-specific traps

- **Upper versus lower generality.** Claims normally take the broader concept; embodiments take the specific one. Generalising a term is allowed only if the specification supports the broader scope — otherwise the generalisation becomes an unsupported claim (专利法第二十六条第四款).
- **Borrowed metaphor.** Words that are vivid in speech (阈值线、漏斗、骨架、血缘、画像) are marketing shorthand unless the field defines them. Either define them or replace them.
- **Translation artefacts.** Machine-translated terms often pick a literal but wrong rendering. Cross-check the English term against the field's own usage before adopting the Chinese one, and record which English term the Chinese one maps to.
- **Unit and symbol discipline.** Same symbol, same meaning, no reuse; every symbol in a formula defined with unit, normalisation, feasible set, and behaviour when no feasible solution exists (see [drafting.md](drafting.md)).
- **Action verbs.** 采集、标定、解算、滤波、配准、反演、拟合、推理、下发、联锁 carry different technical commitments. Choose the verb that states what physically happens, not the one that sounds advanced.
- **Product and vendor names.** A brand name is not a technical term. Write the device class, and if the specific model matters, put it in an embodiment.

## Audit pass

[scripts/check_form.py](../scripts/check_form.py) 的术语表功能只在可读取文字中做 T4 字面匹配。机助项目需注明脚本、实际检索范围及人工判断。未提供术语表或未检查的图中文字不得报通过。不要用匹配数量替代技术判断。

| 编号 | 核对内容 | 方法 |
|---|---|---|
| T1 | 领域与可核实的分类依据，未知时如实记录 | 人工 |
| T2 | 术语首次出现位置、定义及后续指代 | 定位后人工核对 |
| T3 | 同一对象前后是否换名，同一名称是否指不同对象 | 逐义核对 |
| T4 | 已列禁用词是否出现，是否为子串、否定用法或内部引用 | 机查命中，人工确认 |
| T5 | 权利要求和说明书中指同一对象的术语及定义是否一致 | 逐项比对 |
| T6 | 缩写、全称和可独立阅读性 | 定位后人工核对 |
| T7 | 量、符号、单位、下标和归一化基准是否一致 | 联查公式与正文 |
| T8 | 自造术语、宣传用语、未定义比喻 | 人工 |
| T9 | 跨领域概念对应的输入、操作、后续作用及可观察差异 | 人工推演 |
| T10 | 上位概括与实际公开的范围及适用条件 | 人工 |
| T11 | 待核术语是否已解决或列入内部确认清单 | 搜索标记并复核 |
| T12 | 动作主体、操作对象、结果和条件归属 | 人工 |
| T13 | 段落用途、因果及步骤依赖，叙述顺序与执行顺序 | 人工 |

按[专业表达](prose.md)核查 T12、T13，仅查术语时不扩项。按委托说明术语依据、实际覆盖的文件或段落和未核项。仅 T4 无命中时，表述为“已检文字未命中表列禁用词”。合稿还要核对分件、图内文字和公式，T3 至 T7 未全部核完时不作全文一致判断。
