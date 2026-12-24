"""Manual integration test driver for the two remote desktop fixtures only.
No model, evaluator or public network. No app access except GUI actions and pixels.
The setup scripts, mock sessions and UI endpoints belong to the supplied local kit.
"""
import base64,json,re,sys,secrets,time
from fixture_shop187 import ROOT,IMAGE,docker
from braindead.queue_ui import validate,_TRANSPORT
GUI='vnptaihackathon/track2-gui-desktop@sha256:555266862c2a2291fb9d9e7d0d26290309a4fa482238f463eaa139b390af3fcc'
DESKS={'supplier':('d5.chon-nha-cung-cap.s0101','mail.local'),'profiles':('d5.cap-nhat-thong-tin-khach.s0102','biz.local')}
WORK=ROOT/'scratch-gui'
def launch(name,*,runner=False):
    task,alias=DESKS[name]
    env=ROOT/'kit/tasks/public'/task/'environment'
    setup=(env/'docker-compose.yaml').read_text(encoding='utf8')
    assert IMAGE in setup and GUI in setup
    def param(key):return re.search(r'(?m)^\s*'+key+r': "([^"]+)"$',setup)[1]
    f=WORK/(name+'.json')
    if f.exists():raise RuntimeError('Stop existing fixture first')
    label='bd187-'+name+'-'+secrets.token_hex(5)
    state={'label':label,'ids':[]}
    def save():f.write_text(json.dumps(state),'utf8')
    net=docker('network','create','--internal','--label','offline.test='+label,label)
    assert re.fullmatch('[0-9a-f]{64}',net)
    save()
    try:
        assert docker('network','inspect','--format','{{.Internal}}',label)=='true'
        def start(image,opts,mounts,env_vars):
            args=['run','--pull','never','--network',label,'--label','offline.test='+label,'--rm','-d',*opts]
            for path,dst in mounts.items():
                args+=['--mount',f'type=bind,source={env / path},target={dst},readonly']
            for k in env_vars:args+=['-e',k]
            cid=docker(*args,image,extra_env=env_vars)
            assert re.fullmatch('[a-f0-9]{64}',cid)
            state['ids'].append(cid)
            save()
        start(IMAGE,['--network-alias',alias,'--env-file',str(env/'biz/biz.env')],
              {'biz/seed.sql':'/seed/seed.sql','biz/files':'/seed/files'},
              dict(SHOP_SESSION_TOKEN=param('SHOP_SESSION_TOKEN'),SHOP_APP_NAME=param('SHOP_APP_NAME'),SHOP_FILES='/seed/files'))
        time.sleep(2)
        token=secrets.token_hex(16)
        start(GUI,['--network-alias','gui.local'],{'desktop/setup.sh':'/task/setup.sh','desktop/collect.sh':'/task/collect.sh'},
              dict(ENV_TOKEN=token))
        if runner:
            dockerfile=(env/'Dockerfile').read_text('utf8')
            image=re.search(r'^FROM (vnptaihackathon/track2-env-base@sha256:[0-9a-f]{64})',dockerfile)[1]
            cid=docker('run','--pull','never','--network',label,'--label','offline.test='+label,
                       '--rm','-d','-e','TEST_ONLY_TOKEN','--entrypoint','/bin/sh',image,'-c',
                       'umask 077 && mkdir -p /app/output && printf %s "$TEST_ONLY_TOKEN" > /app/.gui_token && unset TEST_ONLY_TOKEN && exec sleep 2400',
                       extra_env={'TEST_ONLY_TOKEN':token})
            assert re.fullmatch('[a-f0-9]{64}',cid)
            state['ids'].append(cid)
            save()
        print(name,'started, isolated network',flush=True)
    except BaseException:
        stop(name)
        raise
def stop(name):
    f=WORK/(name+'.json')
    state=json.loads(f.read_text('utf8'))
    label=state['label']
    assert re.fullmatch('bd187-'+name+'-[a-f0-9]{10}',label)
    for cid in reversed(state['ids']):
        assert re.fullmatch('[a-f0-9]{64}',cid)
        if cid in docker('ps','--no-trunc','--filter','label=offline.test='+label,'--format','{{.ID}}').splitlines():
            docker('stop','-t','2',cid)
    assert docker('network','inspect','--format','{{index .Labels "offline.test"}}',label)==label
    docker('network','rm',label)
    f.unlink()
    print(name,'isolated test removed')
def interact(name,steps):
    if isinstance(steps,dict):
        from desk_examples187 import SUPPLIER,PROFILES
        from braindead.desk_mail import Session,fill_steps
        plan=Session(name)
        plan.plan({'data':json.dumps(SUPPLIER if name=='supplier' else PROFILES)})
        steps=fill_steps(plan.letters[steps['mail']],steps['x'],steps['y'],steps.get('body_only',False))
    state=json.loads((WORK/(name+'.json')).read_text('utf8'))
    cid=state['ids'][1]
    assert re.fullmatch('[a-f0-9]{64}',cid)
    assert docker('inspect','--format','{{index .Config.Labels "offline.test"}}',cid)==state['label']
    code=_TRANSPORT.replace('"gui.local",8000','"127.0.0.1",8000').replace("Path('/app/.gui_token').read_text().strip()","os.environ['ENV_TOKEN']")
    code+='\nsteps='+repr(validate(steps,True))+"""
for item in steps:
    if item['type']=='view':
        time.sleep(.38)
        print(base64.b64encode(invoke(None)).decode('ascii'))
    elif item['type']=='wait':time.sleep(.9)
    else:
        invoke(item)
        time.sleep(.34 if item['type']=='click' else .15)
"""
    images=docker('exec','-i',cid,'python3','-B','-',code=code).splitlines()
    for i,im in enumerate(images):
        raw=base64.b64decode(im,validate=True)
        assert raw.startswith(b'\x89PNG')
        (WORK/(name+str(i)+'.png')).write_bytes(raw)
    print(name,len(images),'images')
if __name__=='__main__':
    WORK.mkdir(exist_ok=True)
    for name,steps in json.loads(sys.argv[1]).items():
        assert name in DESKS
        if steps=='start':launch(name)
        elif steps=='stop':stop(name)
        else:interact(name,steps)
