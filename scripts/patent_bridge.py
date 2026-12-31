from pathlib import Path
import sys, re, json, hashlib, subprocess, argparse
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from patent_citations import citation_errors, combination_errors
from check_form import read_text,_disclosure_heading,DISCLOSURE_PARTS,LEGACY_PARTS,_markdown_tables,subsection
tools=base/'disclosure_tools'
sys.path.insert(0,str(tools))
import gen_draft


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def extract(source,output):
    text,meta=read_text(str(source))
    blocks={}
    lines=text.splitlines()
    tables=meta.get('tables',[]) if meta['kind']=='docx' else list(_markdown_tables(lines))
    skip={i for start,end,_ in tables for i in range(start,end)}
    keys=[_disclosure_heading(line) for i,line in enumerate(lines) if i not in skip]
    nine=any(k in keys for k in DISCLOSURE_PARTS[3:5])
    chapters=DISCLOSURE_PARTS if nine else LEGACY_PARTS
    for i,line in enumerate(text.splitlines(),1):
        key=_disclosure_heading(line) if i-1 not in skip else ""
        if key in chapters:
            if key in blocks: raise ValueError('重复标题或目录干扰，请核对 '+key)
            blocks[key]=dict(line=i,lines=[])
        elif blocks: blocks[next(reversed(blocks))]['lines'].append(line)
    if list(blocks)!=chapters: raise ValueError('请先核对九章或历史七章顺序，已识别 '+str(list(blocks)))
    def body(k):
        raw='\n'.join(blocks[chapters[k]]['lines']).strip()
        if not nine or k not in (4,5,6):return raw
        raw=re.sub(r"\x60{3}mermaid[\s\S]*?\x60{3}","",raw)
        raw=re.sub(r"!\[[^\]]*\]\([^)]+\)","",raw)
        return '\n'.join('' if subsection(line) else line for line in raw.splitlines()).strip()
    parts={'发明名称':body(0),'技术领域':body(1),'背景技术':re.split(r'(?m)^.*现有技术对比表\s*$',body(2))[0],
           '技术问题':'','独权前序':'','必要技术特征':'','附加技术特征':'','有益效果':body(5),
           '附图':body(6),'附图标记':'','实施例':body(3),'用途':'','摘要':''}
    parts['背景技术']='\n'.join(line for i,line in enumerate(blocks[chapters[2]]['lines'],blocks[chapters[2]]['line']) if i not in skip and not re.match(r'^.{0,12}现有技术对比表\s*$',line)).strip()
    if nine:
        parts['技术问题']=body(3)
        parts['技术方案']=body(4)
        parts['实施例']=body(5)
        parts['有益效果']=body(6)
        parts['附图']=body(8)
    for line in body(7 if nine else 4).splitlines():
        match=re.match(r'^\s*[-*]?\s*(必要技术特征|技术问题|独权前序|用途|附图标记)[：:]\s*(.+)',line)
        if match:
            k,v=match.groups()
            if nine and k=="技术问题": continue
            parts[k]+=('- ' if k in ('必要技术特征','附图标记') else '')+v+'\n'
    output.mkdir(parents=True,exist_ok=False)
    (output/'source.json').write_text(json.dumps(dict(sha256=digest(source),file=source.name,revision=meta.get('revision'),blocks=blocks),ensure_ascii=False,indent=2),encoding='utf8')
    if nine: parts={k:parts[k] for k in '发明名称 技术领域 背景技术 技术问题 技术方案 独权前序 必要技术特征 附加技术特征 有益效果 附图 附图标记 实施例 用途 摘要'.split()}
    (output/'fields.md').write_text('\n\n'.join('## '+k+'\n\n'+v.strip() for k,v in parts.items())+'\n',encoding='utf8')
    print('仅生成候选字段。对照 source.json 第'+('八' if nine else '五')+'章复核必需与可选关系，核对公式、图号、原图及修订。')

def draft(source,work,out):
    if digest(source)!=json.loads((work/'source.json').read_text(encoding='utf8'))['sha256']:
        raise ValueError('原稿已变化，请重新抽取')
    fields=work/'fields.md'
    disc=gen_draft.parse_disclosure(fields.read_text(encoding='utf-8-sig'))
    if disc['_unknown'] or disc['_stray']: raise ValueError('存在未识别的字段或从属项 '+str(disc['_unknown']+disc['_stray']))
    if out.exists(): raise ValueError('输出已存在，请换新版本路径')
    args=[sys.executable,'-I','-B','-X','utf8',str(tools/'gen_draft.py'),str(fields),'-o',str(out),'--strict']
    return subprocess.call(args)

def trace(source,table):
    text,_=read_text(str(source))
    rows=json.loads(table.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list) or not rows: raise ValueError('缺少修改记录')
    failed=False
    groups={}
    for n,row in enumerate(rows,1):
        if not isinstance(row,dict):
            raise ValueError(f'第{n}条修改记录须为对象')
        required=['意见','修改前','修改后','位置','原文','组合依据','范围影响']
        missing=[k for k in required if not isinstance(row.get(k),str) or not row[k].strip()]
        if missing:
            print(n,'缺项',missing)
            failed=True
            continue
        quote=row['原文'].replace('\r\n','\n').replace('\r','\n')
        errors=citation_errors(text,row['位置'],quote)
        print(n,'原文命中',text.count(quote),*errors)
        failed |= bool(errors)
        key=tuple(row[k].strip() for k in ('意见','修改前','修改后'))
        groups.setdefault(key,[]).append(quote)
    for (issue,_,proposal),quotes in groups.items():
        for problem in combination_errors(text,quotes,proposal):
            print(issue,problem)
            failed=True
    print('需人工判断原始组合及概括范围，核对跨组、跨文件和非标准定位。')
    return int(failed)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='cmd',required=True)
    for fn,names in [(extract,'source output'),(draft,'source work out'),(trace,'source table')]:
        s=sub.add_parser(fn.__name__)
        for name in names.split(): s.add_argument(name,type=Path)
        s.set_defaults(fn=fn)
    a=vars(p.parse_args()); fn=a.pop('fn'); a.pop('cmd')
    try: sys.exit(fn(**a))
    except (OSError,ValueError,KeyError,AttributeError) as e: sys.exit(str(e))
