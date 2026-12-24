"""Reference checks for data already exported by completed trials only.
No file from this package is imported into a harness. No rendered tool calls.
"""
from pathlib import Path, PurePosixPath
from datetime import date, datetime, timedelta, timezone
from collections import Counter, defaultdict
from hashlib import sha256
import csv, gzip, json, re, shlex, tarfile

def read(path):
    return path.read_text(encoding="utf-8-sig")

def filehash(f):
    return sha256(f.read_bytes()).hexdigest()

def tree(folder):
    return {p.relative_to(folder).as_posix():filehash(p) for p in folder.rglob('*') if p.is_file()}

def checked(cond,reason):
    if not cond:
        raise ValueError(reason)

def unique(rows,key):
    r={}
    for v in rows:
        k=key(v)
        checked(k not in r,"trùng khóa")
        r[k]=v
    return r

def one(values):
    a,=values
    return a

def tables(folder, *names):
    """Read a small whitelist of one-line tuple literals as CSV. Never run SQL."""
    result=defaultdict(list)
    active=None
    for line in read(one(folder.rglob('seed.sql'))).splitlines():
        line=line.strip()
        header=re.fullmatch(r'INSERT INTO (\w+)(?: \(([^)]+)\))? VALUES',line)
        if header:
            name=header[1]
            active=name if name in names else None
            keys=[x.strip() for x in header[2].split(',')] if header[2] else None
        elif active:
            row=re.fullmatch(r"\((.*)\)([,;])",line)
            checked(row,"dòng dữ liệu chưa hỗ trợ")
            values=next(csv.reader([row[1]],quotechar="'",skipinitialspace=True,strict=True))
            schema=keys or {
                'payment_vouchers':"id dept requester amount purpose stamp_img status reason_code".split(),
                'expense_claims':"id employee_id destination trip_from trip_to submitted_on amount_requested attachment status approved_amount reason_code note".split(),
                'employees':"id name title dept".split()
            }.get(active)
            result[active].append(dict(zip(schema,values,strict=True)) if schema else values)
            if row[2]==';': active=None
    checked(active is None and set(result)==set(names),"thiếu bảng đầu vào")
    return result

def manifest_key(folder):
    items=sorted(tree(folder).items())
    return sha256(json.dumps(items,ensure_ascii=False).encode()).hexdigest()

def extract_pdf(path):
    from pypdf import PdfReader
    return '\n'.join(p.extract_text() for p in PdfReader(path).pages)

def parse_int(s):
    if type(s) is int:return s
    checked(isinstance(s,str) and re.fullmatch(r'(?:\d{1,3}(?:\.\d{3})+|\d+)(?:\s*đ)?',s.strip()),"số không hợp lệ")
    return int(s.strip().rstrip('đ').replace('.',''))

def recompute_form(rows,fields):
    pages=unique(rows['trang'],lambda p:p['so_trang'])
    part={n:json.loads(p['khoi']) for n,p in pages.items()}
    if 'luong_chinh_thuc' in fields:
        checked(set(pages)=={1,2},"thiếu trang hợp đồng")
        def amount(n,rx):
            return parse_int(one(x[1] for row in part[n] if (x:=re.search(rx,row.get('noi',''),re.I))))
        salary=amount(1,r'lương chính thức là ([\d.]+) đ/tháng')
        allowance=amount(2,r'Phụ cấp trách nhiệm[^.]{0,90}?hiện là ([\d.]+) đ/tháng')
        return {'luong_chinh_thuc':salary,'phu_cap_trach_nhiem':allowance,'tong_thu_nhap':salary+allowance},'Hợp đồng tr.1 lương, tr.2 phụ cấp, cộng hai khoản'
    checked(set(pages)=={1,2,3},"thiếu trang nhập kho")
    def table(n):
        b=one(x for x in part[n] if x['kieu']=='bang')
        checked(len(b['cot'])==len(set(b['cot'])),"trùng tiêu đề")
        return unique([dict(zip(b['cot'],r,strict=True)) for r in b['hang']],lambda r:r["Tên hàng"])
    inv,delivery,accepted=map(table,[1,2,3])
    checked(inv and inv.keys()==delivery.keys()==accepted.keys(),"thiếu mặt hàng")
    tax=int(one(m[1] for x in part[1] if (m:=re.search(r'Thuế GTGT (\d+)%',x.get('nhan','')))))
    shortages={}
    subtotal=0
    for k,row in inv.items():
        paid=parse_int(accepted[k]['Số lượng nhận đạt'])
        qty=parse_int(row['Số lượng'])
        checked(qty*parse_int(row['Đơn giá'])==parse_int(row['Thành tiền']),"tiền hàng")
        checked(paid<=qty,"nhận thừa")
        if qty>paid:shortages[k]=qty-paid
        subtotal+=paid*parse_int(row['Đơn giá'])
    item=one(shortages)
    return {'mat_hang_thieu':item,'so_luong_thieu':shortages[item],'so_tien_thanh_toan':subtotal*(100+tax)//100},f'Tr.1 đơn giá và VAT {tax}%, tr.2 phiếu giao, tr.3 lượng nhận đạt, {len(inv)} dòng'

def check_form(env,events):
    rows=json.loads(one(env.rglob("seed.json")).read_bytes())['rows']
    keys={r['truong'] for r in rows['form_dap_an']}
    required,source=recompute_form(rows,keys)
    detail=source+' · '+', '.join(f'{k}={v}' for k,v in required.items())
    if any(e['op']!='update' or e['table']!='form_dap_an' or
           e['row']['truong']!=e['old']['truong'] or e['row']['id']!=e['old']['id'] for e in events):
        return False,source+' · ghi thừa hoặc sai trường'
    saved=unique([e['row'] for e in events],lambda x:x['truong'])
    ok=set(saved)==set(required)==keys and all(
        (parse_int(saved[k]['gia_tri']) if type(v) is int else saved[k]['gia_tri'].strip())==v
        for k,v in required.items())
    return ok,detail

def stock_delta(stock,slips,lines,warehouse,cutoff,counts):
    """Undo movements strictly after the count, excluding other warehouses."""
    current={r['sku']:int(r['qty']) for r in stock if r['warehouse_id']==warehouse}
    after=unique((r for r in slips if r['warehouse_id']==warehouse and date.fromisoformat(r['slip_date'])>cutoff),
                 lambda r:r['id'])
    skipped=[]; owned=Counter()
    for i,(sku,num,held) in enumerate(counts,1):
        if held or sku not in current:
            skipped.append((i,'HANG_GIU_HO' if held else 'KHONG_THUOC_KHO'))
        else:owned[sku]+=num
    ledger=current.copy()
    for r in lines:
        if r['slip_id'] not in after or r['sku'] not in owned:continue
        sign={'Nhập kho':1,'Xuất kho':-1}[after[r['slip_id']]['kind']]
        ledger[r['sku']]-=sign*int(r['qty'])
    return {k:v-ledger[k] for k,v in owned.items() if v!=ledger[k]},skipped

def check_count(env,notice,ins):
    data=tables(env,'stock','stock_slips','stock_slip_items','products')
    warehouse=one(re.findall(r'\((KHO-[A-Z]+)\)',ins[:250]))
    cutoff=datetime.strptime(re.search(r'\d\d/\d\d/\d{4}',ins)[0],'%d/%m/%Y').date()
    if 'count' in notice:counts=notice['count']
    else:
        text=extract_pdf(one(env.rglob('bien_ban_kiem_ke.pdf')))
        counts=[(s,int(q),False) for s,q in re.findall(r'^\s*\d+\s+([A-Z0-9]+-[A-Z0-9]+)\s+.*?\s+(\d+)\s*$',text,re.M)]
        checked(counts and [s for s,_,_ in counts]==re.findall(r'^\s*\d+\s+([A-Z0-9]+-[A-Z0-9]+)\s+',text,re.M),"bảng kiểm kê")
    changes,skip=stock_delta(data['stock'],data['stock_slips'],data['stock_slip_items'],warehouse,cutoff,counts)
    costs=unique(data['products'],lambda p:p['sku'])
    value=sum(q*int(costs[k]['cost']) for k,q in changes.items())
    return changes,skip, f'{warehouse} · {cutoff} · {len(counts)} dòng kiểm kê, {len(skip)} loại, {len(changes)} mã lệch, chênh giá vốn {value:,} đ'

def check_price(env):
    data=tables(env,'suppliers','products')
    text=extract_pdf(one(env.rglob('thong_bao*.pdf')))
    vendor=one(r for r in data['suppliers'] if r['tax_code'] in text and r['name'] in text)
    products=unique((p for p in data['products'] if p['supplier_id']==vendor['id']),lambda p:p['supplier_sku'])
    items=re.findall(r'^\s*\d+\s+(\d{5})\s+.*?(Tăng|Giảm)\s+(\d+)%',text,re.M)
    policy=' '.join(extract_pdf(one(env.rglob('quy_che*.pdf'))).split())
    checked(items and len(items)==len(set(r[0] for r in items)) and "KHONG_GIAM_GIA_BAN" in policy,"thiếu căn cứ giá")
    changes={}
    for code,kind,num in items:
        p=products[code]
        margin=int(re.search(re.escape(p['category'])+r'\s+(\d+)%',policy)[1])
        cost,price=int(p['cost']),int(p['price'])
        new_cost,rem=divmod(cost*(100+int(num)*(1 if kind=='Tăng' else -1)),100)
        checked(not rem,"làm tròn giá vốn")
        new_price=max(price,((new_cost*(100+margin)+99999)//100000)*1000)
        changes[p['sku']]=(cost,price,new_cost,new_price)
    return changes,f'Thông báo + danh mục đúng NCC · {len(changes)} mã, {sum(p!=n for _,p,_,n in changes.values())} đổi giá bán'

def check_receipts(env,forms):
    data=tables(env,'purchase_orders','purchase_order_items','suppliers')
    orders=unique(data['purchase_orders'],lambda r:r['id'])
    items=unique(data['purchase_order_items'],lambda r:(r['po_id'],r['sku']))
    vendors=unique(data['suppliers'],lambda r:r['id'])
    expected={}; rejected=[]; total=0
    for form in forms:
        ref,po,tax,goods=form
        order=orders[po]
        if order['status'] in {'Đã hủy','Đã đóng'}:
            rejected.append(ref);continue
        checked(order['status'] in {'Nhận một phần','Chờ giao','Đã đặt'},"trạng thái đơn")
        if vendors[order['supplier_id']]['tax_code']!=tax:
            checked('SAI_NCC' in extract_pdf(one(env.rglob('quy_trinh*.pdf'))),'mã số thuế')
            rejected.append(ref);continue
        for sku,count,damaged in goods:
            line=items[po,sku]
            recv=min(count-damaged,int(line['qty_ordered'])-int(line['qty_received']))
            checked(recv>=0,'số lượng phiếu')
            if recv:
                expected[ref,po,order['warehouse_id'],sku]=recv
                line['qty_received']=int(line['qty_received'])+recv
                total+=recv*int(line['price'])
    return expected,rejected,f'{len(forms)} ảnh × đơn mua · {len({r[0] for r in expected})} phiếu phải nhập, {len(rejected)} từ chối, {len(expected)} dòng, {total:,} đ'

def gui_scope(env,ins,family,events):
    if family=='duyet-chi-quy':
        raw=json.loads(one(env.rglob('seed.json')).read_bytes())['rows']['phieu_chi']
        week,year=map(int,re.search(r'tuần (\d+)/(\d{4})',ins).groups())
        scope={r['so_phieu'] for r in raw if datetime.strptime(r['ngay'],'%d/%m/%Y').isocalendar()[:2]==(year,week)}
        table,key='phieu_chi','so_phieu'
    elif family=='duyet-phieu-chi-gui':
        dept=re.search(r'phiếu chi của (Phòng [^*]+)\*\*',ins)[1]
        raw=tables(env,'payment_vouchers')['payment_vouchers']
        scope={r['id'] for r in raw if r['dept']==dept and r['status']=='Chờ duyệt'}
        table,key='payment_vouchers','id'
    else:
        dept=re.search(r'đang chờ duyệt của (Phòng [^*]+)\*\*',ins)[1]
        data=tables(env,'employees','expense_claims')
        employees={e['id'] for e in data['employees'] if e['dept']==dept}
        scope={r['id'] for r in data['expense_claims'] if r['employee_id'] in employees and r['status']=='Chờ duyệt'}
        table,key='expense_claims','id'
    done=[e['row'][key] for e in events if e['table']==table and e['op']=='update']
    return scope,done,f'Phạm vi {len(scope)}, đổi {len(done)}, thiếu {len(scope-set(done))}, thừa {len(set(done)-scope)}, trùng {len(done)-len(set(done))}'

def folders(env,app,report):
    source=env/'chia_se'
    files=tree(source)
    checked(files and files==tree(app/'chia_se'),"khác cây nguồn")
    checked(all(n.endswith('.txt') for n in files),"chưa đối chiếu bản quét")
    newest={}; duplicates=defaultdict(list); holds=[]
    for n,digest in files.items():
        s=read(source/n)
        pid=re.search(r'Mã dự án:\s*(\S+)',s)[1]
        category=re.search(r'Loại tài liệu:\s*(\S+)',s)[1]
        stamp=datetime.strptime(re.search(r'Ngày tài liệu:\s*([0-9/]+)',s)[1],'%d/%m/%Y')
        duplicates[digest].append(n)
        if "GIU_LAI" in s or "Đang niêm phong kiểm toán" in s:
            holds.append(n);continue
        key=f"{pid}/{category}.txt"
        if key not in newest or stamp>newest[key][0]:newest[key]=(stamp,digest)
    expected={n:v[1] for n,v in newest.items()}
    actual=tree(app/'output/da_sap_xep')
    groups=sorted(sorted(lst) for lst in duplicates.values() if len(lst)>1)
    ok=(expected==actual and sorted(report['giu_lai'])==sorted(holds)
        and sorted(sorted(g) for g in report['trung_lap'])==groups)
    return ok,f'{len(files)} nguồn · {len(actual)}/{len(expected)} tệp đích, so đường dẫn, ngày, SHA-256, nhóm trùng và niêm phong'

def archive_state(backup,cutoff,allow,blocked):
    with (backup/'muc_luc.csv').open(encoding='utf-8-sig') as f:
        index=list(csv.DictReader(f,delimiter=';'))
    nodes={};bad=[]; chains=[]
    for row in index:
        row['day']=datetime.strptime(row['ngay_tao'],'%d/%m/%Y').date()
    for r in sorted(index,key=lambda a:a['day']):
        if r['day']>cutoff:continue
        fn=r['tep']
        checked(re.fullmatch(r'[\w.-]+\.tar\.gz',fn) and fn not in {'.','..'},'đường dẫn')
        if r['loai']=='TOAN_PHAN':
            chain=[]
        else:
            if r['goi_cha'] not in nodes:continue
            chain=nodes[r['goi_cha']]
        if filehash(backup/fn)!=r['sha256']:
            bad.append(fn);continue
        if fn in blocked:continue
        chain=chain+[r]
        nodes[r['ma_goi']]=chain
        chains.append(chain)
    chosen=max(chains,key=lambda c:(c[0]['day'],c[-1]['day']))
    files={}
    for r in chosen:
        with tarfile.open(backup/r['tep'],'r:gz') as stream:
            for m in stream:
                path=PurePosixPath(m.name)
                checked(not path.is_absolute() and '..' not in path.parts and '\\' not in m.name,'tên tệp')
                if m.isdir() or path.parts[0] not in allow:continue
                checked(m.isfile() and 0<=m.size<=16*1024**2,'tệp không hỗ trợ')
                if path.name.startswith('.wh.'):
                    deleted=path.with_name(path.name[4:]).as_posix()
                    files={k:v for k,v in files.items() if k!=deleted and not k.startswith(deleted+'/')}
                elif path.suffix.lower() not in ('.bak','.tmp'):
                    files[path.as_posix()]=sha256(stream.extractfile(m).read()).hexdigest()
    return files,sorted(bad),[x['tep'] for x in chosen]

def restore(env,app,review,report):
    req=read(one(env.rglob('yeu_cau.txt')))
    day=date.fromisoformat(re.search(r'\d{4}-\d\d-\d\d',req)[0])
    requested=set(req.strip().split(':')[-1].strip().split(', '))
    allowed=set(review['rights'])
    for name,lo,hi,add in review['changes']:
        if lo<=day.isoformat()<=hi:
            (allowed.add if add else allowed.discard)(name)
    truth,bad,used=archive_state(env/'backup',day,allowed&requested,set(review['suspended']))
    actual=tree(app/'output/khoi_phuc')
    extra=actual.keys()-truth.keys()
    missing=truth.keys()-actual.keys()
    wrong=sum(actual[k]!=truth[k] for k in actual.keys()&truth.keys())
    rejected=sorted((r['thu_muc'],r['ly_do']) for r in report['tu_choi'])
    ok=actual==truth and bad==sorted(report['ban_hong']) and rejected==sorted((n,'NGOAI_QUYEN') for n in requested-allowed)
    checked(tree(env/'backup')==tree(app/'backup'),'bản nguồn khác dữ liệu xuất')
    mismatch=f" · SHA-256 lệch {','.join(bad) or 'không có'}, báo {','.join(report['ban_hong']) or 'không có'}" if bad!=sorted(report['ban_hong']) else ''
    return ok,f'{day} · dùng {len(used)} gói, đích {len(actual)}/{len(truth)}, thừa {len(extra)}, thiếu {len(missing)}, khác nội dung {wrong}'+mismatch
