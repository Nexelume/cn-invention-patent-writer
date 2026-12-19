
"""Drafting review: placement, count conventions and renumbered formula references."""
import json
from pathlib import Path
import re
from collections import defaultdict

DETAILS = (
    ("模型结构", r"GELU|Softplus|高斯误差线性单元|非恒定径向激活|全连接层|卷积核|核长为?\d|无偏置复数线性变换|目标特征.{0,6}置零|(?:特征|向量).{0,10}拼接.{0,12}映射|取共轭.{0,18}逐分量相乘|自然指数.{0,18}自然对数"),
    ("数值实现", r"(?:单|双|半|混合)精度(?:浮点|乔|求解|计算)|Cholesky|乔列斯基分解|零初值|初值.{0,4}(?:零|0)|频率插值|逆离散傅里叶变换|分块重叠相加|对角元素.{0,30}较大值.{0,25}残差除数|(?:正下限|下限|容差|阈值).{0,10}(?:10\^?[\-−]|1e-)\d+"),
    ("损失与训练", r"批次.{0,24}(?:均值|平均).{0,24}(?:取对数|自然对数)|梯度范数裁剪|余弦学习率|权重衰减系数|AdamW"),
    ("效果成立条件", r"一次(?:前向计算|推理).{0,16}多(?:个)?(?:设计)?频点|(?:\d+通道示例|\d+组候选系数)"),
)

def detail_hits(role, line, dependent):
    if dependent or role not in {"原理","效果","权利要求","摘要"}:
        return
    for label,rx in DETAILS:
        match=re.search(rx,line,re.I)
        if match:
            yield label,match.group()

NUM = r"[（(](\d+)[）)]"
REF = re.compile(r"(?:公式|式|方程)"+NUM)
def equations(text):
    defs=defaultdict(list)
    refs=[]
    external=False
    for i,line in enumerate(text.splitlines(),1):
        x=re.sub(r"\s+","",line).strip("$*")
        heading=re.sub(r"^[#一二三四五六七八九十\d.、（）]+","",x)
        if re.fullmatch(r"(?:现有技术对比表|对比文献与定位|参考文献)",heading):
            external=True
        elif re.match(r"(?:本发明所要解决的技术问题|发明内容|技术方案|本发明的技术方案|技术问题|具体实施|核心技术|本发明的有益效果|附图说明)",heading):
            external=False
        if external:continue
        if re.search(r"文献|原文|论文|第[\d.、]+节|et al|DOI|doi\.org|第\d+章|授权公告",x,re.I):
            continue
        m=re.search(r"(?:\\tag\{(\d+)\}|"+NUM+r")$",x)
        if m and ("=" in x or "≈" in x or "≔" in x) and not REF.search(x):
            number=m[1] or m[2]
            formula=re.sub(r"^\[\d{4}\]","",x[:m.start()]).strip("$")
            defs[number].append((i,formula))
        else:
            refs.extend((i,k[1],x,k.start(),k.end()) for k in REF.finditer(x))
    return defs,refs

def count_file(path):
    if not path or str(path).startswith("<"):return None
    p=Path(path).resolve()
    for folder in (p if p.is_dir() else p.parent, *list(p.parents)[:6]):
        f=folder/"patent-counts.json"
        if f.is_file() and not f.is_symlink():return f
    return None

def audit(text,rep,path=None,previous=None):
    defs,refs=equations(text)
    for key,items in defs.items():
        if len(items)>1:
            rep.add("WARN","L6 公式重号",f"式（{key}）出现于第{[n for n,_ in items]}行。检查编号和正文、表格引用。")
    olddefs,oldrefs=equations(previous or "")
    targets=defaultdict(set)
    for key,items in defs.items():
        for _,formula in items:targets[formula].add(key)
    moves={}
    for key,items in olddefs.items():
        if len(items)==1:
            candidates=targets[items[0][1]]
            if len(candidates)==1:
                new=next(iter(candidates))
                if new!=key:moves[key]=new
    contexts={(k,x[:j][-10:],x[z:z+14]) for _,k,x,j,z in oldrefs}
    previous_line={n+1:key for key,items in defs.items() for n,_ in items}
    for i,key,x,j,z in refs:
        if not defs:
            continue
        if key not in defs:
            rep.add("WARN","L6 公式引用缺号",f"第{i}行 {x[max(0,j-14):z+16]}。核对本稿编号、外部引文或未解析的公式。")
            continue
        near=previous_line.get(i)
        explains=re.fullmatch(r"(?:\[\d{4}\])?(?:上|在|由)?",x[:j]) and re.match(r"中|的(?:两项|第一项|第1项|各项|左端|右端|第一部分|分子|分母)",x[z:])
        if near and near!=key and explains and (not previous or moves.get(key)==near or key not in olddefs):
            rep.add("WARN","L7 公式后解释与编号可能不符",f"第{i}行紧接式（{near}），却解释式（{key}）。核对「{x[:45]}」是否有意跨式引用。")
        elif key in moves and (key,x[:j][-10:],x[z:z+14]) in contexts:
            rep.add("WARN","L7 跨版公式指向可能变化",f"第{i}行 {x[max(0,j-14):z+16]}。原式（{key}）现为式（{moves[key]}），请核对语义。")
    if refs and not defs:
        rep.add("SKIP","L6 未定位编号公式","逐项核对原件、未编号公式及外部引文。")
    if moves:
        rep.add("SKIP","L7 公式移位复核","逐项核对不同表述、表格和图注。旧号→新号 "+", ".join(f"{k}→{v}" for k,v in sorted(moves.items())))
    profile=count_file(path)
    if not profile:return
    try:
        cfg=json.loads(profile.read_text("utf-8-sig"))
        keys=cfg["keywords"]
        counts=cfg["counts"]
        if not (isinstance(keys,list) and keys and all(isinstance(v,str) and v for v in keys)
                and isinstance(counts,list) and len(counts)==3 and all(type(v)==int and v>0 for v in counts)
                and all(isinstance(cfg[k],str) and cfg[k] for k in ("unit","sample"))):
            raise ValueError("检查 keywords、counts、unit 和 sample")
    except (OSError,ValueError,TypeError,KeyError) as exc:
        rep.add("WARN","L5 项目计数规则不可用",str(exc));return
    compact=re.sub(r"\s+","",text)
    if not any(k in compact for k in keys):return
    expected=tuple(counts)
    for i,line in enumerate(text.splitlines(),1):
        x=re.sub(r"\s+","",line).replace(",","")
        hit=re.search(r"训练(?:集)?.{0,16}验证(?:集)?.{0,16}测试(?:集)?",x)
        if not hit and re.search(r"\d+个房间用于训练.{0,19}验证.{0,16}测试",x):hit=re.search(r"\d+个房间用于训练",x)
        if not hit:continue
        tail=x[hit.start():].split("。")[0]
        nums=re.findall(r"(\d+)(?:条|个房间|间房间|个摆位)",tail)
        groups=re.search(r"(\d+)(?:条|个)?(?:、|/|，)(\d+)(?:条|个)?(?:、|/|和|及|，)(\d+)(?:条|个房间|个摆位)",tail)
        if not nums and not groups:continue
        vals=tuple(map(int,groups.groups() if groups else nums[:3]))
        if vals!=expected or "条" not in tail or cfg["sample"] not in compact or cfg["unit"] not in compact or not re.search(r"每(?:个)?"+re.escape(cfg["unit"])+r".{0,110}(?:计为?|作为|为)1条",compact):
            rep.add("WARN","L5 数据计数口径",f"第{i}行 {tail[:86]}。项目约定每{cfg['unit']}计1条{cfg['sample']}，依次为{expected}。分组方法及统计单位另核，不得据此重划数据。")
