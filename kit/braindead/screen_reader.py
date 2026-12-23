"""OCR for the visible screen only. No app files or internal desktop APIs."""
from __future__ import annotations
from .actions import program

_SETUP = """if ! command -v tesseract >/dev/null || ! tesseract --list-langs 2>/dev/null | grep -qx vie; then
    timeout 50 sh -c 'export DEBIAN_FRONTEND=noninteractive; apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=6 update -qq && apt-get install -qq --no-install-recommends tesseract-ocr tesseract-ocr-vie' > /dev/null 2>&1
fi
tesseract --list-langs 2>/dev/null | grep -qx vie && echo READY
"""

_FUNCTIONS = r"""
import csv,io,subprocess,os,json
def read_screen(path, *, top_only=False, convert_limit=4, ocr_limit=10):
    # OCR is guidance only. Preserve the exact original image for the visual model.
    region=["-crop","1280x390+0+0","+repage"] if top_only else []
    pic=subprocess.run(["convert",path,*region,"-resize","175%","-colorspace","Gray","-contrast-stretch","1%x1%","png:-"],
                       timeout=convert_limit,check=True,capture_output=True).stdout
    tsv=subprocess.run(["tesseract","stdin","stdout","-l","vie+eng","--psm","11","tsv"],
            input=pic,capture_output=True,timeout=ocr_limit,check=True,env={**os.environ,"OMP_THREAD_LIMIT":"1"}).stdout
    fields={}
    for r in csv.DictReader(io.StringIO(tsv.decode("utf8","replace")),delimiter="\t",quoting=csv.QUOTE_NONE):
        if not r.get("text","").strip() or r.get("level")!="5":
            continue
        key=(r["block_num"],r["par_num"],r["line_num"])
        x,y,w,h=(int(r[k])/1.75 for k in ("left","top","width","height"))
        fields.setdefault(key,[]).append((x,y,x+w,y+h,r['text']))
    output=[]
    for items in fields.values():
        x=round((min(t[0] for t in items)+max(t[2] for t in items))/2)
        y=round((min(t[1] for t in items)+max(t[3] for t in items))/2)
        label=" ".join(t[4] for t in items).strip()
        if len(label)>1 or label.isdecimal():output.append([x,y,label[:115]])
    return sorted(output,key=lambda a:(round(a[1]/8),a[0]))[:115]
"""
_OCR = _FUNCTIONS + r"""
try:
    print(json.dumps(read_screen(path),ensure_ascii=False))
except Exception:
    print("[]")
"""


async def setup(container):
    try:
        return (await container._exec(_SETUP,seconds=55)).strip()=="READY"
    except (RuntimeError,OSError,TimeoutError):
        return False


async def read(container,path):
    import json,re
    if not re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',path):
        return []
    try:
        raw=await container._exec(program("path="+repr(path)+"\n"+_OCR,isolated=True),seconds=16)
        rows=json.loads(raw)
        return [[x,y,t] for x,y,t in rows if type(x)==type(y)==int and 0<=x<1280 and 0<=y<800
                and type(t)==str and not re.search(r'(?i)bearer |session=|password|token=',t)]
    except (ValueError,TypeError,RuntimeError,OSError,TimeoutError):
        return []


def coordinates(rows):
    return "\n".join(f"({x},{y}) {label}" for x,y,label in rows)
