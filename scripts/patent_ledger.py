"""每件发明独立保存用户明确决定。调用者须核实来源，不可把推测写成决定。

head 为全量内容的 SHA-256 校验值，只用于发现误改，不证明来源或防止回滚。
"""
import hashlib
import json
import os
import stat
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 须为非空字符串")
    return value


def _fields(obj, required, optional, where):
    if not isinstance(obj, dict):
        raise ValueError(f"{where} 须为对象")
    missing = required - obj.keys()
    extra = obj.keys() - required - optional
    if missing or extra:
        raise ValueError(f"{where} 字段错误，缺少 {sorted(missing)}，多出 {list(extra)}")


def _validate_rule(rule, where):
    kind = rule.get("kind") if isinstance(rule, dict) else None
    if kind not in ("require", "forbid", "manual"):
        raise ValueError(f"{where} 的 kind 须为 require、forbid 或 manual")
    _fields(rule, {"kind", "check" if kind == "manual" else "terms"}, {"scope"}, where)
    if rule.get("scope", "all") not in ("all", "claims", "specification", "abstract"):
        raise ValueError(f"{where} 的 scope 须为 all、claims、specification 或 abstract")
    if kind == "manual":
        _text(rule["check"], f"{where}.check")
    else:
        if not isinstance(rule["terms"], list) or not rule["terms"]:
            raise ValueError(f"{where}.terms 须为非空数组")
        for term in rule["terms"]:
            _text(term, f"{where}.terms 中的词条")


def _replay(events):
    if not isinstance(events, list):
        raise ValueError("账本 events 须为数组")
    seen, current = set(), {}
    for index, event in enumerate(events, 1):
        where = f"第 {index} 条决定"
        _fields(event, {"id", "decision", "source", "rules"}, {"reason", "replaces"}, where)
        for key in event.keys() - {"rules"}:
            _text(event[key], f"{where}.{key}")
        key = event["id"]
        if key != key.strip() or key in seen:
            raise ValueError(f"{where} 的 id 重复或首尾有空白，请使用新编号")
        if "replaces" in event:
            old = event["replaces"]
            if old not in current:
                raise ValueError(f"{key} 只能替换仍有效的旧决定，未找到有效的 {old}")
            del current[old]
        if not isinstance(event["rules"], list) or not event["rules"]:
            raise ValueError(f"{key}.rules 须至少含一条规则，无法自动判断时用 manual")
        for i, rule in enumerate(event["rules"], 1):
            _validate_rule(rule, f"{key} 第 {i} 条规则")
        seen.add(key)
        current[key] = event
    return list(current.values())


def _digest(state):
    data = {k: v for k, v in state.items() if k != "head"}
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def active(state: dict) -> list[dict]:
    """校验全部历史，再按记录顺序返回仍有效的决定。"""
    _fields(state, {"project_id", "title", "events", "head"}, set(), "账本")
    _text(state["title"], "项目名称")
    pid = _text(state["project_id"], "项目编号")
    if len(pid) != 32 or any(c not in "0123456789abcdef" for c in pid):
        raise ValueError("账本项目编号异常")
    current = _replay(state["events"])
    if state["head"] != _digest(state):
        raise ValueError("决策账本校验失败，请核对原始记录或备份，勿直接修改账本")
    return current


def _check(path, directory=False, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return False
        raise ValueError(f"路径不存在，请核实项目目录及是否已初始化账本 {path}") from None
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"不能通过链接或重解析点访问账本 {path}")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"需要现有目录 {path}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"账本与锁须为无硬链接的普通文件 {path}")
    return True


def _path(root, init=False):
    root = Path(root).absolute()
    for parent in (*reversed(root.parents), root):
        _check(parent, directory=True)
    folder = root / ".patent-review"
    if init:
        folder.mkdir(mode=0o700, exist_ok=True)
    _check(folder, directory=True)
    return folder / "ledger.json"


@contextmanager
def _writer(path, lock_name="ledger.lock"):
    # 单独锁文件在原子替换账本时保持不变。进程退出时系统释放锁。
    lock = path.with_name(lock_name)
    _check(lock, optional=True)
    with lock.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _save(path, state, init=False):
    _replay(state["events"])
    state["head"] = _digest(state)
    fd, filename = tempfile.mkstemp(dir=path.parent)
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if init:
            # Windows 的 rename 与 POSIX 的 link 均在目标已存在时拒绝覆盖。
            if os.name == "nt":
                tmp.rename(path)
            else:
                os.link(tmp, path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return state


def create(root: Path, title: str) -> dict:
    """仅在指定的现有项目目录内显式初始化一次。"""
    state = {"project_id": uuid.uuid4().hex, "title": _text(title, "项目名称"), "events": []}
    path = _path(root, init=True)
    with _writer(path):
        if _check(path, optional=True):
            raise ValueError(f"已有决策账本，拒绝覆盖 {path}")
        return _save(path, state, init=True)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("账本 JSON 含重复字段")
    return obj


def load(root: Path) -> dict:
    path = _path(root)
    _check(path)
    try:
        state = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"无法读取账本，请核实 UTF-8 JSON 文件 {path}") from exc
    active(state)
    return state


def append(root: Path, event: dict) -> dict:
    """只追加有明确来源的决定，原有决定须用新编号和 replaces 明确替换。"""
    path = _path(root)
    with _writer(path):
        state = load(root)
        state["events"].append(event)
        return _save(path, state)


def self_test():
    import subprocess

    def reject(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError(f"{fn.__name__} 未拒绝非法操作")

    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "甲", Path(tmp) / "乙"
        a.mkdir()
        b.mkdir()
        reject(load, a)
        reject(create, a, " ")
        first = create(a, "甲项目")
        second = create(b, "乙项目")
        assert first["project_id"] != second["project_id"]
        reject(create, a, "另一个项目")
        event = dict(id="D1", decision="采用甲称谓", source="模拟确认记录第1条",
                     rules=[dict(kind="require", terms=["甲", "甲称谓"], scope="claims")])
        one = append(a, event)
        assert one == load(a) and one["head"] != first["head"]
        two = append(a, dict(event, id="D2", replaces="D1", decision="弃用甲称谓",
                             rules=[dict(kind="forbid", terms=["甲称谓"]),
                                    dict(kind="manual", check="是否逐项核对？")]))
        assert active(two) == two["events"][1:] and two["events"][0] == event
        for bad in (dict(id="D1"), dict(replaces="D1"), dict(replaces="不存在"),
                    dict(source=" "), dict(reason=""), dict(unknown=True), dict(rules=[]),
                    dict(rules=[dict(kind="manual", check="")]),
                    dict(rules=[dict(kind="forbid", terms=[""])]),
                    dict(rules=[dict(kind="require", terms=["词"], scope="其他")])):
            reject(append, a, {**event, "id": "D3", **bad})
        assert load(a) == two
        # 独立解释器必须读到已有历史，并发提交的两条新决定都应保留。
        worker = ("import runpy,sys,json; m=runpy.run_path(sys.argv[1]); "
                  "m['append'](sys.argv[2], json.loads(sys.argv[3]))")
        command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, __file__, str(a)]
        jobs = [subprocess.Popen(command + [json.dumps(dict(event, id=k))]) for k in ("D3", "D4")]
        codes = [job.wait(timeout=30) for job in jobs]
        assert codes == [0, 0]
        assert {e["id"] for e in active(load(a))} == {"D2", "D3", "D4"}
        assert load(b) == second
        path = _path(a)
        # 在禁止创建链接的文件系统上也可验证三类链接的判定。
        from unittest.mock import Mock
        for mode, count, attributes in ((stat.S_IFREG, 2, 0), (stat.S_IFLNK, 1, 0),
                                        (stat.S_IFDIR, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            link = Mock()
            link.lstat.return_value = Mock(st_mode=mode, st_nlink=count, st_file_attributes=attributes)
            reject(_check, link, mode == stat.S_IFDIR)
        state = load(a)
        path.write_text(path.read_text(encoding="utf-8").replace("采用甲", "采用乙"), encoding="utf-8")
        reject(load, a)
        reject(append, a, dict(event, id="D5"))
        path.write_text('{"title":"冲突",' + json.dumps(state)[1:], encoding="utf-8")
        reject(load, a)
        state["events"][0]["rules"] = []
        state["head"] = _digest(state)
        path.write_text(json.dumps(state), encoding="utf-8")
        reject(load, a)


if __name__ == "__main__":
    if sys.argv[1:] != ["--self-test"]:
        raise SystemExit("用法：python -I -B -X utf8 patent_ledger.py --self-test")
    self_test()
    print("决策账本自测通过")
