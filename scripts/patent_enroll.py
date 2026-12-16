"""为一件发明登记独立工作目录。只创建项目钩子，信任由本机用户另行审核。"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import patent_workflow as workflow

SUPERVISOR = HERE / "patent_supervisor.py"
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop")
MODES = ("revision", "wording", "formula")
RESERVED = {".codex", ".patent-review", "answers.json", "scan.json", "review.json",
            "answers.template.json", "review-status.json", "agents.md", ".git", ".agents"}


def _plain(path, *, folder=False, optional=False):
    """拒绝重解析点、非常规文件、硬链接和 Windows 的流或路径别名。"""
    path = Path(os.path.abspath(path))
    if any(":" in p or p.endswith((" ", ".")) for p in path.parts[1:]):
        raise ValueError("路径含歧义 " + str(path))
    for parent in reversed(path.parents):
        workflow.ledger._check(parent, directory=True, optional=optional)
    workflow.ledger._check(path, directory=folder, optional=optional)
    return path.resolve()


def _document(path):
    root = _plain(path, folder=path.is_dir())
    for f in root.iterdir() if root.is_dir() else [root]:
        _plain(f)
        if f.suffix.lower() not in (".md", ".txt", ".docx"):
            raise ValueError("稿件仅支持单个文件或直属 MD、TXT、DOCX 分件")
    _, warnings = workflow.checks.read_documents(root)
    if any("无法读取，请人工核验" in text for text in warnings):
        raise ValueError("存在无法读取的分件")
    return root


def hook_config(control: Path) -> dict:
    """命令只含安装时的绝对路径和固定枚举。事件内容只走标准输入。"""
    python = str(Path(sys.executable).resolve(strict=True))
    script = str(_plain(SUPERVISOR))
    folder = str(Path(control).resolve())

    def command(event):
        args = [python, "-I", "-B", "-X", "utf8", script, "hook", "--control", folder,
                "--event", event]
        if os.name != "nt":
            return shlex.join(args)
        # Windows 默认 PowerShell。限制固定路径字符，避免变量替换、引号逃逸与命令拼接。
        if any(not re.fullmatch(r"[\w .:\\()#!{}~\-]+", p) for p in (python, script, folder)):
            raise ValueError("请为 Python、监督程序与控制目录选择不含 shell 特殊字符的路径")
        exe = f'& "{python}"' if re.search(r"[ ()#!{}]", python) else python
        return f'{exe} -I -B -X utf8 "{script}" hook --control "{folder}" --event {event}'

    return {"hooks": {e: [{"hooks": [{"type": "command", "command": command(e), "timeout": 60}]}]
                      for e in EVENTS}}


def _write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def _copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        dst.mkdir()
        for f in src.iterdir():
            _copy(_plain(f), dst / f.name)
    else:
        with src.open("rb") as source, dst.open("xb") as target:
            shutil.copyfileobj(source, target)


def _transfer(stack, src, dst):
    """仅移入新条目。Windows rename 不覆盖已有目标，既有钩子永不合并。"""
    if dst.exists() or dst.is_symlink():
        raise ValueError("目标已有文件，未覆盖 " + str(dst))
    src.rename(dst)
    stack.callback(dst.rename, src)


def enroll(work: Path, control: Path, base: Path, title: str, *, terms: Path | None = None,
           evidence: tuple = (), mode: str = "revision") -> dict:
    """登记空目录或核验原登记。重复执行不恢复旧稿，不重建丢失的监督状态。"""
    if mode not in MODES or not isinstance(title, str) or not title.strip():
        raise ValueError("需要非空发明名称和有效修订模式")
    work, control = (_plain(p, folder=True, optional=True) for p in (work, control))
    base = _document(Path(base))
    terms = _plain(terms) if terms is not None else None
    evidence = tuple(_plain(p) for p in evidence)
    paths = [work, control, base, *([terms] if terms else []), *evidence]
    if any(p.is_relative_to(q) or q.is_relative_to(p)
           for i, p in enumerate(paths) for q in paths[i + 1:]):
        raise ValueError("工作目录、控制目录与原始材料须相互独立")
    if base.name.casefold() in RESERVED:
        raise ValueError("稿件名与监督工作文件冲突")
    hooks = hook_config(control)
    source = SimpleNamespace(base=base, draft=base, terms=terms, evidence=evidence)
    initial = workflow.bindings(source)
    support = control / "support"
    files = SimpleNamespace(base=control / "base" / base.name, draft=work / base.name,
                            terms=support / "terms" / terms.name if terms else None,
                            evidence=[support / str(i) / f.name for i, f in enumerate(evidence, 1)])
    config = dict(schema=1, work=str(work), control=str(control), mode=mode,
                  base=str(files.base), draft=str(files.draft), terms=str(files.terms) if terms else None,
                  evidence=[str(p) for p in files.evidence], initial=initial)
    local = work / ".codex" / "hooks.json"
    registry = control / "config.json"
    status = control / ".patent-review" / "supervision.json"
    if registry.exists():
        ledger = workflow.ledger.load(control)
        config["project_id"] = ledger["project_id"]
        state = workflow.read_json(_plain(status))
        if (ledger["title"] != title or workflow.read_json(_plain(registry)) != config
                or state.get("schema") != 1 or state.get("project_id") != config["project_id"]
                or state.get("config_hash") != workflow.digest(config)
                or workflow.read_json(_plain(local)) != hooks):
            raise ValueError("登记、监督状态或项目钩子与原配置不一致，未覆盖")
        _document(files.base)
        _plain(files.draft, folder=files.base.is_dir())
        for p in [*files.evidence, *([files.terms] if terms else [])]:
            _plain(p)
        fixed = SimpleNamespace(**{**vars(files), "draft": files.base})
        if workflow.bindings(fixed) != initial:
            raise ValueError("受控基准稿或证据与原始材料不一致")
        return config
    if any(d.exists() and any(d.iterdir()) for d in (work, control)):
        raise ValueError("首次登记必须使用独立空目录，原有内容未修改")
    for d in (work, control):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        _plain(d, folder=True)
    # 在各自目录下分开准备，兼容两块不同磁盘。最后一步才登记项目钩子。
    with tempfile.TemporaryDirectory(dir=work) as w, tempfile.TemporaryDirectory(dir=control) as c:
        staging, archive = Path(w), Path(c)
        staged = SimpleNamespace(base=archive / files.base.relative_to(control),
                                 draft=staging / base.name,
                                 terms=archive / files.terms.relative_to(control) if terms else None,
                                 evidence=[archive / p.relative_to(control) for p in files.evidence])
        _copy(base, staged.base)
        _copy(staged.base, staged.draft)
        if terms:
            _copy(terms, staged.terms)
        for src, dst in zip(evidence, staged.evidence):
            _copy(src, dst)
        if workflow.bindings(staged) != initial or workflow.bindings(source) != initial:
            raise ValueError("登记期间输入材料发生变化")
        ledger = workflow.ledger.create(archive, title)
        config["project_id"] = ledger["project_id"]
        _write(archive / registry.name, config)
        _write(archive / ".patent-review" / status.name,
               dict(schema=1, project_id=ledger["project_id"], config_hash=workflow.digest(config),
                    sessions={}, pending={}, mandate="", observed=initial,
                    ledger_count=0, ledger_head=ledger["head"]))
        hook_dir = staging / ".codex"
        hook_dir.mkdir()
        _write(hook_dir / local.name, hooks)
        with ExitStack() as undo:
            for child in list(archive.iterdir()):
                _transfer(undo, child, control / child.name)
            _transfer(undo, staged.draft, files.draft)
            if workflow.bindings(files) != initial or workflow.ledger.load(control) != ledger:
                raise ValueError("登记后材料或账本未通过复核")
            _transfer(undo, hook_dir, local.parent)
            undo.pop_all()
    return config


def self_test():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        work, control = root / "工作 稿", root / "控制 目录"
        work.mkdir()
        control.mkdir()
        base = root / "稿件.md"
        base.write_text("导向轮带动输纸带。", "utf8")
        terms = root / "词表.tsv"
        terms.write_text("中文术语\t禁用词\n导向轮\t导向盘", "utf8")
        proof = root / "测量.csv"
        proof.write_text("样品,速度\n甲,1", "utf8")
        stub = root / "测试 脚本.py"
        stub.write_text("import json,sys\nprint(json.dumps(sys.argv[1:]))", "utf8")

        def run():
            return enroll(work, control, base, "输纸机构", terms=terms, evidence=(proof,))

        def reject(fn):
            try:
                fn()
            except (ValueError, OSError):
                return
            raise AssertionError("应拒绝登记")

        with patch.dict(globals(), SUPERVISOR=stub):
            reject(lambda: enroll(work, work / "控制", base, "错误"))
            original = _transfer

            def interrupted(undo, src, dst):
                original(undo, src, dst)
                if dst == work / ".codex":
                    raise OSError("模拟最后一步登记失败")

            with patch.dict(globals(), _transfer=interrupted):
                reject(run)
            assert not any(work.iterdir()) and not any(control.iterdir())
            config = run()
            hooks = work / ".codex" / "hooks.json"
            assert workflow.read_json(hooks) == hook_config(control)
            assert config["initial"]["base"] == config["initial"]["draft"]
            assert Path(config["terms"]).read_bytes() == terms.read_bytes()
            assert Path(config["evidence"][0]).read_bytes() == proof.read_bytes()
            draft = Path(config["draft"])
            draft.write_text("工作稿的修改。", "utf8")
            workflow.ledger.append(control, dict(id="D1", decision="保持参数可选", source="批注1",
                                                 rules=[dict(kind="manual", check="可选条件未收紧")]))
            assert run() == config and draft.read_text("utf8") == "工作稿的修改。"
            assert workflow.ledger.load(control)["events"][0]["id"] == "D1"
            assert base.read_text("utf8") == "导向轮带动输纸带。"
            hooks.write_text("{}", "utf8")
            reject(run)
            assert hooks.read_text("utf8") == "{}"
            parts = root / "申请分件"
            parts.mkdir()
            (parts / "01_claims.txt").write_text("1. 一种滑台，其特征在于具有导轨。", "utf8")
            (parts / "02_spec.txt").write_text("滑台沿导轨运动。", "utf8")
            second = enroll(root / "分件稿", root / "分件库", parts, "滑台", mode="wording")
            assert workflow.inventory(Path(second["draft"])) == workflow.inventory(parts)
            assert second["project_id"] != config["project_id"]
            if os.name == "nt":
                reject(lambda: hook_config(root / "a$($env:TEMP)"))
    print("patent_enroll self-test OK")


def main():
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("work", "control", "base", "terms"):
        parser.add_argument("--" + key, type=Path, required=key != "terms")
    parser.add_argument("--title", required=True)
    parser.add_argument("--mode", choices=MODES, default="revision")
    parser.add_argument("--evidence", type=Path, action="append", default=[])
    try:
        config = enroll(**vars(parser.parse_args()))
    except (OSError, ValueError) as exc:
        print("未完成登记。", exc, file=sys.stderr)
        return 1
    print(json.dumps(config, ensure_ascii=False, indent=2))
    print("已核对登记。请在专用工作目录用 /hooks 审核三个项目钩子。", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
