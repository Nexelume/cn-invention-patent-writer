"""只供已登记的监督器调用。输出目录应由监督器独占，散列值不证明审查人身份。"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patent_workflow as workflow


def _plain(path, *, directory=False, optional=False):
    path = Path(path).absolute()
    if ".." in path.parts or any(":" in part for part in path.parts[1:]):
        raise ValueError("拒绝不明确的路径")
    for parent in reversed(path.parents):
        workflow.ledger._check(parent, directory=True, optional=optional)
    return workflow.ledger._check(path, directory=directory, optional=optional)


def _paths(args, answers, output):
    if getattr(args,"review_file",None) or getattr(args,"disclosure_layout",None):
        raise ValueError("受监督发布只采用登记输入，不能另附模板或例外记录")
    paths = [args.project / ".patent-review", answers, args.draft, *args.evidence]
    if args.base:
        paths.append(args.base)
    if args.terms:
        paths.append(args.terms)
    _plain(output, directory=True, optional=True)
    seen = [output.resolve()]
    for p in paths:
        folder = p == paths[0] or (p in (args.base, args.draft) and p.is_dir())
        _plain(p, directory=folder)
        real = p.resolve()
        if any(real.is_relative_to(q) or q.is_relative_to(real) for q in seen):
            raise ValueError("发布目录、账本、答卷及输入路径不得重叠")
        seen.append(real)
        if p in (args.base, args.draft):
            for item in p.iterdir() if folder else [p]:
                _plain(item)
                if item.suffix.lower() not in {".md", ".txt", ".docx"}:
                    raise ValueError("仅可发布直属 MD、TXT 或 DOCX 稿件")


def _verified(args, answers, output):
    _paths(args, answers, output)
    report = workflow.scan(args)
    if any("无法读取，请人工核验" in warning for warning in report["warnings"]):
        raise ValueError("存在无法读取的分件，不能发布")
    content = answers.read_bytes()
    data = json.loads(content.decode("utf-8-sig"), object_pairs_hook=workflow.unique)
    if not isinstance(data, dict):
        raise ValueError("审查答卷格式错误")
    result = workflow.verify(report, data)
    if result["status"] != "reviewed":
        raise ValueError("拒绝发布。" + "。".join(result["blockers"][:3]))
    # 只归档可信扫描和已核字段，丢弃外部传入的状态、清单、告警等。
    by_id = {item["id"]: item for item in report["items"]}
    checked = {"fingerprint": report["fingerprint"], "answers": [
        workflow.gate.checked_answer(by_id[row["id"]], row) for row in data["answers"]
    ]}
    receipt = {**result, "scan_digest": workflow.digest(report), "answers_digest": workflow.digest(checked),
               "draft": report["materials"]["draft"]}
    return {"scan.json": report, "answers.json": checked, "receipt.json": receipt}, content


def _check_copy(folder, metadata):
    _plain(folder, directory=True)
    if {p.name for p in folder.iterdir()} != set(metadata) | {"draft"}:
        raise ValueError("发布目录清单异常")
    for name, data in metadata.items():
        _plain(folder / name)
        if (folder / name).read_bytes() != data:
            raise ValueError("发布记录不一致 " + name)
    draft = folder / "draft"
    _plain(draft, directory=True)
    for item in draft.iterdir():
        _plain(item)
    if workflow.inventory(draft) != json.loads(metadata["receipt.json"])["draft"]:
        raise ValueError("发布稿与审查原件字节不一致")


def publish(args, answers: Path, output: Path) -> Path:
    """复验当前磁盘输入并原子归档。相同输入仅接受内容完整一致的既有快照。"""
    records, raw = _verified(args, answers, output)
    dest = output / workflow.digest(records["receipt.json"])
    metadata = {k: (json.dumps(v, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf8")
                for k, v in records.items()}

    def recheck():
        if _verified(args, answers, output) != (records, raw):
            raise ValueError("发布期间输入或答卷变化，请重新核验")

    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    _plain(output, directory=True)
    if _plain(dest, directory=True, optional=True):
        _check_copy(dest, metadata)
        recheck()
        return dest
    with tempfile.TemporaryDirectory(prefix=".pending-", dir=output) as temp:
        stage = Path(temp) / "snapshot"
        (stage / "draft").mkdir(parents=True)
        for name in records["receipt.json"]["draft"]:
            src = args.draft / name if args.draft.is_dir() else args.draft
            _plain(src)
            shutil.copyfile(src, stage / "draft" / name)
        for name, data in metadata.items():
            (stage / name).write_bytes(data)
        _check_copy(stage, metadata)
        recheck()
        # 同一文件系统内整目录提交，完整的历史目录不会被覆盖。
        try:
            stage.rename(dest)
        except OSError:
            if not _plain(dest, directory=True, optional=True):
                raise
            _check_copy(dest, metadata)
            recheck()
            return dest
        try:
            _check_copy(dest, metadata)
            recheck()
        except BaseException:
            dest.rename(stage)
            raise
    return dest


def self_test():
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        workflow.ledger.create(root, "滑台")
        draft, answers, output = (root / k for k in ("正文.md", "答卷.json", "发布"))
        source = "导轨支承滑块。\n还可采用防尘罩。\n".encode("utf8")
        draft.write_bytes(source)
        args = workflow.parser().parse_args(["scan", "--project", tmp, "--mode", "review", "--draft", str(draft)])
        report = workflow.scan(args)
        findings = {
            "mechanism": "导轨承受滑块载荷，去掉罩仍能支承滑块。",
            "coverage": "仅提供正文两句，不含权利要求。",
            "evidence": "只陈述部件关系，未报告实测性能。",
            "prose": "还可指防尘罩可选，支承主体始终为导轨。",
            "formula": "两句原文均无数学关系。",
            "visuals": "正文未附图表也没有引用图号。",
            "scope-check": "仅审查当前两句正文，不作逐版对照。",
            "history-check": "本例初始记录为空，没有其他发明人批注。",
            "six.form.1": "全文用词与导轨支承关系一致，本例无术语表。",
        }
        data = {"fingerprint": report["fingerprint"], "status": "reviewed", "answers": []}

        def blocked(out=output):
            try:
                publish(args, answers, out)
            except (ValueError, OSError):
                return
            raise AssertionError("应当拒绝发布")

        answers.write_text(json.dumps(data), "utf8")
        blocked()
        data["answers"] = [dict(id=k, verdict="pass", evidence="正文第1、2句", finding=v)
                           for k, v in findings.items()]
        answers.write_text(json.dumps(data), "utf8")
        blocked(root)
        original = shutil.copyfile

        def swap(src, dest):
            original(src, dest)
            src.write_bytes(source + b"x")

        with patch.object(shutil, "copyfile", swap):
            blocked()
        assert not list(output.iterdir()) and draft.read_bytes() != source
        blocked()
        draft.write_bytes(source)
        target = publish(args, answers, output)
        assert target == publish(args, answers, output)
        copy = target / "draft" / draft.name
        assert copy.read_bytes() == source and "status" not in workflow.read_json(target / "answers.json")
        alias = root / "别名.md"
        try:
            alias.hardlink_to(draft)
        except OSError:
            # 部分受限环境禁止创建硬链接。模拟已存在的双链接稿件。
            from types import SimpleNamespace
            lstat = Path.lstat
            info = draft.lstat()
            shared = SimpleNamespace(st_mode=info.st_mode, st_nlink=2)
            with patch.object(Path, "lstat", lambda path: shared if path == draft else lstat(path)):
                blocked()
        else:
            blocked()
            alias.unlink()
        copy.write_bytes(b"broken")
        blocked()
        assert copy.read_bytes() == b"broken" and list(output.iterdir()) == [target]
    print("patent_release self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] != ["--self-test"]:
        sys.exit("仅允许监督器按已登记路径发布。")
    self_test()
