"""Synthetic Word and claim checks, with an optional read-only published example."""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import check_form as form

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def para(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def mr(text):
    return f"<m:r><m:t>{text}</m:t></m:r>"


def report(path, kind):
    text, meta = form.read_text(path)
    rep = form.Report()
    form.check_all(text, meta, None, None, rep, kind)
    return text, meta, {item.split()[0]: status for status, item, *_ in rep.rows}


class DocxRegression(unittest.TestCase):
    def word(self, body):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "稿件.docx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="{W}" xmlns:m="{M}">'
                       f'<w:body>{body}</w:body></w:document>')
        return path

    def test_word_subscript_superscript_and_l(self):
        def aligned(val, text):
            return (f'<w:r><w:rPr><w:vertAlign w:val="{val}"/></w:rPr>'
                    f'<w:t>{text}</w:t></w:r>')
        doc = self.word('<w:p><w:r><w:t>H</w:t></w:r>' + aligned('subscript', 'Z') +
                        aligned('superscript', 'H') + '</w:p>' +
                        para('第l个扬声器为第1行，频率1 Hz。'))
        text, meta = form.read_text(doc)
        self.assertEqual(text.splitlines(), ['H_Z^H', '第l个扬声器为第1行，频率1 Hz。'])
        self.assertEqual(meta['script_runs'], 2)

    def test_math_fraction_and_indices(self):
        numerator = (f'<m:sSubSup><m:e>{mr("H")}</m:e><m:sub>{mr("Zi")}</m:sub>'
                     f'<m:sup>{mr("H")}</m:sup></m:sSubSup>')
        denominator = f'<m:sSup><m:e>{mr("10")}</m:e><m:sup>{mr("−12")}</m:sup></m:sSup>'
        def read(num, den):
            return form.read_text(self.word(f'<w:p><m:oMath><m:f><m:num>{num}</m:num>'
                                           f'<m:den>{den}</m:den></m:f></m:oMath></w:p>'))
        text, meta = read(numerator, denominator)
        self.assertEqual(text.strip(), '(H_{Zi}^H)/(10^{−12})')
        self.assertNotEqual(text, read(denominator, numerator)[0])
        self.assertEqual(meta['equations'], 1)
        self.assertEqual(meta['formula_limits'], [])

    def test_count_layout_not_native_objects(self):
        atom = '<m:oMath>' + mr('x') + '</m:oMath>'
        line = '<w:p><w:r><w:t>计算</w:t></w:r>' + atom * 3 + '</w:p>'
        tag = '<w:r><w:tab/><w:t>（甲）</w:t></w:r>'
        labelled = '<w:p><m:oMathPara>' + atom * 2 + '</m:oMathPara>' + tag + '</w:p>'
        doc = self.word(para('权利要求书') + line + para('说明书') + labelled +
                        '<w:p>' + atom + '</w:p>' + para('说明书摘要') + para('参见文献式（6）'))
        text, meta = form.read_text(doc)
        rep = form.Report()
        form.check_all(text, meta, None, None, rep, 'application')
        self.assertEqual((meta['equations'], meta['display_blocks'], meta['inline_math']), (6, 2, 3))
        self.assertEqual(meta['section_math']['claims'], (0, 3))
        self.assertEqual(meta['section_math']['spec'], (2, 0))
        self.assertIn('说明书独立列式 2 处，行内数学对象 0 个', rep.render(meta))
        self.assertNotIn('6 个公式', rep.render(meta))

    def test_multiple_symbols_and_numbered_blocks(self):
        atom = '<m:oMath>' + mr('v') + '</m:oMath>'
        body = '<w:p><w:r><w:t>令</w:t></w:r>' + atom * 125 + '</w:p>'
        for n in range(1, 22):
            body += '<w:p>' + atom + f'<w:r><w:t>（{n}）</w:t></w:r></w:p>'
        _, meta = form.read_text(self.word(body))
        self.assertEqual((meta['equations'], meta['display_blocks'], meta['inline_math']), (146, 21, 125))

    def test_text_scripts_and_math_in_cells(self):
        atom = '<m:oMath>' + mr('t') + '</m:oMath>'
        body = ('<w:p><w:r><w:t>H</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/>'
                '</w:rPr><w:t>Z</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p>'
                '<w:r><w:t>令</w:t></w:r>' + atom + '</w:p></w:tc></w:tr></w:tbl>')
        _, meta = form.read_text(self.word(body))
        self.assertEqual((meta['script_runs'], meta['display_blocks'], meta['inline_math']), (1, 0, 1))

    def test_math_in_selected_alternate_content(self):
        atom = '<m:oMath>' + mr('v') + '</m:oMath>'
        body = ('<w:p><w:AlternateContent><w:Choice>' + atom + '</w:Choice>'
                '<w:Fallback>' + atom + atom + '</w:Fallback></w:AlternateContent></w:p>')
        _, meta = form.read_text(self.word(body))
        self.assertEqual((meta['equations'], meta['display_blocks'], meta['inline_math']), (1, 1, 0))

    def test_uncertain_formula_is_flagged(self):
        doc = self.word('<w:p><m:oMath><m:f><m:num>' + mr('a') +
                        '</m:num></m:f></m:oMath></w:p>')
        _, meta = form.read_text(doc)
        self.assertTrue(meta['formula_limits'])

    def test_image_in_claims_and_elsewhere(self):
        title = para('权利要求书')
        claim = para('1.一种装置，其特征在于，包含支架。')
        drawing = '<w:p><w:r><w:drawing/></w:r></w:p>'
        spec = para('说明书') + para('技术领域') + para('本申请涉及机械技术领域。')
        for body, kind, expected in [
            (title + claim + spec + drawing, 'application', 'PASS'),
            (title + claim + drawing + spec, 'application', 'WARN'),
            (title + claim + para('说明书附图') + drawing, 'claims', 'PASS'),
            (drawing + claim, 'claims', 'WARN'),
            (claim + drawing, 'claims', 'WARN'),
            (title + claim + drawing + spec + drawing, 'application', 'WARN'),
        ]:
            _, meta, status = report(self.word(body), kind)
            self.assertEqual(status["C3"], expected)
            self.assertEqual(meta["claim_images"], int(expected == 'WARN'))

    def test_claim_values_are_not_reference_numbers(self):
        body = ('每区至少启用1个控制点，至少有1个，取值为1表示启用，取值为0表示未启用，'
                '区内权重的和为1，均由2级构成，取逻辑函数值的2倍，分别加1，与1相加，'
                '将其与1相加，频率为1000 Hz，分辨率达到10.2毫米，长度12毫米，'
                '根据权利要求1至3中任一项，步骤2，传感器（3），传感器(12)。')
        self.assertEqual(list(form.bare_figure_marks(body)), [])

    def test_genuine_reference_numbers_survive_quantity_filter(self):
        body = '支架12与壳体2连接，传感器1位于导轨3上，插头1001对准孔道4，气缸 10动作。'
        hits = list(form.bare_figure_marks(body))
        for mark in ('支架12', '壳体2', '传感器1', '导轨3', '插头1001', '孔道4', '气缸 10'):
            self.assertTrue(any(hit.endswith(mark) for hit in hits), (mark, hits))
        doc = self.word(para('1.一种夹具，其特征在于，所述支架12与壳体2连接。'))
        self.assertEqual(report(doc, 'claims')[2]['C5'], 'WARN')


if __name__ == "__main__":
    unittest.main()
