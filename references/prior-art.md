# Prior-art search and novelty mapping

Use this reference when the task includes related-patent search, novelty, inventive-step positioning, patent-family analysis, or citation verification.

A novelty assessment requires feature-by-feature comparison against the full disclosure of the closest references. Label a requested preliminary scan as preliminary, and record any evidence gap that prevents a completed assessment.

## Contents

- [Search decomposition](#search-decomposition)
- [Search-string template](#search-string-template-do-not-improvise)
- [Source hierarchy](#source-hierarchy-calibrated-to-what-each-source-actually-returns)
- [Coverage](#coverage-for-patent-candidate-validation)
- [Evidence record](#evidence-record)
- [Novelty matrix](#novelty-matrix)
- [Disclosure checklist](#disclosure-checklist)
- [Search workflow](#mandatory-workflow-this-is-what-makes-a-search-a-search)
- [Search-to-revision loop](#search-to-revision-loop-close-the-loop)
- [Combinations and simple alternatives](#combination-and-simple-alternatives)
- [Conclusions](#conclusion-discipline)

## Local evidence first

Use the [direction library](local-library.md) before any search or source request. Reopen the exact version and location when present. Carry forward the historical search date and scope. For a new search, check a missing source, revised combination or new time window. Honor an explicit fresh search and required current verification. Save each batch and its limits immediately where writing is allowed. Keep the source library separate from the novelty assessment.

## Search decomposition

Search through the applicable concept groups. Adapt them to the field, recording only operations or structures relevant to the proposed invention. Omit absent functions without adding them to the invention.

1. industrial object and failure or quality state;
2. data association or process-tracking mechanism;
3. prediction, optimization, control, or decision mechanism;
4. knowledge, rules, constraints, uncertainty, calibration, or safety mechanism;
5. executable disposition or control action;
6. downstream technical effect.

Run Chinese and English synonym variants. Search both the complete chain and the rare distinguishing sub-combinations. Classification codes can expand results but do not replace keyword searches.

## Search-string template (do not improvise)

For every concept group, build a search string mechanically. The template below is the minimum repeatable form; adapt the keywords but not the structure.

**Step 1 — keyword pools.** For the invention, list keywords per group in a two-column table (中文 / English synonym), drawn from the term table in [terminology.md](terminology.md). Example pools:

| Group | 中文关键词 | English synonym |
|---|---|---|
| object + state | 多智能体 / 科研自动化 / 报告生成 | multi-agent / scientific automation / report generation |
| data association | 证据对齐 / 断言校验 / 引用可验证 | assertion-evidence alignment / verifiable citation |
| mechanism | 冲突仲裁 / 置信治理 / 预算调度 | conflict arbitration / confidence governance |
| rule / uncertainty | 最小充分支持 / 支持度阈值 | minimum sufficient support / support threshold |
| action | 再检索 / 重写 / 人工复核 | re-search / rewrite / manual review |
| effect | 可溯源 / 可审计 / 减少无效实验 | traceability / auditability |

**Step 2 — combine.** Build three kinds of query, always in both languages:

- **Chain query** (breadth): object + mechanism + action, e.g. `多智能体 科研 冲突仲裁 证据` / `multi-agent scientific conflict arbitration evidence`.
- **Distinguishing sub-combination query** (precision): the one or two features you believe are rarest, e.g. `断言证据对齐 最小充分支持` / `assertion evidence alignment minimum sufficient support`. **This is the query most likely to surface the single closest reference — run it first, not last.**
- **Classification query**: IPC/CPC main group + mechanism keyword, e.g. `G10L 双耳房间冲激响应` / `G10L binaural room impulse response`.

**Step 3 — record.** Write every query string verbatim into the evidence register, with the date and the database used. A search whose queries were not recorded cannot be reproduced and must be reported as such.

## Source hierarchy (calibrated to what each source actually returns)

Rank sources by what they actually provide, not by authority name alone:

- **Publication full text:** Prefer the official publication and published language. Use patent office sources (including CNIPA, EPO Espacenet, and WIPO PATENTSCOPE) or full-text indexes such as Google Patents or PatSnap to locate it. Resolve material differences in extracted text, translated terms, claims, and drawings against the publication.
- **Bibliographic and legal-status verification:** Use the relevant patent office records to confirm application number, dates, publication version, and status. Record anything that could not be verified and assess conditionally where it matters.
- **Non-patent literature:** original standards, journal or conference papers, theses, official technical manuals, product documentation. Cite the original, not a search-results page.

## Coverage for patent candidate validation

Record five search entries for each candidate: Chinese invention patents and utility models, international patent publications and families, papers, technical standards, and public products or technical documentation. Search neighboring fields for the same mechanism across these sources and record which adjacent mechanisms were checked. For each entry record date, database, languages, scope, exact queries, results, original-text access and gaps. An unsuccessful search describes its own coverage. Record user-scoped or inaccessible categories explicitly. See [candidate validation](candidate-validation.md#search-and-comparison) for the schema.

## Evidence record

For every retained patent, record:

- publication number, application number when available, and family relationship;
- title, applicant or assignee, inventors if relevant;
- priority date, filing date, publication date, and legal status where needed;
- exact paragraphs, claims (including applicable parent claims), pages, or figures supporting each mapped feature;
- source URL and access date;
- whether the record is a patent application publication, grant publication, utility model, or non-patent reference, and which version supplied the mapped text;
- the date relevant to the assessed claim, if known, and whether the reference is eligible as prior art, a potential conflicting application (抵触申请), or of uncertain status for this analysis. If the relevant date is unknown, give a conditional assessment.

Never infer content from the title or abstract alone when the mapped feature depends on claim language or a detailed embodiment.

Link each material assertion about what an existing technique does or fails to do to a source and locator. Keep unverified statements as background hypotheses, including in a disclosure. A patent publication can document disclosure of a feature, an external paper can document the author's reported result, and a project run can document an observation under its own conditions. State what the source supports before comparing effects. Use authorized search terms that avoid exposing unpublished invention details.

## Novelty matrix

Use one row per essential feature (including required relationships or steps) and one column per specific publication and version. Keep different publications in separate columns, including a patent and a similar paper. Use the retrieved A/B or international member actually read as its own column if mapped. The register records family relationships; each matrix cell uses the disclosure of its own publication. Record two separate fields in each cell:

| Field | Values |
|---|---|
| Disclosure finding | 明示公开 (explicit) / 隐含公开 (directly and unambiguously derivable) / 未找到 (not found in the reviewed full text) / 不确定 (unavailable or ambiguous evidence) |
| Evidence location | 独立权利要求 / 从属权利要求（注明引用链） / 说明书、实施例或附图 / 非专利文献. Record each material location and a precise locator. For 未找到 or 不确定, record the sections checked and any missing evidence. |

For an implicit finding, explain the link from the cited text or figure to the feature. Record partial matches at their actual level of detail and identify the missing limitation. A broad label may disclose a general function while leaving a specific implementation unresolved.

Do not use percentages as a substitute for this matrix. A document can be semantically similar yet miss an essential feature, or look different while disclosing the same technical chain.

## Disclosure checklist

For each essential feature and reference:

1. Review the independent claims for the same technical operation or structure, including its inputs, outputs, and required relationships. Record the claim number and the limitation actually disclosed.
2. Review the dependent claims and trace their references. Identify the added limitation, its parent chain, and the applicable branch of any alternative dependency. Check compatibility before combining features.
3. Review the description, embodiments, and drawings. An optional embodiment can disclose an implemented feature. A statement of desired effect, an unexplained mention, or a drawing that permits several interpretations does not by itself disclose the specific means. Record the related passage and what it establishes.
4. Use **未找到** only after reviewing the complete relevant disclosure of that publication and documenting the search terms or sections checked, including synonyms, conditions, and relationships. Use **不确定** when missing material or ambiguity could change the finding. For non-patent sources, apply the same check to the full relevant text, figures, and supplements where needed.

Disclosure location does not determine its legal effect. For novelty, test whether one eligible reference discloses the assessed claim's complete combination in a single technical teaching, explicitly or directly and unambiguously. A dependent claim with its inherited features or an embodiment in the description can supply that teaching. Do not assemble a novelty objection from unrelated embodiments, sibling claim branches, or multiple references. Treat claim scope separately: a feature mentioned in a publication does not by itself show that a patent was granted or that an in-force claim covers the proposed implementation. A feature omitted from the claims has not necessarily been relinquished. See [legal-baseline.md](legal-baseline.md) for the Chinese examination sources.

## Mandatory workflow (this is what makes a search a search)

A search is **not complete** when similar patents are found. It is complete only after the feature comparison is done. Execute these steps in order and report the scope and any skipped steps. For an assessment restricted to user-supplied references, use the supplied corpus, start at step 3, and report that no external search was performed.

1. **Decompose and build strings.** Produce the three query kinds above in both languages and record them verbatim.
2. **Run the distinguishing sub-combination query first**, then the chain query, then the classification query.
3. **Select the closest references** by technical relevance, starting with 1–3 and adding material references that affect the conclusion.
4. **Retrieve the claims and full disclosure** for each patent reference, or the original text for a non-patent reference. An abstract-only record remains a screening lead. Without the relevant text, mark the feature comparison 不确定.
5. **Apply the disclosure checklist and fill the novelty matrix** feature by feature. Record the disclosure finding, locator, and limits of each match.
6. **Assess each claim as a whole.** Record the document's eligibility and the technical teaching that does or does not disclose the combination. Evaluate inventive step separately, then follow the search-to-revision loop within the requested scope.

## Search-to-revision loop (close the loop)

1. **Decide whether the current combination can remain.** If one eligible reference discloses it, report the novelty risk and stop drafting that combination as a new invention. If only part matches, retain known features that are necessary to define the mechanism, its operation, or its relationship to other features. Their role in the claim is independent of novelty.
2. **Test candidate distinctions.** Take the 未找到 features or relationships from the comparison and, if further search is in scope, search them again using synonyms, the distinctive sub-combination, and adjacent technical fields. Resolve material 不确定 entries where possible. A single reference's silence does not establish an unoccupied area. A desired effect needs a disclosed mechanism that produces it.
3. **Test the proposed chain.** Identify a defined input, executable mechanism, output or system action, and directly attributable technical effect. Explain how the candidate distinctions interact with the necessary known features, where the user's materials support the mechanism, and what technical problem and combination rationale the closest art suggests. Flag any genuinely new or unsupported mechanism for confirmation.
4. **Respect the requested scope.** Report risks and missing evidence in search or review mode. Amend a claim outline or disclosure only when substantive edits to that specific item are in scope and supported. A request to polish wording, adjust layout or condense formulas gives no authority to change the proposed protection. Keep unsupported conclusions open and continue the unaffected work.

## Combination and simple alternatives

After the single-document findings, test technically credible combinations separately. Record the starting document and its operation, each missing feature and the supplementary disclosure supplying it with precise locations, the technical reason a skilled person would adopt it, interfaces and state/data compatibility, operating conditions and constraints, required adaptations, and whether the resulting effect would reasonably follow. Record successive additions for combinations involving more than two documents and assess the cumulative technical teaching. Shared field or objective alone does not establish a combination.

### 迁移与组合的技术依据

沿用同一份文献矩阵。分别记录文献实际公开的关系、根据文献提出的组合理由和申请人方案新增的内容。对照原始段落，检查在不知道本方案时能否从原问题及已有手段找到改动理由，记录相反教导和无法兼容的条件。

| 情形 | 核对方法 |
|---|---|
| 已有方案跨领域迁移 | 对齐原对象与新对象的输入、物理含义、适用假设及限制。说明直接套用时哪一步受阻，哪项具体改动解决这一困难。若只换对象名称，保留直接迁移作为对照 |
| 并列使用或共享输入 | 分别追踪各模块的输出及用途。共用数据、网络或训练过程时，指出实际交换的量及其作用。无法指出时，只描述已证实的共用关系 |
| 功能依赖 | 说明一方的输出、状态或约束如何改变另一方的操作。固定或移除这一联系，检查目标输出是否变化，再核对文献是否已给出该联系 |
| 额外技术效果 | 先定义比较基准、评价量、方向和适用条件。区分组合优于单项、具体联系带来的增益、超出已知作用可预期范围的效果，逐条给出依据 |

按[反例审查](mechanism-review.md)比较最简可行方案和最接近的已公开方案。比较目标、资源、约束、指标及工况应一致，差异无法排除时限制归因。可按需比较基线、单独采用甲、单独采用乙、甲乙并用及切断联系后的结果。单独运行不可行时说明原因，改用可运行的替代路径或推导。仅凭联合训练或整机优于基线，不能将提升归因于模块协同。

依据[证据核对](evidence.md)区分有前提的理论推导、拟实施方案与已验证结果。缺少实验时，先判断现有依据能支持到哪一步，仅对仍需验证的结论列出最小补证方案。若简单替代已足以达到同一目标，在探索阶段退回方案比较并记录理由。审查或修订既有稿件时标明受影响的区别特征与效果，不擅自删改。按[候选验证](candidate-validation.md)开展评估时，把结论填入原有 `combinations` 和 `technology` 记录。

## Conclusion discipline

### 逐条核对创造性理由

对每条被评估的[权项路径](claim-coverage.md)或拟议方案，分别列明已核实的起点文献及位置、实际区别及其配合关系、区别产生的效果及依据、由此确定的技术问题、已有改动启示和适用障碍。表述技术问题时避免预先写入拟证明的解决手段。再提出最有力的常规替代或组合解释，核实哪些材料支持或削弱该解释。未经核实的部分列为待核。

把每个效果成立所需的条件逐一放回该路径。若某效果依赖的条件只在一个实施例或从属项出现，先查有无依据说明其余实现也能产生该效果。无依据时限于相应实现表述，另评上位项。不为保留效果结论擅自增加权项限定。分开报告技术差异、效果证据强度和创造性风险。

Separate:

- novelty risk: one eligible reference discloses all essential features in the claimed combination, including the required relationships. Check dates and the applicable conditions before treating an earlier-filed, later-published application as a conflicting application. A conflicting application in that capacity is considered for novelty, not inventive step;
- inventive-step risk: identify the closest prior art, the differences and their technical effects, the technical problem actually solved, and whether prior art gives a reason to make the proposed modification or combination. A difference may be obvious even if no single reference discloses the combination;
- drafting risk: the supposed distinction is only a desired result, generic AI wording, or an unsupported parameter;
- search limitation: database, language, time, family, or full-text gaps.

State the searched scope and unresolved gaps. A negative search finding supports a candidate distinction for further assessment. It does not establish patentability or freedom to operate.
