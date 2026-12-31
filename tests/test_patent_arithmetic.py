"""Synthetic scalar checks, not evidence for any application."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from patent_arithmetic import errors


def q(value, unit="1"):
    return dict(value=str(value), unit=unit)


def step(name, expr, value, unit="1"):
    return dict(name=name, expr=expr, **q(value, unit))


class ArithmeticTests(unittest.TestCase):
    def setUp(self):
        self.values = dict(fs=q("4.8e4", "Hz"), n=q(480), limit=q(12, "ms"))
        self.steps = [step("duration", "n/fs", 10, "ms"), step("budget", "duration <= limit", "true")]

    def test_sample_budget(self):
        self.assertFalse(errors(self.values, self.steps))
        self.values["limit"] = q(9, "ms")
        self.assertTrue(errors(self.values, self.steps))
        self.assertTrue(errors(self.values, [self.steps[0], step("budget", "duration <= limit", "false")]))

    def test_conversions(self):
        cases = [
            (q(36, "km/h"), q("2.5", "s"), "a*b", q(25, "m")),
            (q(2, "kg"), q(4, "m/s²"), "a*b", q(8, "N")),
            (q(20, "N"), q(4, "cm²"), "a/b", q(50, "kPa")),
            (q(500, "mL"), q("0.5", "L"), "a+b", q("0.001", "m³")),
            (q(2, "kW"), q(30, "min"), "a*b", q(1, "kWh")),
            (q(1200, "mV"), q(2, "mA"), "a*b", q("2.4", "mW")),
            (q(1200, "mV"), q(2, "mA"), "a/b", q("0.6", "kΩ")),
            (q(5, "W"), q(20, "%"), "a*(1-b)", q(4, "W")),
            (q(500, "μs"), q(500, "us"), "-(-a-b)", q(1, "ms")),
        ]
        for a, b, expr, result in cases:
            with self.subTest(expr=expr, result=result):
                self.assertEqual(errors(dict(a=a, b=b), [dict(name="out", expr=expr, **result)]), [])

    def test_comparison_is_exact(self):
        values = {"x": q(1, "s"), "y": q(3), "bound": q("0.3333333333", "s")}
        first = step("t", "x/y", "0.3333333333", "s")
        self.assertFalse(errors(values, [first, step("check", "t > bound", "true")]))
        self.assertTrue(errors(values, [first, step("check", "t <= bound", "true")]))
        self.assertFalse(errors({"x": q(1, "s")}, [step("ok", "x > 0", "true")]))

    def test_dimensions_and_invalid_numbers(self):
        for stmt in [step("t", "n+fs", 48480), step("t", "n/fs", 10, "s"),
                     step("t", "n/fs", "0.01", "Hz"), step("t", "n <= fs", "true"),
                     step("t", "fs/n", 100, "dB"), step("t", "n/fs", "1e99999", "s")]:
            self.assertTrue(errors(dict(n=q(480), fs=q(48000, "Hz")), [stmt]))
        for value in [q("NaN"), q("inf"), q(2, "℃"), q(1, "dBm"), q(1, "hz"),
                      {"value": 1, "unit": "1"}, {"value": "1", "unit": []}, None]:
            self.assertTrue(errors({"x": value}, [step("y", "x", 1)]))

    def test_steps_require_inputs_and_preserve_order(self):
        values = {"x": q(2)}
        for chain in [[], [None], [step("y", "z", 1)], [step("x", "x", 2)],
                      [step("y", "x", 2), step("z", "1+1", 2)],
                      [step("y", "x", 2), step("y", "x", 2)],
                      [step("y", "x > 1", "true"), step("z", "y", 1)]]:
            self.assertTrue(errors(values, chain))
        self.assertTrue(errors({}, [step("y", "1+1", 2)]))
        self.assertTrue(errors(self.values, self.steps[:1]))

    def test_untrusted_expression(self):
        for expr in ["True", "a+3", "a/0", "a/a**2", "a//2", "abs(a)", "a.real", "a[0]",
                     "0 < a < 10", "a=1", "a#comment", "()", "a or 1", "a\t+" * 300, None]:
            with self.subTest(expr=expr):
                self.assertTrue(errors({"a": q(1)}, [step("b", expr, 1)]))


if __name__ == "__main__":
    unittest.main()
