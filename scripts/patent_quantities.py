"""Extract candidate quantities from intact text; never reinterpret clipped quotations."""
from __future__ import annotations

import re

from patent_arithmetic import _UNITS

# Preserve character offsets, case, decimal precision and exponent notation.
_TRANSLATE = str.maketrans("０１２３４５６７８９．＋－−‑％（）｜［］", "0123456789.+---%()|[]")
_ALIAS = {key: key for key in _UNITS if key != "1"}
_ALIAS.update({key: key for key in (
    "dB", "dBA", "dB(A)", "dB SPL", "dBFS", "dBm", "°C", "°", "rpm", "r/min", "fps",
    "bit", "bit/s", "kbit/s", "Mbit/s", "Mbps", "KB", "MB", "GB", "mAh", "Ah", "lx", "lm")})
_ALIAS.update({
    "分贝": "dB", "℃": "°C", "摄氏度": "°C", "度": "°", "赫兹": "Hz", "赫": "Hz",
    "千赫兹": "kHz", "千赫": "kHz", "兆赫兹": "MHz", "兆赫": "MHz", "吉赫兹": "GHz",
    "帧/秒": "fps", "毫秒": "ms", "秒": "s", "微秒": "us", "纳秒": "ns",
    "分钟": "min", "小时": "h", "米": "m", "厘米": "cm", "毫米": "mm", "微米": "um",
    "千米": "km", "公里": "km", "米/秒": "m/s", "米每秒": "m/s", "公里/小时": "km/h",
    "千米/小时": "km/h", "千米每小时": "km/h", "公里每小时": "km/h", "平方米": "m²",
    "立方米": "m³", "升": "L", "毫升": "mL", "千克": "kg", "公斤": "kg", "克": "g",
    "帕": "Pa", "帕斯卡": "Pa", "千帕": "kPa", "兆帕": "MPa", "牛顿": "N", "瓦": "W",
    "瓦特": "W", "毫瓦": "mW", "千瓦": "kW", "焦耳": "J", "千瓦时": "kWh", "伏": "V",
    "伏特": "V", "毫伏": "mV", "安培": "A", "毫安": "mA", "欧姆": "Ω", "勒克斯": "lx",
})
_ALIAS.update(dict.fromkeys("个采样点 采样点 样点 点 个样本 样本 帧 个通道 通道 路 声道 个 只 次 台 位".split(), "1"))

_NUM = r"(?:[+-][ \t]*)?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_SEP = r"(?:至|到|[-~～—–〜])[ \t]*"
_UNIT = "(?:" + "|".join("个(?!月)" if u == "个" else re.escape(u)
                         for u in sorted(_ALIAS, key=len, reverse=True)) + ")"
# An unknown compound unit must not be shortened into a known prefix.
_UNIT += r"(?![A-Za-z0-9_⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺μµ^]|[ \t]*[/／·⋅*][ \t]*[A-Za-zμµΩ])"
_EXPLICIT = re.compile(
    rf"(?<![0-9A-Za-z_+.±-])(?P<a>{_NUM})[ \t]*(?:(?:(?P<u>{_UNIT})[ \t]*)?{_SEP}"
    rf"(?P<b>{_NUM})[ \t]*(?P<v>{_UNIT})|(?P<single>{_UNIT}))")
_BARE = re.compile(rf"(?P<a>{_NUM})(?:[ \t]*{_SEP}(?P<b>{_NUM}))?")
_REFERENCE = re.compile(r"(?:第|图|表|实施例|权利要求|步骤|编号|公开号|申请号|(?:CN|EP|US|WO|JP)[0-9 ]*|[0-9][,/]|±)\s*$")
_HEADER = re.compile(rf"(?:^|[/（(\[：: ])\s*({_UNIT})\s*[)\]]?$")
_INDEX = re.compile(r"^(?:序号|顺序号|编号|项目号|ID|段号|图号|权项号?|权利要求号?|实施例|样本号|申请号|公开号|专利号)$")


def _value(number):
    return number.replace(" ", "").replace("\t", "").replace(",", "")


def _cell(cell, offset, default=None):
    """Yield half-open spans including signs and any explicit unit."""
    if default is not None and (bare := _BARE.fullmatch(cell)):
        for key in ("a", "b"):
            if bare[key]:
                yield offset + bare.start(key), offset + bare.end(key), (_value(bare[key]), default)
        return
    for m in _EXPLICIT.finditer(cell):
        start = m.start("a")
        if _REFERENCE.search(cell[max(0, start-48):start]):
            continue
        unit = m["single"] or m["u"] or m["v"]
        end = m.end("u") if m["u"] else m.end()
        yield offset + start, offset + end, (_value(m["a"]), _ALIAS[unit])
        if m["b"]:
            yield offset + m.start("b"), offset + m.end(), (_value(m["b"]), _ALIAS[m["v"]])


def _spans(text):
    header = None
    offset = 0
    for n, raw in enumerate(text.splitlines(keepends=True), 1):
        line = raw.rstrip("\r\n").translate(_TRANSLATE)
        pos, offset = offset, offset + len(raw)
        delim = "|" if "|" in line else "\t" if "\t" in line else None
        if not delim:
            header = None
            for a, b, pair in _cell(line, pos):
                yield n, a, b, pair
            continue
        cells, cursor = [], pos
        parts = line.split(delim)
        for column, part in enumerate(parts):
            start = cursor + len(part) - len(part.lstrip())
            cursor += len(part) + 1
            if delim == "|" and column in (0, len(parts)-1) and not part.strip():
                continue
            cells.append((part.strip(), start))
        if not cells or all(re.fullmatch(r":?-+:?", s) for s, _ in cells):
            continue
        if header is None or len(header) != len(cells):
            header = [s for s, _ in cells]
        row_unit = next((cell for i, (cell, _) in enumerate(cells)
                         if header[i] in ("单位", "计量单位", "Unit")), None)
        for i, (cell, start) in enumerate(cells):
            label = header[i]
            if _INDEX.fullmatch(label):
                continue
            marker = _HEADER.search(label)
            if marker:
                unit = _ALIAS[marker[1]]
            elif row_unit and label in ("值", "数值", "参数值", "输入", "输出", "Value"):
                unit = _ALIAS.get(row_unit)
            elif re.search(r"[(\[][a-zA-Z°μµΩ]+[)\]]$", label):
                unit = None  # Do not guess the meaning of an unrecognized unit.
            else:
                unit = "1"
            for a, b, pair in _cell(cell, start, unit):
                yield n, a, b, pair


def tokens(text: str) -> set[tuple[str, str]]:
    return {pair for _, _, _, pair in _spans(text)}


def by_line(text: str) -> dict[int, set[tuple[str, str]]]:
    result = {}
    for n, _, _, pair in _spans(text):
        result.setdefault(n, set()).add(pair)
    return result


def quoted(text: str, quote: str) -> set[tuple[str, str]]:
    """Use original spans and column headers. A duplicated short quote proves nothing."""
    if not quote or (start := text.find(quote)) < 0 or text.find(quote, start + 1) >= 0:
        return set()
    end = start + len(quote)
    return {pair for _, a, b, pair in _spans(text) if start <= a and b <= end}
