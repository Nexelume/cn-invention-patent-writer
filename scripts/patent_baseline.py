"""Read-only comparison of working and versioned manuscripts of ONE invention.

Only inspect the named directory, its direct version packages and their source
and Word part directories. Version numbers give order, never release approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
from pathlib import Path


VERSION = re.compile(r"(?<![A-Za-z0-9])v(\d+(?:\.\d+)*)(?![A-Za-z0-9]|\.\d)", re.I)
EXCLUDE = re.compile(
    r"草稿|初稿|未定稿|临时|副本|备份|归档|历史|废弃|作废|旧版|过期|撤回|弃用|原始记录|预览|"
    r"draft|archive|backup|obsolete|preview|alpha|beta|(?:^|[\s_.-])(?:bak|old|rc\d*|tmp)(?:[\s_.-]|$)",
    re.I,
)
SOURCE_DIR = re.compile(r"^(?:\d+[_ -]?)?(?:.*源稿|源文件.*|source|sources|src)$", re.I)
PART_DIR = re.compile(r"(?:Word.*分件|分件.*Word|^(?:\d+[_ -]?)?(?:分件|parts)$)", re.I)


def _key(value):
    if not re.fullmatch(r"[vV]?\d{1,12}(?:\.\d{1,12})*", value):
        raise ValueError("请提供单个数字版本号，如 V3.7")
    parts = [int(p) for p in value.lstrip("vV").split(".")]
    return tuple(parts)


def _name(key):
    return "V" + ".".join(map(str, key)) if key else None


def _link(p):
    if not p.exists():
        return p.is_symlink()
    info = p.lstat()
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _hash(p):
    h = hashlib.sha256()
    with p.open("rb") as stream:
        for chunk in iter(lambda: stream.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()


def _scan(root):
    versions, ignored = {}, []

    def collect(key, kind, path):
        row = versions.setdefault(key, dict(version=_name(key), packages=[], sources=[],
                                            applications=[], parts=[]))
        row[kind].append(str(path))

    def entries(folder):
        for p in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
            if p.name.startswith((".", "~", "$")) or EXCLUDE.search(p.name) or _link(p):
                ignored.append(str(p))
                continue
            yield p

    def source_type(p):
        if not p.is_file():
            return None
        stem = VERSION.sub("", p.stem).strip(" _.-（）()")
        if not stem or re.search(r"manuscript|申请稿|申请定稿|申请文件|申请材料|合稿|正文|修订稿", stem, re.I):
            if p.suffix.lower() in (".md", ".txt"):
                return "sources"
            if p.suffix.lower() == ".docx":
                return "applications"
        return None

    def inspect_item(p, key):
        kind = source_type(p)
        if kind:
            ids = VERSION.findall(p.stem)
            if len(ids) > 1 or (ids and _key(ids[0]) != key):
                ignored.append(str(p))
                return
            collect(key, kind, p)

    for p in entries(root):
        ids = VERSION.findall(p.name)
        if len(ids) != 1:
            if ids:
                ignored.append(str(p))
            continue
        key = _key(ids[0])
        if p.is_file():
            inspect_item(p, key)
            continue
        if not p.is_dir():
            continue
        # An empty version directory cannot justify silently using an older file.
        collect(key, "packages", p)
        for item in entries(p):
            if item.is_dir() and SOURCE_DIR.fullmatch(item.name):
                for src in entries(item):
                    inspect_item(src, key)
            elif item.is_dir() and PART_DIR.search(item.name):
                for part in entries(item):
                    if part.is_file() and part.suffix.lower() == ".docx":
                        collect(key, "parts", part)
            else:
                inspect_item(item, key)
    return versions, ignored


def check_baseline(project, *, registered=None, requested=None, current="manuscript.md"):
    """Return evidence, never modify the working copy or infer an approved version.

    registered is a version supplied by a trusted record, requested an explicit
    user-selected version, including an older one. Neither is parsed from prose.
    """
    root = Path(project).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请指定单一发明的工作目录")
    work = (root / current).absolute()
    if ".." in work.parts or not work.is_relative_to(root) or work == root:
        raise ValueError("工作稿路径须位于本发明目录内")
    here = root
    for piece in work.relative_to(root).parts:
        here /= piece
        if _link(here):
            raise ValueError("工作稿路径不能经过链接或重解析点")
    versions, ignored = _scan(root)
    latest = max(versions, default=None)
    reg = _key(registered) if registered is not None else None
    req = _key(requested) if requested is not None else None
    chosen = req or reg or latest
    basis = "requested" if req else "registered" if reg else "discovered" if latest else "current"
    report = dict(status="unresolved", basis=basis, version=_name(chosen), latest=_name(latest),
                  registered=_name(reg), requested=_name(req), source=None, current=str(work),
                  same_content=None, warnings=[], candidates=[versions[k] for k in sorted(versions, reverse=True)],
                  ignored=ignored)
    warnings = report["warnings"]
    if req and reg and req != reg:
        warnings.append("指定版本与登记版本不同，仅按本次指定版本核对，保留登记记录。")
    if chosen and latest and chosen < latest:
        warnings.append(f"存在更高编号 {_name(latest)}，不自动替换本次基准 {_name(chosen)}。")
    if not work.is_file() or not work.stat().st_size:
        warnings.append("工作稿不存在或为空。")
    else:
        report["current_sha256"] = _hash(work)
    if chosen:
        item = versions.get(chosen)
        if not item:
            warnings.append(f"找不到 {_name(chosen)} 的有效版本包，请核对指定路径和排除项。")
            return report
        sources = [Path(p) for p in item["sources"]]
        if not sources or any(not f.stat().st_size for f in sources):
            warnings.append("所选版本缺少非空源稿。请核对合稿及分件，不回退至旧版。")
            return report
        hashes = {_hash(f) for f in sources}
        if len(hashes) > 1:
            warnings.append("同一版本存在内容不同的源稿，须核对来源，不能按时间选取。")
            return report
        if len(item["applications"]) > 1 and len({_hash(Path(p)) for p in item["applications"]}) > 1:
            warnings.append("同一版本存在内容不同的合稿，须先核对差异。")
            return report
        if len(sources) > 1 or len(item["packages"]) > 1:
            warnings.append("同一版本有多份文件或目录，请核对分件来源。")
        if basis == "discovered":
            warnings.append("仅按编号列出候选，须结合本案记录核实适用版本。")
        src = sources[0]
        report["source_sha256"] = hashes.pop()
    elif "current_sha256" in report:
        src = work
        report["source_sha256"] = report["current_sha256"]
    else:
        return report
    report["source"] = str(src)
    if "current_sha256" in report:
        report["same_content"] = report["current_sha256"] == report["source_sha256"]
        if not report["same_content"]:
            warnings.append("工作稿与候选源稿的文件哈希不同。先核对改动与来源，勿覆盖任何一版。")
    report["status"] = "review" if warnings else "ok"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读核对单件发明的基准和工作稿，不改动文件。")
    parser.add_argument("--project", required=True, help="包含版本目录的单件发明工作目录")
    parser.add_argument("--current", default="manuscript.md", help="工作稿路径，默认相对项目目录")
    parser.add_argument("--registered", help="从权威登记记录核实的版本号")
    parser.add_argument("--requested", help="本次明确指定的版本号，优先于登记号")
    try:
        report = check_baseline(**vars(parser.parse_args(argv)))
    except (ValueError, OSError) as exc:
        report = dict(status="unresolved", source=None, warnings=[str(exc)])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "unresolved" else 0


if __name__ == "__main__":
    raise SystemExit(main())
