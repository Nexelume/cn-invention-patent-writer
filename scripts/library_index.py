"""Render a self-contained, read-only index. Treat archived values as untrusted text."""
import re
from html import escape
from urllib.parse import urlsplit


CATEGORIES = {"CN_PATENT": "中国专利", "INTERNATIONAL_PATENT": "海外及国际专利",
              "PAPER": "论文", "OFFICIAL": "官方资料", "STANDARD": "标准",
              "PRODUCT": "产品与技术文档", "OTHER": "其他"}
READ = {"HISTORICAL": "历史线索", "LEAD": "待核线索", "PARTIAL": "部分核读",
        "FULL": "已核读相关原文", "UNAVAILABLE": "未取得原文"}
STATUS = {"IMPORT": "历史导入", "NO_HITS": "限定范围内无结果", "PARTIAL": "部分完成",
          "ERROR": "检索失败", "OK": "已检索"}
FILE = re.compile(r"原文/[a-f0-9]{64}\.(pdf|md|(?:html?\.)?txt)")


def esc(value):
    return escape(str(value or ""))


def public_link(url):
    try:
        u = urlsplit(url)
        if (u.scheme in ("http", "https") and u.hostname and u.username is None
                and not re.search(r"[\s\\\x00-\x1f\x7f]", url)):
            return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">原始出处 ↗</a>'
    except (TypeError, ValueError):
        pass
    return ""


def source_row(row):
    cat = row.get("category")
    cat = cat if cat in CATEGORIES else "OTHER"
    status = READ.get(row.get("read"), "待核")
    files = [p for p in row.get("files", []) if isinstance(p, str) and FILE.fullmatch(p)]
    links = [f'<a href="{p}" target="_blank" rel="noopener noreferrer">本地附件'
             f'{i if len(files) > 1 else ""} · {p.split(".")[-1].upper()}</a>'
             for i, p in enumerate(files, 1)]
    origin = f'<small>记录出处　{esc(row["origin"])}</small>' if row.get("origin") else ""
    locator = esc(row.get("locator")) or "尚无原文定位"
    latest = row.get("history", [{}])[-1]
    note = esc(row.get("limits"))
    if latest.get("read") == "UNAVAILABLE":
        note += " 最近一次获取受限。" + esc(latest.get("summary"))
    when = esc(latest.get("date") or row.get("date"))
    history = ""
    if len(row.get("history", [])) > 1:
        notes = []
        for event in reversed(row["history"]):
            line = " · ".join(v for v in (event.get("date"), READ.get(event.get("read")),
                                event.get("summary"), event.get("locator"), event.get("origin")) if v)
            notes.append(f"<li>{esc(line)}</li>")
        history = f'<details><summary>查看 {len(notes)} 条历次记录</summary><ol>{"".join(notes)}</ol></details>' 
    return f'''<article data-kind="{cat}">
<div class="meta"><b>{CATEGORIES[cat]}</b>{status}　{("最近记录 " + when) if when else ""}</div>
<h2>{esc(row.get("title"))}</h2>
<div class="meta">{esc(row.get("publication_id"))}</div>
<p>{esc(row.get("summary"))}</p>
<div class="locator">定位　{locator}</div>{origin}<small>{note}</small>{history}
<footer>{"".join(links) or "暂无本地附件"}{public_link(row.get("url") or "")}</footer></article>'''


def query_row(run):
    return f'''<article data-kind="history">
<div class="meta"><b>{STATUS.get(run.get("status"), "待核")}</b>
{esc(run.get("database"))}　{esc(run.get("date"))}</div>
<code>{esc(run["query"])}</code><small>{esc(run.get("limits"))}</small></article>'''


def render(title: str, key: str, sources: list[dict], runs: list[dict]) -> str:
    queries = [r for r in runs if r.get("query", "").strip() and r.get("database") != "URL"]
    options = "".join(f'<option value="{k}">{v}</option>' for k, v in CATEGORIES.items()
                      if any(row.get("category", "OTHER") == k for row in sources))
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{esc(title)} · 专利资料库</title><style>{STYLE}</style>
<header><div>专利资料库　/　{esc(key)}
<h1>{esc(title)}</h1>资料 {len(sources)} 条　 · 　附有本地文件 {sum(bool(s.get("files")) for s in sources)} 条　 · 　检索式 {len(set(r["query"] for r in queries))} 条</div></header>
<main>
<p>历史线索和本地附件仅供回查。引用前请核对原文版本与具体位置，涉及法律状态时另查最新登记。</p>
<nav><select aria-label="筛选类别"><option value="">全部资料</option>{options}
<option value="history">检索记录</option></select>
<input type="search" aria-label="关键词" placeholder="按公开号、关键词或原文位置查找">
<button type="button">重置</button></nav><output aria-live="polite"></output>
{"".join(map(source_row, sources))}
<section><h2>检索记录</h2>{"".join(map(query_row, queries))}</section>
<noscript>当前显示所有记录，可用浏览器的页面查找功能检索。</noscript>
</main><script>{SCRIPT}</script></html>'''


STYLE = """
*{box-sizing:border-box}body{margin:0;color:#192f3c;background:#f3f6f7;font:15px/1.7 system-ui,'Microsoft YaHei',sans-serif;overflow-wrap:anywhere}
main,header>div{width:min(920px,92%);margin:auto}header{background:#173743;color:#bde4de;padding:30px 0}
h1{font-size:clamp(22px,3vw,29px);color:#fff;margin:6px 0 10px;line-height:1.45}
h2{font-size:18px;line-height:1.5;margin:8px 0}main{padding-bottom:42px}main>p,small,.meta,output,footer{color:#506672;font-size:14px}
nav{display:flex;gap:8px;flex-wrap:wrap;position:sticky;top:0;padding:10px 0;background:#f3f6f7}
input,select,button{font:inherit;padding:8px 12px;border-radius:6px;border:1px solid #b6c7cd;background:white;color:inherit}
input{flex:1;min-width:0}button{background:#16695e;color:white;cursor:pointer}
article{background:#fff;padding:18px 22px;margin:12px 0;border:1px solid #dce5e7;border-radius:8px}
b,.locator,a{color:#09665d}b{margin-right:15px}p,code,.locator{white-space:pre-wrap;margin:8px 0}
small,code{display:block}footer{display:flex;gap:18px;flex-wrap:wrap;margin-top:10px}a{font-weight:600;text-underline-offset:4px}
details{font-size:14px;color:#435d65;margin:8px 0}summary{cursor:pointer;color:#09665d}li{margin:6px 0}
@media(max-width:600px){input{order:-1;flex-basis:100%}select{flex:1}article{padding:14px}}
"""
SCRIPT = r"""
const $ = selector => document.querySelector(selector);
const input = $('input'), select = $('select');
const normalize = value => value.normalize('NFKC').toLowerCase();
const rows = [...document.querySelectorAll('article')].map(row => [row,normalize(row.textContent)]);
function filter(){
  const terms = normalize(input.value).trim().split(/\s+/), kind = select.value;
  $('section').hidden = kind !== 'history';
  let hits = 0;
  for(const [row,text] of rows){
    const match = kind ? row.dataset.kind === kind : row.dataset.kind !== 'history';
    row.hidden = !match || !terms.every(term => text.includes(term));
    if(!row.hidden) hits++;
  }
  $('output').textContent = hits ? '显示 ' + hits + ' 条' : '本库当前筛选范围内无匹配记录';
}
input.oninput = select.onchange = filter;
$('button').onclick = () => {input.value = select.value = ''; filter(); input.focus()};
filter();
"""
