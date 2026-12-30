"""Rebuild outputs from the allowed in-task evidence and verify before completion."""
import json,re,shlex
from datetime import datetime,timezone,timedelta
from collections import Counter,defaultdict
from .reviewed import require,encode
from . import table_output

def select(d):
    t=d.env.task
    keys=set(d.env.report_keys)
    if d.gui or d.env.web_helper:return
    if keys=={'ban_hong','tu_choi'} and '/app/backup/' in t and '/app/output/khoi_phuc/' in t and '.wh.' in t:return restore
    if keys=={'ngay_bao_cao','tong_loi','theo_dich_vu','su_co','khoang_thieu'} and '/app/logs/' in t and re.search(r'UTC\+0?7(?::?00)?\b',t):return timeline
    if d.table and '/app/files/hoa_don/' in t:
        spec=table_output._layout(t)
        if (spec and spec.sheet and spec.header==['Cửa hàng','Tổng tiền'] and spec.count and spec.unique_first
             and spec.path.endswith('.xlsx') and 'tổng tiền thanh toán' in t):return stores
    if '/app/files/phieu_thu/' in t and 'phieu_thu.csv' in t:return receipts

# All programs below run in the task, without access to host paths or grader data.
_DOCS=r'''
from pathlib import Path
import subprocess,base64,json,hashlib,tempfile
root=Path('/app/files')
assert root.resolve()==root
items=[]
def emit(name,p):
    blob=p.read_bytes()
    if not blob.startswith(b'\x89PNG'):
        blob=subprocess.run(['convert','-','png:-'],input=blob,capture_output=True,check=True,timeout=7).stdout
    assert 0<len(blob)<4800000
    items.append([name,base64.b64encode(blob).decode()])
def readpdf(f):
    if mode=='backup':
        data=subprocess.check_output(['pdftotext','-layout',str(f),'-'],timeout=6).decode()
        if data.strip():
            items.append([f.name,None,data]);return
    with tempfile.TemporaryDirectory() as dest:
        width='940' if f.name.startswith('phieu_') else '1500'
        subprocess.run(['pdftoppm','-png','-scale-to',width,str(f),dest+'/p'],check=True,timeout=12)
        images=sorted(Path(dest).glob('p-*.png'))
        assert images and len(images)<=20
        for path in images:
            key=hashlib.sha256(path.read_bytes()).digest()
            label=f.name+' '+path.stem
            if key in seen:
                items.append([label,None,'Trang trùng nguyên vẹn với '+seen[key]])
            else:
                seen[key]=label
                emit(label,path)
seen={}
for f in sorted(root.iterdir()):
    assert f.is_file() and not f.is_symlink()
    if f.suffix.lower()=='.pdf':readpdf(f)
    elif f.suffix.lower() in ('.png','.jpg','.jpeg'):
        emit(f.name,f)
    elif f.suffix=='.txt':items.append([f.name,None,f.read_text(encoding='utf-8-sig')])
    else:raise ValueError('unknown source')
print(json.dumps(items,ensure_ascii=False))
'''
async def docs(s,mode):
    parts=await s.script("mode="+repr(mode)+"\n"+_DOCS,seconds=85,packages=True)
    require(parts,'Thiếu tài liệu')
    return [(name,dict(type='image_url',image_url=dict(url='data:image/png;base64,'+im)) if im else rest[0]) for name,im,*rest in parts]

_BACKUP=r'''
from pathlib import Path,PurePosixPath
from datetime import datetime
import csv,json,hashlib,tarfile,re,tempfile,os,shutil
src=Path('/app/backup')
assert src.resolve()==src and not (src/'muc_luc.csv').is_symlink()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else hashlib.sha256(f.read()).hexdigest()
with (src/'muc_luc.csv').open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f,delimiter=';'))
assert 0<len(rows)<=500 and len({r['ma_goi'] for r in rows})==len(rows)==len({r['tep'] for r in rows})
day=lambda r:datetime.strptime(r['ngay_tao'],'%d/%m/%Y').date().isoformat()
nodes={};bad=[];hold=set(hold)
assert hold<={r['tep'] for r in rows}
for r in sorted(rows,key=day):
    if day(r)>cutoff:continue
    name=r['tep']
    assert re.fullmatch(r'[\w.-]+\.tar\.gz',name) and not (src/name).is_symlink()
    if r['loai']=='TOAN_PHAN':seq=[]
    else:
        assert r['loai']=='GIA_TANG'
        if r['goi_cha'] not in nodes:continue
        seq=nodes[r['goi_cha']]
    if sha(src/name)!=r['sha256'].lower():
        bad.append(name);continue
    if name not in hold:nodes[r['ma_goi']]=seq+[r]
rank=lambda c:(day(c[0]),day(c[-1]))
chain=max(nodes.values(),key=rank)
assert sum(rank(c)==rank(chain) for c in nodes.values())==1
files={}
total=0
for r in chain:
    with tarfile.open(src/r['tep'],'r:gz') as a:
        for member in a:
            p=PurePosixPath(member.name)
            assert not p.is_absolute() and '..' not in p.parts and '\\' not in member.name
            if member.isdir() or not p.parts or p.parts[0] not in allowed:continue
            assert member.isfile() and len(p.parts)>1 and 0<=member.size<=16777216
            if p.name.startswith('.wh.'):
                target=p.with_name(p.name[4:])
                files={k:v for k,v in files.items() if k!=target and target not in k.parents}
            elif p.suffix.lower() not in ('.tmp','.bak'):
                total+=member.size;assert total<=67108864
                blob=a.extractfile(member).read()
                assert len(blob)==member.size
                files[p]=blob
manifest={p.as_posix():hashlib.sha256(v).hexdigest() for p,v in files.items()}
dest=Path('/app/output/khoi_phuc')
assert dest.parent.resolve()==dest.parent and not dest.is_symlink()
def digest(folder):
    paths=list(folder.rglob('*'))
    assert all(not f.is_symlink() for f in paths)
    return {f.relative_to(folder).as_posix():sha(f) for f in paths if f.is_file()}
if write:
    dest.parent.mkdir(exist_ok=True)
    assert not dest.exists() or (dest.is_dir() and not any(dest.iterdir()))
    stage=Path(tempfile.mkdtemp(dir=dest.parent))
    try:
        for rel,v in files.items():
            p=stage/rel
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:f.write(v)
        assert digest(stage)==manifest
        os.replace(stage,dest)
    finally:
        if stage.exists():shutil.rmtree(stage)
    assert digest(dest)==manifest
print(json.dumps(dict(bad=sorted(bad),chain=[r['tep'] for r in chain],files=manifest)))
'''
async def restore(s,opening):
    pages=await docs(s,'backup')
    request=next((v for n,v in pages if n=='yeu_cau.txt'),None)
    require(isinstance(request,str),'Thiếu yêu cầu')
    cutoff=datetime.strptime(re.search(r'\d{4}-\d\d-\d\d',request)[0],'%Y-%m-%d').date().isoformat()
    dirs=[x.strip() for x in request.strip().split(':')[-1].split(',')]
    require(dirs and all(re.fullmatch(r'[\w-]+',v) for v in dirs) and len(set(dirs))==len(dirs),'Tên thư mục')
    filtered=[(n,v) for n,v in pages if not (isinstance(v,str) and v.startswith('Trang trùng nguyên vẹn với '))]
    img_pages=[p for p in filtered if isinstance(p[1],dict)]
    txt_pages=[p for p in filtered if isinstance(p[1],str)]
    require(len(img_pages)<=100 and len(txt_pages)<=120 and sum(len(v) for _,v in txt_pages)<=80000,'Cần kiểm thêm phụ lục')
    def validate(d):
        require(set(d)=={'rights','suspended'} and set(d['rights'])==set(dirs) and all(type(b)==bool for b in d['rights'].values()),'Thiếu quyền')
        require(isinstance(d['suspended'],list) and all(isinstance(v,str) for v in d['suspended']),'Thiếu lệnh đình chỉ')
        return dict(rights=d['rights'],suspended=sorted(d['suspended']))
    if len(img_pages)<=16:
        evidence=[x for n,v in filtered for x in (n,v)]
        facts=await s.pair('backup_rights','Chỉ xác định quyền của người trong phiếu tại ngày khôi phục sau mọi điều chỉnh, và gói bị đình chỉ. Trả {"rights":{"từng thư mục được yêu cầu":true hoặc false},"suspended":["tên tệp .tar.gz bị đình chỉ"]}. Không có đình chỉ ghi [].',evidence,validate)
    else:
        doc_counts=Counter(p[0].split(' ',1)[0] for p in img_pages)
        def _is_core(p):
            doc=p[0].split(' ',1)[0]
            return bool(re.search(r'(?i)quy_che|quyen|dieu_chinh|chinh_sach|phan_quyen',doc)) or doc.lower().endswith(('.png','.jpg','.jpeg')) or doc_counts[doc]<=2
        core_imgs=[p for p in img_pages if _is_core(p)]
        log_imgs=[p for p in img_pages if not _is_core(p)]
        extra_core=core_imgs[16:]
        core_imgs=core_imgs[:16]
        core_ev=[x for n,v in [*txt_pages,*core_imgs] for x in (n,v)]
        facts=await s.pair('backup_rights','Chỉ xác định quyền của người trong phiếu tại ngày khôi phục sau mọi điều chỉnh, và gói bị đình chỉ trong các tài liệu này. Trả {"rights":{"từng thư mục được yêu cầu":true hoặc false},"suspended":["tên tệp .tar.gz bị đình chỉ"]}. Không có đình chỉ ghi [].',core_ev,validate)
        rights=dict(facts['rights'])
        susp=set(facts['suspended'])
        def val_extra(d):
            require(set(d)=={'rights_updates','suspended'} and isinstance(d['rights_updates'],dict)
                    and set(d['rights_updates'])<=set(dirs)
                    and all(type(b)==bool for b in d['rights_updates'].values()),'Thiếu điều chỉnh quyền')
            require(isinstance(d['suspended'],list) and all(isinstance(v,str) for v in d['suspended']),'Thiếu lệnh đình chỉ')
            return dict(rights_updates=d['rights_updates'],suspended=sorted(set(d['suspended'])))
        for idx_e in range(0,len(extra_core),16):
            chunk=extra_core[idx_e:idx_e+16]
            chunk_ev=[x for n,v in [*txt_pages[:1],*chunk] for x in (n,v)]
            part_r=await s.pair(f'backup_rights_extra_{idx_e//16+1}',
                'Quyền hiện tại đã đọc: '+encode(rights)+'. Chỉ liệt kê trong rights_updates các thư mục có điều chỉnh cấp/thu hồi quyền rõ ràng trong các trang bổ sung này (không có ghi {}), và tên tệp .tar.gz bị đình chỉ trong suspended (không có ghi []). Trả {"rights_updates":{},"suspended":[]}.',
                chunk_ev,val_extra)
            rights.update(part_r['rights_updates'])
            susp.update(part_r['suspended'])
        def val_susp(d):
            require(set(d)=={'suspended'} and isinstance(d['suspended'],list) and all(isinstance(v,str) for v in d['suspended']),'Thiếu lệnh đình chỉ')
            return dict(suspended=sorted(set(d['suspended'])))
        for idx_c in range(0,len(log_imgs),16):
            chunk=log_imgs[idx_c:idx_c+16]
            chunk_ev=[x for n,v in [*txt_pages[:1],*chunk] for x in (n,v)]
            part_s=await s.pair(f'backup_suspended_{idx_c//16+1}','Chỉ đọc các trang nhật ký ảnh này và liệt kê mọi tên tệp .tar.gz bị đình chỉ (nếu không có ghi []). Trả {"suspended":["goi_...tar.gz"]}.',chunk_ev,val_susp)
            susp.update(part_s['suspended'])
        facts=dict(rights=rights,suspended=sorted(susp))
    allow=sorted(k for k,b in facts['rights'].items() if b)
    prefix=f"cutoff={cutoff!r}\nallowed={allow!r}\nhold={facts['suspended']!r}\n"
    plan=await s.script(prefix+'write=False\n'+_BACKUP)
    s.watch('backup_plan '+encode(plan['chain']))
    require(plan==await s.script(prefix+'write=True\n'+_BACKUP),'Nguồn thay đổi trong lúc khôi phục')
    s.watch('verified_files '+str(len(plan['files'])))
    await s.save(dict(ban_hong=plan['bad'],tu_choi=[dict(thu_muc=k,ly_do='NGOAI_QUYEN') for k in sorted(set(dirs)-set(allow))]))

_LOGS=r'''
from pathlib import Path
import gzip,json
src=Path('/app/logs')
assert src.resolve()==src
all_logs={}
size=0
for p in sorted(src.rglob('*')):
    assert not p.is_symlink()
    if not p.is_file():continue
    with (gzip.open(p,'rb') if p.suffix=='.gz' else p.open('rb')) as f:blob=f.read(1000001)
    size+=len(blob)
    assert size<=1000000
    all_logs[p.relative_to(src).as_posix()]=blob.decode('utf-8-sig')
assert all_logs
print(json.dumps(all_logs,ensure_ascii=False))
'''
ZONE=timezone(timedelta(hours=7))
def _tz_offset(tz):
    t=str(tz or '').strip().upper()
    if t in ('UTC','GMT','Z','UTC+0','UTC-0','GMT+0','GMT-0'):
        return '+0000'
    for pfx in ('UTC','GMT'):
        if t.startswith(pfx) and len(t)>len(pfx) and t[len(pfx)] in '+-':
            t=t[len(pfx):]
            break
    m=re.fullmatch(r'([+-])(\d{1,2})(?::?(\d{2}))?',t)
    if m:
        return f'{m[1]}{int(m[2]):02d}{int(m[3] or 0):02d}'
    return tz

def decode_line(l):
    if l.startswith('{'):
        d=json.loads(l)
        stamp,tz,level,name,code=d['timestamp'],d['tz'],d['severity'],d['service'],d.get('err_code')
    elif l.startswith('ts='):
        d=dict(v.split('=',1) for v in shlex.split(l))
        stamp,tz,level,name,code=d['ts'].replace('-','/'),d['tz'],d['level'],d['svc'],d.get('err')
    elif l.startswith('['):
        date,rest=l[1:].split('] ',1)
        stamp,tz=date.rsplit(' ',1)
        level,name,*msg=rest.split()
        code=msg[0].strip('()') if msg else None
    else:
        stamp,level,name,*msg=l.split()
        dt=datetime.fromisoformat(stamp.replace('Z','+00:00'))
        require(dt.tzinfo is not None,'Thiếu múi giờ')
        return dt.astimezone(ZONE),level,name,msg[0].strip('[]') if msg else None
    off=_tz_offset(tz)
    dt=datetime.strptime(stamp+' '+off,'%d/%m/%Y %H:%M:%S %z')
    return dt.astimezone(ZONE),level,name,code

def analyze(lines,day,policy):
    events=[];hours=defaultdict(set);counts=Counter()
    aliases=policy['aliases'];maintenance=policy['maintenance']
    changes=sorted(policy['switches'],key=lambda r:r[1])
    require(all(type(v)==int and 0<=v<=23 for hs in maintenance.values() for v in hs),'Giờ bảo trì')
    for l in lines:
        if not l.strip() or l[0].isspace():continue
        dt,level,raw,code=decode_line(l)
        if dt.date().isoformat()!=day:continue
        service=aliases.get(raw,raw)
        for node,threshold,target in changes:
            if node==raw and dt>=datetime.strptime(threshold,'%Y-%m-%d %H:%M:%S').replace(tzinfo=ZONE):service=target
        hours[service].add(dt.hour)
        if level!='ERROR' or '[PROBE]' in l or dt.hour in maintenance.get(service,[]):continue
        require(isinstance(code,str) and re.fullmatch(r'ERR-\d+',code),'Mã sự cố không xác định')
        events.append(dict(dich_vu=service,ma_loi=code,thoi_diem_vn=dt.strftime('%Y-%m-%d %H:%M:%S')))
        counts[service]+=1
    gaps=[]
    require(hours,'Không có nhật ký trong ngày')
    for name in sorted(hours):
        exempt=set(maintenance.get(name,[]))
        start=None
        for h in range(25):
            if h<24 and h not in hours[name] and h not in exempt:
                if start is None:start=h
            elif start is not None:
                if h-start>=2:gaps.append(dict(dich_vu=name,tu_gio_vn=f'{day} {start:02}:00',den_gio_vn=f'{day} {h-1:02}:00'))
                start=None
    return dict(ngay_bao_cao=day,tong_loi=len(events),theo_dich_vu=dict(counts),
                su_co=sorted(events,key=lambda x:(x['thoi_diem_vn'],x['dich_vu'],x['ma_loi'])),khoang_thieu=gaps)

async def timeline(s,opening):
    pages=await docs(s,'logs')
    logs=await s.script(_LOGS)
    lines=[l for data in logs.values() for l in data.splitlines()]
    names=sorted({decode_line(l)[2] for l in lines if l.strip() and not l[0].isspace()})
    m=re.search(r'(?:ngày báo cáo|tổng hợp(?:\s+dữ liệu)?\s+ngày|báo cáo(?:\s+sự cố)?\s+ngày|nhật ký\s+ngày)[^0-9\n]{0,30}(\d{4}-\d\d-\d\d)',s.env.task,re.I)
    day=m[1] if m else re.search(r'\d{4}-\d\d-\d\d',s.env.task)[0]
    primary=[];supp=[]
    for name,v in pages:
        if name.startswith('phieu_kiem_tra_luong_'):
            if isinstance(v,dict):supp.extend((name,v))
        else:primary.extend((name,v))
    def policy(x):
        require(set(x)=={'aliases','maintenance','switches'} and isinstance(x['aliases'],dict) and isinstance(x['maintenance'],dict),'Quy tắc')
        require(all(k!=v and isinstance(k,str) and k and isinstance(v,str) and v for k,v in x['aliases'].items()),'Tên dịch vụ')
        return dict(aliases=x['aliases'],maintenance={k:sorted(v) for k,v in x['maintenance'].items() if v},switches=sorted(x['switches']))
    rule='Trả JSON {"aliases":{"tên phụ":"tên chuẩn ban đầu"},"maintenance":{"tên chuẩn":[giờ nguyên]},"switches":[["tên phụ","YYYY-MM-DD HH:MM:SS","tên chuẩn mới"]]}. Đọc tất cả dòng hiệu lực, bỏ dòng bị gạch và khung bị hủy. Không liệt kê ánh xạ chính nó, giờ là UTC+7. Chỉ khi quy chế đếm ERROR trừ [PROBE] và bảo trì, khoảng thiếu từ hai giờ, JSON theo đề. Các tên trong nhật ký '+encode(names)
    rules=await s.pair('log_rules',rule,primary,policy)
    for i in range(0,len(supp),20):
        await s.verify('log_appendix',{'consistent':True},supp[i:i+20]+[encode(rules)],
            'Xét CHỈ các dòng được đánh dấu áp dụng (✓/☒); bỏ qua hoàn toàn dòng bị gạch [X]/✗. Dòng bị gạch [X] trên phiếu phụ lục chỉ có nghĩa phiếu phụ lục đó không áp dụng, KHÔNG hủy hay mâu thuẫn với bảng quy tắc chính đã chốt trong JSON. Chỉ báo conflict nếu có dòng được đánh dấu áp dụng (✓/☒) mà mâu thuẫn hoặc bổ sung ngoại lệ ngoài quy tắc đã ghi. Trang chú thích không phải điều chỉnh.')
    report=analyze(lines,day,rules)
    require(report==analyze(list(reversed(lines)),day,rules),'Thứ tự tệp làm thay đổi kết quả')
    s.watch('parsed '+str(len(logs))+' files '+str(len(lines))+' lines')
    await s.save(report)

def totals(rows,names,missing,count):
    require(isinstance(rows,dict) and set(rows)==set(names) and len(rows)==len(names),'Thiếu hóa đơn')
    groups={}
    for f in names:
        shop,amount=rows[f]
        require(type(shop)==str and shop.strip()==shop and shop and not shop.startswith(('=','@','+','-')),'Tên cửa hàng')
        require(type(amount)==int and 0<=amount<10**13 or amount is None and missing,'Tiền thanh toán')
        prev=groups.get(shop,0)
        groups[shop]=missing if prev==missing or amount is None else prev+amount
    require(len(groups)==count,'Nhầm tên cửa hàng')
    return [[k,groups[k]] for k in sorted(groups)]

async def stores(s,opening):
    spec=table_output._layout(s.env.task)
    names=await s.script("""from pathlib import Path
import json
d=Path('/app/files/hoa_don')
assert d.resolve()==d
print(json.dumps(sorted(p.name for p in d.iterdir() if p.is_file() and not p.is_symlink())))""")
    n=re.search(r'(\d+) ảnh hóa đơn',s.env.task)
    require(n and 0<len(names)==int(n[1])<=16 and all(re.fullmatch(r'[\w.-]+\.(?:png|jpg|jpeg)',x,re.I) for x in names),'Phạm vi ảnh')
    evidence=[]
    for name in names:
        image=await s.env.view_image('/app/files/hoa_don/'+name)
        require(isinstance(image,list) and any(x.get('type')=='image_url' for x in image),'Thiếu ảnh hóa đơn')
        evidence.extend([name,*[x for x in image if x['type']=='image_url']])
    def valid(x):
        totals(x,names,spec.unreadable,spec.count)
        return x
    rows=await s.pair('receipt_amounts','Đọc riêng từng ảnh. Trả object {"tên_tệp":["tên cửa hàng đầy đủ",số nguyên tiền cuối sau giảm]}. Chỉ dùng null khi số cuối bị làm mờ. Không dùng tiền khách đưa hoặc số trước giảm. Đủ các tệp '+encode(names),evidence,valid)
    data=[spec.header,*totals(rows,names,spec.unreadable,spec.count)]
    out=await table_output.call(dict(sheet_name=spec.sheet,rows_json=encode(data)),s.env)
    require(out.startswith('Đã lưu và mở lại'),'Không xác nhận bảng')
    s.watch('workbook_readback '+str(len(rows)))


def _receipt_header(task_text=''):
    default=['so_phieu','ngay','nguoi_nop','so_tien','ly_do']
    spec=table_output._layout(task_text or '')
    if spec and spec.header and len(spec.header)==5:
        return list(spec.header)
    return default


def _receipt_order(header):
    """Map semantic receipt fields to the dynamic header column order."""
    canonical=['so_phieu','ngay','nguoi_nop','so_tien','ly_do']
    pats=[
        ('so_phieu',r'so_?phieu|ma_?phieu|phieu|receipt|id'),
        ('ngay',r'ngay|date'),
        ('nguoi_nop',r'nguoi|nop|payer|ho_?ten|ten'),
        ('so_tien',r'so_?tien|tien|amount|total'),
        ('ly_do',r'ly_?do|noi_?dung|dien_?giai|reason|note'),
    ]
    used=set()
    order=[]
    for col in header:
        low=col.strip().lower()
        hit=None
        for key,pat in pats:
            if key not in used and re.search(pat,low):
                hit=key;break
        if hit is None:
            return canonical
        used.add(hit)
        order.append(hit)
    return order


def _receipt_int(value):
    if type(value) is int:return value
    if isinstance(value,str):
        s=value.strip()
        if re.fullmatch(r'(?:\d+|\d{1,3}(?:[.,\s]\d{3})+)',s):
            return int(re.sub(r'[.,\s]+','',s))
    return None

def receipt_rows(batches,task_text='',header=None):
    """Validate, resolve words-over-digits when stated, and deduplicate handwritten receipts."""
    prefer_words=bool(re.search(r'(?:ưu\s+tiên|lấy\s+theo|ghi\s+theo|căn\s+cứ)[^.\n]{0,40}(?:bằng\s+chữ|chữ\s+viết)|viết\s+bằng\s+chữ',task_text,re.I))
    cols=header if header else _receipt_header(task_text)
    order=_receipt_order(cols)
    by_id={}
    for batch in batches:
        require(isinstance(batch,dict),'Cần đối tượng theo tên tệp')
        for fname,rec in batch.items():
            if rec is None:continue
            require(isinstance(rec,dict),'Mỗi phiếu là đối tượng')
            sp=str(rec.get('so_phieu','')).strip()
            ngay=str(rec.get('ngay','')).strip()
            nguoi=str(rec.get('nguoi_nop','')).strip()
            ly_do=str(rec.get('ly_do','')).strip()
            require(re.fullmatch(r'\d{1,12}',sp),'Số phiếu không hợp lệ')
            datetime.strptime(ngay,'%d/%m/%Y')
            require(bool(nguoi) and bool(ly_do),'Thiếu người nộp hoặc lý do')
            amt_words=_receipt_int(rec.get('so_tien_chu'))
            amt_digits=_receipt_int(rec.get('so_tien_so'))
            amt=_receipt_int(rec.get('so_tien'))
            if amt_words is not None and amt_words>0 and amt_digits is not None and amt_digits>0 and amt_words!=amt_digits:
                amt=amt_words if prefer_words else amt
            elif amt_words is not None and amt_words>0 and amt is None:
                amt=amt_words
            elif amt_digits is not None and amt_digits>0 and amt is None:
                amt=amt_digits
            require(type(amt)==int and 0<amt<10**13,'Số tiền không hợp lệ')
            vals=dict(so_phieu=sp,ngay=ngay,nguoi_nop=nguoi,so_tien=str(amt),ly_do=ly_do)
            if sp in by_id:
                prev=by_id[sp]
                require(prev['ngay']==ngay and prev['so_tien']==str(amt),'Trùng số phiếu nhưng lệch ngày hoặc số tiền')
                if len(ly_do)>len(prev['ly_do']):by_id[sp]=vals
            else:
                by_id[sp]=vals
    require(len(by_id)>0,'Không có phiếu thu hợp lệ')
    return [[by_id[k][f] for f in order] for k in sorted(by_id,key=lambda x:(int(x),x))]


async def receipts(s,opening):
    spec=table_output._layout(s.env.task)
    out_path=spec.path if (spec and spec.path.lower().endswith('.csv')) else '/app/output/phieu_thu.csv'
    header=_receipt_header(s.env.task)
    names=await s.script("""from pathlib import Path
import json
d=Path('/app/files/phieu_thu')
assert d.resolve()==d
print(json.dumps(sorted(p.name for p in d.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.png','.jpg','.jpeg'))))""")
    require(0<len(names)<=24,'Phạm vi ảnh phiếu thu')
    batches=[]
    for idx in range(0,len(names),4):
        chunk=names[idx:idx+4]
        evidence=[]
        for name in chunk:
            image=await s.env.view_image('/app/files/phieu_thu/'+name)
            require(isinstance(image,list) and any(x.get('type')=='image_url' for x in image),'Thiếu ảnh phiếu thu')
            evidence.extend([name,*[x for x in image if x['type']=='image_url']])
        def valid(x,chunk=chunk):
            require(isinstance(x,dict) and set(x)==set(chunk),'Thiếu ảnh trong lô')
            receipt_rows([x],s.env.task,header=header)
            return x
        prompt=('Đọc kỹ từng ảnh phiếu thu viết tay trong lô. Trả JSON object {"tên_tệp":{"so_phieu":"chuỗi giữ nguyên số 0 đầu","ngay":"dd/mm/yyyy","nguoi_nop":"...","so_tien_so":số_nguyên_theo_chữ_số,"so_tien_chu":số_nguyên_theo_bằng_chữ,"so_tien":số_nguyên_chốt,"ly_do":"..."}}. '
                'Nếu ảnh là mặt sau/trống không phải phiếu thu thì đặt giá trị null. Đủ các tệp '+encode(chunk))
        batches.append(await s.pair(f'receipt_batch_{idx//4+1}',prompt,evidence,valid))
    rows=receipt_rows(batches,s.env.task,header=header)
    csv_code=("import csv,json\nfrom pathlib import Path\n"
              f"rows={rows!r}\nheader={header!r}\nout_path={out_path!r}\n"
              "out=Path(out_path)\nout.parent.mkdir(parents=True,exist_ok=True)\n"
              "with out.open('w',encoding='utf-8',newline='') as f:\n"
              "    w=csv.writer(f);w.writerow(header);w.writerows(rows)\n"
              "with out.open(encoding='utf-8',newline='') as f:\n"
              "    rb=list(csv.reader(f))\n"
              "assert rb==[header,*rows]\nprint(json.dumps({'written':len(rows)}))\n")
    res=await s.script(csv_code)
    require(res.get('written')==len(rows),'Không xác nhận tệp phieu_thu.csv')
    s.env.acted=True
    s.watch('csv_readback '+str(len(rows)))
