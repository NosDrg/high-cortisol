"""Integration tests use disposable local applications. No external model or network."""
from fixture_shop187 import ROOT,docker,IMAGE,web_session,stock
import secrets,contextlib,asyncio,json,sys,re
INVENTORY='d1.dieu-chinh-ton-kho.s0106'
TRAVEL='d6.cong-tac-phi.s0103'
CASES=(INVENTORY,TRAVEL)
@contextlib.contextmanager
def fixture(task):
    assert task in CASES
    env=ROOT/'kit/tasks/public'/task/'environment'
    compose=(env/'docker-compose.yaml').read_text('utf-8')
    assert IMAGE in compose
    sub='shop' if task==INVENTORY else 'erp'
    opts=['--network','none','--pull','never','--rm','-d','--env-file',str(env/sub/'biz.env'),
          '-e','SHOP_SESSION_TOKEN','-e','SHOP_APP_NAME=Offline fixture',
          '--mount',f'type=bind,source={env / sub / "seed.sql"},target=/seed/seed.sql,readonly']
    if 'SHOP_FILES' in compose:
        opts+=['-e','SHOP_FILES=/seed/files','--mount',f'type=bind,source={env / sub / "files"},target=/seed/files,readonly']
    cid=docker('run',*opts,IMAGE,extra_env={'SHOP_SESSION_TOKEN':secrets.token_hex(15)})
    assert re.fullmatch('[a-f0-9]{64}',cid)
    try:
        assert docker('inspect','--format','{{.HostConfig.NetworkMode}}',cid)=='none'
        prefix='http://127.0.0.1:8080/'+'erp'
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

async def replay_workflow(task,run,expected,rows,mail_data=None):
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
        wf.extended=task==INVENTORY
        policy=next((path/'environment/files').glob('*.pdf'))
        wf.policy='\n'.join(page.extract_text(extraction_mode='layout') for page in PdfReader(policy).pages)
        if wf.incoming:
            wf.n=len(list((path/'environment/files/phieu_giao').glob('*.png')))
        else:
            wf.record=re.search(r'biên bản kiểm kê số ([A-Z0-9/-]+)',text,re.I)[1]
            wf.warehouse=re.search(r'\((KHO-[A-Z0-9-]+)\)',text)[1]
            wf.cutoff=re.search(r'Cuối ngày (\d\d/\d\d/\d{4})',text,re.I)[1]
        fn='plan_stock'
        args={'rows_json':json.dumps(rows)}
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
        assert wf.result==expected['report'],wf.result
    else:
        assert wf.sales==expected
    submitted=await gate.resolve(planner,dict(verdict='match',evidence='Simulated review for a local isolated integration test.'))
    assert wf.done and d.ledger.checked==set(d.ledger.items),str(submitted)[:260]
    saved=json.loads(run("print(open('/tmp/offline-output/answer.json', encoding='utf8').read())"))
    assert saved==expected['report' if mail_data is None else 'answer']
    print('  controller, simulated review and answer.json OK, receipts',len(d.ledger.checked),flush=True)
    return dict(kind='isolated Docker business app, mock transcription and review',task=task,output=saved,
                receipts=sorted(d.ledger.checked),steps=['plan_stock','simulated_review','readback','json_readback'])
def inventory():
    from offline import reference as ref
    source=ROOT/'kit/tasks/public'/INVENTORY/'environment'
    data=json.loads((ROOT/'offline/observations.json').read_text('utf8'))[ref.manifest_key(source)]['inputs']
    rows=[[i,*v] for i,v in enumerate(data['count'],1)]
    expected=dict(report=dict(dieu_chinh=[dict(ma_hang=k,so_luong=q,phan_loai=('TRONG_DINH_MUC' if k=='DAU-DEN' else 'CHO_XU_LY'))
      for k,q in [('DAU-DEN',-13),('STM-MM50',8),('KD-SH16',-3),('HN-TH40',-7)]],
      loai_khoi_bien_ban=[dict(dong=2,ma_ly_do='HANG_GIU_HO'),dict(dong=11,ma_ly_do='KHONG_THUOC_KHO')],tong_gia_tri_chenh_lech=-322400))
    with fixture(INVENTORY) as run:
        result=asyncio.run(replay_workflow(INVENTORY,run,expected,rows))
        assert len(result['receipts'])==4
        path=ROOT/'scratch-gui/inventory'
        path.mkdir(exist_ok=True,parents=True)
        (path/'check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
        print('PASS D1 inventory 4 adjustments and 2 excluded lines',flush=True)
