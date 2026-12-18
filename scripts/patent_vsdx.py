"""Read-only checks for native Visio drawings. No rendering, extraction or network I/O."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import posixpath
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile
import zlib


def _xml(z, path, root):
    data = z.read(path)
    if b"<!DOCTYPE" in data.replace(b"\x00", b"").upper():
        raise ValueError("不解析含 DTD 的部件 " + path)
    node = ET.fromstring(data)
    if node.tag.rsplit("}", 1)[-1] != root:
        raise ValueError(f"{path} 应为 {root}")
    return node


def _links(z, part, kind, required=True):
    folder, leaf = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", leaf + ".rels")
    found = {}
    for rel in _xml(z, rels, "Relationships"):
        if rel.get("Type", "").split("/")[-1] != kind:
            continue
        key = rel.get("Id")
        ref = urlsplit(rel.get("Target", ""))
        target = unquote(ref.path)
        path = posixpath.normpath(posixpath.join(folder, target)).lstrip("/")
        if (not key or key in found or not target or ref.netloc or ref.scheme or
                rel.get("TargetMode", "Internal") != "Internal" or "\\" in target or
                path.startswith("../") or path not in z.namelist()):
            raise ValueError(f"{rels} 内部关系无效或部件缺失 {key} → {path}")
        found[key] = path
    if required and not found:
        raise ValueError(f"{rels} 缺少 {kind} 关系")
    return found


def _index(z, document, kind):
    group = kind + "s"
    for path in _links(z, document, group.lower(), required=kind == "Page").values():
        links = _links(z, path, kind.lower())
        for item in _xml(z, path, group).findall("{*}" + kind):
            rel = item.find("{*}Rel")
            key = next((v for k, v in rel.attrib.items() if k.split("}")[-1] == "id"), None) if rel is not None else None
            if key not in links:
                raise ValueError(f"{path} 无法定位 {kind} 关系 {key}")
            yield item, links[key]


def _shapes(root):
    for shape in root.iter():
        if shape.tag.rsplit("}", 1)[-1] == "Shape" and shape.get("Del") != "1":
            yield shape


def _traits(shape):
    if shape.get("Type") == "Foreign" or shape.find("{*}ForeignData") is not None:
        return False, False
    cells = {c.get("N"): c.get("V") for c in shape.findall("{*}Cell")}
    line = "BeginX" in cells and "EndX" in cells or cells.get("OneD") == "1"
    geometry = any(r.get("Del") != "1" and r.get("T") != "MoveTo"
                   for s in shape.findall("{*}Section") if s.get("N") == "Geometry" and s.get("Del") != "1"
                   for r in s.findall("{*}Row"))
    return geometry, line


def _inspect_page(root, name, masters, errors, warnings):
    ids, lines, text, vectors, images = set(), set(), [], 0, 0
    for shape in _shapes(root):
        sid = shape.get("ID")
        if not sid or sid in ids:
            errors.append(f"{name} 图形 ID 缺失或重复 {sid}")
        ids.add(sid)
        if shape.get("Type") == "Foreign" or shape.find("{*}ForeignData") is not None:
            images += 1
            continue
        label = shape.find("{*}Text")
        if label is not None:
            value = "".join(label.itertext()).strip()
            if value:
                text.append(value)
        master = shape.get("Master")
        if master is not None and master not in masters:
            errors.append(f"{name} 图形 {sid} 引用不存在的主形状 {master}")
        geo, line = _traits(shape)
        base_geo, base_line = masters.get(master, (False, False))
        vectors += int(geo or base_geo)
        if line or base_line:
            lines.add(sid)
    refs = root.findall(".//{*}Connect")
    bound = set()
    for edge in refs:
        src, dst = edge.get("FromSheet"), edge.get("ToSheet")
        if src not in ids or dst not in ids:
            errors.append(f"{name} 连接引用不存在的图形 {src} → {dst}")
        elif edge.get("FromCell", "").startswith(("Begin", "End")):
            lines.add(src)
            bound.add(src)
    if not vectors and (images or not text):
        errors.append(f"{name} 无原生矢量图形，检查空页、整图贴图或缺失的几何数据")
    elif not vectors or images or not text:
        warnings.append(f"{name} 请目视核对外部对象、图形及原生文字的可编辑性")
    if lines - bound:
        warnings.append(f"{name} 有 {len(lines - bound)} 条一维线未检测到端点连接，区分示意线和流程线")
    return dict(name=name, shapes=len(ids), texts=len(text), connectors=len(lines),
                connections=len(refs), text="\n".join(text))


def inspect_vsdx(path):
    """Return structural evidence only. Matching the source drawing requires a visual check."""
    pages, errors, warnings = [], [], []
    try:
        with zipfile.ZipFile(path) as z:
            if len(set(z.namelist())) != len(z.infolist()) or sum(e.file_size for e in z.infolist()) > 256 << 20:
                raise ValueError("包内文件重名或解压内容超过 256 MiB 检查上限")
            if z.testzip() is not None:
                raise ValueError("ZIP 校验失败")
            _xml(z, "[Content_Types].xml", "Types")
            document, = _links(z, "", "document").values()
            _xml(z, document, "VisioDocument")
            masters = {}
            for item, part in _index(z, document, "Master"):
                features = [_traits(s) for s in _shapes(_xml(z, part, "MasterContents"))]
                masters[item.get("ID")] = (any(g for g, _ in features), any(l for _, l in features))
            seen = set()
            for item, part in _index(z, document, "Page"):
                name = item.get("Name") or item.get("NameU") or part
                if part in seen:
                    errors.append(f"{name} 重复引用页面 {part}")
                seen.add(part)
                pages.append(_inspect_page(_xml(z, part, "PageContents"), name, masters, errors, warnings))
            if not pages:
                errors.append("未找到图页")
    except (OSError, KeyError, ValueError, ET.ParseError, zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, LookupError) as exc:
        errors.append(f"不能完整读取 Visio 文件 {exc}")
    return dict(pages=pages, errors=errors, warnings=warnings)


def self_test():
    if not __debug__:
        raise RuntimeError("验证须开启断言")
    def sample(shapes, refs="", target="p.xml", master=False):
        def rel(kind, part):
            return f'<Relationship Type="urn:visio/{kind}" Id="r{kind}" Target="{part}"/>'
        raw = BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("_rels/.rels", "<Relationships>"+rel("document","visio/doc.xml")+"</Relationships>")
            z.writestr("visio/doc.xml", "<VisioDocument/>")
            z.writestr("visio/_rels/doc.xml.rels", "<Relationships>"+rel("pages","pages/list.xml")
                       +(rel("masters","masters/list.xml") if master else "")+"</Relationships>")
            if master:
                z.writestr("visio/masters/list.xml", '<Masters><Master ID="3"><Rel id="rmaster"/></Master></Masters>')
                z.writestr("visio/masters/_rels/list.xml.rels", "<Relationships>"+rel("master","m.xml")+"</Relationships>")
                z.writestr("visio/masters/m.xml", "<MasterContents><Shapes>"+node+"</Shapes></MasterContents>")
            z.writestr("visio/pages/list.xml", '<Pages><Page Name="示例"><Rel id="rpage"/></Page></Pages>')
            z.writestr("visio/pages/_rels/list.xml.rels", "<Relationships>"+rel("page",target)+"</Relationships>")
            z.writestr("visio/pages/p.xml", f'<PageContents xmlns="urn:v"><Shapes>{shapes}</Shapes>{refs}</PageContents>')
        return inspect_vsdx(raw)
    node = '<Shape ID="1"><Section N="Geometry"><Row T="LineTo"/></Section><Text>输<cp/>入</Text></Shape>'
    edge = '<Shape ID="2"><Cell N="BeginX"/><Cell N="EndX"/></Shape>'
    refs = '<Connects><Connect FromSheet="2" FromCell="BeginX" ToSheet="1"/></Connects>'
    test = sample(node + edge, refs)
    assert not test["errors"] and test["pages"][0]["text"] == "输入"
    assert test["pages"][0]["connectors"] == test["pages"][0]["connections"] == 1
    assert not sample('<Shape ID="2" Master="3"/>', master=True)["errors"]
    assert not sample(node.replace("<Text>输<cp/>入</Text>", ""))["errors"]
    assert all(r["errors"] for r in (sample(""), sample('<Shape ID="1" Type="Foreign"/>'),
               sample(node, refs), sample(node, target="missing.xml"), inspect_vsdx(BytesIO(b"bad"))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--check")
    options.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("patent_vsdx self-test PASS")
    else:
        out = inspect_vsdx(args.check)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(2 if out["errors"] else int(bool(out["warnings"])))
