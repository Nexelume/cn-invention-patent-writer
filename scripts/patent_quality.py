"""Read-only installation comparison and isolated smoke tests for any project."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "cn-invention-patent-writer"
RELEASE = "2026.12.31.2"


def files(root):
    # Compare only contract files. User notes, caches and repository metadata are independent.
    root = Path(root)
    paths = [root / "SKILL.md", root / "agents/openai.yaml", root / "LICENSE"]
    for sub, masks in (("references", ("*.md",)), ("scripts", ("*.py", "*.html"))):
        for mask in masks:
            paths.extend((root / sub).glob(mask))
    for filename in ("gen_draft.py", "check_patent.py", "disclosure-example.md", "LICENSE"):
        paths.append(root / "scripts" / "disclosure_tools" / filename)
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths) if p.is_file() and not p.is_symlink()}


def compare_installs(loaded=ROOT, targets=None):
    loaded = Path(loaded).resolve()
    if targets is None:
        home = Path.home()
        codex = Path(os.environ.get("CODEX_HOME") or home / ".codex")
        targets = [codex / "skills" / NAME, home / ".agents/skills" / NAME]
        # From a project root also detect local overrides, without running their code.
        for directory in (Path.cwd()/".agents"/"skills"/NAME, Path.cwd()/".codex"/"skills"/NAME,
                          Path.cwd()/"专利"/"专利技能升级"/"source"):
            if ((directory/"SKILL.md").is_file() and not directory.is_symlink()
                    and directory.resolve() != loaded and directory not in targets):
                targets.append(directory)
    installed = []
    base = files(loaded)
    if "SKILL.md" not in base or "scripts/patent_quality.py" not in base:
        raise ValueError("实际加载目录缺少入口或回归工具")
    for root in targets:
        root = Path(root)
        if not root.is_dir():
            installed.append(dict(path=str(root), state="absent"))
            continue
        got = files(root)
        changed = [key for key in sorted(base) if got.get(key) != base[key]]
        extra = sorted(set(got) - set(base))
        installed.append(dict(path=str(root), state="different" if changed or extra else "same",
                              changed=changed, extra=extra, files=len(got)))
    return dict(release=RELEASE, loaded=str(loaded), files=len(base), installations=installed,
                identical=bool(installed) and all(i["state"] == "same" for i in installed))


def self_test():
    if not __debug__:
        raise RuntimeError("请勿使用优化模式跳过断言")
    sys.path.insert(0, str(HERE))
    import patent_workflow as wf
    import patent_delta as delta
    import patent_gate as gate
    import check_form
    import patent_operations
    import patent_scope
    import patent_delivery
    import patent_vsdx
    # A deployed package must generate the actual, mandatory review questions.
    with tempfile.TemporaryDirectory() as tmp:
        draft = Path(tmp) / "试件.md"
        draft.write_text("## 权利要求书\n1. 一种装置，其特征在于，快速移动时取均值。\n"
                         "2. 如权利要求1所述的装置，其特征在于，以中位数取代均值。\n"
                         "## 说明书\n实施例一，测量位移。", encoding="utf8")
        wf.ledger.create(Path(tmp), "申请前复核")
        args = wf.parser().parse_args(["scan", "--project", tmp, "--draft", str(draft), "--mode", "review"])
        report = wf.scan(args)
        questions = {q["id"]: q for q in report["items"]}
        case = questions["six.scenario"]
        assert gate.answer_template(case)["scenarios"][0]["markers"] and not case["allow_na"]
        assert gate.validate([case], [dict(id=case["id"], verdict="pass",
                             evidence="实施例一", finding="测量机构按原理可以运动。")])
        assert not wf.scenario.arithmetic.errors({"v": dict(value="1", unit="s")},
            [dict(name="duration", expr="v", value="1000", unit="ms")])
        assert wf.scenario.arithmetic.errors({"v": dict(value="1", unit="s")},
            [dict(name="duration", expr="v", value="1000", unit="m")])
        assert "six.prefile.search" in questions
        route = questions["six.prefile.route.1"]
        assert "快速" in route["prompt"] and "reserve" in gate.answer_template(route)
        assert report["reserve"]["stage"] == "application" and not report["reserve"]["verified"]
        assert gate.validate([route], [dict(id=route["id"], verdict="pass",
                             evidence="实施例一", finding="原文只描述测量手段。")])
        assert "2→1" in questions["six.prefile.inherit.2"]["prompt"]
        assert not any("C8 检出多个独立" in r["item"] for r in report["form"])
    check_form.test_disclosure_layout()
    patent_scope.self_test()
    patent_operations.self_test()
    patent_delivery.self_test()
    patent_vsdx.self_test()
    # Use actual paths and parsers, not snapshots of expected response text.
    with tempfile.TemporaryDirectory() as sandbox:
        project = Path(sandbox).resolve()
        work = project / "manuscript.md"
        work.write_text("旧稿", "utf8")
        for version in ("V1.9", "V1.10"):
            draft = project / ("试样_" + version) / "02_修订源稿" / "manuscript.md"
            draft.parent.mkdir(parents=True)
            draft.write_text("新版" + version, "utf8")
        args = wf.parser().parse_args(["scan", "--project", str(project), "--draft", str(draft),
                                      "--base", str(work), "--mode", "wording"])
        result = wf.scan(args)
        assert result["baseline"]["version"] == "V1.10"
        assert result["baseline"]["same_content"] is False and result["warnings"]
        args.requested = "V1.9"
        old = wf.scan(args)
        assert old["baseline"]["version"] == "V1.9"
        assert old["fingerprint"] != result["fingerprint"]
        # The supervisor stores its ledger outside the draft workspace.
        control = project / "separate-control"
        control.mkdir()
        args.project, args.baseline_root = control, project
        assert wf.scan(args)["baseline"]["source"] == old["baseline"]["source"]
        assert work.read_text("utf8") == "旧稿"
        assert not (project / ".patent-review").exists()
        assert not compare_installs(ROOT, [project / "absent"])["identical"]
        assert compare_installs(ROOT, [ROOT])["identical"]
        nested=project / "scripts" / "disclosure_tools"
        nested.mkdir(parents=True)
        candidate=nested / "gen_draft.py"
        candidate.write_text("# regression", encoding="utf8")
        changed=compare_installs(ROOT, [project])["installations"][0]["changed"]
        assert "scripts/disclosure_tools/gen_draft.py" in changed
        assert "scripts/disclosure_tools/gen_draft.py" in files(project)
    docs = {"claims": "1. 一种训练方法，特征在于，残差为右端向量减去矩阵与当前解的乘积所得的向量。"}
    newer = {"claims": "1. 根据权利要求2所述的训练方法，每次迭代必须重新计算残差。"}
    original = next(i for i in gate.checklist(docs, [], [], mode="initial") if i["id"] == "claim.1")
    assert "alternative" in gate.answer_template(original)["scope_review"]
    diffs = delta.compare(docs, newer)
    prompts = {q["id"]:q["prompt"] for q in gate.checklist(newer, [], diffs, mode="wording")}
    assert "T14" in prompts["claim.1"] and "T23" in prompts["claim.1"]
    assert "独立保护路径" in prompts["change.1"] and "排除递推" in prompts["change.1"]
    assert "未经委托不补实验" in prompts["evidence"]
    assert "外部意见" in prompts["prose"]
    assert not list(check_form.bare_figure_marks("每组至少启用1个探头，掩码取值为1。"))
    assert list(check_form.bare_figure_marks("支架12与壳体2连接。"))
    prose = (ROOT / "references/prose.md").read_text("utf-8-sig")
    assert re.findall(r"(?m)^\| T(1[4-9]|2[0-3]) \|", prose) == [str(i) for i in range(14, 24)]
    print("patent_quality self-test PASS", RELEASE)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_mutually_exclusive_group(required=True)
    actions.add_argument("--self-test", action="store_true")
    actions.add_argument("--check-installed", action="store_true")
    p.add_argument("--target", type=Path, action="append", help="只读比较指定安装目录，可重复")
    args = p.parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    result = compare_installs(targets=args.target)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["identical"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
