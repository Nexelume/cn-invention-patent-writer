"""Source-span and tabular unit tests. Only synthetic text is used here."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from patent_quantities import by_line, quoted, tokens


class Quantities(unittest.TestCase):
    def test_counts_and_rates(self):
        text = "采样率为 48,000 Hz，480 个采样点对应10毫秒，同时保留2帧。"
        self.assertEqual(tokens(text), {("48000", "Hz"), ("480", "1"), ("10", "ms"), ("2", "1")})
        self.assertEqual(tokens("480个采样点/480点/480帧"), {("480", "1")})
        self.assertEqual(tokens("４８千赫兹，耗时１.０e-３秒。"), {("48", "kHz"), ("1.0e-3", "s")})
        self.assertEqual(tokens("50 km/h，−12 dB，20摄氏度。"), {("50", "km/h"), ("-12", "dB"), ("20", "°C")})

    def test_range_with_shared_or_explicit_units(self):
        self.assertEqual(tokens("10 至 20 ms，−40℃～＋85℃。"),
                         {("10","ms"), ("20","ms"), ("-40","°C"), ("+85","°C")})
        self.assertEqual(tokens("速率变化 100-200 kHz"), {("100","kHz"), ("200","kHz")})
        self.assertFalse(quoted("−20～10℃", "−20"))
        self.assertEqual(quoted("−20～10℃", "−20～10℃"), {("-20","°C"), ("10","°C")})
        self.assertEqual(tokens("48 kHz/96 kHz"), {("48", "kHz"), ("96", "kHz")})

    def test_metadata_and_case_sensitive_units(self):
        text = ("[0020] 权利要求1至3，实施例9、第5帧、图1A、表1，CN119206877A。"
                "CN 110 866 235 A，公开日2024-12-27，202411455631.2。")
        self.assertFalse(tokens(text))
        self.assertFalse(tokens("错误大小写 48 KHZ, 12 DB, 10 MS, 25 hz, 8 mfoo，4 m/min。"))
        self.assertFalse(tokens("2 m·s⁻²，3 m / s，4 m⁻¹，5 V／m，12个月。"))
        self.assertEqual(tokens("2 mA，3 MAh，5 MA，8 m/s²。"), {("2", "mA"), ("8", "m/s²")})

    def test_quotes_do_not_change_sign_decimals_or_units(self):
        for text, short in [("−12.50 dB", "12.50 dB"), ("− 5℃", "5℃"),
                            ("1e-4 s", "4 s"), ("-1.25 s", ".25 s"), ("0.480 s", "480 s"),
                            ("48,000 Hz", "000 Hz"), ("10 ms", "10 m"), ("10 m/s", "10 m"),
                            ("10 ms，两者均10 ms", "10 ms"), ("−5℃", "-5℃")]:
            with self.subTest(case=text, quote=short):
                self.assertFalse(quoted(text, short))
        self.assertEqual(quoted("每路均为 −12.50 dB。", "−12.50 dB"), {("-12.50", "dB")})
        self.assertEqual(quoted("温度 1 ℃，温差为 2 ℃。", "1 ℃"), {("1", "°C")})

    def test_markdown_and_word_table_lines(self):
        text = ("算例\r\n|序号|采样率（kHz）|帧长/ms|样本数|\r\n|---|---:|---|---|\r\n"
                "|1|48|10|480|\r\n|2|44.1|20|882|\r\n结论另列。")
        first, second = {("48","kHz"), ("10","ms"), ("480","1")}, {("44.1","kHz"), ("20","ms"), ("882","1")}
        self.assertEqual(by_line(text), {4:first, 5:second})
        self.assertEqual(quoted(text, "|2|44.1|20|882|"), second)
        self.assertFalse(quoted(text, "4.1|"))
        self.assertEqual(tokens("| 帧长 | 采样率(kHz) |\n| 480 | 48 |"), {("480","1"), ("48","kHz")})
        self.assertEqual(tokens("序号\t时长[ms]\n1\t8~10"), {("8","ms"), ("10","ms")})
        self.assertFalse(tokens("|序号|频率(KHZ)|\n|01|48|"))

    def test_unit_column_and_explicit_override(self):
        text = "| 指标 | 数值 | 单位 |\n|温度|-20|℃|\n|采样率|48|千赫兹|"
        self.assertEqual(tokens(text), {("-20", "°C"), ("48","kHz")})
        self.assertFalse(quoted(text, "20"))
        self.assertEqual(quoted(text, "48"), {("48", "kHz")})
        self.assertEqual(tokens("|采样率(kHz)|帧长(ms)|\n|48000 Hz|10|"), {("48000","Hz"), ("10","ms")})


if __name__ == "__main__":
    unittest.main()
