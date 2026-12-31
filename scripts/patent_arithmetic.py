"""Bounded scalar checks for evidence-backed worked examples, in SI base units."""
from __future__ import annotations

import ast
from fractions import Fraction
import keyword
import operator
import re


# Dimensions in kg, m, s, A, K. No affine or logarithmic conversions.
_ONE = (0, 0, 0, 0, 0)
_UNITS = {}


def _units(dim, **scales):
    for aliases, scale in scales.items():
        for unit in aliases.split():
            _UNITS[unit] = Fraction(scale), dim


_units(_ONE, **{"1": 1, "%": "0.01"})
_units((0, 0, -1, 0, 0), Hz=1, kHz=1000, MHz=10**6, GHz=10**9)
_units((0, 0, 1, 0, 0), s=1, ms="1e-3", ns="1e-9", min=60, h=3600, **{"us μs µs": "1e-6"})
_units((0, 1, 0, 0, 0), m=1, km=1000, cm="1e-2", mm="1e-3", **{"um μm µm": "1e-6"})
_units((0, 2, 0, 0, 0), **{"m² m2 m^2": 1, "cm² cm2 cm^2": "1e-4", "mm² mm2 mm^2": "1e-6"})
_units((0, 3, 0, 0, 0), **{"m³ m3 m^3": 1, "L": "1e-3", "cm³ cm3 cm^3 mL": "1e-6",
                            "mm³ mm3 mm^3": "1e-9"})
_units((0, 1, -1, 0, 0), **{"m/s": 1, "km/h": "5/18", "mm/s": "1e-3"})
_units((0, 1, -2, 0, 0), **{"m/s² m/s2 m/s^2": 1})
_units((1, 0, 0, 0, 0), kg=1, g="1e-3")
_units((1, 1, -2, 0, 0), N=1)
_units((1, -1, -2, 0, 0), Pa=1, kPa=1000, MPa=10**6)
_units((1, 2, -3, 0, 0), W=1, mW="1e-3", kW=1000)
_units((1, 2, -2, 0, 0), J=1, kJ=1000, Wh=3600, kWh=3600000)
_units((1, 2, -3, -1, 0), V=1, mV="1e-3")
_units((0, 0, 0, 1, 0), A=1, mA="1e-3")
_units((1, 2, -3, -2, 0), Ω=1, kΩ=1000)
_units((0, 0, 0, 0, 1), K=1)

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")
_OP = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
            ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def _name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,63}", name) or keyword.iskeyword(name):
        raise ValueError("变量名须为不超过 64 字符的 ASCII 标识符")


def _read(row):
    if not isinstance(row, dict):
        raise ValueError("量值需填写 value、unit")
    value, unit = row.get("value"), row.get("unit")
    if not isinstance(value, str) or len(value) > 64 or not _NUMBER.fullmatch(value):
        raise ValueError("value 须为有限十进制数字字符串")
    if not isinstance(unit, str) or unit not in _UNITS:
        raise ValueError("未知或非线性单位，请另行核对换算与计算方法")
    scale, dim = _UNITS[unit]
    return Fraction(value) * scale, dim


def _step(row, quantities, used):
    expr = row.get("expr")
    if not isinstance(expr, str) or not re.fullmatch(r"[a-zA-Z0-9_ \t+*/()=<>\-!]{1,512}", expr):
        raise ValueError("表达式仅允许变量、整数字面量、四则运算、括号和单个比较")
    nodes = ast.parse(expr.strip()).body
    if len(nodes) != 1 or not isinstance(nodes[0], ast.Expr):
        raise ValueError("应填写一个算术表达式")
    root = nodes[0].value
    refs = set()

    def calc(node):
        if isinstance(node, ast.Name):
            if node.id not in quantities:
                raise ValueError(f"变量 {node.id} 未定义或尚不可用")
            refs.add(node.id)
            return quantities[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value in (0, 1, 2, 10):
            return Fraction(node.value), _ONE
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value, dim = calc(node.operand)
            return (-value if isinstance(node.op, ast.USub) else value), dim
        if not isinstance(node, ast.BinOp) or type(node.op) not in _OP:
            raise ValueError("只允许 + - * / 和无量纲常数 0、1、2、10，其他量须引用输入")
        a, da = calc(node.left)
        b, db = calc(node.right)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            if da != db:
                raise ValueError("加减量纲不一致")
            dim = da
        else:
            op = operator.add if isinstance(node.op, ast.Mult) else operator.sub
            dim = tuple(op(x, y) for x, y in zip(da, db))
        result = _OP[type(node.op)](a, b)
        if max(result.numerator.bit_length(), result.denominator.bit_length(), *map(abs, dim)) > 4096:
            raise ValueError("数值或量纲超出自动复算范围")
        return result, dim

    if isinstance(root, ast.Compare):
        if len(root.ops) != 1 or type(root.ops[0]) not in _COMPARE:
            raise ValueError("仅允许一次 < <= == != >= > 比较")
        left, right = root.left, root.comparators[0]
        a, da = calc(left)
        b, db = calc(right)
        # Literal zero may check the sign of any dimensional quantity.
        if da != db and not any(isinstance(x, ast.Constant) and x.value == 0 for x in (left, right)):
            raise ValueError("比较量纲不一致")
        if row.get("value") != "true" or row.get("unit") != "1" or not _COMPARE[type(root.ops[0])](a, b):
            raise ValueError("比较必须实际成立，记录 value 为 true 字符串、unit 为 1 字符串")
    else:
        actual, dim = calc(root)
        expected, target = _read(row)
        if dim != target:
            raise ValueError("计算结果与所列单位量纲不一致")
        if abs(expected - actual) * 10**9 > abs(actual):
            raise ValueError("复算数值与所列结果不符")
        quantities[row["name"]] = actual, dim  # Never propagate a rounded display value.
    if not refs:
        raise ValueError("每一步必须引用已核输入或此前计算量")
    used.update(refs)


def errors(values: dict[str, dict], steps: list[dict]) -> list[str]:
    """Report the first broken dependency. Evidence, feasibility and semantics are separate checks."""
    if not isinstance(values, dict) or not values or not isinstance(steps, list) or not steps:
        return ["复算需要非空输入字典和非空步骤列表"]
    quantities, used = {}, set()
    where = "输入"
    try:
        for name, row in values.items():
            _name(name)
            where = f"输入 {name}"
            quantities[name] = _read(row)
        seen = set(quantities)
        for i, row in enumerate(steps, 1):
            where = f"第{i}步"
            name = row.get("name") if isinstance(row, dict) else None
            _name(name)
            if name in seen:
                raise ValueError("变量名与输入或之前步骤重复")
            seen.add(name)
            _step(row, quantities, used)
    except ZeroDivisionError:
        return [f"{where} 除数为零"]
    except SyntaxError:
        return [f"{where} 算术语法错误"]
    except ValueError as exc:
        return [f"{where} {exc}"]
    unused = sorted(set(values) - used)
    return ["未参与复算的输入：" + "、".join(unused)] if unused else []
