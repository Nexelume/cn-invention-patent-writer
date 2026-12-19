"""Exercise the actual workflow in a disposable, unregistered case."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import patent_workflow as wf

def test():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        wf.ledger.create(root,"测试用反馈控制器")
        def write(path,text):
            path.write_text(text,encoding="utf8")
            return path
        def scan(path,*args,mode="initial"):
            options=wf.parser().parse_args(["scan","--mode",mode,"--project",tmp,"--draft",str(path),*map(str,args)])
            return wf.scan(options)
        d=root/"parts";d.mkdir()
        claims=write(d/"权利要求书.md","1. 一种反馈方法，其特征在于，采集位置；根据预测偏差驱动滑台。\n"
            "2. 根据权利要求1所述的反馈方法，其特征在于，采用红外测距。\n"
            "3. 根据权利要求1或2所述的反馈方法，其特征在于，记录实测偏差。")
        spec=write(d/"说明书.md","一种反馈方法\n技术领域\n机械控制。\n背景技术\n固定驱动存在偏差。\n发明内容\n通过反馈预期减小偏差。\n"
            "附图说明\n图1为驱动框图。\n具体实施方式\n输入位置，采用CNN估计偏差，训练阶段更新参数，控制器接收估计值并驱动滑台。\n![图1](../结构.svg)")
        graph=write(root/"结构.svg","<svg/>")
        evidence=write(root/"对比.md","试验用文献，固定驱动。")
        assert any("未绑定" in x for x in scan(d)["blockers"])
        options=("--evidence",graph,"--evidence",evidence)
        r=scan(d,*options)
        assert not r["blockers"],r["blockers"]
        ids={x["id"]:x for x in r["items"]}
        for key in ("ai.application","ai.training","support.1.3","visual.1","ladder.3","layers.reverse","recheck.evidence.2"):
            assert "six."+key in ids,key
        assert all(val in ids["six.ladder.3"]["prompt"] for val in ("3→1","3→2→1"))
        assert len([k for k in ids if k.startswith("six.form.")])==sum(f["status"]!="FAIL" for f in r["form"])
        for item in ids.values():
            if "audit" not in item.get("review_fields",{}):continue
            row=dict(id=item["id"],verdict="pass",finding="滑台位置用于反馈调节电机行程。",evidence="说明书第3段")
            assert wf.gate.validate([item],[row])
            row["audit"]={k:"依据待核查" for k in item["review_fields"]["audit"]}
            assert wf.gate.validate([item],[row])
        for path in (spec,graph,evidence,claims):
            old=path.read_bytes()
            path.write_bytes(old+b"\n")
            result=wf.verify(scan(d,*options),{"fingerprint":r["fingerprint"],"answers":[]})
            assert any("失效" in x for x in result["blockers"])
            path.write_bytes(old)
        base=write(root/"base.md","## 权利要求书\n"+claims.read_text("utf8").replace("红外","激光"))
        delta=scan(claims,"--base",base,mode="revision")
        assert any(x["id"].startswith("six.recheck.") and "从属" in x["prompt"] for x in delta["items"])
        partial=write(root/"技术交底书.md","技术交底书\n一、发明名称\n一种滑台\n二、技术领域\n机械控制。")
        strict=scan(partial)
        assert any("D1 " in x for x in strict["blockers"])
        loose=scan(partial,mode="review")
        assert not loose["blockers"]
        assert any(f["item"].startswith("D1 ") and f["status"]=="WARN" for f in loose["form"])
        warn=next(i for i in loose["items"] if i["id"].startswith("six.form.") and "D1 " in i["prompt"])
        assert warn["review_fields"]["audit"] and not warn["allow_na"]
        assert not any(i["id"].startswith("six.ai.") for i in loose["items"])
        for word in ("训练CNN模型","基于AI计算","通过MLP预测","采用随机森林"):
            assert wf.six.AI.search(word)
        assert not wf.six.AI.search("CHAIN")
        for operation,optional in [("将输入交由预训练模型计算",True),("更新神经网络参数",False)]:
            probe=write(root/"权利要求书.md","1. 一种控制方法，其特征在于，"+operation+"。")
            ai={item["id"]:item["allow_na"] for item in scan(probe)["items"]}
            assert ai["six.ai.application"] is False and ai["six.ai.training"] is optional,ai
        assert scan(partial,"--disclosure-layout","custom","--mandate","限校内模板")["disclosure_checks"][0]["layout"]=="custom"
    print("six audits via scan/verify PASS")

if __name__=="__main__":
    test()
