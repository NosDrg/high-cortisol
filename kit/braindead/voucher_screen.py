"""Read the same GUI screenshot for label matching and visual review, in a single exec."""
import secrets,json,re
from . import actions,queue_ui,screen_reader

# This code runs in the task environment. Only use the documented GUI transport.
_READ=r"""
import hashlib, zlib
os.environ['DISPLAY']=':99'
if action:
    if remote:invoke(action)
    else:x11(action)
    selecting=not remote and action['type']=='click' and action['x']<split
    time.sleep(1.4 if selecting else .65)
elif pause:time.sleep(.8)
im=invoke(None) if remote else desktop(['import','-window','root','png:-'])
Path(path).write_bytes(im)
rows=read_screen(path,top_only=bool(split),convert_limit=9,ocr_limit=18)
def convert(*args):
    return subprocess.check_output(['convert',path,*args],timeout=10)
def jpeg(box):
    return base64.b64encode(convert('-crop',box,'+repage','-quality','94','jpg:-')).decode()
data={'rows':rows,'screen':jpeg('1280x720+0+0' if remote else '1280x800+0+0')}
if not remote and split:
    pixels=convert('-depth','8','rgb:-')
    assert len(pixels)==1280*800*3
    active=[]
    for y in range(52,640):
        i=(1280*y+8)*3
        r,g,b=pixels[i:i+3]
        if b>g+10 and g>r+12 and b<220:active.append(y)
    area=b''.join(pixels[(1280*y+670)*3:(1280*y+953)*3] for y in range(144,219))
    data['band']=base64.b64encode(zlib.compress(b''.join(
        pixels[(y*1280+900)*3:(y+1)*1280*3] for y in range(90,290)))).decode('ascii')
    data.update(active=active,digest=hashlib.sha256(area).hexdigest(),
        receipt=jpeg('%dx704+%d+35'%(978-split,split)),summary=jpeg('1180x315+0+0'))
print(json.dumps(data))
"""


async def frame(w,op,**kw):
    remote=w.mode=='payments'
    if op=='click':item=[kw['x'],kw['y']]
    elif op=='key':item=['key',kw['key']]
    elif op=='scroll':item=['scroll',kw['x'],kw['y'],kw['amount']]
    elif op in ('wait','screenshot'):item=None
    else:raise ValueError('unsupported screen action')
    action=queue_ui.validate([item],remote)[0] if item else None
    path='/tmp/t2-view-'+secrets.token_hex(8)+'.png'
    args=dict(action=action,path=path,pause=op=='wait',remote=remote,split=getattr(w,'split',0))
    code='\n'.join(k+'='+repr(v) for k,v in args.items())+'\n'+queue_ui._TRANSPORT+screen_reader._FUNCTIONS+_READ
    w.env.screen_rows=[]
    w.env.screen_path=None
    try:
        data=json.loads(await w.env._exec(actions.program(code,isolated=True),seconds=43))
    except (TimeoutError,ValueError,RuntimeError,TypeError,OSError) as exc:
        w.info['frame_error']=type(exc).__name__
        return []
    w.env.screen_rows=[[a,b,t] for a,b,t in data['rows'] if type(a)==type(b)==int and
        0<=a<1280 and 0<=b<800 and isinstance(t,str) and not re.search(r'(?i)bearer |password|session=|token=',t)]
    w.env.screen_path=path
    w.frame=data
    w.env.gui_seen=True
    if remote:w.book.screen(w.rows)
    if item:w.d.interacted=w.env.acted=True
    w.desk.steps.append(dict(action=op,ok=True))
    return [picture(data['screen'])]

def picture(jpeg):
    return {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+jpeg}}

