"""Source extraction fixtures. Sample counts follow N = sampling rate * seconds."""
from pathlib import Path
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_checks as checks
import patent_gate as gate


def paragraph(s):
    return f"<w:p><w:r><w:t>{escape(s)}</w:t></w:r></w:p>"


def row(*cells):
    return "<w:tr>" + "".join("<w:tc>"+paragraph(s)+"</w:tc>" for s in cells) + "</w:tr>"


class ScenarioInputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def word(self, body, name="说明书.docx"):
        path = self.folder / name
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="urn:w" xmlns:m="urn:m">'
                       f"<w:body>{body}</w:body></w:document>")
        return path

    def test_regular_rows_and_unchanged_source_quotations(self):
        rows = row("采样率（Hz）", "帧长（ms）", "每通道采样点数")
        for rate in (48000, 44100):
            rows += row(str(rate), "20", str(rate * 20 // 1000))
        p = self.word(paragraph("实施例一") + "<w:tbl>"+rows+"</w:tbl>" + paragraph("以上为计算值。"))
        raw, _ = checks.read_documents(p)
        view, warnings = checks.read_documents(p, scenario_tables=True)
        self.assertFalse(warnings)
        self.assertIn("48000\n20\n960", raw["specification"])
        self.assertEqual(view["specification"].splitlines(), [
            "实施例一", "| 采样率（Hz） | 帧长（ms） | 每通道采样点数 |",
            "| 48000 | 20 | 960 |", "| 44100 | 20 | 882 |", "以上为计算值。"])
        probe = [dict(id="join", rules=[dict(kind="forbid", terms=["4800020960"])])]
        self.assertEqual(checks.regress(view, probe)[0]["status"], "pass")

    def test_table_headings_do_not_move_numbered_claims_or_abstract(self):
        claim = "1. 一种采样方法，其特征在于，按帧提取采样点。"
        p = self.word(paragraph("权利要求书")+paragraph(claim)+paragraph("说明书")
                      + paragraph("具体实施方式")+"<w:tbl>"+row("说明书", "权利要求书", "摘要")
                      + row("20 ms", "1", "960 个采样点")+"</w:tbl>"
                      + paragraph("说明书摘要")+paragraph("按帧处理信号。"), "合稿.docx")
        for opt in (False, True):
            docs, warnings = checks.read_documents(p, scenario_tables=opt)
            self.assertFalse(warnings)
            self.assertEqual(docs["claims"], claim)
            self.assertEqual(docs["abstract"], "按帧处理信号。")
            self.assertIn("960 个采样点", docs["specification"])
            claims = [q["id"] for q in gate.checklist(docs, [], []) if q["id"].startswith("claim.")]
            self.assertEqual(claims, ["claim.1"])

    def test_markdown_unchanged_with_two_columns(self):
        text = "每通道样本数，帧长 20 ms。\n| 采样率 | 点数 |\n|---|---|\n|48 kHz|960|"
        (self.folder/"说明书.md").write_text(text, encoding="utf8")
        self.assertEqual(checks.read_documents(self.folder, scenario_tables=True),
                         ({"specification": text}, []))

    def test_complex_tables_do_not_invent_a_computed_number(self):
        cell = "<w:tc><w:tcPr><w:gridSpan w:val='2'/></w:tcPr>" + paragraph("48000") + paragraph("20") + "</w:tc>"
        nested = "<w:tc><w:tbl>"+row("960", "点")+"</w:tbl></w:tc>"
        p = self.word("<w:tbl><w:tr>"+cell+nested+"</w:tr></w:tbl>")
        docs, warnings = checks.read_documents(p, scenario_tables=True)
        text = docs["specification"]
        self.assertEqual(text.count("960"), 1)
        self.assertNotIn("4800020", text)
        self.assertIn("行列", "".join(warnings))
        self.assertIn("合并", "".join(warnings))

    def test_image_and_formula_caveats_are_preserved(self):
        p = self.word(paragraph("帧长由采样率和点数确定。") +
                      "<w:tbl><w:tr><w:tc><w:p><m:oMath><m:r><m:t>N</m:t></m:r></m:oMath>"
                      "</w:p></w:tc><w:tc><w:p><w:r><w:drawing/></w:r></w:p></w:tc></w:tr></w:tbl>")
        docs, warnings = checks.read_documents(p, scenario_tables=True)
        self.assertIn("N", docs["specification"])
        self.assertIn("图片", "".join(warnings))
        self.assertIn("公式", "".join(warnings))


if __name__ == "__main__":
    unittest.main()
