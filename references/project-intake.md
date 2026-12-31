# Project intake and source triage

Use this reference when the input is a project folder, paper/code bundle, engineering design, experiment archive, or mixed technical material.

## Intake record

Record, when available: jurisdiction and intended filing type; applicant-side title, terminology, inventors, applicant, and template; source paths and file types actually inspected; execution or experiment entry points and relevant versions; data provenance, dates, seeds, baselines, and measured outputs; requested deliverable and read-only or write scope.

Do not infer inventor, applicant, priority, production deployment, or achieved effect from filenames or directory names.

## Triage order

1. Read the [current decisions](technical-decisions.md), project notes, baseline drafts, source inventory and template labels. Reuse explicit choices at the scope confirmed by the user.
2. Identify the authoritative implementation or technical description and its interfaces.
3. Separate source evidence from plans, comments, claims, and generated artifacts.
4. Run the problem and material check below before treating an idea as an applicant-supported invention. Develop provisional alternatives only when exploration is in scope.
5. Ask only for facts that materially change the problem, mechanism, claim scope, or requested deliverable.

## Problem and material check

Record the following before screening a candidate as an applicant-supported invention:

1. **实际技术问题。** 从一次使用、生产或运行过程入手。谁要让什么对象达到什么状态？当时可用的信息、部件或资源有哪些？沿原有做法找到受限的具体环节，追问受限原因、造成的后果和能观察到差异的工况或指标。区分已观察的现象、推测的原因和设计目标。多种原因都说得通时保留分歧。暂时拿掉拟用的算法、材料或部件名称，检查问题是否仍然成立。若只剩“如何采用某技术”，回查任务约束和失败记录，避免用方案名称代替工程需求。按[场景与算例核验](scenario-review.md)从第一性原理核实工况是否可达。逐个追溯关键输入的来源、单位、适用范围和取得时点，确认各条件能在同一次任务中成立。来源不明的场景或数字列为待核。
2. **Support:** Cite the supplied observation, failure example, design requirement, drawing, interface, code, or record that grounds the problem and constrains possible mechanisms. A user-confirmed design objective plus enough technical detail to trace a proposed mechanism can suffice before software development, model training, a prototype or experiments. Record their completion status separately from the material basis for drafting. Public literature can suggest hypotheses and baselines; it is not evidence of an applicant's own implementation or observed results.
3. **Decision.** Ground the technical problem and proposed mechanism in the supplied materials or explicit confirmation. If a material choice remains open, check the available sources and identify the smallest missing fact or decision. Continue work on supported parts. Use [active invention discovery](idea-discovery.md) only if requested or within the agreed scope. Keep provisional hypotheses separate from the applicant’s technical solution and proposed checks separate from completed work.

挖掘发明、起草初稿或实质改变主线时，先将有依据的“使用条件、原有做法、受限原因、可观察后果”带入[路线选择](invention-selection.md)和[起草](drafting.md)。复用现有记录，资料中能查明的由助手核实。单独检索、审查或形式核对只处理委托范围，说明缺失信息对结论的影响。

## Evidence labels

Use exactly one label for each material assertion: verified fact, prior-art fact, proposed implementation, design parameter, acceptance criterion, or unknown. Keep measured, calculated, exploratory, training, calibration, and historical results distinct.

## Intake output

For an intake report, give the inspected sources, supported conclusions and any material gaps. When intake is one step of another task, keep the notes internal and report only limits relevant to the requested work. Intake alone does not authorize training, production execution, remote access, downloading, filing or external communication.
