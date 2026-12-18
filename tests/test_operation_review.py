"""Cross-project tests for expression, mechanisms, delivery and versioned terms."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest
import zipfile

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent/"scripts"))
import patent_gate as gate
import patent_delta as delta
import patent_workflow as wf
import patent_operations as ops
import patent_delivery as release
import patent_library as lib
import patent_conclusions as mem


class OperationReview(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.a, self.b = self.root/"a", self.root/"b"
        self.a.mkdir()
        self.b.mkdir()
        self.db = self.root/"library"
        patcher = patch.object(lib, "ROOT", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def scan(self, x,y, *options):
        f,g = self.a/"稿.md",self.b/"稿.md"
        f.write_text(x,encoding="utf8")
        g.write_text(y,encoding="utf8")
        return wf.scan(wf.parser().parse_args(["scan","--project",str(self.root),"--mode","wording",
                           "--base",str(f),"--draft",str(g),*options]))

    def tags(self,x,y):
        return " ".join(k for d in delta.compare({"all":x},{"all":y}) for k in d["tags"])

    def term(self):
        lib.save(lib.folder(self.db,"mix"), [],"混配")
        original = dict(id="Q11",base=0,question="如何汇总各探头响应？",aliases=["探头如何求和"],
            scope="本组输入",state="RESOLVED",answer="使用融合核权重加权求和",evidence="实施例一第3段",
            revisit="分母或分组方式改变")
        mem.finish(self.db,"mix",[original])
        p = dict(version="V2.1",source="新版说明书第10段",preferred="按各探头的系数加权求和",retired=["融合核权重"])
        mem.finish(self.db,"mix",[dict(id="Q11",base=1,op="wording",wording=p)])

    def test_R01_name_only_when_useful(self):
        def prompt(t):
            return next(q["prompt"] for q in gate.checklist({"all":t},[],[],mode="wording") if q["id"]=="prose")
        self.assertIn("「通道融合因子」出现1次",prompt("加权所用系数称为通道融合因子。"))
        self.assertNotIn("出现1次",prompt("按通道求和。"))

    def test_R02_path(self):
        base = "对本组各测点加权求和。"
        self.assertIn("等权",self.tags(base,"对本组各测点取算术平均。"))
        self.assertNotIn("等权",self.tags(base,"对本组各测点分别加权求和。"))

    def test_R03_order(self):
        self.assertIn("取幅值",self.tags("先加权求和再取幅值。","先取幅值再加权求和。"))
        self.assertEqual((0.5,0,1),ops._contrast((1,-1),(.75,.25)))
        self.assertEqual((1,0,2),ops._contrast((2j,-2j),(.25,.75)))

    def test_R04_object_and_denominator(self):
        self.assertIn("权重用途",self.tags("按特征权重求和。","按测量权重求和。"))
        self.assertIn("归一化",self.tags("以组内像素归一化。","以全部像素归一化。"))

    def test_R05_optional(self):
        x = "求解时可以使用迭代法。"
        report = self.scan(x,x.replace("可以","必须"))
        self.assertTrue(any("可选与必要" in v for v in report["blockers"]))

    def test_R06_no_extrapolation(self):
        x = "各工况的平均误差降低。"
        self.assertIn("逐样本",self.tags(x,"所有工况的误差均降低。"))
        self.assertNotIn("逐样本",self.tags(x,"这不能说明所有工况的误差均降低。"))
        self.assertNotIn("逐样本",self.tags(x,"在其他工况下的平均误差降低。"))

    def test_R07_evidence(self):
        x = "理论推导预计振幅降低。"
        self.assertIn("验证结论",self.tags(x,"实验表明振幅降低。"))
        self.assertNotIn("验证结论",self.tags(x,"尚无实验表明振幅降低。"))

    def test_R08_versioned_terms_and_scan(self):
        self.term()
        q = mem.lookup(self.db,"mix","融合核权重")["matches"][0]
        self.assertIn("融合核权重",q["wording_conflicts"])
        self.assertIn("融合核权重",q["answer"])
        for key in ("mix","another"):
            state = self.scan("求和。","根据融合核权重求和。","--direction",key)
            self.assertEqual(any("历史用语" in m for m in state["warnings"]),key=="mix")

    def test_R09_all_related_deliveries(self):
        rules = [dict(retired=["融合核权重"])]
        for folder,version,pic in [(self.a,"V1.0",b"before"),(self.b,"V1.1",b"after")]:
            f = folder/("申请稿_"+version+".md")
            f.write_text("按各探头的系数求和。",encoding="utf8")
            (folder/"交底书.md").write_text("融合核权重",encoding="utf8")
            (folder/"图2.png").write_bytes(pic)
            with zipfile.ZipFile(folder/"附图.docx","w") as doc:
                doc.writestr("word/document.xml",'<document/>')
                doc.writestr("word/media/image2.png",b"before")
        result = release.audit(self.a,self.b,rules)
        self.assertEqual(result["status"],"different")
        self.assertTrue(any("附图未同步" in t for t in result["differences"]))
        self.assertTrue(any("交底书" in t for t in result["manual"]))
        (self.a/"附表.txt").write_text("旧版",encoding="utf8")
        self.assertIn("附表.txt",str(release.audit(self.a,self.b,rules)["differences"]))

    def test_R10_existing_evidence(self):
        q = self.scan("实现取样。","对材料取样。","--mandate","保留结论，不增加实验")
        self.assertIn("不启动补验",next(t["prompt"] for t in q["items"] if t["id"]=="scope-check"))
        self.assertIn("未经委托不补实验",next(t["prompt"] for t in q["items"] if t["id"]=="evidence"))

    def test_R11_count_is_not_scope(self):
        x = "1. 一种控制方法，其特征在于，对传感器数据加权求和。\n2. 根据权利要求1所述的方法，采用热电偶。"
        report = self.scan(x,x.replace("加权求和","取算术平均"))
        self.assertTrue(any("等权" in tag for d in report["changes"] for tag in d["tags"]))
        self.assertTrue(any("从属项继承" in tag for d in report["changes"] for tag in d["tags"]))

    def test_R12_reuse_and_isolation(self):
        self.term()
        self.assertFalse(mem.finish(self.db,"mix",dict(questions=["探头如何求和"]),preview=True)["clear"])
        self.assertEqual(release.policies("other"),[])
        self.assertEqual(release.policies("mix")[0]["version"],"V2.1")

    def test_formula_only_change_and_subdirectory(self):
        for folder, sym in [(self.a,"x"),(self.b,"y")]:
            (folder/"材料").mkdir()
            with zipfile.ZipFile(folder/"材料"/"交底.docx","w") as z:
                z.writestr("word/document.xml",'<r xmlns:m="'+release.M[1:-1]+'"><m:oMath><m:t>'+sym+'</m:t></m:oMath></r>')
        self.assertTrue(release.audit(self.a,self.b,wording=True)["differences"])
        self.assertFalse(release.audit(self.a,self.b,wording=False)["differences"])

    def test_ambiguous_directories_fail(self):
        for folder in [self.a,self.b]:
            (folder/"稿_V3.7.md").write_text("文字",encoding="utf8")
        (self.a/"稿_V3.8.md").write_text("文字",encoding="utf8")
        with self.assertRaises(ValueError):
            release.audit(self.a,self.b)
        with self.assertRaises(ValueError):
            release.audit(self.a,self.a)


if __name__=="__main__":
    unittest.main()
