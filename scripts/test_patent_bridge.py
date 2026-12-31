from pathlib import Path
import sys, tempfile, subprocess, json, shutil
s=Path(__file__).resolve().parent
sys.path.insert(0,str(s))
import patent_conclusions
d=s/'disclosure_tools'
def run(file,*args,ok=True):
    r=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(file),*map(str,args)],capture_output=True,encoding='utf8')
    if (r.returncode==0)!=ok: raise RuntimeError(r.stdout+r.stderr)
    print(file.name, args[0], 'PASS' if ok else 'EXPECTED REJECTION')
for f in (d/'gen_draft.py',d/'check_patent.py',s/'check_form.py',s/'patent_delta.py'):
    run(f,'--self-test')
if patent_conclusions.self_test()['self_test']!='ok': raise RuntimeError('conclusions')
print('conclusions PASS')
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    source=p/'test.md'
    source.write_text('## 一、发明名称\n检测方法\n## 二、技术领域\n视觉\n## 三、背景技术\n现有检测\n## 四、发明内容\n采集图像\n## 五、关键保护点\n必要技术特征：检测区域\n可选：阈值\n## 六、技术优势\n减少重复\n## 七、附图说明\n图1 检测流程',encoding='utf8')
    b=s/'patent_bridge.py'
    w=p/'fields'
    run(b,'extract',source,w)
    t=(w/'fields.md').read_text(encoding='utf8')
    if '检测区域' not in t or '可选：阈值' in t: raise RuntimeError('optional feature leak')
    run(b,'draft',source,w,p/'gap.md',ok=False)
    shutil.copyfile(d/'disclosure-example.md',w/'fields.md')
    run(b,'draft',source,w,p/'ok.md')
    run(b,'draft',source,w,p/'ok.md',ok=False)
    table=p/'trace.json'
    row=dict(意见='1',修改前='旧',修改后='新',位置='四',原文='采集图像',组合依据='同一段',范围影响='缩小')
    table.write_text(json.dumps([row]),encoding='utf8')
    run(b,'trace',source,table)
    source.write_text('无依据',encoding='utf8')
    run(b,'trace',source,table,ok=False)
    run(b,'draft',source,w,p/'changed.md',ok=False)

def run_trace_sources():
    from patent_citations import citation_errors, locator_errors, combination_errors
    source = ("[0001] 实施例一，仅使用红光灯采集图像。\n"
              "[0002] 根据位移调整取样区。\n"
              "［0003］ 实施例2，仅使用蓝光灯采集图像。两种照明模式互斥，不可同时开启。")
    red, blue = "仅使用红光灯采集图像", "仅使用蓝光灯采集图像"
    assert not citation_errors(source, "第1段，实施例1", red)
    assert not citation_errors(source, "实施例二【0003】", blue)
    assert not citation_errors(source, "实施例一 [0001]至[0003]", "根据位移调整取样区")
    assert not citation_errors("具体实施方式\n"+red, "具体实施方式", red)
    assert not citation_errors("实施例十二\n"+red, "实施例12", red)
    assert not citation_errors(source, "实施例一", red+"。\r\n[0002] 根据位移调整取样区。")
    assert locator_errors(source+"\n参见实施例九。", "实施例9")
    assert locator_errors(source+"\n见[9999]。", "第[9999]段")
    assert citation_errors(source, "实施例二", red)
    assert citation_errors(source, "第3段", red)
    assert citation_errors(source, "实施例一", "采集图像")
    assert citation_errors(source, "实施例一", red+"。\n[0002] 根据位移调整取样区。\n［0003］ 实施例2")
    no_conflict=source.replace("两种照明模式互斥，不可同时开启。","两种照明模式不互斥。")
    assert not combination_errors(no_conflict, [red, blue], "同时开启红、蓝光灯")
    assert not combination_errors(source, [red, blue], "红光灯和蓝光灯不可同时开启")
    assert not combination_errors(source, [red, blue], "红光灯或蓝光灯与成像器同时启动")
    assert combination_errors(source, [red, blue], "同时开启红、蓝光灯")
    assert combination_errors(source, [red, blue], red+'；'+blue, conjunctive=True)
    assert combination_errors(source, [red, blue], '固定或自适应曝光；同时开启两灯')
    assert combination_errors(source, [red, blue], '若检测到甲或乙，则'+red+'；'+blue, conjunctive=True)
    assert not combination_errors(source, [red, blue], '两灯不同时开启')
    different = ('实施例一：'+red+'。实施例二：采用绿光。实施例三：'+blue+'。'
                 '实施例一与实施例三互斥。')
    assert combination_errors(different, [red, blue], '同时开灯')
    assert not combination_errors(different, [red, '采用绿光'], '同时开灯')
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        src, change = p / 'source.md', p / 'changes.json'
        src.write_text(source, encoding='utf8')
        first = dict(意见="权1", 修改前="照明", 修改后="同时开红蓝两灯", 位置="实施例一",
                     原文=red, 组合依据="测试用", 范围影响="排除单灯")
        second = dict(first, 位置="实施例二", 原文=blue)
        def trace(*rows, ok=True):
            change.write_text(json.dumps(rows),encoding="utf8")
            run(s/'patent_bridge.py', 'trace', src, change, ok=ok)
        trace(first, second, ok=False)
        trace(dict(first,位置="实施例九"), ok=False)
        trace(dict(first,位置="第[0003]段"), ok=False)
        trace(dict(first,原文=None), ok=False)
        trace(dict(first,修改后="启动红灯与相机"), dict(second,修改后="启动蓝灯与相机"))
        trace(*(dict(row,修改后="红光灯或蓝光灯与相机同时启动") for row in [first,second]))
        trace(dict(first,意见='权1 配置甲',修改后='灯具与本机同时运行'),
              dict(second,意见='权2 配置乙',修改后='灯具与本机同时运行'))
    print('Trace locations and mutually exclusive alternatives PASS')
run_trace_sources()

# 九章模式，测试内容退化及跨章转稿
import check_form as cf, patent_bridge as pb
def run_nine():
    data=[
        '一种止挡定位方法','机械定位领域。',
        '手动调节止挡时难以控制间隙。\n|来源|已有方案|区别|\n|---|---|---|\n|测试文献|手动调节|反馈控制|',
        '在定位时因手动调节难以控制止挡间隙。',
        '图1中采集止挡间隙，根据偏差计算驱动指令并输出至电机。',
        '首先安装止挡，读取间隙后根据阈值驱动电机，达到目标时停止。',
        '通过间隙反馈，预期减少手动调节次数。',
        '核心保护点为根据间隙偏差驱动止挡的关系。\n必要技术特征：根据间隙偏差驱动止挡\n可选：采用步进电机',
        '图1 止挡间隙反馈流程']
    def render(items):
        return '\n'.join('## '+n+'、'+h+'\n'+v for n,h,v in zip('一二三四五六七八九',cf.DISCLOSURE_PARTS,items))
    def report(text,mode='standard'):
        rep=cf.Report()
        cf.check_disclosure(text,{'kind':'text'},rep,mode)
        return {k.split()[0]:status for status,k,*_ in rep.rows}
    good=render(data)
    result=report(good)
    if any(result.get('D'+str(i))!='PASS' for i in range(1,13)) or result.get('D13')!='FAIL': raise AssertionError(result)
    cases=[(3,'### 4.1 核心问题','D1','FAIL'),(2,'技术现状','D3','FAIL'),
           (2,'现有方式。','D2','WARN'),(3,'提高性能。','D4','WARN'),
           (4,'效果优良。','D5','WARN'),(5,'具体实施见前文。','D6','WARN'),
           (6,'表现优异。','D7','WARN'),(7,'电机、止挡。','D8','WARN'),
           (8,'图2 装置图','D9','WARN'),(5,data[4],'D10','FAIL'),
           (7,'水稻叶片共同特征。','D11','WARN'),(6,'实测提升30%。','D12','WARN')]
    for index,value,key,expected in cases:
        sample=data.copy()
        sample[index]=value
        got=report(render(sample))
        if got[key]!=expected:raise AssertionError((key,got))
    wrong=good.replace('具体实施方式','TEMP').replace('本发明的技术方案','具体实施方式').replace('TEMP','本发明的技术方案')
    if report(wrong)['D1']!='FAIL' or 'FAIL' in report(wrong,'review').values() or set(report(wrong,'custom').values())!={'SKIP'}:raise AssertionError('layout')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'source.md'
        path.write_text(good,encoding='utf8')
        output=Path(tmp)/'nine'
        pb.extract(path,output)
        fields=pb.gen_draft.parse_disclosure((output/'fields.md').read_text(encoding='utf8'))
        if fields['features']!=['根据间隙偏差驱动止挡'] or '测试文献' in fields['background']:raise AssertionError(fields)
        for i,k in [(3,'problem'),(4,'solution'),(5,'embodiment')]:
            if fields[k]!=data[i]:raise AssertionError(k)
        draft,*_=pb.gen_draft.build_draft(fields)
        if not all(x in draft for x in data[3:6]) or '步进电机' in draft:raise AssertionError('scope')
    print('D1-D12, order, review/custom, nine-chapter conversion PASS')
run_nine()
def run_sections():
    data=['一种定位装置','机械定位领域。','手动定位难以控制止挡间隙。\n|来源|已有方案|区别|\n|---|---|---|\n|测试文献|手动调节|反馈控制|',
          '在定位时因手动调节难以控制止挡间隙。','','','','核心为根据间隙反馈控制止挡位置。测距传感器的选型可替换。','图1 定位系统框图']
    graph='\x60\x60\x60mermaid\nflowchart LR\n A[测距] --> B[控制器]\n\x60\x60\x60'
    parts=dict(zip(cf.SUBTITLES,[
        '在定位工况下，通过测距反馈控制止挡间隙。','图1表示测距件与控制器的连接。\n'+graph,
        '测距件向控制器发送间隙，控制器根据间隙控制电机。',
        '采集读数后再输出指令。','偏差变化使驱动方向改变。','根据行程确定限位阈值。',
        '首先安装止挡，根据实时间隙驱动电机，达到目标时停止。','另一工况改用双止挡，保持相同反馈。',
        '以光学测距替换接触测距，保持间隙接口。','在无遮挡时适用，但增加标定成本。',
        '通过测距反馈使止挡的调整误差减少。','与手动定位相比，预期减小止挡间隙偏差。']))
    def render(p):
        doc=data.copy()
        for k,line in p.items():
            doc[int(k[0])-1]+='\n### '+k+' '+cf.SUBTITLES[k]+'\n'+line
        return '\n'.join('## '+n+'、'+h+'\n'+v for n,h,v in zip('一二三四五六七八九',cf.DISCLOSURE_PARTS,doc))
    def check(txt,meta=None,mode='standard'):
        rep=cf.Report()
        cf.check_disclosure(txt,meta or {'kind':'text'},rep,mode)
        return {label.split()[0]:state for state,label,*_ in rep.rows}
    text=render(parts)
    out=check(text)
    if any(out.get('D'+str(i))!='PASS' for i in range(1,20)):raise AssertionError(out)
    for k in parts:
        if check(render({**parts,k:'待填写'}))['D13']!='FAIL':raise AssertionError(k)
    for k,num in [('5.1',14),('5.2',15),('5.3',16),('6.1',17),('6.3',18),('6.4',18),('7.2',19)]:
        if check(render({**parts,k:'以下为说明。'}))['D'+str(num)]!=('FAIL' if num==15 else 'WARN'):raise AssertionError(k)
    if check(text.replace(graph,''))['D15']!='FAIL' or check(text.replace('图1 定位','图2 定位'))['D15']!='FAIL':raise AssertionError('figure')
    subset=render({k:v for k,v in parts.items() if k!='6.2'})
    if check(subset,mode='review')['D13']!='WARN': raise AssertionError('review')
    with tempfile.TemporaryDirectory() as td:
        p=Path(td); doc=p/'sample.md'; record=p/'case.json'
        doc.write_text(subset,encoding='utf8')
        run(s/'check_form.py',doc,'--kind','disclosure','--init-review',record)
        review=json.loads(record.read_text(encoding='utf8'))
        review['omit']={'6.2':'装置只定义单一装配工况，缺少第二种输入配置依据'}
        record.write_text(json.dumps(review),encoding='utf8')
        run(s/'check_form.py',doc,'--kind','disclosure','--review-file',record)
        doc.write_text(text,encoding='utf8')
        run(s/'check_form.py',doc,'--kind','disclosure','--review-file',record,ok=False)
        pb.extract(doc,p/'fields')
        fields=(p/'fields/fields.md').read_text(encoding='utf8')
        if '### 5.2' in fields or 'mermaid' in fields or parts['6.3'] not in fields:raise AssertionError('transfer')
        import zipfile
        table='<w:tbl>'+''.join('<w:tr>'+''.join('<w:tc><w:p><w:r><w:t>'+x+'</w:t></w:r></w:p></w:tc>' for x in row)+'</w:tr>' for row in [['来源','已有方案','区别'],['测试文献','手动调节','反馈控制']])+'</w:tbl>'
        for image in (True,False):
            word=p/'sample.docx'
            body=''
            for x in text.replace(graph,'GRAPH').splitlines():
                if x.startswith('|'):
                    if x.startswith('|来源'):body+=table
                    continue
                inner=('<w:drawing/>' if image else '') if x=='GRAPH' else '<w:t>'+x.lstrip('# ')+'</w:t>'
                body+='<w:p><w:r>'+inner+'</w:r></w:p>'
            with zipfile.ZipFile(word,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="urn:w"><w:body>'+body+'</w:body></w:document>')
            tx,meta=cf.read_text(word)
            out=check(tx,meta)
            if out['D13']!='PASS' or out['D15']!=('PASS' if image else 'FAIL'): raise AssertionError(out)
    print('D13-D19 all sections, graph references, Word drawing markers, review binding, transfer PASS')
run_sections()
