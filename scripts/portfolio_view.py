"""Self-contained, read-only view. Treat all portfolio and library fields as text."""
import base64
import hashlib
import re
from html import escape


STATES = {"active": "进行中", "blocked": "受阻", "paused": "暂缓", "merged": "已合并",
          "dropped": "已放弃", "done": "已完成"}


def esc(value):
    return escape(str(value or ""))


def library_link(item):
    key = str(item.get("key") or "")
    index = str(item.get("index") or "").replace("\\", "/")
    if (re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,55}", key)
            and not re.fullmatch(r"con|aux|prn|nul|com\d|lpt\d", key)
            and index in (key + "/资料索引.html", "./" + key + "/资料索引.html")):
        return f'<a href="{key}/资料索引.html" target="_blank" rel="noopener noreferrer">资料库 ↗</a>'
    return ""


def field(label, value, style=""):
    if not value:
        return ""
    return f'<section class="{style}"><h3>{label}</h3><p>{esc(value)}</p></section>'


def log_entry(row):
    text = " · ".join(esc(x) for x in (row.get("date"), row.get("event")) if x)
    detail = f'<p>{esc(row["detail"])}</p>' if row.get("detail") else ""
    note = f'<small>依据　{esc(row["evidence"])}</small>' if row.get("evidence") else ""
    return f"<li><b>{text}</b>{detail}{note}</li>"


def card(item):
    state = item.get("state")
    active = state in ("active", "blocked")
    changes = item.get("changes") or []
    pending = active and bool(state == "blocked" or item.get("needs") or item.get("blocker") or changes)
    alert = item.get("alert") if active and item.get("alert") in ("watch", "overdue") else "none"
    age = item.get("age")
    label = {"none": "", "watch": " · 需关注", "overdue": " · 优先跟进"}[alert]
    clock = f'　{esc(str(age))} 天{label}' if active and age is not None else ""
    last, opened = item.get("last_progress"), item.get("opened")
    base = last or opened
    date = f"上次推进 {esc(last)}" if last else "上次推进未知"
    if opened and not last:
        date += f" · 登记于 {esc(opened)}"
    key = item["key"]
    group = " · ".join(esc(x) for x in (item.get("group"), key) if x)
    focus = field("下一步", item.get("next"), "step") if active else ""
    focus += field("当前阻碍" if active else "存档时的阻碍", item.get("blocker"), "warning")
    if active:
        focus += field("需要你确认", item.get("needs"), "warning")
        focus += field("依赖这项决定的步骤", item.get("pending_step"), "warning")
        if not item.get("wake"):
            focus += field("等待资料更新", item.get("standby"), "warning")
    focus += field("待复核", "\n".join(changes), "warning" if active else "")
    more = field("目标", item.get("goal")) + field("核心构想", item.get("core"))
    more += field("已完成", item.get("done")) + field("已有决定", item.get("decision"))
    more += field("依据", item.get("evidence")) + field("相关方向", "、".join(item.get("related") or []))
    if not active:
        more += field("存档时的下一步", item.get("next")) + field("存档时的待确认事项", item.get("needs"))
    history = item.get("history") or []
    if history:
        more += f'<h3>进度记录 · {len(history)}</h3><ol>{"".join(map(log_entry, history))}</ol>'
    if more:
        revision = f'<small>进度记录版本 {esc(item["revision"])}</small>' if item.get("revision") else ""
        more = f"<details><summary>方向详情与记录</summary>{more}{revision}</details>"
    return f'''<article data-live="{int(active)}" data-pending="{int(pending)}"
 data-alert="{alert}" data-base="{esc(base)}">
<div class="top"><b>{STATES.get(state, "状态待核实")}</b>{esc(item.get("stage"))}</div>
<h2>{esc(item.get("title") or key)}</h2>
<small>{group}</small>
<div class="clock">{date}<strong>{clock}</strong></div>
{focus}
<footer>{library_link(item)}{more}</footer></article>'''


def render(report: dict) -> str:
    items = report.get("items") or []
    other = report.get("untracked") or []
    extras = ""
    if other:
        names = "".join(f'<li>{esc(i.get("title"))}　{esc(i.get("key"))}</li>' for i in other)
        extras = f'<details class="other"><summary>未纳入跟进的资料库 · {len(other)}</summary><ul>{names}</ul></details>'
    filters = [("live", "在办方向"), ("todo", "待处理"), ("archive", "暂缓与归档"), ("all", "全部")]
    tabs = "".join(f'<button type="button" data-filter="{k}">{v} <b></b></button>' for k, v in filters)
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii")
    empty = "" if items else "<p>暂无跟进记录。</p>"
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>专利总看板</title><style>{STYLE}</style></head>
<body><header><div class="wrap">
<div class="line"><span>本地资料库　/　方向跟进</span><span>快照生成于 {esc(report.get("as_of"))}</span></div>
<h1>专利总看板</h1>
<div class="line"><span>连续 3 天无实质推进时提示关注，满 7 天优先跟进。上次推进未知时从登记日起算。</span>
<span id="today"></span></div></div></header>
<main class="wrap">
<nav aria-label="筛选方向" hidden>{tabs}</nav>
<noscript>当前显示所有方向，提醒以生成日为准。</noscript>{empty}
<output aria-live="polite"></output>
<div class="grid">{"".join(map(card, items))}</div>
{extras}</main><script>{SCRIPT}</script></body></html>'''


STYLE = """
*{box-sizing:border-box}body{margin:0;color:#172f38;background:#f3f6f6;font:15px/1.65 system-ui,'Microsoft YaHei',sans-serif;overflow-wrap:anywhere}
.wrap{width:min(1280px,93%);margin:auto}header{background:#153b43;color:#d1e8e6;padding:30px 0 28px}
.line,.top,nav{display:flex;gap:6px 12px;flex-wrap:wrap;align-items:center}.line{justify-content:space-between;font-size:14px}
h1{color:white;font-size:clamp(25px,4vw,34px);margin:12px 0 7px;font-weight:650}
main{padding:24px 0 56px}nav{margin-bottom:18px;gap:8px}button,summary{font:inherit;cursor:pointer}
button{color:#38525d;background:white;padding:7px 13px;border:1px solid #cbdadc;border-radius:7px}
button[aria-pressed=true]{color:white;background:#08665e;border-color:#08665e}button b{padding-left:6px}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));align-items:start;gap:16px}
article{border:1px solid #d7e4e5;border-radius:13px;background:white;padding:22px;box-shadow:0 3px 9px #17374306}
.top,small,output{color:#526a74;font-size:14px}small{display:block}
h2{font-size:clamp(18px,1.65vw,21px);line-height:1.5;margin:14px 0 5px;text-wrap:balance}
.top b{padding:3px 9px;color:#08695f;background:#e1f4ee;border-radius:5px}
[data-live="0"] .top b{color:#4f636a;background:#edf1f3}.clock{font-size:14px;margin:12px 0;color:#526a74}
[data-alert=watch] strong{color:#8c5000}[data-alert=overdue] strong{color:#b23e25}
section,ol{margin:15px 0}h3{margin:0 0 4px;font-size:14px;color:#47616c}p,li small{margin:0;white-space:pre-wrap}
.step,.warning{background:#eef8f6;border-radius:7px;padding:12px 15px}.step h3,summary,a{color:#06645b}
.warning{background:#fff6e8}.warning h3{color:#925419}a{text-underline-offset:4px;float:right;font-weight:600;margin-left:8px}
footer{border-top:1px solid #dfe8e9;padding-top:14px;margin-top:17px;font-size:14px;display:flow-root}
details section:first-of-type{clear:both}summary{font-weight:600}li{padding-bottom:10px}ol{padding-left:24px}
.other{padding:22px 0}output:not(:empty){display:block;margin-bottom:12px}[hidden]{display:none!important}
@media(min-width:701px) and (max-width:1260px){h2{min-height:3em}}
@media(max-width:990px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:700px){.grid{grid-template-columns:1fr}nav{display:grid;grid-template-columns:1fr 1fr}
button{padding:8px 4px;font-size:14px}article{padding:17px}header{padding:20px 0}main{padding-top:16px}}
"""

SCRIPT = """
const $ = s => document.querySelector(s);
const cards = [...document.querySelectorAll('article')], buttons = [...document.querySelectorAll('button')];
let mode = cards.some(c => c.dataset.live === '1') ? 'live' : 'all';
function matches(c, filter) {
  const d = c.dataset, live = d.live === '1';
  if (filter === 'live') return live;
  if (filter === 'archive') return !live;
  if (filter === 'todo') return live && (d.pending === '1' || d.alert !== 'none');
  return true;
}
function refresh() {
  const now = new Date(), today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  $('#today').textContent = '提醒计算至 ' + new Date(today).toISOString().slice(0,10);
  for (const card of cards) {
    const d = card.dataset, from = Date.parse(d.base + 'T00:00:00Z');
    if (d.live !== '1' || !Number.isFinite(from)) continue;
    const age = Math.max(0, Math.floor((today - from) / 86400000));
    d.alert = age >= 7 ? 'overdue' : age >= 3 ? 'watch' : 'none';
    card.querySelector('strong').textContent = '　' + age + ' 天' +
        (age >= 7 ? ' · 优先跟进' : age >= 3 ? ' · 需关注' : '');
  }
  for (const b of buttons) {
    b.setAttribute('aria-pressed', String(mode === b.dataset.filter));
    b.querySelector('b').textContent = cards.filter(c => matches(c, b.dataset.filter)).length;
  }
  cards.forEach(c => {c.hidden = !matches(c, mode)});
  $('output').textContent = cards.length && cards.every(c => c.hidden) ? '当前筛选下没有方向。' : '';
}
buttons.forEach(b => b.onclick = () => {mode = b.dataset.filter; refresh()});
refresh();
$('nav').hidden = !cards.length;
window.addEventListener('pageshow', refresh);
window.addEventListener('focus', refresh);
"""
