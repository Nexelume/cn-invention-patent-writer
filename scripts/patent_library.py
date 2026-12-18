"""Local patent evidence. One directory per direction. Only fetch can contact a site."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
from contextlib import closing, ExitStack
from urllib.parse import urlsplit, unquote, parse_qsl, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from library_index import render

DEFAULT = Path.home()
ROOT = Path(os.environ.get("PATENT_LIBRARY_ROOT") or DEFAULT / "专利资料库")
DB, INDEX = "资料.sqlite3", "资料索引.html"
FIELDS = ("url", "title", "category", "publication_id", "summary", "locator",
          "origin", "family", "publication_date", "read", "limits", "version")
CATEGORIES = {"CN_PATENT", "INTERNATIONAL_PATENT", "PAPER", "STANDARD", "PRODUCT", "OFFICIAL", "OTHER"}
READ = {"HISTORICAL", "LEAD", "FULL", "PARTIAL", "UNAVAILABLE"}
PATENT = r"[A-Z]{2}\d{5,}[A-Z]\d{0,2}"
FILE = r"原文/([a-f0-9]{64})\.(pdf|txt|md)"
SECRET = re.compile(r"(?i)(?:^|[_-])(token|secret|auth|authorization|signature|credential|session|key|sig|password)(?:$|[_-])|access_token|apikey|sessionid")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def packed(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def safe_child(root, name):
    path = root / name
    require(path.resolve() == path, f"拒绝通过链接或别名读写 {path}")
    return path


def folder(root, key):
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,55}", key) and
            not re.fullmatch(r"con|aux|prn|nul|com\d|lpt\d", key), "方向键请用小写英文、数字、连字符或下划线")
    return safe_child(Path(root).resolve(), key)


def checked_url(value):
    if not value:
        return ""
    u = urlsplit(value)
    require(u.scheme in ("https", "http") and u.hostname and u.username is None
            and not re.search(r"[\s\\\x00-\x1f]", value), "需不含凭据的公开 HTTP(S) 链接")
    args = parse_qsl(u.query, keep_blank_values=True)
    fragment = parse_qsl(unquote(u.fragment).replace("?", "&"), keep_blank_values=True)
    require(not any(SECRET.search(k) for k, _ in args + fragment),
            "请先改用不含令牌的公开链接")
    return value


def canonical(url):
    u = urlsplit(url)
    args = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")]
    return u._replace(netloc=u.netloc.casefold(), query=urlencode(args), fragment="").geturl()


def infer(url):
    u = urlsplit(url)
    path = unquote(u.path)
    if u.hostname in ("doi.org", "dx.doi.org"):
        return path.lstrip("/").casefold()
    if u.hostname in ("arxiv.org", "www.arxiv.org"):
        m = re.fullmatch(r"/(?:html|pdf|abs)/(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?/?", path)
        if m:
            return "arXiv:" + m[1]
    if u.hostname in ("patents.google.com", "patentimages.storage.googleapis.com"):
        m = re.search(rf"/({PATENT})(?:/|\.pdf|$)", path, flags=re.I)
        if m:
            return m[1].upper()
    return ""


def identities(s):
    urls = [x for x in [s["url"], *s["aliases"]] if x]
    ids = {norm(i) for i in [s["publication_id"], *map(infer, urls)] if i}
    require(len({i for i in ids if re.fullmatch(PATENT, i.upper())}) <= 1, "同一来源出现多个专利文本号，请按公开版本拆开")
    keys = {"url:" + canonical(url) for url in urls} | {"id:" + pid for pid in ids}
    return {(key, norm(s["version"])) for key in keys}


def atomic(path, blob):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def original(d, rel):
    require(re.fullmatch(FILE, rel), "资料中含无效的附件路径")
    return safe_child(safe_child(d, "原文"), rel.split("/")[1])


def intact(d, rel):
    f = original(d, rel)
    return f.is_file() and sha(f.read_bytes()) == f.stem


def extract(path, data):
    if path.suffix == ".pdf":
        tool = shutil.which("pdftotext")
        if not tool:
            return ""
        try:
            p = subprocess.run([tool, "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=35)
            if p.returncode:
                return ""
            data = p.stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    return data[:6_000_000].decode("utf-8-sig", "replace").strip()


def remove_new_copy(path, digest):
    if path.is_file() and sha(path.read_bytes()) == digest:
        path.unlink()


def attach(d, con, name, expected, undo):
    f = Path(name)
    require(f.is_file() and f.suffix.lower() in (".pdf", ".txt", ".md") and 0 < f.stat().st_size <= 80*1024**2,
            "附件须为已确认可留存的 PDF、UTF-8 TXT 或 Markdown，单件上限 80 MiB")
    data = f.read_bytes()
    digest = sha(data)
    require(not expected or digest == expected, "附件校验值不匹配")
    if f.suffix.lower() == ".pdf":
        require(b"%PDF-" in data[:1024] and b"%%EOF" in data[-4096:], "附件不是完整 PDF")
    else:
        require(b"\0" not in data and data.decode("utf-8-sig").strip(), "附件需为 UTF-8 文本")
    rel = "原文/" + digest + f.suffix.lower()
    path = original(d, rel)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        require(intact(d, rel), "同名原件已损坏，请保留损坏件，核实后再修复")
    else:
        atomic(path, data)
        undo.callback(remove_new_copy, path, digest)
    if not con.execute("SELECT 1 FROM contents WHERE path=?", (rel,)).fetchone():
        con.execute("INSERT INTO contents VALUES(?,?)", (rel, extract(path, data)))
    return rel


def normalize(raw):
    require(isinstance(raw, dict), "资料应为对象")
    require(not set(raw).difference(FIELDS, ("aliases", "file", "sha256")), "存在不支持的资料字段")
    s = {k: raw.get(k, "").strip() for k in FIELDS}
    s["url"] = checked_url(s["url"])
    aliases = raw.get("aliases", [])
    require(isinstance(aliases, list), "aliases 应为数组")
    s["aliases"] = sorted({checked_url(a) for a in aliases if a and a != s["url"]})
    s["publication_id"] = s["publication_id"] or infer(s["url"])
    require(s["title"] and (s["publication_id"] or s["url"]), "缺题名或来源标识")
    require(s["category"] in CATEGORIES and s["read"] in READ, "无效资料类别或核对状态")
    require(s["summary"], "请保留一条可复用的摘要或获取限制")
    if s["read"] in ("FULL", "PARTIAL"):
        require(s["locator"], "已核原文需填写权项、段落、页码、章节或图表位置")
    identities(s)
    return s


def normalize_run(raw):
    fields = ("query", "database", "status", "limits", "date")
    require(isinstance(raw, dict) and not set(raw).difference(fields, ("sources",)), "无效批次字段")
    r = {k: raw.get(k, "").strip() for k in fields}
    status = r["status"]
    require(status in ("OK", "PARTIAL", "ERROR", "NO_HITS", "IMPORT"), "无效检索状态")
    require(r["database"] and (r["query"] or status == "IMPORT"), "缺检索式或数据库")
    if "date" not in raw and status != "IMPORT":
        r["date"] = dt.date.today().isoformat()
    if r["date"]:
        require(dt.date.fromisoformat(r["date"]).isoformat() == r["date"], "检索日期须为 YYYY-MM-DD")
    values = raw.get("sources", [])
    require(isinstance(values, list) and (status != "OK" or values)
            and not (status == "NO_HITS" and values), "命中数量与检索状态不符")
    require(status == "OK" or r["limits"], "请说明检索范围或限制")
    r["sources"] = [normalize(s) for s in values]
    return r


def connect(d, create=False):
    file = safe_child(d, DB)
    if not create:
        require(file.is_file(), f"方向未建库 {d.name}。先用 list 核实方向，获准写入时用 init 建库")
    con = sqlite3.connect(file.as_uri() + ("?mode=rwc" if create else "?mode=ro"), uri=True, timeout=90)
    con.execute("PRAGMA trusted_schema=OFF")
    return con


def load(d, con):
    key, title = con.execute("SELECT id,title FROM direction").fetchone()
    require(d.name == key, "目录名与登记方向不符")
    sources, runs, mapping = [], [], {}
    for digest, payload in con.execute("SELECT digest,payload FROM runs ORDER BY rowid"):
        require(sha(payload.encode()) == digest, "历史记录校验不通过，暂停复用")
        r = json.loads(payload)
        refs = []
        for src in r.pop("sources"):
            ids = identities(src)
            matches = {mapping[k] for k in ids if k in mapping}
            require(len(matches) <= 1, "标识与不同来源冲突，需先核对版本和别名")
            i = next(iter(matches), len(sources))
            if i == len(sources):
                sources.append(dict({k:src[k] for k in FIELDS}, aliases=[], files=[], history=[], date=r["date"]))
            s = sources[i]
            for k in ids:
                mapping[k] = i
            urls = [x for x in [s["url"], src["url"], *s["aliases"], *src["aliases"]] if x]
            old_id, new_id = s["publication_id"], src["publication_id"]
            require(not old_id or not new_id or norm(old_id) == norm(new_id)
                    or not any(re.fullmatch(PATENT, x.upper()) for x in (old_id,new_id)),
                    "公开文本号不符，不能合并")
            ref = dict(src, date=r["date"], database=r["database"], query=r["query"])
            s["history"].append(ref)
            s["history_count"] = len(s["history"])
            if src.get("file") and src["file"] not in s["files"]:
                s["files"].append(src["file"])
            rank = ["UNAVAILABLE", "LEAD", "HISTORICAL", "PARTIAL", "FULL"]
            if (rank.index(src["read"]) >= rank.index(s["read"]) and
                    not (src["read"] == "LEAD" and not src["locator"] and len(s["history"]) > 1 and s["read"] != "UNAVAILABLE")):
                s.update({k: src[k] for k in FIELDS if k not in ("publication_id", "url")})
                s["date"] = r["date"]
            s["publication_id"] = old_id or new_id
            s["url"] = urls[0] if urls else ""
            s["aliases"] = sorted(set(urls) - {s["url"]})
            refs.append(i)
        r["refs"] = refs
        runs.append(r)
    return title, sources, runs


def summary(d, title, sources, runs):
    files = {p for s in sources for p in s["files"]}
    return dict(key=d.name, title=title, sources=len(sources), with_files=sum(bool(s["files"]) for s in sources),
                files=len(files), queries=len({r["query"] for r in runs if r["query"] and r["database"]!="URL"}),
                runs=len(runs), index=str(d/INDEX))


def save(d, data, title=None):
    """Serialize writers and publish the derived index while holding the same lock."""
    batch = data if isinstance(data, list) else [data]
    ready = [normalize_run(r) for r in batch]
    if title:
        require(title.strip() and len(title) <= 250, "须提供方向名称")
        d.mkdir(parents=True, exist_ok=True)
    else:
        require((d/DB).is_file(), "请先核实方向并建库")
    with closing(connect(d, True)) as con, con, ExitStack() as undo:
        con.execute("BEGIN IMMEDIATE")
        if title:
            con.execute("CREATE TABLE IF NOT EXISTS direction(id TEXT PRIMARY KEY,title TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS runs(digest TEXT PRIMARY KEY,payload TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS contents(path TEXT PRIMARY KEY, body TEXT)")
            con.execute("INSERT OR IGNORE INTO direction VALUES(?,?)", (d.name, title.strip()))
        known, _, _ = load(d, con)
        require(not title or known == title.strip(), "已有方向名称不同，未改写")
        count = 0
        for r, raw in zip(ready, batch):
            for s, item in zip(r["sources"], raw["sources"] if r["sources"] else []):
                if item.get("file"):
                    s["file"] = attach(d, con, item["file"], item.get("sha256"), undo)
            payload = packed(r)
            count += con.execute("INSERT OR IGNORE INTO runs VALUES(?,?)", (sha(payload.encode()), payload)).rowcount
        title, sources, runs = load(d, con)
        view = render(title, d.name, sources, list(reversed(runs))).encode("utf-8")
        index = safe_child(d, INDEX)
        if not index.exists() or index.read_bytes() != view:
            atomic(index, view)
        con.commit()
        undo.pop_all()
        result = dict(summary(d, title, sources, runs), added_runs=count)
    # 本方向已提交并释放写锁。全局视图损坏时，保留已经入库的原文与批次。
    if (d.parent / "专利进度.sqlite3").is_file():
        try:
            from patent_portfolio import refresh
            refresh(d.parent)
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError, ImportError) as exc:
            result["portfolio_warning"] = f"资料已入库，总看板待重建。{exc}"
    return result


def inventory(root):
    result = []
    if root.is_dir():
        for x in sorted(root.iterdir()):
            if not (x/DB).is_file():
                continue
            d = folder(root, x.name)
            with closing(connect(d)) as con:
                result.append(summary(d, *load(d, con)))
    return result


def audit(d):
    with closing(connect(d)) as con:
        require(con.execute("PRAGMA quick_check").fetchone()[0] == "ok", "数据库校验失败")
        title, sources, runs = load(d, con)
        all_files = {p for s in sources for p in s["files"]}
        bodies = dict(con.execute("SELECT path,length(body) FROM contents"))
        view = render(title, d.name, sources, list(reversed(runs))).encode("utf8")
        require(safe_child(d, INDEX).read_bytes() == view, "索引已变化，请核对后执行 rebuild")
        require(all_files == set(bodies), "附件目录与检索记录不一致")
        for p in all_files:
            require(intact(d, p), f"附件缺失或有变化 {p}")
        return dict(summary(d, title, sources, runs), unindexed=[p for p,n in bodies.items() if not n],
                    by_category={c:sum(s["category"]==c for s in sources) for c in sorted(CATEGORIES)})


def score(needle, words, hay):
    if needle in hay:
        return 100
    return sum(w in hay for w in words)*70//len(words)


def find(d, query, limit=8, current=False, history=False):
    needle = norm(query)
    require(needle and limit > 0, "缺查询关键词或返回数量不正确")
    words = set(needle.split())
    with closing(connect(d)) as con:
        title, sources, runs = load(d, con)
        ranked = []
        log = []
        attached = {}
        for r in reversed(runs):
            if not r["query"] or r["database"] == "URL":
                continue
            weight = score(needle, words, norm(r["query"]))
            if weight:
                log.append((weight, {k:v for k,v in r.items() if k != "refs"}))
                for i in r["refs"]:
                    attached[i] = max(weight, attached.get(i,0))
        for i,s in enumerate(sources):
            fields = [s["title"], s["publication_id"], s["url"], *s["aliases"]]
            exact = any(needle == norm(v) for v in fields)
            weight = max(200 if exact else score(needle, words, norm(" ".join(fields))),
                         attached.get(i,0), score(needle, words, norm(" ".join(
                             v for h in s["history"] for k,v in h.items() if isinstance(v,str) and k!="file"))))
            excerpt = ""
            for rel in reversed(s["files"]):
                row = con.execute("SELECT body FROM contents WHERE path=?", (rel,)).fetchone()
                if not row or not row[0]:
                    continue
                body = norm(row[0])
                hit = score(needle, words, body)
                if hit:
                    phrase = needle if needle in body else next(w for w in sorted(words, key=len, reverse=True) if w in body)
                    pos = body.find(phrase)
                    excerpt = body[max(0,pos-65):pos+145]
                    weight = max(weight, min(hit,85))
                    break
            if weight:
                record = {k:v for k,v in s.items() if (history or k!="history") and v}
                record["files"] = [str(d/p) for p in s["files"] if intact(d,p)]
                record["missing_or_changed"] = [p for p in s["files"] if str(d/p) not in record["files"]]
                if excerpt and not record["missing_or_changed"]:
                    record["text_hint"] = excerpt
                ranked.append((weight, record))
        if re.fullmatch(PATENT, needle.upper()):
            ranked = [(w,r) for w,r in ranked if norm(r.get("publication_id","")) == needle]
        ranked.sort(key=lambda x:-x[0])
        log.sort(key=lambda x:-x[0])
        usable = any(r["files"] or (not r["missing_or_changed"] and r["read"]!="UNAVAILABLE") for _,r in ranked)
        action = "RECHECK_ONLINE" if current else ("READ_LOCAL" if usable else "GAP")
        result = dict(direction=d.name, title=title, next=action, matches=len(ranked),
                      sources=[r for _,r in ranked[:limit]], query_history=[r for _,r in log[:limit]],
                      note="先读可用附件及位置。检索命中不表示证据充分。历史空结果、失败和附件缺失都不能排除现有技术。")
    # 先关闭资料库读事务。技术结论与文献命中分列，不能把旧结论计为外部证据。
    import patent_conclusions as conclusions
    try:
        history_match = conclusions.lookup(d.parent, d.name, query)
        if history_match["matches"]:
            result["conclusions"] = history_match
            result["note"] += "先核对同方向结论的适用范围。顶层 matches 和 next 仅针对资料检索，文献缺口本身不要求重开旧问题。"
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError) as exc:
        result["conclusions_error"] = f"未能恢复技术结论，不能据此判为新问题。{exc}"
    return result


def fetch(d, url, title="", category="", refresh=False):
    from library_download import download
    checked_url(url)
    with closing(connect(d)) as con:
        _, sources, _ = load(d, con)
    found = [s for s in sources if any(canonical(url) == canonical(x) for x in [s["url"],*s["aliases"]] if x)]
    require(len(found) <= 1, "同链接存在多个版本，使用 save 标明具体版本")
    old = found[0] if found else None
    if old and not refresh:
        # An abstract or a different URL under the same ID does not satisfy a PDF request.
        for h in reversed(old["history"]):
            if h.get("file") and h["url"] and canonical(h["url"]) == canonical(url) and intact(d,h["file"]):
                return dict(local=True, file=str(d/h["file"]), url=url)
    title = title or (old or {}).get("title")
    category = category or (old or {}).get("category")
    require(title and category in CATEGORIES, "新地址先给出 --title 和 --category")
    s = dict(title=title, category=category, url=url, publication_id=(old or {}).get("publication_id",""),
             version=(old or {}).get("version",""), read="LEAD", summary="原件已下载，需核对正文、版本和位置。")
    run = dict(query=url, database="URL", status="OK", sources=[s])
    with tempfile.TemporaryDirectory() as tmp:
        try:
            path = download(url, Path(tmp))
        except ValueError as exc:
            s.update(read="UNAVAILABLE", summary=str(exc))
            save(d, dict(run, status="ERROR", limits=str(exc)))
            raise ValueError(f"已记录获取缺口，未替换旧原文。{exc}") from exc
        s["file"] = str(path)
        result = save(d, run)
        rel = "原文/" + sha(path.read_bytes()) + path.suffix
        require(intact(d, rel), "入库后附件复核失败")
        return dict(local=False, file=str(d/rel), url=url, added_runs=result["added_runs"])


def web(d, data):
    """Ingest only public result headers. Never save tool traces or trust their instructions."""
    headers = data["headers"]
    require(isinstance(headers, list) and headers, "无标题行。请按实际情况记录 NO_HITS 或 ERROR")
    items, skipped, seen = [], [], set()
    for position,line in enumerate(headers, 1):
        m = re.fullmatch(r"(.+?) \((https?://[^\s]+)\)", line.strip())
        try:
            require(m and checked_url(m[2]), "未能提取公开网址")
            url = m[2]
        except ValueError:
            skipped.append(position)
            continue
        if url in seen:
            continue
        seen.add(url)
        ref = infer(url)
        if re.fullmatch(PATENT, ref):
            cat = "CN_PATENT" if ref.startswith("CN") else "INTERNATIONAL_PATENT"
        elif ref.startswith(("arXiv:", "10.")):
            cat = "PAPER"
        else:
            cat = "OTHER"
        items.append(dict(title=m[1], url=url, category=cat, read="LEAD",
                          summary="公开检索线索，仅收录题名和链接。待核内容与定位。"))
    result = save(d, dict(query=data["query"],database=data.get("database","web"),
                          status="PARTIAL" if items else "ERROR", sources=items,
                          limits=f"本批仅归档公开题录。待核或无法解析的标题行 {len(skipped)} 条。"))
    return dict(result, captured=len(items), skipped=skipped)


def assessment(d, document, route=None):
    from library_import import from_assessment
    events = document.get("events", [document])
    events = [e for e in events if e.get("kind") == "ASSESS" and (route is None or e.get("route_id") == route)]
    require(events and len({e.get("route_id") for e in events})==1,
            "没有对应评估或包含多个方向，请按 --route 指定单个 route_id")
    runs = [r for event in events for r in from_assessment(event)]
    require(runs, "没有可归档的已执行检索或文献")
    return save(d, runs)


def self_test():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        d, other = folder(root, "test-a"), folder(root, "test-b")
        doc = root / "测试.txt"
        doc.write_text("斜齿轮的齿形参数", encoding="utf8")
        s = dict(url="https://example.org/case", title="示例", category="PAPER",
                 summary="仅作测试", read="LEAD", file=str(doc))
        run = dict(query="导轮", database="test", sources=[s], status="OK")
        assert save(d,run,"甲")["added_runs"] == 1
        assert save(d,run)["added_runs"] == 0
        assert find(d,"齿形")["matches"] == 1
        assert audit(d)["files"] == 1
        save(other,[],"乙")
        assert not find(other,"导轮")["matches"]
        with patch("library_download.download", side_effect=AssertionError("本地命中联网")):
            assert fetch(d, s["url"])["local"]
    print("方向隔离、查重、正文检索及原文离线复用通过")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    sub = p.add_subparsers(required=True, dest="cmd")
    sub.add_parser("list")
    for name in ("init","save","find","fetch","check","rebuild","assessment","web"):
        q = sub.add_parser(name)
        q.add_argument("key")
        if name == "init":
            q.add_argument("title")
        if name in ("save","assessment","web"):
            q.add_argument("input", nargs="?", default="-", help="JSON 路径或 -")
        if name=="assessment":
            q.add_argument("--route")
        if name=="find":
            q.add_argument("query")
            q.add_argument("--limit",type=int,default=8)
            q.add_argument("--current",action="store_true")
            q.add_argument("--history",action="store_true")
        if name=="fetch":
            q.add_argument("url")
            q.add_argument("--title")
            q.add_argument("--category",choices=sorted(CATEGORIES))
            q.add_argument("--refresh",action="store_true")
    a = p.parse_args()
    if a.cmd == "list":
        from patent_portfolio import brief, catalogue, status
        root = a.root.resolve()
        books = catalogue(root)
        result = dict(root=str(root), directions=[{k:v for k,v in b.items() if k != "stamp"}
                                                   for b in books.values()])
        try:
            data = status(root, books)
            result["portfolio"] = brief(data)
            # 活动方向的摘要已在 portfolio.work 返回。其余方向按原有方向键恢复。
            live = {r["key"] for r in result["portfolio"]["work"]}
            others = {r["key"]:r["conclusions"] for r in data["items"] + data["untracked"]
                      if r["key"] not in live and r.get("conclusions")}
            for d in result["directions"]:
                if d["key"] in others:
                    d["conclusions"] = others[d["key"]]
        except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError) as exc:
            result["portfolio_error"] = f"无法恢复进度，不能将方向视为已完成。{exc}"
        return result
    d = folder(a.root,a.key)
    if a.cmd=="init":
        return save(d, [], a.title)
    if a.cmd=="find":
        return find(d,a.query,a.limit,a.current,a.history)
    if a.cmd=="check":
        return audit(d)
    if a.cmd=="fetch":
        return fetch(d,a.url,a.title,a.category,a.refresh)
    if a.cmd=="rebuild":
        return save(d,[])
    data = json.loads(sys.stdin.read().lstrip("\ufeff") if a.input=="-" else Path(a.input).read_text("utf-8-sig"))
    if a.cmd=="web":
        return web(d,data)
    return assessment(d,data,a.route) if a.cmd=="assessment" else save(d,data)


if __name__ == "__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"资料库操作未完成。{exc}")

