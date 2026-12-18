"""技术结论端到端测试。所有记录只写入临时资料库。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import patent_conclusions as pc
import patent_library as lib
import patent_portfolio as board


class ConclusionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for k in ("feed","other"):
            lib.save(lib.folder(self.root,k), [], k)
        self.row = dict(id="Q07",base=0,question="滑台必须配双导轨吗",
                        aliases=["一定要用两条导轨吗","单轨能否满足低载要求"],
                        scope="低载静载试验",state="EVIDENCE_LIMITED",
                        answer="只试验了双轨，无单轨承重对照",evidence="试验记录表3",
                        revisit="取得相同载荷和材料下的对照数据")
        self.cause = dict(op="reopen",id="Q07",base=1,kind="new_data",source="新试验记录表4",
                          impact="新增相同载荷下的单轨承重读数")
        self.policy = dict(version="V1.9",preferred="写明导轨的数量、位置及受力条件",
                           retired=["双轨","承载轨组"],source="样机版本1.9，图2及表3的表达决定")
        self.wording = dict(op="wording",id="Q07",base=1,wording=self.policy)

    def put(self, *rows):
        return pc.finish(self.root,"feed",list(rows))

    def get(self):
        return pc.read(self.root,"feed").get("feed",{}).get("Q07",[])

    def test_dry_run_and_read_only(self):
        pc.finish(self.root,"feed",[self.row],preview=True)
        self.assertFalse((self.root/board.DB).exists())
        self.assertEqual(pc.lookup(self.root,"feed")["count"],0)
        self.put(self.row)
        before=(self.root/board.DB).read_bytes()
        self.assertFalse(pc.finish(self.root,"feed",{"questions":["一定要用两条导轨吗？"]})["clear"])
        self.assertFalse(pc.lookup(self.root,"other")["matches"])
        self.assertTrue(pc.finish(self.root,"feed",[self.cause],preview=True)["clear"])
        self.assertEqual((self.root/board.DB).read_bytes(),before)

    def test_alias_and_fuzzy_checks(self):
        self.put(self.row)
        self.put(dict(op="alias",id="Q07",base=1,aliases=["单根直线轨道能否胜任"]))
        rows = [self.get()[-1]]
        prior = self.get()[0]
        self.assertEqual(rows[0]["answer"],prior["answer"])
        for q in ["滑台必须配双导轨吗？","单根直线轨道能否胜任","请再核实到底一定要用两条导轨吗",
                  {"question":"抗弯要加强吗","against":["Q07"]}]:
            self.assertEqual(pc.screen(rows,[q])[0]["blocked_by"],["Q07"])
        topic = dict(question="滑台必须配双导轨吗，冲击载荷下",distinct={"Q07":"冲击载荷与静载条件不同"})
        self.assertFalse(pc.screen(rows,[topic])[0]["blocked_by"])
        self.assertTrue(pc.screen(rows,[dict(topic,question=self.row["question"])])[0]["blocked_by"])
        self.assertFalse(pc.screen(rows,["送纸电机的转速上限是多少"])[0]["matches"])

    def test_cannot_relabel_or_overwrite(self):
        self.put(self.row)
        for bad in [dict(self.row,state="REOPENED",base=1),dict(self.row,id="Q2"),
                    dict(self.row,base=1,state="OPEN"),dict(self.row,base=1,state="RESOLVED"),
                    dict(self.row,id="Q2",question="要求改变了吗",aliases=["一定要用两条导轨吗？"]),
                    dict(self.row,id="Q2",question="滑台必须配双导轨吗，增加宽度时",aliases=["加宽后是否必须双轨"])]:
            with self.assertRaises(ValueError):
                self.put(bad)
        self.assertEqual(len(self.get()),1)

    def test_trigger_and_history(self):
        self.put(self.row)
        for bad in [dict(self.cause,kind="new_chat"),dict(self.cause,impact=""),
                    dict(self.cause,source=self.row["evidence"]),dict(self.cause,base=0)]:
            with self.assertRaises(ValueError):
                self.put(bad)
        self.put(self.cause)
        latest=self.get()[-1]
        self.assertEqual(latest["previous_state"],"EVIDENCE_LIMITED")
        self.assertEqual(latest["action"],"review_delta")
        self.assertEqual(latest["answer"],self.row["answer"])
        self.put(dict(self.row,base=2,state="RESOLVED",answer="样机在限定载荷下单轨满足要求",
                      evidence="复核表4及载荷记录"))
        self.assertEqual([r["state"] for r in self.get()],["EVIDENCE_LIMITED","REOPENED","RESOLVED"])
        with self.assertRaises(ValueError):
            self.put(dict(self.cause,base=3))

    def test_active_and_settled(self):
        self.put(dict(self.row,state="OPEN"))
        self.put(dict(self.row,state="INVESTIGATING",base=1))
        self.put(dict(self.row,state="DEFERRED",base=2))
        self.assertFalse(pc.finish(self.root,"feed",{"questions":[self.row["question"]]})["clear"])
        self.put(dict(self.cause,base=3,kind="user_request",source="发明人第7次明确复查要求"))
        self.put(dict(self.row,base=4,state="REJECTED"))
        self.assertEqual(self.get()[-1]["action"],"exclude")

    def test_transaction_and_tampering(self):
        self.put(self.row)
        alias = dict(op="alias",id="Q07",base=1,aliases=["导轨有两条才行吗"])
        result = pc.finish(self.root,"feed",{"conclusions":[alias],"questions":[alias["aliases"][0]]})
        self.assertFalse(result["clear"])
        self.assertEqual(len(self.get()),1)
        with self.assertRaises(ValueError):
            self.put(alias,alias)
        self.assertEqual(len(self.get()),1)
        with closing(board.connect(self.root,True)) as con, con:
            con.execute("UPDATE conclusion_events SET payload='{}'")
        with self.assertRaises(ValueError):
            self.get()
        self.assertIn("conclusions_error",board.status(self.root))
        self.assertFalse(pc.lookup(self.root,"other")["matches"])

    def test_concurrent_revision(self):
        self.put(self.row)
        def attempt(alias):
            try:
                self.put(dict(op="alias",id="Q07",base=1,aliases=[alias]))
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt,["单轨能用吗","一定用双轨吗"])),1)
        self.assertEqual(len(self.get()),2)

    def test_wording_cli_preserves_technical_history_and_scope(self):
        def run(*args, data=None):
            command = [sys.executable,"-I","-B","-X","utf8",pc.__file__,"--root",str(self.root),*args]
            return json.loads(subprocess.check_output(command,
                                input=json.dumps(data, ensure_ascii=False).encode("utf8")).decode("utf8"))
        self.put(self.row)
        pc.finish(self.root,"other",[self.row])
        old = self.get()[0]
        before = (self.root/board.DB).read_bytes()
        preview = run("check","feed","-",data=[self.wording])
        self.assertFalse(preview["saved"])
        self.assertEqual(preview["preview"][0]["revision"],2)
        self.assertEqual((self.root/board.DB).read_bytes(), before)
        self.assertEqual(run("finish","feed","-",data=[self.wording])["saved"][0]["revision"],2)
        hit = run("recall","feed","承载轨组如何确定")["matches"][0]
        for name in pc.CORE | {"action"}:
            self.assertEqual(hit[name],old[name])
        self.assertEqual(hit["wording"],self.policy)
        self.assertEqual(hit["wording_conflicts"],["双轨"])
        self.assertIn("wording_warning",hit)
        self.assertEqual(hit["match"],"wording")
        self.assertEqual(pc.summaries(self.root)["feed"][0]["wording"],self.policy)
        self.assertEqual(run("history","feed","Q07")["history"][0],old)
        self.assertNotIn("wording_warning",self.get()[-1])
        self.assertNotIn("wording",pc.summaries(self.root)["other"][0])
        self.assertFalse(pc.lookup(self.root,"other","承载轨组")["matches"])
        self.assertTrue(pc.finish(self.root,"feed",{"questions":["承载轨组用何种材料制造"]})["clear"])
        self.assertFalse(pc.finish(self.root,"feed",{"questions":[self.row["aliases"][0]]})["clear"])

    def test_wording_cannot_overwrite_or_bypass_integrity(self):
        self.put(self.row)
        for bad in [dict(self.wording,id="Qnew",base=0),dict(self.wording,state="RESOLVED"),
                    dict(self.wording,answer="修改技术含义"),dict(self.wording,base=0),
                    dict(self.wording,wording=dict(self.policy,source="未核")),
                    dict(self.wording,wording=dict(self.policy,retired="双轨")),
                    dict(self.wording,wording=dict(self.policy,retired=["双轨","双 轨"])),
                    dict(self.wording,wording=dict(self.policy,preferred="双轨"))]:
            with self.assertRaises(ValueError):
                self.put(bad)
        with self.assertRaises(ValueError):
            self.put(self.wording,dict(self.wording,base=2))
        self.assertEqual(len(self.get()),1)

    def test_wording_follows_alias_and_reopen_but_not_other_issues(self):
        self.put(dict(self.row,wording=self.policy))
        self.put(dict(op="alias",id="Q07",base=1,aliases=["受力导轨数量下限是多少"]))
        self.put(dict(self.cause,base=2))
        self.put(dict(self.row,base=3,state="RESOLVED",answer="规定载荷下仅需一条导轨",
                      evidence="样机表4第3行"))
        self.assertTrue(all(row["wording"] == self.policy for row in self.get()))
        next_policy = dict(self.policy,version="V1.10",retired=["单列导轨"],preferred="按导轨实际数量表述")
        self.put(dict(self.wording,base=4,wording=next_policy))
        hit = pc.lookup(self.root,"feed","承载轨组")["matches"][0]
        self.assertEqual(hit["wording"],next_policy)
        self.assertFalse(hit["wording_conflicts"])
        self.assertNotIn("wording_warning",hit)
        self.assertEqual(pc.wording_conflicts("原理图中的单 列\n导轨",next_policy),["单列导轨"])
        self.assertFalse(pc.wording_conflicts("原理图中的单列导轨",None))


if __name__=="__main__":
    unittest.main(verbosity=2)
