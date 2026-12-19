"""Collect six case-specific audits during the existing scan/verify cycle."""
from __future__ import annotations
import re
from pathlib import Path
import check_form as cf
import patent_gate as gate
import patent_scope as scope

LINK = re.compile(r'!\[[^\]\n]*\]\(([^)\n]+)\)')
AI = re.compile(r'人工智能|机器学习|支持向量机|随机森林|深度网络|参数学习|预训练模型|Transformer|支持向量回归|梯度提升树|深度学习|神经网络|卷积层|全连接层|学习模型|训练模型|模型训练|模型推理|反向传播|损失函数|(?:模型|网络).{0,8}(?:预测|学习)|(?<![A-Za-z0-9_])(?:AI|SVM|CNN|RNN|MLP|LSTM|DNN)(?![A-Za-z0-9_])',re.I)
TRAIN = re.compile(r'训练|微调|学习率|训练集|损失函数|反向传播|梯度更新')
FIGURE = re.compile(r'(?<![代意试])图\s*([0-9一二三四五六七八九十]+(?:[-.]\d+)?[a-zA-Z]?)')
GRAPH = {'.png','.jpg','.jpeg','.svg','.vsdx','.emf','.webp'}

def disclosures(args, form, blockers):
    """Read the original files. Only registered external figures may contribute."""
    selected=getattr(args,"disclosure_layout",None)
    layout=selected or ("review" if args.mode in ("review","wording","formula") or args.allow_section else "standard")
    if selected and (selected=="custom" or (selected=="review" and args.mode in ("initial","revision"))) and not args.mandate.strip():
        raise ValueError("偏离默认模板须用 --mandate 注明委托、范围和依据")
    record=getattr(args,"review_file",None)
    paths=sorted(args.draft.iterdir()) if args.draft.is_dir() else [args.draft]
    bound={p.resolve() for p in [*paths,*args.evidence]}
    checks=[]
    originals=[]
    for p in paths:
        if p.suffix.lower() not in ('.docx','.md','.txt'):continue
        text,meta=cf.read_text(str(p))
        for url in LINK.findall(text):
            url=url.strip(' <>')
            if re.match(r'^(?:https?:|data:)',url,re.I):continue
            if url.startswith(("//","\\\\")):
                blockers.append(f"{p.name} 网络图件请改为本地交付件并显式绑定")
            elif (p.parent/url).resolve() not in bound:
                blockers.append(f"{p.name} 引用的本地图件 {url} 未绑定，请通过 --evidence 提供")
        heads={cf._disclosure_heading(line) for line in text.splitlines()}
        if not (("交底书" in p.stem and not ("权利要求书" in heads and "说明书" in heads)) or cf.document_kind(text,{})=="disclosure"
                or len(heads.intersection(cf.DISCLOSURE_PARTS))>=5
                or (selected and len(paths)==1)):
            continue
        originals.append(p)
        if record:
            meta['review']=cf.read_review(p,record)
            if meta['review'].get("number"):
                import json
                rel=json.loads(record.read_text("utf-8-sig"))["figure"]["file"]
                if (record.resolve().parent/rel).resolve() not in bound:
                    blockers.append("独立图件须通过 --evidence 绑定原件")
        meta["path"]=str(p)
        rep=cf.Report()
        cf.check_all(text,meta,args.terms,None,rep,"disclosure",layout)
        rows=[]
        for status,key,detail,_ in rep.rows:
            row={"scope":p.name,"status":status,"item":key,"detail":detail}
            if key.startswith("D"):rows.append(row)
            if status in ("WARN","FAIL") or (status=="SKIP" and key.startswith(("D","Word","T4","C2/"))):
                form.append(row)
        checks.append(dict(file=p.name,layout=layout,rows=rows))
    if len(originals)==len(paths):
        # Use the original DOCX positions, not a second check of its flattened text.
        form[:]=[r for r in form if r["scope"]!="all" and not r["item"].startswith("C2/S10/T3/T5")]
    if (record or selected) and len(checks)!=1:
        raise ValueError("指定模板或例外记录时须定位单份交底书")
    return checks

def extend(args,docs,changes,form,checks,items):
    """Generate review records from fresh inputs. Never infer semantic approval."""
    def add(key,prompt,fields=None,na=False):
        entry=dict(id="six."+key,prompt=prompt,allow_na=na)
        if fields:entry["review_fields"]={"audit":fields}
        items.append(entry)
    for i,row in enumerate(form,1):
        if row["status"]=="FAIL":continue
        add(f"form.{i}",f'{row["scope"]} {row["status"]} {row["item"]}。{row["detail"]}。'
            "定位当前稿，说明核实依据及处理结果。未查项补核，确实超出范围时说明依据。",fields={
                "locator":"原件可定位的段号、图名或原句",
                "inspection":"复查了什么，不依赖原警告得出的具体依据",
                "action":"修订后重查结果或维持原文的理由和适用边界"
            } if row["status"]=="WARN" else None,na=row["status"]=="SKIP")
    full=args.mode in ("initial","revision","review") and not args.allow_section
    text='\n'.join(docs.values())
    claims=[]
    for k,t in docs.items():
        if k not in ("claims","all"):continue
        if k=="all" and not re.search(r'(?m)^\s*(?:[#*]*\s*权利要求书|(?:第?\s*\d+\s*项权利要求|权利要求\s*\d+)|[（(]?\d+[.、．)）:：]\s*(?:一种|如权利要求|根据权利要求)[^\n]*其特征)',t):continue
        lines={k:list(gate._lines(t))}
        marks=list(gate._claims(k,lines[k]))
        index=scope.analyse(lines,marks)
        for n,num,_,raw in scope._body(lines,marks):
            claims.append((index[k,n],raw))
    changed="\n".join(c["before"]+"\n"+c["after"] for c in changes)
    relevant=text if full else changed
    claimed_ai=any(AI.search(raw) for _,raw in claims)
    claimed_training=claimed_ai and any(re.search(r"训练步骤|训练阶段|进行训练|更新.{0,12}参数|训练所述|(?<!预)训练(?:神经网络|模型)|优化损失|反向传播",raw) for _,raw in claims)
    if AI.search(relevant) or (full and AI.search(args.mandate)):
        add("ai.application","核实学习算法是否参与技术操作。仅背景提及时解释适用范围。",{
            "inputs":"真实输入数据的物理意义、来源和可得时刻",
            "operation":"预测量进入的控制方程、设备动作或变换",
            "effect":"输出与技术效果的因果路径及证据边界",
            "boundary":"使用阶段无需的训练量、可替换结构和不可丢失关系"},not claimed_ai)
        if claimed_training or TRAIN.search(text):
            add("ai.training","仅针对涉及模型构建或训练的路径。无训练主张时区分预训练模型使用与构建。",{
                "structure":"必要模型模块、层级连接及可替代部分",
                "samples":"训练输入及目标或自监督来源，划分训练、反馈和评价",
                "loss":"训练目标、参数的确定方式与约束",
                "update":"固定量、可更新量、迭代、保存和部署步骤"},not claimed_training)
    if full and (claims or checks or docs.get("specification") or "发明内容" in text):
        add("layers.reverse","逐条从交付件反查到原始事实，再正向检查遗漏。未委托的层只记范围。",{
            "facts":"事实、证据、推导与未知项边界","invention":"问题、区别和效果",
            "model":"可复述的对象、动作与接口","rights":"特征和可保留路径或本轮保护意图",
            "support":"实施例与图文位置","disclosure":"能否据文实施，边界与补证必要性",
            "delivery":"检查交付件覆盖、旧称、摘要新特征及未委托事项"})
    if claims and (full or any(c["scope"]=="claims" for c in changes)):
        for i,(row,raw) in enumerate(claims,1):
            label=f'权{row["number"]} {row["source"]} 第{row["line"]}行'
            clauses=[x.strip("。 ") for x in re.split(r"[;；]|其特征(?:在于|是)[,，:：]?",raw) if x.strip("。 ")]
            for j,clause in enumerate(clauses or [raw],1):
                add(f"support.{i}.{j}",f"{label} 候选限定「{clause}」。句内多个特征分别列出，含组合依据。",{
                    "feature":"拆分实际限定、所属阶段及必要性","support":"说明书原句或段号及组合支持",
                    "example":"实例位置、可实施条件和边界","step":"对应图号或操作步骤及数据流",
                    "effect":"该限定的技术作用、支持程度及缺口处理"},na=not docs.get("specification"))
            routes='、'.join("→".join(route) for route in row["paths"])
            add(f"ladder.{i}",f"{label} {routes}。正文调用 {row['body_refs']}。核实实际引用和退守价值。",{
                "inherited":"按每条引用路径分别展开共同及继承限定",
                "difference":"本层增加的关系、解决的次级困难和相对现有技术的差异",
                "fallback":"收窄时保住什么、失去哪种实现，有无可行替代或无退守依据",
                "support":"说明书位置及概括边界"})
    elif full and checks and not claims:
        add("ladder.intent","只核交底书保护意图，不代写权项。",{
            "core":"共同必要关系及说明位置","branches":"可选改进和互斥分支或单一路径理由",
            "fallback":"下移限定的代价、可保留路径和实施依据"})
    figures=sorted(set(FIGURE.findall(text)))
    if full or FIGURE.search(changed) or re.search("模块|连接|步骤|输入|输出",changed):
        cues=list(dict.fromkeys(re.findall(r"(?:步骤\s*)?[Ss]\d{1,4}(?:[.-]\d+)?|[\u4e00-\u9fffA-Za-z0-9]{1,10}(?:模块|单元|控制器|传感器)",text)))
        for i,num in enumerate(figures,1):
            add(f"visual.{i}",f"图{num}。逐图看原件，不以同号或图形标记代替。候选步骤与模块（人工校正并分图）："+"、".join(cues[:24]),{
                "source":"独立图文件或稿内图号及可定位位置",
                "nodes":"图中模块、标记或步骤与正文和适用权项逐项对照",
                "edges":"逐条记录起点、方向、传递对象、终点与使用方式，非连线图记配合关系",
                "reverse":"反查正文有图缺、图有正文缺、方向相反和超出原始内容的情形"})
        if not figures and (any(p.suffix.lower() in GRAPH for p in args.evidence) or re.search('框图|流程图|结构图|示意图',text)):
            add("visual.inventory","稿内未提取图号。核对源图和编号、模块、连线、标记、正文及引用位置，说明图源用途。",na=True)
    for i,change in enumerate(changes,1):
        passage=change["before"]+" "+change["after"]
        targets=[]
        if change["scope"]=="claims" or '权利要求' in passage:targets.append("引用路径、未改从属项、跨主题系统和介质、说明书支持")
        if re.search("效果|验证|试验|实测|降低|提升|改善|增加|减少|仿真|%|dB",passage):targets.append("基线、条件、原始证据、摘要结论")
        if re.search("模块|步骤|图|方案|输出|输入|控制|连接|公式|实施",passage) or change["scope"]=="specification":
            targets.append("技术模型、图文、实施例、权项和摘要")
        if change["scope"]=="abstract":targets.append("说明书原文及有无摘要独有特征")
        if targets:
            add(f"recheck.{i}",f"变更{i} {change['location']}，复核关联项："+"；".join(targets),
                {"links":"受影响和看似未改的引用位置","result":"复核结论、调整处和仍保留的限制"})
    if changes and claims and not any(c["scope"]=="claims" for c in changes):
        add("recheck.support","核对未改权项中的限定是否因说明书、交底书或术语变化而失去支持。",{
            "links":"对应权项、原依据与现依据","result":"是否改变限定解释与覆盖路径"})
    for i,p in enumerate(args.evidence,1):
        if p.suffix.lower() not in GRAPH:
            add(f"recheck.evidence.{i}",f"核实「{p.name}」涉及的权项、区别特征、效果及退守选择。",{
                "links":"文件位置与具体主张或公开特征","result":"是否改变检索结论、范围或证据等级及理由"},True)
