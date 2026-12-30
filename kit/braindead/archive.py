"""Review whole scan sets in small batches, then copy only selected originals."""
from __future__ import annotations

from datetime import datetime
import json
import re
from . import actions, special, folder_check

_INVENTORY = r'''
import json, csv, subprocess, tempfile, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image, ImageOps
root=Path('/app/chia_se')
policy=Path('/app/files')
assert root.resolve()==root and policy.resolve()==policy
def pdf_text(p):
    return subprocess.check_output(['pdftotext','-layout',str(p),'-'],timeout=6).decode()
policies=[p for p in sorted(policy.glob('*.pdf')) if not p.is_symlink() and
          p.name.startswith(('quy_che','phu_luc'))]
rules='\n'.join(pdf_text(p) for p in policies)
assert all(x in rules for x in ('ke_hoach','bao_cao','bien_ban','thiet_ke','giu_lai','mới nhất','phê duyệt cuối','Dự thảo','ngay_chot'))
catalog=policy/'danh_muc_du_an.csv'
assert catalog.resolve()==catalog
with catalog.open(encoding='utf-8-sig') as f:
    projects={r['ma_du_an']:r['ngay_chot'] if r['trang_thai']=='DA_CHOT' else '' for r in csv.DictReader(f)}
temp=Path(tempfile.mkdtemp(prefix="bd-docs-"))
def panel(p):
    with Image.open(p) as src:
        assert src.width*src.height<30000000
        im=ImageOps.exif_transpose(src).convert('RGB')
        im.thumbnail((1400,1600))
        # Keep all ink, remove only broad empty top/bottom margins.
        box=im.convert('L').point(lambda x: 255 if x<177 else 0).getbbox()
        if box:
            im=im.crop((0,max(box[1]-8,0),im.width,min(im.height,box[3]+8)))
        return im
files=[]
for i,p in enumerate(sorted(root.rglob('*'))):
    assert not p.is_symlink() and p.resolve()==p
    if p.is_dir():continue
    assert len(files)<72 and p.is_file()
    ext=p.suffix.casefold()
    entry=dict(name=p.relative_to(root).as_posix())
    if ext=='.txt':
        entry['text']=p.read_text('utf-8-sig')
    elif ext=='.docx':
        with zipfile.ZipFile(p) as doc:
            assert doc.getinfo('word/document.xml').file_size<4000000
            xml=ET.fromstring(doc.read('word/document.xml'))
        entry['text']='\n'.join(''.join(t.text or '' for t in par.iterfind('.//{*}t'))
                                for par in xml.iterfind('.//{*}p'))
    else:
        if ext=='.pdf':
            prefix=temp/('page%d'%i)
            subprocess.run(['pdftoppm','-png','-scale-to','980',str(p),str(prefix)],timeout=15,check=True)
            pages=sorted(temp.glob(prefix.name+'-*.png'),key=lambda f:int(f.stem.split('-')[-1]))
        else:
            assert ext in ('.png','.jpg','.jpeg')
            pages=[p]
        assert 1<=len(pages)<=12
        parts=[panel(page) for page in pages]
        height=sum(part.height+8 for part in parts)
        if height>5400 and len(parts)>1:
            rows=[parts[k:k+2] for k in range(0,len(parts),2)]
            grid_h=sum(max(p.height for p in r)+8 for r in rows)
            if grid_h>5400:
                scale=5200/grid_h
                parts=[p.resize((max(1,int(p.width*scale)),max(1,int(p.height*scale))),Image.LANCZOS) for p in parts]
                rows=[parts[k:k+2] for k in range(0,len(parts),2)]
                grid_h=sum(max(p.height for p in r)+8 for r in rows)
            assert grid_h<=5400
            col0=max(r[0].width for r in rows)
            col1=max((r[1].width for r in rows if len(r)>1),default=0)
            sheet=Image.new('RGB',(col0+(col1+8 if col1 else 0),grid_h),'white')
            y=0
            for r in rows:
                sheet.paste(r[0],(0,y))
                if len(r)>1:sheet.paste(r[1],(col0+8,y))
                y+=max(p.height for p in r)+8
        else:
            assert height<=5400
            sheet=Image.new('RGB',(max(part.width for part in parts),height),'white')
            y=0
            for part in parts:
                sheet.paste(part,(0,y))
                y+=part.height+8
        pic=temp/('review%d.png'%i)
        sheet.save(pic)
        entry['image']=str(pic)
    files.append(entry)
assert all(len(f.get("text",""))<2800 for f in files)
print(json.dumps(dict(files=files,projects=projects,rules=rules),ensure_ascii=False))
'''

_EXPORT_BODY = r'''
import json, shutil, tempfile
from pathlib import Path
root=Path('/app/chia_se')
out=Path('/app/output')
dest=out/'da_sap_xep'
answer=out/report_name
assert answer.parent==out
assert out.resolve()==out and root.resolve()==root
assert not answer.exists() and not answer.is_symlink() and not dest.is_symlink()
assert not dest.exists() or not any(dest.iterdir())
out.mkdir(exist_ok=True)
seen={}
source={}
for name in names:
    p=root/name
    assert p.resolve()==p and p.is_relative_to(root) and '..' not in p.parts and p.is_file()
    seen.setdefault(p.read_bytes(),[]).append(name)
    source[name]=p
assert sum(map(len,seen))<134217728
for group in seen.values():
    assert len({tuple(records[n]) for n in group})==1,'Inconsistent duplicate'
report=dict(trung_lap=sorted(sorted(g) for g in seen.values() if len(g)>1),giu_lai=sorted(held))
with tempfile.TemporaryDirectory(dir=out) as tmp:
    stage=Path(tmp)/'ready'
    stage.mkdir()
    for name,slot in copies.items():
        file=stage/(slot+source[name].suffix)
        assert file.is_relative_to(stage) and '..' not in file.parts and not file.exists()
        file.parent.mkdir(exist_ok=True)
        shutil.copyfile(source[name],file)
        assert file.read_bytes()==source[name].read_bytes()
    if dest.exists():dest.rmdir()
    stage.rename(dest)
    f=Path(tmp)/answer.name
    f.write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    f.rename(answer)
    assert json.loads(answer.read_bytes())==report
print('EXPORTED',len(copies),len(held),len(report['trung_lap']))
'''

# Standalone compatibility for callers of the old script. The live workflow
# always supplies its validated name and never falls back to a default path.
_EXPORT = "report_name='answer.json'\n" + _EXPORT_BODY


def select(records, projects):
    latest, held = {}, []
    for name,(project,kind,stamp,state) in records.items():
        if project not in projects or kind not in ('ke_hoach','bao_cao','bien_ban','thiet_ke'):
            raise ValueError("Sai dự án hoặc loại")
        day = datetime.strptime(stamp,"%d/%m/%Y").date()
        if state=="hold":
            held.append(name)
            continue
        if state=="draft":
            continue
        if state!="approved":
            raise ValueError("Sai trạng thái")
        cutoff=projects[project]
        if cutoff and day>datetime.strptime(cutoff,"%Y-%m-%d").date():
            continue
        slot=project+"/"+kind
        if slot not in latest or day>latest[slot][0]:
            latest[slot]=(day,name)
    return {name:key for key,(_,name) in latest.items()},held

class Review:
    def __init__(self,delivery):
        self.d=delivery
        self.env=delivery.env
        self.active=self.done=False
        self.records={}
        self.current=[]
        self.summary=''
        self.tool=special._tool('read_records','Đọc toàn bộ nhóm hiện tại. Gửi rows_json là mảng JSON gồm các dòng [số thứ tự, mã DA-..., mã loại, ngày dd/mm/yyyy, trạng thái]. Trạng thái hold nếu niêm phong hiệu lực, draft nếu dự thảo, approved nếu được duyệt. Công cụ tự chọn theo ngày, kiểm tra mốc chốt và xuất bản sao khi hết nhóm.',
                                {'rows_json':{'type':'string'}},['rows_json'])

    async def prepare(self):
        self.report_name=folder_check.report_name(self.env.task)
        if not self.report_name:return []
        try:
            data=json.loads(await self.env._exec(actions.program(_INVENTORY),seconds=68))
            self.projects=data['projects']
            self.files=data['files']
            if not self.files or not all(re.fullmatch('DA-[0-9]+',k) for k in self.projects):
                return []
            self.queue=sorted(range(len(self.files)),key=lambda i:'image' not in self.files[i])
            evidence=await self.next_group()
            self.active=True
            self.env.tools.append(self.tool)
            return [{'type':'text','text':data['rules']+'\nDự án và ngày chốt '+str(self.projects)},*evidence]
        except (ValueError,RuntimeError,KeyError,TimeoutError,TypeError,OSError):
            return []

    async def next_group(self):
        n=4 if 'image' in self.files[self.queue[0]] else 6
        self.current,self.queue=self.queue[:n],self.queue[n:]
        evidence=[]
        for i in self.current:
            doc=self.files[i]
            evidence.append({'type':'text','text':f"Tài liệu số {i}\n"+doc.get('text','')})
            if 'image' in doc:
                if not re.fullmatch('/tmp/bd-docs-[a-z0-9_]+/review[0-9]+.png',doc['image']):
                    raise ValueError('Unexpected temporary filename')
                view=await self.env.view_image(doc['image'])
                if not isinstance(view,list):
                    raise ValueError("Không hiển thị được bản scan")
                evidence.extend(view)
        return evidence

    async def call(self,args):
        if self.done or not self.active:
            return "Không có tài liệu cần đọc."
        try:
            rows=json.loads(args['rows_json'])
            if not isinstance(rows,list) or len(rows)!=len(self.current) or any(
                    not isinstance(row,list) or len(row)!=5 or type(row[0]) is not int or
                    not all(isinstance(v,str) for v in row[1:]) for row in rows
                    ) or sorted(row[0] for row in rows)!=sorted(self.current):
                raise ValueError("Cần đúng số thứ tự "+str(self.current))
            updates={self.files[i]['name']:row for i,*row in rows}
            copies,held=select({**self.records,**updates},self.projects)
        except (ValueError,TypeError,KeyError,IndexError):
            return "Đọc lại đúng nhóm "+str(self.current)+". Cần mảng các dòng [số thứ tự, mã dự án, mã loại, dd/mm/yyyy, approved|draft|hold]."
        self.records.update(updates)
        try:
            if self.queue:
                return await self.next_group()
            assert len(self.records)==len(self.files)
            if self.report_name!=folder_check.report_name(self.env.task):raise ValueError('Changed targets')
            code=f'report_name={self.report_name!r}\nnames={list(self.records)!r}\nrecords={self.records!r}\ncopies={copies!r}\nheld={held!r}\n'+_EXPORT_BODY
            result=await self.env._exec(actions.program(code,isolated=True),seconds=26)
            if not re.fullmatch(r'EXPORTED \d+ \d+ \d+',result):
                raise ValueError("Không xuất được")
            self.d.needs_probe=True
            self.env.acted=True
            if await self.d.probe()!='valid_structure':
                raise ValueError("Không xác nhận được")
            self.summary=result
            self.done=True
            return result+" (số tệp chép, số tệp giữ tại nguồn, số nhóm trùng). Đã kiểm tra. Gọi finish."
        except (ValueError,RuntimeError,OSError,TimeoutError):
            self.active=False
            return "Chưa thể xác nhận bộ tệp. Kiểm tra bằng Python. Kết quả đọc "+json.dumps(self.records,ensure_ascii=False)
