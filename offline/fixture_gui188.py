"""Isolated integration test for the two D5 desktops.
No model or gateway. A real archived rejection is replayed before the
simulated reviewer is allowed to approve. All UI actions run on a fresh copy.
"""
import asyncio,base64,collections,json,re,sys,time,zlib
from types import SimpleNamespace as NS
from fixture_gui187 import launch,stop,WORK,DESKS,ROOT,docker
from desk_examples187 import SUPPLIER,PROFILES
from braindead import desk_mail
from braindead.engine import Engine
from PIL import Image

class Runner:
    def __init__(self,name):
        self.name=name
        self.path=WORK/name
        self.path.mkdir(exist_ok=True)
        self.n=0
        state=json.loads((WORK/(name+'.json')).read_text('utf8'))
        net=state['label']
        self.cid=state['ids'][2]
        assert re.fullmatch(r'bd187-'+name+'-[a-f0-9]{10}',net)
        assert re.fullmatch('[0-9a-f]{64}',self.cid)
        assert docker('network','inspect','--format','{{.Internal}}',net)=='true'
        assert docker('inspect','--format','{{index .Config.Labels "offline.test"}}',self.cid)==net
        assert docker('inspect','--format','{{.HostConfig.NetworkMode}}',self.cid)==net

    async def exec(self,command,timeout_sec):
        out=await asyncio.to_thread(docker,'exec','-i',self.cid,'/bin/sh','-s',code=command+'\n',timeout=timeout_sec+2)
        if '\nread_pixels=True' in command:
            status=json.loads(out)
            for frame in status[-1]:
                self.n+=1
                raw=zlib.decompress(base64.b64decode(frame))
                Image.frombytes('RGB',(1280,720),raw).save(self.path/f'{self.n:02}.png')
            print(self.name,'screen',self.n,'actions',status[:2],flush=True)
        return NS(return_code=0,stdout=out,stderr='')

async def test(name):
    start=time.monotonic()
    env=Runner(name)
    assert not docker('exec',env.cid,'ls','-A','/app/output'),'Requires a fresh test copy'
    task=(ROOT/'kit/tasks/public'/DESKS[name][0]/'instruction.md').read_text('utf8')
    supplier=name=='supplier'
    expected=SUPPLIER if supplier else PROFILES
    calc=desk_mail.quotes if supplier else desk_mail.profiles
    report,letters,closed,_=calc(expected)
    engine=Engine(client=None,models=['vnptai-hackathon-2026/v-pro'],environment=env,
                  instruction=task,logs=env.path,context=NS(),session='offline-'+name)
    calls=[]
    rejected=json.loads((ROOT/'offline/rejected_reviews189.json').read_text('utf8'))[name][-1]
    assert rejected['task']==DESKS[name][0] and rejected['response']['verdict']=='conflict'
    refused=[]
    async def review(params):
        diag=engine.trace['extra'].get('desk_scan')
        print(name,'review',diag,flush=True)
        assert params['tools'][0]['function']['name']=='audit_decision'
        wf=engine.delivery.workflow
        desk=wf.mail_session
        plan=wf.reader.plan
        # This is a test oracle only. Nothing is passed into the collector.
        assert desk.report==report and desk.close==closed and desk.letters==letters
        if supplier:
            assert plan==expected
            assert report=={'de_xuat':'NCC-B','tong_gia_tri':52531200,'bi_loai':{'NCC-A':'HET_HIEU_LUC'}}
        else:
            assert plan['tickets']==expected['tickets'] and sorted(plan['messages'])==sorted(expected['messages'])
            assert set(desk.close)=={'YC-601','YC-602'}
        kind,fn,args,scope,pics,_=engine.gate.pending
        assert len(pics)>=len(desk.sources)
        decision={}
        response=None
        if kind=='batch':
            assert fn=='save_desk'
            key=args['key']
            phase=[key,args.get('confirm',False)]
            assert 'MỘT thao tác' in params['messages'][0]['content']
            if key=='tickets':
                assert '"reply"' not in scope and 'Chỉ kiểm nút Lưu phiếu' in scope
                decision=dict(close=sorted(closed))
            elif supplier:
                assert '29491200' in scope and '23040000' in scope
                decision=dict(mail=key,to=expected['to'],de_xuat='NCC-B',tong_gia_tri=52531200)
            else:
                decision=dict(mail=key,to=letters[key]['to'],customer=letters[key]['customer'],ket_qua='CHAP_NHAN')
            if not refused:
                assert not desk.attempted and not desk.confirmations
                refused.append((phase,len(wf.history)))
                response=rejected['response']
            else:
                if not calls:
                    assert not desk.attempted and not desk.confirmations and phase==refused[0][0]
                    assert 'Kiểm lại độc lập' in scope and wf.history[refused[0][1]:]==[[1,'OK',1]]
                calls.append(phase)
                assert len(calls)==len(set(map(tuple,calls)))
        elif kind=='save':
            assert fn=='write_json' and json.loads(args['json_text'])==report and desk.readback
            assert set(wf.reader.sent)==set(letters) and (supplier or wf.reader.verified)
            if supplier:
                decision=dict(report,mail=expected['mail'],to=expected['to'],sent=1)
            else:
                decision={v['customer']:dict(report['khach_hang'][v['customer']],mail=k,to=v['to'],sent=1,
                    closed=True,ticket=expected['tickets'][v['customer']][0]) for k,v in letters.items()}
            calls.append(['report',False])
        else:raise AssertionError(kind)
        response=response or dict(evidence='Kiểm duyệt mô phỏng ngoại tuyến theo mẫu kiểm thử.',verdict='match',
                      decision_json=json.dumps(decision,ensure_ascii=False))
        turn=str(len(refused)+len(calls))
        call=NS(id='mock-call-'+turn,function=NS(name='audit_decision',arguments=json.dumps(response)))
        return NS(id='mock-'+turn,usage=NS(prompt_tokens=0,completion_tokens=0),
                  choices=[NS(finish_reason='tool_calls',message=NS(content='',tool_calls=[call]))])
    engine.complete=review
    try:
        await engine.run()
    finally:
        print(name,'end',engine.trace['extra'].get('status'),engine.trace['extra'].get('desk_scan'),
              'reviews',calls,round(time.monotonic()-start,1),flush=True)
    assert engine.env.finished and engine.env.ui_verified and engine.gate.stats['semantic_checks']==1
    assert len(calls)==(3 if supplier else 4) and len(calls)+len(refused)<=24
    assert len(refused)==1 and engine.gate.stats['conflict']==1
    assert engine.gate.stats['approved']==len(calls) and engine.gate.stats['requested']==len(calls)+1
    assert engine.trace['extra']['desk_scan']['rechecks']==[refused[0][0]]
    actual=docker('exec',env.cid,'cat','/app/output/answer.json')
    assert json.loads(actual)==report
    (env.path/'answer.json').write_text(actual,'utf8')
    rec=dict(test='offline',review='archived rejection then simulated matches',
             first_review=rejected['job'],screens=env.n,approved=calls,elapsed=round(time.monotonic()-start,1),
             report=report,checked=engine.trace['extra']['desk_scan'],output_read_back=True)
    (env.path/'checked.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2),'utf8')
    print('PASS',name,flush=True)

async def run(names,keep):
    WORK.mkdir(exist_ok=True)
    async def one(name):
        assert name in DESKS
        if not keep:
            assert not (WORK/(name+'.json')).exists()
            await asyncio.to_thread(launch,name,runner=True)
        try:
            if not keep:await asyncio.sleep(6)
            await test(name)
        finally:
            if not keep:await asyncio.to_thread(stop,name)
    results=await asyncio.gather(*(one(n) for n in names),return_exceptions=True)
    for x in results:
        if isinstance(x,BaseException):raise x
if __name__=='__main__':
    keep='--existing' in sys.argv
    names=[n for n in sys.argv[1:] if n!='--existing'] or list(DESKS)
    assert len(set(names))==len(names)
    asyncio.run(run(names,keep))
