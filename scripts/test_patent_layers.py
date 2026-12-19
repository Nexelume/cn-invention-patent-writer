
"""Regression fixtures for placement and formula migration. Never modify user manuscripts."""
import tempfile
from pathlib import Path
import json
def test(Report,check_all):
    def inspect(t,previous="",path=None,kind="disclosure"):
        r=Report()
        check_all(t,dict(kind="text",path=path,previous=previous),None,None,r,kind)
        return {row[1].split()[0] for row in r.rows if row[0]=="WARN" and row[1].startswith("L")}
    for case in ("采用GELU激活。","采用双精度乔列斯基分解。","对批次内误差取均值，再取自然对数。","取下限10^−12。","一次前向计算给出多个设计频点的结果。"):
        for kind,h in (("disclosure","5.5 核心技术原理及实现方法"),("application","发明内容")):
            assert "L4" in inspect(h+"\n"+case,kind=kind),case
            assert "L4" not in inspect("具体实施方式\n"+case,kind=kind)
    assert "L4" in inspect("1. 一种调节方法，采用Softplus。",kind="claims")
    assert "L4" not in inspect("2. 根据权利要求1所述的方法，采用Softplus。",kind="claims")
    assert "L4" not in inspect("发明内容\n采用学习模型预测两个参数。")
    a="E=x+y（1）\nc=u*v（2）\n式（1）的两项分别对应两区误差。"
    b="c=u*v（1）\nE=x+y（2）\n式（1）的两项分别对应两区误差。"
    assert "L7" in inspect(b,a)
    assert "L7" not in inspect(b.replace("式（1）","式（2）"),a)
    assert "L6" in inspect(b+"\n求解式（3）。")
    assert "L6" in inspect(b+"\nx=y（2）")
    assert "L6" not in inspect(b+"\n文献[1]式（6）")
    external="（二）现有技术对比表\n式（1）的两项分别对应两区误差。\n四、本发明所要解决的技术问题\n"
    assert "L7" not in inspect(external+b.replace("式（1）","式（2）"),external+a)
    assert "L7" in inspect(external+b,external+a)
    old="c=u*v（1）\nE=x+y（2）\n式（2）的第一项为误差。"
    stale="E=x+y（1）\n式（2）的两项分别是误差和代价。\nc=u*v（2）"
    assert "L7" in inspect(stale,old)
    assert "L7" not in inspect(stale.replace("式（2）","式（1）"),old)
    assert "L7" in inspect(stale)
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"example.md"
        sample="装配测试。每个工位计1条记录。训练、验证和测试集分别含80条、10条和10条记录。"
        assert "L5" not in inspect(sample,path=p)
        (p.parent/"patent-counts.json").write_text(json.dumps(dict(keywords=["装配测试"],counts=[80,10,10],unit="工位",sample="记录")),"utf8")
        assert "L5" not in inspect(sample,path=p)
        assert "L5" in inspect(sample.replace("80条","160条"),path=p)
        assert "L5" in inspect(sample.replace("每个工位","每个通道"),path=p)
        assert "L5" not in inspect(sample.replace("装配测试","别的项目").replace("80条","160条"),path=p)
    print("L4-L7: 38 checks PASS")
