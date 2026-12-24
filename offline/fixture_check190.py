"""Isolated integration checks. No external API. Fixtures never go into the agent."""
from fixture_shop187 import docker,ROOT,IMAGE
from fixture_gui187 import WORK,DESKS
from fixture_gui188 import Runner
from braindead.engine import Engine
from types import SimpleNamespace as NS
from datetime import date
from pathlib import Path
import re,json,time,secrets,asyncio,contextlib,base64,concurrent.futures,subprocess,sys
from offline import reference
CASES=dict(backup='d3.khoi-phuc-sao-luu.s0101',logs='d3.phan-tich-nhat-ky.s0100',
    viewer='d4.doi-chieu-nhap-kho.s0100',stores='d4.tong-theo-cua-hang.s0104',
    profiles='d5.cap-nhat-thong-tin-khach.s0100',supplier='d5.chon-nha-cung-cap.s0103',
    travel='d6.cong-tac-phi.s0103',credit='d6.han-muc-cong-no.s0100')
PUB=ROOT/'kit/tasks/public'
REMOTE=('profiles','supplier','credit')
DESKS.update({k:(CASES[k],v) for k,v in zip(REMOTE,('biz.local','mail.local','erp.local'))})
WORK.mkdir(exist_ok=True)
class Local:
    def __init__(self,name,cid):
        self.name,self.cid=name,cid
        self.path=WORK/name
        self.path.mkdir(exist_ok=True)
        self.n=0
    async def exec(self,command,timeout_sec):
        try:out=await asyncio.to_thread(docker,'exec','-i',self.cid,'/bin/sh','-s',code=command+'\n',timeout=timeout_sec+3)
        except RuntimeError as exc:
            print(self.name,repr(exc)[-380:],flush=True)
            raise
        if self.name=='travel' and 'remaining,_=pending()' in command:
            self.observed=json.loads(out)
        if '\nread_pixels=' in command:
            for pic in json.loads(out)[2]:
                self.n+=1
                (self.path/f'{self.n:02}.jpg').write_bytes(base64.b64decode(pic))
        if out.startswith('Exit ') or 'Error:' in out:print(self.name,'script failure',out[-240:],flush=True)
        return NS(return_code=0,stdout=out,stderr='')
@contextlib.contextmanager
def copy(name):
    if name in REMOTE:
        yield Runner(name)
        return
    env=PUB/CASES[name]/'environment'
    base=re.search(r'^FROM (vnptaihackathon/track2-env-base@sha256:[0-9a-f]{64})',(env/'Dockerfile').read_text())[1]
    ids=[]
    network='none'
    tag='bd190-'+secrets.token_hex(6)
    def start(image,opts,args=(),variables=None):
        cid=docker('run','--network',network,'--pull','never','--label','offline.test='+tag,'--rm','-d',*opts,image,*args,extra_env=variables)
        assert re.fullmatch(r'[a-f0-9]{64}',cid)
        ids.append(cid)
        assert docker('inspect','--format','{{.HostConfig.NetworkMode}}',cid)==network
        return cid
    mount=lambda sub,dst:['--mount',f'type=bind,source={env/sub},target={dst},readonly']
    created=False
    try:
        opts=['--entrypoint','/bin/sh']
        extra={}
        setup='set -e\nmkdir -p /app/output\n'
        for sub in ('files','backup','logs'):
            if (env/sub).is_dir():opts+=mount(sub,'/app/'+sub)
        if name=='stores':
            import openpyxl,et_xmlfile
            assert openpyxl.__version__=='3.1.5'
            opts+=['-e','PYTHONPATH=/opt/offline']
            for module in (openpyxl,et_xmlfile):
                opts+=['--mount',f'type=bind,source={Path(module.__file__).parent},target=/opt/offline/{module.__name__},readonly']
        if name=='backup':setup+='mkdir -p /app/output/khoi_phuc\n'
        if name=='travel':
            network=tag
            docker('network','create','--internal','--label','offline.test='+tag,network)
            created=True
            assert docker('network','inspect','--format','{{.Internal}}',network)=='true'
            extra={'SHOP_SESSION_TOKEN':secrets.token_hex(15)}
            start(IMAGE,['--env-file',str(env/'erp/biz.env'),'--network-alias','erp.local',
                 *mount('erp/seed.sql','/seed/seed.sql'),*mount('erp/files','/seed/files'),
                 '-e','SHOP_SESSION_TOKEN','-e','SHOP_APP_NAME=Offline fixture','-e','SHOP_FILES=/seed/files'],variables=extra)
            opts+=['-e','SHOP_SESSION_TOKEN']
            setup+='umask 077\nprintf "session=%s" "$SHOP_SESSION_TOKEN" > /app/.session\nunset SHOP_SESSION_TOKEN\n'
        if name=='viewer':
            vol=docker('volume','create','--label','offline.test='+tag,tag)
            assert vol==tag
            opts+=['-v',tag+':/tmp/.X11-unix']
            setup+='Xvfb :99 -screen 0 1280x800x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &\nsleep 1\ntouch /tmp/.X11-unix/.san_sang\n'
        cid=start(base,opts,['-c',setup+'exec sleep 1000'],extra)
        if name=='viewer':
            gui=re.search(r'image: (vnptaihackathon/track2-gui-service@sha256:[0-9a-f]{64})',(env/'docker-compose.yaml').read_text())[1]
            start(gui,['-v',tag+':/tmp/.X11-unix',*mount('gui/seed.json','/seed/seed.json'),'-e','BTC_GUI_DATA_DIR=/data'],
                ['python3','/srv/service.py','serve-gui','--module','tai_lieu','--seed','/seed/seed.json','--app','/srv/apps/g3_xem_chung_tu.py','--display',':99'])
            time.sleep(6)
        if name=='travel':time.sleep(3)
        yield Local(name,cid)
    finally:
        for instance in reversed(ids):
            if instance in docker('ps','--no-trunc','--filter','label=offline.test='+tag,'--format','{{.ID}}').splitlines():
                docker('stop','-t','2',instance)
        if created and docker('network','inspect','--format','{{index .Labels "offline.test"}}',tag)==tag:docker('network','rm',tag)
        if name=='viewer' and 'vol' in locals() and vol==tag and docker('volume','inspect','--format','{{index .Labels "offline.test"}}',tag)==tag:
            docker('volume','rm',tag)
def transcribe(name,phase):
    if name=='backup':return dict(rights={'phong_ke_toan':True},suspended=[])
    if name=='logs':return dict(aliases={'edge-v2':'auth','node-07':'billing','svc-alpha':'gateway','svc-gamma':'notify'},maintenance={'auth':[3,4,5]},switches=[['edge-v2','2026-04-12 12:00:00','notify']])
    if name=='stores':
        return {f'HD_{key}.png':[shop,amount] for shop,vals in [
           ('Quán cơm Đông Bình',{25173:288000,72000:522000,89186:138000,95652:313500}),
           ('Quán cơm Hoa Sa',{38765:372000}),('Cơm tấm Đông Lâm',{63681:194000,90474:527500})] for key,amount in vals.items()}
    from examples190 import visual
    return visual(name,phase)
def validate(name,env,e):
    source=PUB/CASES[name]/'environment'
    run=lambda code:docker('exec','-i',env.cid,'python3','-B','-',code=code)
    if name=='stores':
        rows=json.loads(run("import openpyxl,json\nw=openpyxl.load_workbook('/app/output/bang_ke.xlsx',data_only=True)\nassert w.sheetnames==['Tong hop']\nprint(json.dumps(list(w.active.values)))"))
        assert rows[0]==['Cửa hàng','Tổng tiền'] and len(rows)==4
        assert dict(rows[1:])=={'Quán cơm Đông Bình':1261500,'Quán cơm Hoa Sa':372000,'Cơm tấm Đông Lâm':721500},rows
        return rows
    if name=='viewer':return e.trace['extra']['verification_path']
    report=json.loads(docker('exec',env.cid,'cat','/app/output/answer.json'))
    if name=='backup':
        files,bad,chain=reference.archive_state(source/'backup',date(2026,4,26),['phong_ke_toan'],[])
        observed=json.loads(run("import hashlib,json,pathlib\np=pathlib.Path('/app/output/khoi_phuc')\nprint(json.dumps({str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file()}))"))
        assert len(files)==4 and observed==files and chain==['goi_09.tar.gz','goi_05.tar.gz','goi_01.tar.gz']
        assert report==dict(ban_hong=bad,tu_choi=[])
        return dict(report=report,files=files)
    if name=='logs':
        assert report['tong_loi']==len(report['su_co'])==14 and report['khoang_thieu']==[]
        assert report['theo_dich_vu']==dict(auth=4,billing=4,gateway=3,notify=3)
    else:
        from examples190 import expected
        assert report==expected(name),(report,expected(name))
        if name=='travel':
            assert env.observed=={'DN-5054':4420000,'DN-5057':'QUA_HAN_NOP','DN-5062':4880000,'DN-5063':'QUA_HAN_NOP'}
    return report
async def check(name,env):
    assert not docker('exec',env.cid,'find','/app/output','-type','f')
    task=(PUB/CASES[name]/'instruction.md').read_text('utf8')
    engine=Engine(client=None,models=['vnptai-hackathon-2026/v-pro'],environment=env,
           instruction=task,logs=env.path,context=NS(),session='offline-'+name)
    calls=[]
    async def model(params):
        fn=params['tools'][0]['function']['name']
        assert len(params['tools'])==1 and fn in ('derive_decision','audit_decision'),str(engine.trace['extra'])[:450]
        phase=params['messages'][-1]['content'][-1]['text']
        if fn=='derive_decision':
            data=transcribe(name,phase)
            args=dict(ready=True)
        else:
            data=json.loads(phase.split('của phương án ')[-1])
            if name=='travel':
                assert data=={'DN-5054':4420000,'DN-5057':'QUA_HAN_NOP','DN-5062':4880000,'DN-5063':'QUA_HAN_NOP'},data
            if name=='logs':assert data=={'consistent':True}
            args=dict(verdict='match')
        calls.append(fn)
        args.update(evidence='Mô phỏng kiểm duyệt nội bộ, không phải phản hồi API.',decision_json=json.dumps(data,ensure_ascii=False))
        call=NS(id='mock-call-'+str(len(calls)),function=NS(name=fn,arguments=json.dumps(args)))
        return NS(id='mock-'+str(len(calls)),usage=NS(prompt_tokens=0,completion_tokens=0),
              choices=[NS(finish_reason='tool_calls',message=NS(content='',tool_calls=[call]))])
    engine.complete=model
    start=time.monotonic()
    await engine.run()
    info=engine.trace['extra']
    print(name,info.get('status'),info.get('check_failure'),info.get('verification_path'),flush=True)
    assert engine.env.finished and engine.gate.stats['semantic_checks']==1 and 0<len(calls)<=24
    if engine.delivery.gui:assert engine.env.ui_verified
    results=validate(name,env,engine)
    proof=dict(kind='isolated Docker integration, mock transcription and review',task=CASES[name],screens=env.n,
        mock_calls=len(calls),elapsed=round(time.monotonic()-start,1),output=results,steps=info.get('verification_path'))
    if name=='travel':proof['observed']=env.observed
    (env.path/'check.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),'utf8')
    print('PASS',name,len(calls),'simulations',flush=True)
def exercise(name):
    assert name in CASES
    if name in REMOTE:
        from fixture_gui187 import launch,stop
        launch(name,runner=True)
        try:
            time.sleep(8)
            with copy(name) as runner:asyncio.run(check(name,runner))
        finally:stop(name)
    else:
        with copy(name) as runner:asyncio.run(check(name,runner))
def tests(names):
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        work=[pool.submit(exercise,name) for name in names]
        for item in work:item.result()
if __name__=='__main__':
    values=sys.argv[1:]
    if not values or len(values)!=len(set(values)) or set(values)-set(CASES)-{'inventory'}:
        raise SystemExit('Use unique names: inventory backup logs viewer stores profiles supplier travel credit')
    if 'inventory' in values:
        from fixture_web190 import inventory
        inventory()
    tests([v for v in values if v!='inventory'])
