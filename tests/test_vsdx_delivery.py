"""Portable offline tests for drawing coverage, editable contents and package relationships."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import patent_delivery as delivery
from patent_vsdx import inspect_vsdx, self_test


def drawing(path, *names, label="进料", image=False, broken=False):
    def relation(kind, target, n=1):
        return f'<Relationship Type="urn:v/{kind}" Id="r{n}" Target="{target}"/>'
    with ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("_rels/.rels", "<Relationships>"+relation("document", "visio/document.xml")+"</Relationships>")
        z.writestr("visio/document.xml", "<VisioDocument/>")
        z.writestr("visio/_rels/document.xml.rels", "<Relationships>"+relation("pages", "pages/pages.xml")+"</Relationships>")
        refs, pages = [], []
        for i, name in enumerate(names, 1):
            pages.append(f'<Page Name="{name}"><Rel r:id="r{i}"/></Page>')
            refs.append(relation("page",f"page{i}.xml",i))
            node = f'<Shape ID="1"><Text>{label}</Text><Section N="Geometry"><Row T="Ellipse"/></Section></Shape>'
            if image:
                node = '<Shape ID="1" Type="Foreign"><ForeignData/></Shape>'
            if broken:
                node += '<Shape ID="2"><Cell N="BeginX"/><Cell N="EndX"/></Shape>'
            connects = '<Connects><Connect FromSheet="2" ToSheet="99"/></Connects>' if broken else ''
            z.writestr(f"visio/pages/page{i}.xml",f'<PageContents xmlns="urn:v"><Shapes>{node}</Shapes>{connects}</PageContents>')
        z.writestr("visio/pages/pages.xml",'<Pages xmlns:r="urn:r">'+''.join(pages)+'</Pages>')
        z.writestr("visio/pages/_rels/pages.xml.rels","<Relationships>"+''.join(refs)+"</Relationships>")


class EditableDrawing(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base, self.new = [Path(tmp.name).resolve()/n for n in ("old","new")]
        for folder in (self.base,self.new):
            folder.mkdir()
            (folder/"说明.md").write_text("技术方案",encoding="utf8")

    def audit(self, **opts):
        return delivery.audit(self.base,self.new,[{"retired":["旧称甲"]}],**opts)

    def test_opc_and_connectors(self):
        self_test()
        self.assertTrue(inspect_vsdx(self.new/"absent.vsdx")["errors"])

    def test_no_figures_or_abstract_only(self):
        (self.new/"普通插图.png").write_bytes(b"image")
        (self.new/"05_摘要附图.txt").write_text("图9",encoding="utf8")
        (self.new/"调研报告.md").write_text("图3 表示相对位置",encoding="utf8")
        self.assertEqual(self.audit()["vsdx"]["expected"],[])
        self.assertFalse(self.audit()["differences"])

    def test_full_set_and_opt_out(self):
        for p in ("fig1.tex","fig2.png","图3_导轨.svg"):
            (self.new/p).write_text("source",encoding="utf8")
        self.assertEqual(self.audit()["vsdx"]["expected"],[1,2,3])
        self.assertEqual(len(self.audit()["differences"]),3)
        self.assertFalse(self.audit(require_vsdx=False)["differences"])
        drawing(self.new/"图1_装置.vsdx","Page-1")
        drawing(self.new/"附图合集.vsdx","图2 装配","图3 导轨")
        result = self.audit()
        self.assertFalse(result["differences"])
        self.assertEqual(result["vsdx"]["covered"],[1,2,3])

    def test_word_captions(self):
        with ZipFile(self.new/"03_说明书附图.docx","w") as z:
            z.writestr("word/document.xml",f'<w:document xmlns:w="{delivery.W[1:-1]}"><w:p><w:t>图</w:t><w:t>1</w:t></w:p><w:p><w:t>图 2</w:t></w:p></w:document>')
        drawing(self.new/"图1_主视图.vsdx","页1")
        result = self.audit()
        self.assertEqual(result["vsdx"]["expected"],[1,2])
        self.assertIn("图2",str(result["differences"]))

    def test_mislabeled_images_and_broken_links(self):
        path = self.new/"图1.vsdx"
        for opts in ({"image":True},{"broken":True}):
            drawing(path,"图1",**opts)
            self.assertTrue(self.audit(require_vsdx=False)["differences"])
        path.write_bytes(b"bad")
        self.assertTrue(self.audit()["differences"])

    def test_consistency_and_retired_terms(self):
        drawing(self.new/"附图.vsdx","图1 前视","图2 后视")
        drawing(self.new/"图1.vsdx","Page-1",label="旧称甲")
        result = self.audit()
        self.assertIn("文字不一致",str(result["differences"]))
        self.assertIn("旧称甲",str(result["manual"]))
        drawing(self.new/"图1.vsdx","图2 后视")
        self.assertIn("图号冲突",str(self.audit()["differences"]))

    def test_old_source_detected(self):
        for i,d in enumerate((self.base,self.new)):
            drawing(d/"图2.vsdx","图2")
            (d/"fig2.tex").write_text(str(i),encoding="utf8")
        # ZIP timestamps need not be identical across repeated builds.
        (self.new/"图2.vsdx").write_bytes((self.base/"图2.vsdx").read_bytes())
        self.assertIn("Visio 文件未更新",str(self.audit()["manual"]))

    def test_book_can_replace_individual_pages(self):
        for i in (1,2):
            drawing(self.base/f"图{i}.vsdx",f"图{i}")
        drawing(self.new/"说明书附图_V1.1.vsdx","图1","图2")
        self.assertEqual(self.audit()["status"],"matched")


if __name__=="__main__":
    unittest.main()
