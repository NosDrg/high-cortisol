"""Offline functional probes for high-cortisol. No live app, model or submission.
Run with Python 3.12, repo dependencies and public Track 2 kit.
python -B -X utf8 tools/audit_components.py
This uses the local repo's test adapters and synthetic inputs, never an API key.
"""
import asyncio, sys, json, re, gzip, tempfile, contextlib, io, ast, hashlib
from collections import Counter, defaultdict
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from datetime import date
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
public = repo/'kit/tasks/public'
here = repo/'reports'
sys.path[:0] = [str(repo), str(repo/'kit'), str(repo/'tests')]
import offline_suite as guard   # blocks network and external tools
from braindead import approved_prices, stock, visible_flow, desk_mail, mailroom, shop
from braindead import evidence_files as ef, reviewed, table_output
from braindead.engine import Engine
from braindead.actions import Container, _CHECK
from braindead.delivery import Delivery
from test_engine import resp, result, MODELS
from test_output_audit import LocalFiles

tasks = {p.parent.name:p.read_text(encoding='utf8') for p in sorted(public.glob('d*/instruction.md'))}
if len(tasks) != 100:
    raise SystemExit('Cần kit public-100. Chạy tools/restore_kit.py trước.')

def subset(prefix):
    return [(k,v) for k,v in tasks.items() if k.startswith(prefix)]
def source(name):
    return public/name/'environment/files'
def rollup():
    return {d: {'tasks':sum(k.startswith(d+'.') for k in tasks),
                'families':len({k.rsplit('.',1)[0] for k in tasks if k.startswith(d+'.')})}
            for d in ['d'+str(i) for i in range(1,7)]}
def trial(fn):
    try: return dict(accepted=True,value=fn())
    except (ValueError,TypeError,KeyError,AssertionError) as ex:
        return dict(accepted=False,reason=str(ex)[:110])

def prices_and_stock():
    price={}
    for name,text in subset('d1.cap-nhat-gia-hang-loat.'):
        before=approved_prices.table(text)
        if before:
            tests={'original':text,'extra_space':text.replace('đã chốt ','đã chốt  '),
                   'alternate':text.replace('đã chốt giá','đã xác nhận giá'),
                   'outside_space':text.rstrip()+'  \n'}
            price[name]={k:len(approved_prices.table(v)) for k,v in tests.items()}
    # Same source rows in standard form and with a nonbreaking space in a category.
    policy='Gạo, ngũ cốc rời 1,5%\nĐường, bột rời 2%\nTRONG_DINH_MUC CHO_XU_LY'
    def calc(group,qty):
        return stock.reconcile({'HH01':qty},{'HH01':dict(qty=100,category=group,unit='kg')},[],'31/01/2026',policy)
    cases={k:calc(group,qty) for k,group,qty in [
        ('at_limit','Đường, bột rời',98),('over_limit','Đường, bột rời',97),
        ('no_break_space','Đường,\u00a0bột rời',98),('unknown','Loại khác',98)]}
    return {'fixed_prices':price,'inventory':cases}

class FinishAttempt(Exception):pass
async def endcheck(name,text,where,mode):
    box=LocalFiles(where)
    e=Engine(client=None,models=MODELS,environment=box,instruction=text,logs=where,context=NS())
    assert len(e.env.artifacts)==1,(name,e.env.artifacts)
    target=e.env.artifacts[0]
    path=where/Path(target).name
    if mode in {'unchanged','missing'}:
        book,=source(name).glob('*.xlsx')
        payload=book.read_bytes()
        code="import shutil\nshutil.copyfile("+repr('/app/files/'+book.name)+","+repr(target)+")"
    else:
        if mode=='receipt':
            csv='so_phieu,ngay,nguoi_nop,so_tien,ly_do\n1,20/01/2026,Người Nộp,-100,Thu phí\n'
        elif mode=='text':csv='so_cv=000\n'
        elif mode=='csv':csv='ma,ten,gia\nA,Ghi sai,1\n'
        elif mode=='uneven':csv='so_phieu,ngay,nguoi_nop,so_tien,ly_do\n1,20/01/2026\n'
        elif mode=='empty':csv=''
        payload=csv.encode()
        code="open("+repr(target)+",'w',encoding='utf-8').write("+repr(csv)+")"
    async def execute(command,timeout_sec):
        if _CHECK in command:return await box.exec(command,timeout_sec)
        if '/app/files/phieu_thu' in command and 'iterdir' in command:
            return result('[]')
        if 'xl/workbook.xml' in command:
            return result('{}')
        if code in command:
            if mode!='missing':path.write_bytes(payload)
            return result('')
        raise AssertionError('Unexpected tool call for '+name+' '+command[:65])
    e.env.env=NS(exec=execute)
    e.env.prepare=AsyncMock(return_value='')
    calls=[]
    async def model(params):
        names=[t['function']['name'] for t in params['tools']]
        if 'work_plan' in names and 'python' not in names:
            tool,args='work_plan',dict(mode='general',steps=['Đọc và ghi tệp theo yêu cầu'],facts='')
        elif 'python' in names and 'python' not in calls:
            tool,args='python',dict(code=code)
        elif 'finish' in names:
            tool,args='finish',dict(summary='Đã lưu')
        else:raise ValueError('Unexpected tools '+repr(names))
        calls.append(tool)
        return resp(tool,json.dumps(args),str(len(calls)))
    e.complete=model
    findings={}
    orig=e.gate.dispatch
    async def track(planner,fn,args,left,remaining):
        out=await orig(planner,fn,args,left,remaining)
        if fn=='finish':
            findings['accepted']=bool(e.env.finished)
            if not e.env.finished:
                findings['why']=str(out)[:150]
                raise FinishAttempt
        return out
    e.gate.dispatch=track
    try:await e.run()
    except FinishAttempt:pass
    findings.update(calls=calls,status=e.trace['extra'].get('status'),
                    checks=e.gate.stats.get('semantic_checks'),checked_fields=e.planner.audit.get('checked_fields'))
    if mode=='unchanged':findings['same_bytes']=path.is_file() and path.read_bytes()==payload
    return findings
async def files():
    out=defaultdict(dict)
    for name,text in tasks.items():
        modes=[]
        if name.startswith('d2.') and re.search(r'/app/output/[\w.-]+\.xlsx',text):
            modes=['unchanged','missing']
        if name.startswith('d4.trich-cong-van.'):modes=['text','empty']
        if name.startswith('d4.hoa-don-viet-tay.'):modes=['receipt','uneven']
        if name.startswith('d4.tra-danh-sach.'):modes=['csv']
        for mode in modes:
            with tempfile.TemporaryDirectory() as tmp:
                try:out[name][mode]=await endcheck(name,text,Path(tmp),mode)
                except Exception as ex:out[name][mode]={'error':str(ex)[:170]}
    return dict(out)
def receipt_table():
    out={}
    for name,t in subset('d4.hoa-don-viet-tay.'):
        spec=table_output._layout(t)
        row=['0001','20/01/2026','Người Nộp',100,'Thu phí']
        cases={'normal':row,'short_id_and_negative':['1',*row[1:3],-100,row[4]],
               'integer_id':[1,*row[1:]],'invalid_date':[row[0],'31/02/2026',*row[2:]]}
        def check(rows):
            return trial(lambda:bool(table_output._validate(spec,dict(rows_json=json.dumps([spec.header,*rows])),t)))['accepted']
        out[name]={**{k:check([v]) for k,v in cases.items()},'duplicate':check([row,row]),
                   'number_of_images':len(list((source(name)/'phieu_thu').glob('*.png'))),'required_count':spec.count}
    return out

class ReachedPair(Exception):pass
async def restore_cases():
    out={}
    for name,t in subset('d3.khoi-phuc-sao-luu.'):
        env=Container(None,t)
        d=Delivery(env,24)
        env.web_helper=False
        assert ef.select(d)==ef.restore
        # One entry per file is a lower bound for returned docs. Even an exact
        # duplicate rendered page returns a named entry in _DOCS.
        parts=[(p.name,p.read_text('utf8') if p.name=='yeu_cau.txt' else 'document')
               for p in source(name).iterdir() if p.is_file()]
        mock=NS(env=env,delivery=d,gate=NS(stats={}),trace={'agent':{},'extra':{}})
        with patch.object(ef,'docs',AsyncMock(return_value=parts)),patch.object(reviewed.Session,'pair',AsyncMock(side_effect=ReachedPair)):
            try:handled=await reviewed.try_route(mock,[])
            except ReachedPair:branch='reached_pair'
            else:branch='returned_to_engine' if not handled else 'stopped'
        out[name]=dict(min_parts=len(parts),branch=branch,why=mock.trace['extra'].get('check_failure'))
    return out

def log_cases():
    from offline import incidents
    from offline.reference import manifest_key
    reviewed_inputs=json.loads((repo/'offline/observations.json').read_text('utf8'))
    observed={}
    for name,t in subset('d3.phan-tich-nhat-ky.'):
        logs=sorted((source(name).parent/'logs').glob('*'))
        lines=[line for f in logs for line in (gzip.decompress(f.read_bytes()) if f.suffix=='.gz' else f.read_bytes()).decode().splitlines()]
        records=[l for l in lines if l.strip() and not l[0].isspace()]
        observed[name]=dict(files=len(logs),lines=len(lines),parsed=sum(trial(lambda:ef.decode_line(l))['accepted'] for l in records),records=len(records))
        day=re.search(r'\d{4}-\d\d-\d\d',t)[0]
        notes=reviewed_inputs[manifest_key(source(name).parent)]['inputs']
        events,gaps=incidents.compute(lines,day,**notes)
        report=ef.analyze(lines,day,notes)
        hits=Counter((r['dich_vu'],r['ma_loi'],r['thoi_diem_vn']) for r in report['su_co'])
        lost=Counter((r['dich_vu'],r['tu_gio_vn'],r['den_gio_vn']) for r in report['khoang_thieu'])
        matches=(hits==Counter(events) and lost==Counter(gaps) and report['tong_loi']==len(events)
                 and report['theo_dich_vu']==dict(Counter(e[0] for e in events)))
        wrong={**notes,'aliases':{}}  # conditional simulation of missing mapping, all other rules unchanged
        other=ef.analyze(lines,day,wrong)
        observed[name].update(reference_matches=matches,events=len(events),gaps=len(gaps),without_aliases=dict(
            changed=report!=other,stable=other==ef.analyze(list(reversed(lines)),day,wrong),
            errors=other['tong_loi'],gaps=len(other['khoang_thieu'])))
    day='2026-04-12'
    rules=dict(aliases={'api-node':'api','pay-node':'pay'},maintenance={},switches=[])
    l1=f'{day}T00:04:00+07:00 INFO api-node ok'
    l2=f'{day}T00:04:00+07:00 INFO pay-node ok'
    other='2026-04-11T00:04:00+07:00 INFO pay-node ok'
    return dict(public=observed,scope_cases={name:ef.analyze(lines,day,rules)['khoang_thieu'] for name,lines in [
        ('two_active',[l1,l2]),('one_silent',[l1,other])]})

async def profiles(n,count):
    # All rows and messages are in scope for this synthetic test.
    # Use the real local validator inside visible_flow.profiles; stop before
    # the independent model verification. No dispatch occurs.
    facts={'count':count,'tickets':{},'messages':[],'order':{}}
    for i in range(1,n+1):
        k=f'KH-{i}';m=f'M-{i}';ticket=f'YC-{i}'
        facts['tickets'][k]=[ticket,'0123456789',m,'0123456789',True,'Địa chỉ '+str(i)]
        facts['messages'].append([k,m,f'user{i}@example.org',f'2026-04-12 10:0{i}'])
        facts['order'][ticket]=i
    s=NS(wf=NS(views=['frame']),index=2,e=NS(max_steps=24))
    audit={}
    async def pair(label,schema,evidence,normalize):
        result=trial(lambda:normalize(facts))
        audit.update(local_ok=result['accepted'],expected_visible=3,claims=count,returned=n,why=result.get('reason'))
        raise ReachedPair
    s.pair=pair
    rows=[230,254,278]
    with patch.object(visible_flow,'plain_rows',return_value=rows),patch.object(visible_flow,'form_y',return_value=420),patch.object(visible_flow,'see',AsyncMock(return_value=['x','y'])):
        try:await visible_flow.profiles(s,[])
        except ReachedPair:pass
    return audit

def embedded(script,names,scope):
    # Only compile named pure functions and their checks from the repository.
    fs=[f for f in ast.parse(script).body if isinstance(f,ast.FunctionDef) and f.name in names]
    assert len(fs)==len(names)
    exec(compile(ast.Module(body=fs,type_ignores=[]),'<local adapter>','exec'),scope)
    return scope
def mails():
    address='buyer@example.org'
    rows=[['OUT-1','M-1',address,'Re: Hồ sơ','PC-1 SAI_MST']]
    ns=embedded(mailroom._COMMON,{'sent'},{'all_rows':lambda inbox:[(r,[]) for r in inbox]})
    test=lambda r:trial(lambda:ns['sent'](r,'M-1',address))
    return {'original':test(rows),'wrong_title_and_body':test([['OUT-1','M-1',address,'Sai tiêu đề','PC-2 LECH_DON_GIA']]),
            'duplicate':test(rows+rows),'wrong_recipient':test([['OUT-1','M-1','other@example.org','Re: Hồ sơ','PC-1 SAI_MST']])}

def refund_cases():
    key='YC-1';order='DH-1';label='Hàng lỗi';sku='SKU-A'
    data={'records':{key:{'order_id':order,'order':'SKU-A 100000\nSKU-B 80000','request':'Yêu cầu hoàn SKU-A và SKU-B'}},
          'policy':'Hàng lỗi được hoàn giá đã trả. QUÁ HẠN: QUA_HAN.'}
    def plan(items,reason):
        return shop.report('refund',shop.validate('refund',{key:{'items':items,'reason':reason}},data))
    readback={}
    for typ,rows in {'standard':[[order,sku,key,'100000',label]],'wrong_reason':[[order,sku,key,'100000','Giao chậm']],
                     'wrong_amount':[[order,sku,key,'50000',label]],'other_column':[[order,sku,key,'50000',label,'PT-100000']],
                     'duplicate':[[order,sku,key,'100000',label]]*2}.items():
        doc=NS(url='local-only',rows=[(r,[]) for r in rows])
        ns=embedded(shop._PROGRAM,{'check','one','to_int','commit_refund'},dict(re=re,data=data,handles={'refunds':doc},
          fields=lambda doc:[['order_id','sku','amount','reason','note']],post=lambda *a:None,w=NS(read=lambda url:doc),pages=lambda doc:[doc]))
        readback[typ]=trial(lambda:ns['commit_refund'](key,{'items':[[sku,100000,label]]}))['accepted']
    return dict(readback=readback,plan={'one_of_two':trial(lambda:plan([[sku,100000,label]],None)),
        'over_amount':trial(lambda:plan([[sku,999999,label]],None)),
        'with_reason':trial(lambda:plan([[sku,100000,label]],'QUA_HAN')),
        'unknown_sku':trial(lambda:plan([['SKU-C',100000,label]],None))})


def restore_ranking():
    """Evaluate only the original ranking expressions on synthetic eligible chains."""
    from braindead import records
    # A and B share one full backup. A later incremental extends A.
    data={'base':['full.tar.gz','TOAN_PHAN','','2026-01-01'],
          'A':['A.tar.gz','GIA_TANG','base','2026-01-02'],
          'B':['B.tar.gz','GIA_TANG','base','2026-01-03'],
          'C':['C.tar.gz','GIA_TANG','A','2026-01-04']}
    primary=ef._BACKUP.split('rank=lambda',1)[1].split('files={}',1)[0]
    secondary=records._RESTORE.split('chains={}',1)[1].split('state={}',1)[0]
    out={}
    for variant in ('linear','fork'):
        items={k:v for k,v in data.items() if variant=='fork' or k!='B'}
        main={'nodes':{},'day':lambda r:r['date']}
        for k,(filename,kind,parent,stamp) in items.items():
            main['nodes'][k]=main['nodes'].get(parent,[])+[dict(date=stamp,file=filename)]
        alt={'data':items,'bad':[],'suspended':[]}
        exec('rank=lambda'+primary,main)
        exec('chains={}'+secondary,alt)
        out[variant]={'evidence_files':[r['file'] for r in main['chain']],'records':alt['chain']}
    return out

def workbook_observations():
    from openpyxl import load_workbook
    out={}
    for name,t in subset('d2.'):
        if not re.search(r'/app/output/[\w.-]+\.xlsx',t):continue
        f,=source(name).glob('*.xlsx')
        wb=load_workbook(f)
        tab=wb.worksheets[0]
        facts={'sheets':len(wb.worksheets)}
        if '.cong-theo-thang.' in name:
            ref=re.search(r'Điền (C2:F\d+)',t)[1]
            cells=[c for row in tab[ref] for c in row]
            facts.update(region=ref,empty=sum(c.value is None for c in cells),cells=len(cells))
        if '.bang-cong-luong.' in name:facts.update(sheet=tab.title,columns=tab.max_column)
        if '.tach-thanh-dong.' in name:facts.update(result_rows=wb['Kết quả'].max_row-1)
        if '.max-theo-nhom.' in name:facts.update(filled_output=sum(c.value is not None for c in tab['E'][1:]))
        wb.close()
        out[name]=facts
    return out


async def main():
    out={'counts':rollup(),'D1':prices_and_stock(),'D2_D4_engine':await files(),'D3_restore':await restore_cases(),'D3_logs':log_cases(),
         'D4_receipts':receipt_table(),'D5_ticket':[await profiles(n,count) for n,count in [(3,3),(2,2),(2,3)]],
         'D5_mail':mails(),'D6':refund_cases(),'blocked':guard.blocked}
    out["D3_chain"]=restore_ranking()
    out["D2_sources"]=workbook_observations()
    here.mkdir(exist_ok=True)
    (here/'probes.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    for mode in ['unchanged','missing','receipt','uneven','text','empty','csv']:
        rows=[v[mode] for k,v in out['D2_D4_engine'].items() if mode in v]
        print(mode,len(rows),Counter(r.get('accepted') for r in rows),next((v['error'] for v in rows if 'error' in v),''))
    for key in ['counts','D1','D3_restore','D3_logs','D4_receipts','D5_ticket','D5_mail','D6','blocked']:print(key,out[key])

if __name__=='__main__':asyncio.run(main())
