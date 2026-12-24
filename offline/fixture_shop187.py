"""Offline-only local integration test. Run manually outside the agent.
Replay published D1 input and inspect forms over loopback on disposable copies.
No Harbor, model, evaluation, pulling images, shared app state or external network.
"""
from pathlib import Path
import asyncio,contextlib,json,os,re,secrets,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'kit'),str(ROOT)]
from braindead import stock,web_session
BASE=Path(os.environ.get('BD_AUDIT_SOURCE','D:/VNPT-Track2-2026'))/'probe-1.8.6-d1d5'
IMAGE='vnptaihackathon/track2-biz-app@sha256:70569ca34ce409835367aa8806605320f89d0cc2b0d93a3a2f8547e644908be5'
CASES=('d1.dieu-chinh-ton-kho.s0105','d1.nhap-kho-theo-giao-hang.s0112','d5.don-hang-b2b.s0104')
def read(path):
    return json.loads(path.read_text('utf-8-sig'))
def archived(task):
    rec=read(BASE/'reports/doi-chieu-bd35/verified-run.json')['v186'][task]
    file=BASE/'kit/jobs'/rec['job']/rec['trial']/'agent/trajectory.json'
    import hashlib
    assert hashlib.sha256(file.read_bytes()).hexdigest()==rec['proof']['trajectory.json']
    return read(file)
def old_plan(task):
    s=next(s for s in archived(task)['steps'] if s.get('source')=='agent')
    raw=s['observation']['results'][0]['content']
    return json.JSONDecoder().raw_decode(raw[raw.index('{'):])[0]
def docker(*args,code=None,timeout=100,extra_env=None):
    res=subprocess.run(['docker.exe','--context','desktop-linux',*args],input=code,encoding='utf-8',
                       env={**os.environ,**(extra_env or {})},capture_output=True,timeout=timeout)
    if res.returncode:
        raise RuntimeError('docker '+args[0]+' failed '+res.stderr[-650:])
    return res.stdout.strip()
@contextlib.contextmanager
def fixture(task):
    assert task in CASES
    env=ROOT/'kit/tasks/public'/task/'environment'
    compose=(env/'docker-compose.yaml').read_text('utf-8')
    assert IMAGE in compose
    opts=['--network','none','--pull','never','--rm','-d','--env-file',str(env/'shop/biz.env'),
          '-e','SHOP_SESSION_TOKEN','-e','SHOP_APP_NAME=Offline fixture',
          '--mount',f'type=bind,source={env / "shop/seed.sql"},target=/seed/seed.sql,readonly']
    if 'SHOP_FILES' in compose:
        opts+=['-e','SHOP_FILES=/seed/files','--mount',f'type=bind,source={env / "files"},target=/seed/files,readonly']
    cid=docker('run',*opts,IMAGE,extra_env={'SHOP_SESSION_TOKEN':secrets.token_hex(15)})
    assert re.fullmatch('[a-f0-9]{64}',cid)
    try:
        assert docker('inspect','--format','{{.HostConfig.NetworkMode}}',cid)=='none'
        prefix='http://127.0.0.1:8080/'+('admin' if task==CASES[2] else 'quan-ly')
        helper='HOME='+repr(prefix)+'\n'+web_session._HELPER.replace('_cookie = _path.read_text().strip()',"_cookie = 'session='+os.environ['SHOP_SESSION_TOKEN']")
        head="""import sys,types,time,socket
for n in range(100):
    try:
        socket.create_connection(('127.0.0.1',8080),1).close()
        break
    except OSError:time.sleep(.15)
else:raise RuntimeError('UI not ready')
w=sys.modules['bdweb']=types.ModuleType('bdweb')
"""+'exec('+repr(helper)+',w.__dict__)\n'
        def run(program):
            return docker('exec','-i',cid,'python3','-B','-',code=head+program)
        yield run
    finally:
        docker('stop','-t','2',cid,timeout=30)

async def replay_workflow(task,run,expected,mail_data=None):
    """Use the real planner, review gate, form adapters and JSON writer.
    Supply the archived transcription and a simulated independent verdict.
    Only fixed project scripts are executed, never code from a trajectory.
    """
    from types import SimpleNamespace
    from braindead import actions,delivery,mailroom,safety,generalist
    path=ROOT/'kit/tasks/public'/task
    text=(path/'instruction.md').read_text('utf8')
    env=actions.Container(SimpleNamespace(),text)
    d=delivery.Delivery(env,24)
    assert d.ledger.protected and d.json_path=='/app/output/answer.json'
    async def execute(program,**options):
        code=program.split('\n',1)[1].rsplit('\n',1)[0]
        if 'dest=Path(path)' in code:
            code=code.replace('/app/output','/tmp/offline-output')
        return run(code)
    env._exec=env.shell=execute
    if mail_data is None:
        from pypdf import PdfReader
        wf=d.workflow=stock.Workflow(d)
        wf.active=True
        wf.spa=False
        wf.incoming=task==CASES[1]
        wf.extended=False
        policy=next((path/'environment/files').glob('*.pdf'))
        wf.policy='\n'.join(page.extract_text(extraction_mode='layout') for page in PdfReader(policy).pages)
        if wf.incoming:
            wf.n=len(list((path/'environment/files/phieu_giao').glob('*.png')))
        else:
            wf.record=re.search(r'biên bản kiểm kê số ([A-Z0-9/-]+)',text,re.I)[1]
            wf.warehouse=re.search(r'\((KHO-[A-Z0-9-]+)\)',text)[1]
            wf.cutoff=re.search(r'Cuối ngày (\d\d/\d\d/\d{4})',text,re.I)[1]
        step=next(s for s in archived(task)['steps'] if s.get('source')=='agent')
        fn='plan_stock'
        args={'rows_json':step['tool_calls'][0]['arguments']['rows_json']}
        start=[]
    else:
        wf=d.workflow=mailroom.Workflow(d)
        async def source(*a,**kw):return json.dumps(dict(mail_data,images=[]))
        env._exec=source
        start=await wf.prepare('bdweb')
        env._exec=execute
        assert wf.inline and wf.active
        fn,args='review_mail',{'data':'{}'}
    gate=safety.Gate(d)
    planner=generalist.Planner(d)
    planner.start(start)
    gate.begin(start)
    result=await gate.dispatch(planner,fn,args,24,570)
    result=await gate.after_plan(planner,fn,result,24,560)
    assert gate.pending and not d.ledger.sent,result[:140]
    if mail_data is None:
        assert wf.plan==expected['plan'] and wf.result==expected['report']
    else:
        assert wf.sales==expected
    submitted=await gate.resolve(planner,dict(verdict='match',evidence='Simulated review for a local isolated integration test.'))
    assert wf.done and d.ledger.checked==set(d.ledger.items),str(submitted)[:260]
    saved=json.loads(run("print(open('/tmp/offline-output/answer.json', encoding='utf8').read())"))
    assert saved==expected['report' if mail_data is None else 'answer']
    print('  controller, simulated review and answer.json OK, receipts',len(d.ledger.checked),flush=True)

def stock_replay(task,run):
    old=old_plan(task)
    op='adjust' if task==CASES[0] else 'receive'
    key='key' if op=='adjust' else 'po'
    def query(operation,params):
        code='params='+repr(params)+'\noperation='+repr(operation)+'\n'+stock._STATIC
        result=json.loads(run(code))
        assert result['ok'],result.get('info')
        return result['value']
    items=old['plan']
    if op=='adjust':
        ctx=dict(warehouse=items[0]['warehouse'],keys=list(old['before']['book']))
        fresh=json.loads(run(stock._STATIC.split('verified=[]')[0]+
            "\nprint(json.dumps(stock(**"+repr(ctx)+")[0]))"))
        assert fresh==old['before']['book']
    else:
        assert query('orders',list(old['before']))==old['before']
    asyncio.run(replay_workflow(task,run,old))
    if op=='adjust':
        fresh=json.loads(run(stock._STATIC.split('verified=[]')[0]+
            "\nprint(json.dumps(stock(**"+repr(ctx)+")[0]))"))
        changes={i['key']:i['qty'] for i in items}
        assert fresh=={sku:dict(row,qty=row['qty']+changes.get(sku,0)) for sku,row in old['before']['book'].items()}
        print(task,'OK',len(items),'inventory changes, checked all',len(fresh),'source codes')
    else:
        for item in items:
            assert query('inspect_receive',dict(edit=item,before=old['before']))==item['po']
        after=query('orders',list(old['before']))
        for k,v in old['before'].items():
            if k not in {i['po'] for i in items}:assert after[k]==v
        print(task,'OK',len(items),'receipts,',sum(len(i['qty']) for i in items),'lines, excluded PO unchanged')

def order_replay(task,run):
    import openpyxl
    from braindead import sales,mailroom
    from datetime import date
    source=ROOT/'kit/tasks/public'/task/'environment/files/bang_gia.xlsx'
    wb=openpyxl.load_workbook(source,read_only=True,data_only=True)
    try:
        sheets=[(s.title,[list(r) for r in s.values if any(x is not None for x in r)]) for s in wb if 'cũ' not in s.title]
    finally:wb.close()
    common='mode="orders"\nspa=False\n'+mailroom._COMMON
    records=json.loads(run(common+"""
_,records=messages()
print(json.dumps({k:[v['address'],v['subject'],w.read(v['url']).text] for k,v in records.items()}))
"""))
    data=dict(notes=sheets,mail={k:v[1:] for k,v in records.items()},addresses={k:v[0] for k,v in records.items()})
    today=date(2026,10,8)
    draft=sales.inline_request(data,today)
    assert draft and set(draft['requests'])=={'KH-204'},'No unique request extracted'
    plan=mailroom.sales_plan(data,draft,today,False)
    target=plan['requests']['KH-204']
    expected=[['MIN-CN2900',12,3696000],['UPS-SA1000',10,1978000],['MUC-HP12',3,442000]]
    assert target['lines']==expected and target['mail']=='M-102' and not target['body'] and target['create']
    assert plan['answer']=={'gia_lech':[],'khong_nhan':[]}
    scope=common+sales._WRITE.split('try:\n    if spa:')[0]
    before=json.loads(run(scope+"\nprint(json.dumps(sorted(order_list()[1])))"))
    asyncio.run(replay_workflow(task,run,plan,data))
    row=json.loads(run(scope+'\nbefore='+repr(before)+"""
_,orders=order_list()
key,=set(orders)-set(before)
doc=w.read(orders[key][0])
print(json.dumps([len(orders),[c for c,_ in doc.rows],bool(same_customer(doc.text,key,'KH-204',"""+repr(target['customer'])+"""))]))
"""))
    assert row[0]==len(before)+1 and row[2] and sales_rows(row[1])==sorted(expected),row[1]
    print(task,'OK 1 order, all 3 exact lines, total',target['total'])

def sales_rows(rows):
    return sorted([[r[0],int(r[3]),int(re.sub(r'\D','',r[2]))] for r in rows])

if __name__=='__main__':
    for task in CASES:
        if len(sys.argv)>1 and task not in sys.argv[1:]:continue
        with fixture(task) as run:
            (order_replay if task==CASES[2] else stock_replay)(task,run)
