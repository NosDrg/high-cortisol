"""Mail linked workflows for the simulated shop. Forms are discovered from visible pages."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import calendar
import json
import re
from . import actions, special
from .report_shape import pending_department


@dataclass(frozen=True)
class WarrantyContract:
    workbook: str
    prefix: str
    outer: str
    status: str
    expiry: str
    closed: str
    cutoff: date


def _unique_object(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError('Duplicate example key')
    return obj


def warranty_contract(task):
    """Bind this accelerator only when its write scope and report are unambiguous."""
    flat=' '.join(task.replace('*','').replace(chr(96),'').casefold().split())
    if re.search(r'\b(?:cấm|không(?: được)?|đừng|chưa)\s+(?:gửi|trả lời)\b|chỉ (?:đọc|lập báo cáo)',flat):
        return None
    if not (re.search(r'(?:tất cả|toàn bộ|mọi)[^.]{0,100}bảo hành[^.]{0,40}đang mở',flat)
            and re.search(r'gửi (?:đúng )?(?:1|một) thư trả lời',flat)
            and all(x in flat for x in ('đóng yêu cầu','không đóng','tháng bảo hành theo lịch',
                'trạng thái bảo hành:', 'hạn bảo hành:', 'con_han','het_han','khong_du_dieu_kien'))):
        return None
    books=set(re.findall(r'(?<![\w./])/app/files/[\w-][\w.-]*\.xlsx(?![\w/])',task,re.I))
    examples=re.findall(r'```json\s*(.*?)```',task,re.S|re.I)
    cutoff=re.findall(r'(?:>=|≥)\s*(\d{2}/\d{2}/\d{4})',flat)
    if len(books)!=1 or len(examples)!=1 or len(set(cutoff))!=1:
        return None
    # Examples use JSON with optional null and boolean alternatives. Bind fields
    # by their value representation, independent of their names and order.
    sample=re.sub(r'("YYYY-MM-DD")\s*\|\s*null',r'\1',examples[0])
    sample=re.sub(r'\b(true|false)\s*\|\s*(?:true|false)\b',r'\1',sample)
    try:
        root=json.loads(sample,object_pairs_hook=_unique_object)
        (outer,by_id),=root.items()
        (placeholder,record),=by_id.items()
        key=re.fullmatch(r'([A-Z][A-Z0-9]*-)(?:\.{3}|…)',placeholder)
        if not key or not isinstance(record,dict) or len(record)!=3:return None
        if not all(re.fullmatch(r'\w+',name) for name in (outer,*record)):return None
        status,=[k for k,v in record.items() if v in ('...','…','CON_HAN','HET_HAN','KHONG_DU_DIEU_KIEN')]
        expiry,=[k for k,v in record.items() if v=='YYYY-MM-DD']
        closed,=[k for k,v in record.items() if type(v) is bool]
        return WarrantyContract(next(iter(books)),key[1],outer,status,expiry,closed,parse_day(cutoff[0]))
    except (AttributeError,ValueError,TypeError,RecursionError):
        return None


def kind_for(task):
    targets=actions.targets(task)
    outputs=[p for p in targets if re.fullmatch(r'/app/output/[\w-][\w.-]*\.json',p,re.I)]
    if not re.search(r'(?<![\w./])/app/\.session(?![\w/]|\.\w)',task) or 'gui.local' in task or len(outputs)!=1:
        return ''
    if len(targets)==1 and warranty_contract(task):
        return 'warranty'
    for kind, keys in [('tender',('/app/ho_so/', '"hop_le"', '"trung_lap"')),
                       ('match',('/app/files/don_mua/', '"phieu_chi"', '"hoa_don_lech"')),
                       ('orders',('bang_gia.xlsx','"gia_lech"','"khong_nhan"'))]:
        if all(k in task for k in keys):
            return kind
    return ''


def parse_day(value):
    for fmt in ('%Y-%m-%d','%d.%m.%Y','%d/%m/%Y'):
        try:
            return datetime.strptime(str(value)[:10],fmt).date()
        except ValueError:
            continue
    raise ValueError('Ngày không hợp lệ')


def inline_serial(mail):
    """Only a single explicit serial from the same message can replace a scan."""
    body=mail[-1] if isinstance(mail,(list,tuple)) and mail else mail
    if not isinstance(body,str):return None
    pattern=r'(?i)\b(?:số\s+)?serial(?:\s+(?:thiết bị|máy))?\s*(?:[:#=]\s*|\s+là\s+|\s+)([A-Z0-9][A-Z0-9_.-]{3,63})(?![\w-])'
    matches={s.rstrip('.') for s in re.findall(pattern,body)
             if any(c.isdigit() for c in s) or s.isupper()}
    matches={s for s in matches if len(s)>=4}
    if len(matches)>1:raise ValueError('Nhiều serial trong cùng thư, cần kiểm tra lại')
    return next(iter(matches),None)


def warranty(day, months, history, replace, merge, ignore_user):
    """Calendar months followed by eligible half-open repair intervals."""
    begin=parse_day(day)
    if replace:
        begin=max([begin]+[parse_day(r[3]) for r in history if r[1]=='DOI_MOI'])
    year,month=divmod(begin.month-1+int(months),12)
    year+=begin.year
    month+=1
    end=date(year,month,min(begin.day,calendar.monthrange(year,month)[1]))
    intervals=sorted((parse_day(row[2]),parse_day(row[3])) for row in history
                     if row[1]=='SUA_CHUA' and not (ignore_user and 'không gia hạn' in str(row[-1]).casefold()))
    last=None
    for start,stop in intervals:
        if stop<start:
            raise ValueError('Khoảng sửa sai')
        if merge and last:
            start=max(start,last)
        end+=timedelta(days=max((stop-start).days,0))
        last=max(last or stop,stop)
    return end


def match_order(po, invoice, stock, paid, cutoff, amount):
    entries=[r for r in paid if [r[k] for k in ('mst_ban','ky_hieu','so_hoa_don')]==
             [invoice[k] for k in ('MST','KHHDon','SHDon')] and r['trang_thai']=='DA_GHI_SO'
             and parse_day(r['ngay_hach_toan'])<=parse_day(cutoff)]
    unique={}
    for row in entries:
        code=row['ma_dong']
        if not code or (code in unique and unique[code]!=row):
            raise ValueError('Mã dòng sổ mâu thuẫn')
        unique[code]=row
    ledger=list(unique.values())
    balance=int(invoice['TgTTTBSo'])-sum({'CHI':1,'DAO':-1}[r['loai']]*int(r['so_tien']) for r in ledger)
    mst,sku,quantity,unit,total=po
    if balance<0 or type(amount)!=int or amount<0 or any(
            type(sign)!=int or sign not in (-1,1) or type(n)!=int or n<0 for sign,item,n in stock):
        raise ValueError('Kiểm tra lại sổ phân bổ và lượng kho')
    received=sum(sign*int(n) for sign,item,n in stock if item==sku)
    if not any(item==sku for _,item,_ in stock) and stock:
        raise ValueError('Mã hàng chưa khớp phiếu kho')
    if not isinstance(mst,str) or not mst.isdecimal() or not all(type(v)==int and v>0 for v in (quantity,unit,total)):
        raise ValueError('MST cần chuỗi đủ số 0, số lượng và tiền là số nguyên')
    if mst!=invoice['MST']:
        reason='SAI_MST'
    elif balance==0:
        reason='TRUNG_HOA_DON'
    elif received!=quantity or received!=int(invoice['SLuong']):
        reason='NHAP_THIEU'
    elif unit!=int(invoice['DGia']) or total!=int(invoice['TgTTTBSo']) or amount!=balance:
        reason='LECH_DON_GIA'
    else:
        reason=None
    return dict(status='Từ chối' if reason else 'Đã duyệt',reason_code=reason,con_lai=balance,
                but_toan=[r['ma_dong'] for r in ledger])


_COMMON=r'''
import re,json,sys,os,tempfile,subprocess,hashlib,csv,shutil
from pathlib import Path
sys.path.insert(0,'/tmp')
import bdweb as w

def one(values):
    v,=set(values)
    return v

def menu(*titles):
    p=w.read()
    return w.read(one(url for name,url in p.links if name.casefold() in titles))

def all_rows(page):
    if getattr(page,'next',None):return w.collect(page,require_complete=True)
    return w.collect(page)

def by_code(rows):
    result={}
    for key,record in rows:
        if key in result:raise ValueError('Duplicate record')
        result[key]=record
    return result

def messages():
    inbox=menu('thư','hộp thư','thư điện tử','email')
    records={}
    for cells,links in all_rows(inbox):
        for label,url in links:
            if re.fullmatch('M-[0-9]+',label) and cells[0]==label:
                addr=one(x for x in cells if re.fullmatch(r'[\w.+-]+@[\w.-]+',x))
                if label in records:raise ValueError('Duplicate mail ID')
                records[label]=dict(address=addr,subject=cells[2],url=url)
    if not records:raise ValueError('No inbox rows')
    return inbox,records

def sent(inbox,key,addr,title=None,body=None):
    rows=[cells for cells,_ in all_rows(inbox) if cells and key in cells and cells[0]!=key]
    if len(rows)>1 or (rows and addr.casefold() not in [s.strip().casefold() for s in rows[0]]):
        raise ValueError('Wrong recipient or duplicate reply')
    if rows and len(rows[0])>3:
        if not any(s.strip().casefold().startswith('re:') for s in rows[0]):
            raise ValueError('Wrong reply subject')
        if title and title.casefold() not in [s.strip().casefold() for s in rows[0]]:
            raise ValueError('Wrong reply subject')
        if body and len(rows[0])>4 and not any(line.strip().casefold() in ' '.join(rows[0]).casefold() for line in body.splitlines() if line.strip()):
            raise ValueError('Wrong reply body')
    return bool(rows)

def confirm(p,key):
    if 'Xác nhận thao tác' in p.text and key in p.text:
        idx,=[i for i,f in enumerate(p.forms) if f['method']=='POST']
        return w.submit(p,idx,{})
    return p

def reply(key,body,expected_address=None):
    inbox,records=messages()
    item=records[key]
    addr=item['address']
    expected_address=expected_address or globals().get('original_addresses',{}).get(key)
    if expected_address and addr.casefold()!=expected_address.casefold():raise ValueError('Recipient changed')
    if sent(inbox,key,addr):raise ValueError('Previous reply')
    title='Re: '+item['subject']
    for i,form in enumerate(inbox.forms):
        fields=[(name,kind) for name,kind in form['fields'] if kind not in ('hidden','submit','button')]
        if form['method']!='POST' or len(fields)!=4 or fields[-1][1]!='textarea':continue
        content={}
        for field,kind in fields:
            k=field.rstrip(']').split('[')[-1].lower()
            if k in ('to','den','nguoi_nhan','recipient'):v=addr
            elif k in ('tieu_de','subject'):v=title
            elif k in ('tra_loi','in_reply_to','reply_to'):v=key
            elif kind=='textarea':v=body
            else:raise ValueError('Unexpected mail control')
            content[field]=v
        if len(set(content.values()))!=4:raise ValueError('Ambiguous mail form')
        globals().setdefault('attempted',{})['reply']=(key,addr)
        try:confirm(w.submit(inbox,i,content),key)
        except (TimeoutError,OSError,RuntimeError):
            # The POST may have succeeded. Only reopen the outbox.
            pass
        refreshed=w.read(inbox.url)
        if sent(refreshed,key,addr,title,body):return
        raise ValueError('Mail not verified')
    raise ValueError('No reply form')

def tickets():
    page=menu('phiếu yêu cầu','yêu cầu hỗ trợ','hỗ trợ')
    return by_code((label,(cells,url)) for cells,links in all_rows(page) for label,url in links
            if re.fullmatch(re.escape(ticket_prefix)+r'\d+',label) and cells[0]==label and
            re.search('yêu cầu kiểm tra bảo hành', ' '.join(cells),re.I) and
            not re.search('không phải|không yêu cầu',' '.join(cells),re.I))

def state(p,key):
    from html.parser import HTMLParser
    class Form(HTMLParser):
        current=False
        status=''
        def handle_starttag(self,tag,attrs):
            d=dict(attrs)
            if tag=='select':
                self.current=d.get('name')=='TT['+key+']'
                if self.current:self.status=d.get('title','')
            if tag=='option' and self.current and 'selected' in d and not self.status:
                self.status=d.get('value','')
    parser=Form()
    parser.feed(p.html)
    if parser.status:return parser.status
    m=re.search(r'(?:Trạng thái|Tình trạng|\bTT)\s*:?\s*(Đã đóng|Đóng\b|DO\b|Mở|MP\b|Đã giao|Đang giao|Đã hủy|Mới|Chờ duyệt|Đã duyệt|Từ chối)',p.text)
    return m[1] if m else ''

def open_ticket(key,msg):
    cells,url=tickets()[key]
    p=w.read(url)
    if not re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',p.text) or state(p,key) not in ('Mở','MP'):
        raise ValueError('Wrong ticket or not open')
    if set(re.findall(r'\bM-\d+\b',p.text))!={msg}:raise ValueError('Ticket message changed')
    return p,url

def close_ticket(key,msg):
    p,url=open_ticket(key,msg)
    for i,f in enumerate(p.forms):
        if f['method']!='POST':continue
        field='TT['+key+']'
        if (field,'select') in f['fields'] and re.search(r"<option\s+value=['\"]DO['\"]",p.html):
            content={field:'DO'}
        elif f['action'].endswith('/close') and 'Đóng yêu cầu' in p.text:
            content={}
        else:continue
        attempted['close']=(key,msg)
        try:confirm(w.submit(p,i,content),key)
        except (TimeoutError,OSError,RuntimeError):pass
        after=w.read(url)
        if not re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',after.text) or state(after,key) not in ('Đã đóng','Đóng','DO'):
            updated=tickets().get(key,([],None))[0]
            if not any(x in ('Đã đóng','Đóng','DO') for x in updated):raise ValueError('Close not verified')
        return
    raise ValueError('No close control')

def vouchers(dept):
    return by_code((k,(cells,url)) for cells,links in all_rows(menu('phiếu chi')) for k,url in links
            if re.fullmatch(r'PC-\d+',k) and cells[0]==k and dept in cells and 'Chờ duyệt' in cells)

def decide(dept,key,reason):
    cells,url=vouchers(dept)[key]
    p=w.read(url)
    if (not re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',p.text)
            or dept not in p.text or state(p,key)!='Chờ duyệt'):
        raise ValueError('Changed voucher')
    for i,form in enumerate(p.forms):
        if form['method']!='POST':continue
        visible=[name for name,kind in form['fields'] if kind!='hidden']
        if reason and visible in (['ma_ly_do'],['reason_code'],['reason']):
            content={visible[0]:reason}
        elif not reason and not visible and form['action'].endswith(('/duyet','/approve')):
            content={}
        else:continue
        attempted['decision']=(dept,key,reason)
        try:confirm(w.submit(p,i,content),key)
        except (TimeoutError,OSError,RuntimeError):pass
        after=w.read(url)
        status='Từ chối' if reason else 'Đã duyệt'
        if (re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',after.text) and dept in after.text and
                state(after,key)==status and (not reason or re.search(r'\b'+re.escape(reason)+r'\b',after.text))):return
        rows=all_rows(menu('phiếu chi'))
        if any(c and c[0]==key and dept in c and status in c and (not reason or reason in c) for c,_ in rows):return
        raise ValueError('Decision not verified')
    raise ValueError('No voucher form')

attempted={}
def check_effect(stage,proof):
    if stage=='reply':
        msg,addr=proof
        inbox,original=messages()
        return original[msg]['address'].casefold()==addr.casefold() and sent(inbox,msg,addr)
    if stage=='close':
        key,msg=proof
        page=w.read(tickets()[key][1])
        return (set(re.findall(r'\bM-\d+\b',page.text))=={msg} and
                re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',page.text) and state(page,key) in ('DO','Đóng','Đã đóng'))
    if stage=='decision':
        dept,key,reason=proof
        rows=[c for c,_ in all_rows(menu('phiếu chi')) if c and c[0]==key and dept in c]
        return (len(rows)==1 and ('Từ chối' if reason else 'Đã duyệt') in rows[0]
                and (not reason or reason in rows[0]))
    return False
'''

_READ=r'''
root=Path(tempfile.mkdtemp(prefix='mail-evidence-'))
out=dict(notes=[],images=[],mail={},docs={},stock={},invoices={},requests={},vouchers={})
def evidence(p,label,group=''):
    ext=p.suffix.lower()
    if ext=='.pdf':
        raw=subprocess.check_output(['pdftotext','-layout',str(p),'-'],timeout=4).decode()
        if raw.strip():
            out['notes'].append([label,raw.strip()[:5000]])
            return
        prefix=root/('scan'+str(len(out['images'])))
        subprocess.run(['pdftoppm','-scale-to','1150','-png',str(p),str(prefix)],check=True,timeout=8)
        for pic in sorted(root.glob(prefix.name+'-*.png')):
            out['images'].append([group,label,str(pic)])
    elif ext in ('.png','.jpg','.jpeg'):
        out['images'].append([group,label,str(p)])
    elif ext in ('.txt','.csv'):
        out['notes'].append([label,p.read_text('utf-8-sig')[:5000]])
    elif ext=='.xlsx':
        if mode=='warranty' and (group or str(p)!=workbook or p.resolve()!=p):return
        import openpyxl
        book=openpyxl.load_workbook(p,data_only=True,read_only=True)
        for sheet in book:
            rows=[list(row) for row in sheet.values if any(x is not None for x in row)]
            if sheet.title in ('ChinhSach','LichSuSua'):out[sheet.title]=rows[1:]
            elif 'cũ' not in sheet.title:out['notes'].append([sheet.title,rows[:140]])
    elif ext=='.xml' and mode=='match':
        import xml.etree.ElementTree as ET
        xml=ET.fromstring(p.read_bytes())
        data={k:xml.findtext('.//'+k) for k in ('SoPO','SHDon','KHHDon','SLuong','DGia','TgTTTBSo')}
        data['MST']=xml.findtext('.//NBan/MST')
        if not all(data.values()) or data['SoPO'] in out['invoices']:raise ValueError('invoice key')
        data['message']=group
        out['invoices'][data['SoPO']]=data

def file_from_message(filename,data,key):
    suffix=Path(filename).suffix.lower()
    if suffix not in ('.pdf','.csv','.png','.jpg','.jpeg','.xml','.txt','.xlsx'):return
    with tempfile.NamedTemporaryFile(dir=root,suffix=suffix,delete=False) as temp:
        temp.write(data)
    evidence(Path(temp.name),key+' '+filename,key)

if mode in ('warranty','match','orders'):
    for p in sorted(Path('/app/files').glob('*')):
        if p.is_file() and not p.is_symlink():
            if mode=='match' and p.name=='hoa_don_da_tt.csv':
                with p.open(encoding='utf-8-sig') as f:out['paid']=list(csv.DictReader(f))
            else:evidence(p,p.name)
if mode=='tender':
    for p in sorted(Path('/app/ho_so').glob('*')):
        if p.is_file() and not p.is_symlink():
            out['docs'][p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
            evidence(p,p.name)
if mode=='match' and not spa:
    for key,(cells,url) in vouchers(dept).items():
        ref=one(re.findall(r'\bPO-\d+', ' '.join(cells)))
        amount=one(int(re.sub(r'\D','',s)) for s in cells if re.fullmatch(r'[\d., ]+\s*[đ₫]',s))
        out['vouchers'][key]=[ref,amount]
        po=Path('/app/files/don_mua')/(ref+'.pdf')
        if not po.is_file() or po.resolve()!=po:raise ValueError('PO')
        evidence(po,po.name)
    for cells,links in all_rows(menu('chứng từ kho','phiếu kho')):
        if not links:continue
        page=w.read(links[0][1])
        refs=set(re.findall(r'\bPO-\d+',page.text))
        if len(refs)!=1:continue
        sign=1 if 'Nhập kho' in cells else -1 if any('xuất' in c.lower() for c in cells) else None
        if not sign:raise ValueError('slip type')
        for row,_ in page.rows:
            if len(row)>=4 and row[-1].isdigit():
                out['stock'].setdefault(one(refs),[]).append([sign,row[0],int(row[-1])])
if mode=='warranty' and not spa:
    for key,(cells,url) in tickets().items():
        ticket=w.read(url)
        status=state(ticket,key)
        if status in ('Đã đóng','Đóng','DO'):continue
        if status not in ('Mở','MP'):raise ValueError('Unknown ticket state')
        order=one(re.findall(r'\bDH-\d+',ticket.text))
        msg=one(re.findall(r'\bM-\d+',ticket.text))
        detail=w.read(one(u for k,u in ticket.links if k==order))
        sku=one(c[0] for c,_ in detail.rows if len(c)>=4 and re.fullmatch(r'[A-Z0-9]+-[\w-]+',c[0]))
        m=re.search(r'Ngày giao(?: hàng)?\s*:?\s*(\d{2,4}[-./]\d{2}[-./]\d{2,4})',detail.text)
        status=state(detail,order)
        if not status:raise ValueError('Unknown delivery state')
        out['requests'][key]=[msg,status,m[1] if m else None,sku]
if not spa:
    inbox,items=messages()
    if mode=='orders':
        sale=menu('đơn hàng','đơn đặt hàng','chứng từ bán')
        out['notes'].append(['Biểu mẫu đơn và thư',[sale.forms,inbox.forms,[item for item in sale.links if 'đơn' in item[0].casefold()]]])
    for key,item in items.items():
        if mode=='warranty' and key not in {v[0] for v in out['requests'].values()}:continue
        detail=w.read(item['url'])
        out['mail'][key]=[item['subject'],detail.text[:2150]]
        out.setdefault('addresses',{})[key]=item['address']
        for lbl,url in set(detail.links):
            if re.search(r'\.(?:pdf|csv|png|jpg|jpeg|xml|txt|xlsx)$',lbl,re.I):
                if mode=='orders':out['attachments']=True
                file_from_message(lbl,w.download(url),key)
elif mode!='orders':
    with browser(read_only=True) as page:
        read_sources()
else:
    from bdbrowser import browser,table,text
    from urllib.parse import urlsplit
    with browser(read_only=True) as p:
        link=p.locator('nav a:visible').filter(has_text=re.compile('thư',re.I)).first
        link.wait_for()
        name=re.sub(r'^[^\w]*','',link.inner_text().strip())
        link.click()
        p.wait_for_timeout(650)
        buttons=p.locator('main a:visible,main button:visible').evaluate_all(
            'els=>els.map(x=>[x.innerText.trim(),x.href||""])')
        for key,url in buttons:
            if not re.fullmatch(r'M-\d+',key) or key in out['mail']:continue
            if url and urlsplit(url).netloc==urlsplit(p.url).netloc:p.goto(url,wait_until='domcontentloaded')
            else:p.locator('main').get_by_text(key,exact=True).first.click()
            p.wait_for_timeout(580)
            out['mail'][key]=[name,text(p)[:1900]]
            for label,href in p.locator('main a:visible').evaluate_all('els=>els.map(a=>[a.innerText.trim(),a.href])'):
                if re.search(r'\.(?:pdf|png|jpg|jpeg|csv|xml)$',label,re.I) and urlsplit(href).netloc==urlsplit(p.url).netloc:
                    response=p.request.get(href,max_redirects=0,timeout=4500)
                    if response.ok:file_from_message(label,response.body(),key)
            p.locator('nav a:visible').filter(has_text=re.compile('thư',re.I)).first.click()
            p.wait_for_timeout(390)
        if not out['mail']:out['notes'].append(['Hộp thư',text(p)[:4700]])
        if mode=='orders':
            from bdbrowser import state
            out['notes'].append(['Công cụ hộp thư',state(p)])
            sales=p.locator('nav a:visible').filter(has_text=re.compile('đơn (?:đặt )?hàng',re.I))
            if sales.count()==1:
                sales.click()
                p.wait_for_timeout(600)
                out['notes'].append(['Trang đơn hàng',state(p)])
                create=p.locator("button:visible,a:visible").filter(has_text=re.compile(r'^(?:\+\s*)?(?:tạo|thêm|lập)\s+(?:đơn|đơn hàng)(?: mới)?$',re.I))
                if create.count()==1 and not p.locator("input[name=customer_id]:visible").count():
                    create.click()
                    p.wait_for_timeout(500)
                    out['notes'].append(['Biểu mẫu tạo đơn',state(p)])
                    form=p.locator('dialog:visible input:visible,dialog:visible select:visible,dialog:visible textarea:visible,dialog:visible button:visible')
                    out['notes'].append(['Điều khiển dialog:visible',form.evaluate_all("es=>es.map(e=>[e.tagName,e.name,e.type,e.placeholder||e.innerText.slice(0,36)])")])
print(json.dumps(out,ensure_ascii=False,default=str))
'''

_SAVE=r'''
def tender(verify_only=False):
    root=Path('/app/ho_so')
    dest=Path('/app/output/ho_so_du_thau')
    if dest.resolve()!=dest:raise ValueError('Destination scope')
    if verify_only:
        if not dest.is_dir():raise ValueError('Missing dossier')
    else:
        if dest.exists() and any(dest.iterdir()):raise ValueError('Destination not empty')
        dest.mkdir(parents=True,exist_ok=True)
    for filename,(source,digest) in copies.items():
        p=root/source
        target=dest/filename
        if p.resolve()!=p or p.parent!=root or target.parent!=dest or target.is_symlink():raise ValueError('File scope')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Changed source')
        if not verify_only:shutil.copyfile(p,target)
        if target.read_bytes()!=p.read_bytes():raise ValueError('Copy mismatch')
    if set(copies)!={p.name for p in dest.iterdir()}:raise ValueError('Extra or missing files')
def effect(stage,fn,*params):
    global pending
    pending=None
    receipts=globals().get('attempted',{})
    receipts.clear()
    try:fn(*params)
    except Exception:
        if stage not in receipts:raise
        pending=stage
        if not check_effect(stage,receipts[stage]):raise
        pending=None

if mode=='tender':tender(bool(globals().get('resume_stage')))
for key,msg,body,action in batch:
    pending=None
    try:
        resume=globals().get('resume_stage')
        if resume:
            if not check_effect(resume,prior_proof):raise ValueError('Unverified action')
            if mode=='match' and resume=='reply' and not check_effect('decision',(dept,key,action)):
                raise ValueError('Decision changed')
            if resume=='close' and not check_effect('reply',(msg,prior_address)):
                raise ValueError('Reply changed')
            resume_stage=None
        if mode=='match' and not resume:effect('decision',decide,dept,key,action)
        if mode=='warranty' and resume!='close':open_ticket(key,msg)
        if body and resume not in ('reply','close'):effect('reply',reply,msg,body)
        if mode=='warranty' and action and resume!='close':effect('close',close_ticket,key,msg)
        if mode=='warranty' and not action:open_ticket(key,msg)
        print('VERIFIED '+key,flush=True)
    except Exception as e:
        print('STOP '+key+' '+(pending or 'unknown')+' '+type(e).__name__,flush=True)
        break
'''


def text(value):
    return dict(type='text',text=value)


# Keep page order and filenames when sharing source evidence with both readers.
# Never discard older appendices just because their message predates the task.
_SHEETS=r'''
import json,os,tempfile
from pathlib import Path
from PIL import Image,ImageChops,ImageDraw,ImageFont
from collections import defaultdict
import re
root=Path(tempfile.mkdtemp(prefix='mail-evidence-'))
groups=defaultdict(list)
for owner,label,path in rows:
    p=Path(path)
    assert p.resolve()==p and p.is_file()
    assert re.fullmatch(r'/(?:tmp/mail-evidence-[\w-]+|app/(?:files|ho_so))/[\w. -]+\.(?:png|jpeg|jpg)',path,re.I)
    groups[(owner,label)].append(p)
sheets=[]
panels=[]
height=0
def flush():
    if not panels:return
    out=Image.new('RGB',(max(x.width for x in panels),sum(x.height for x in panels)),(255,255,255))
    y=0
    for page in panels:
        out.paste(page,(0,y))
        y+=page.height
    dst=root/('page'+str(len(sheets))+'.png')
    out.save(dst)
    sheets.append(['','Trang đối chiếu '+str(len(sheets)+1),str(dst)])
    panels.clear()
for (_,label),paths in groups.items():
    for number,p in enumerate(sorted(paths,key=lambda p:[int(x) if x.isdigit() else x for x in re.split(r'(\d+)',p.name)]),1):
        with Image.open(p) as im:
            assert im.width*im.height<=18000000
            page=im.convert('RGB')
        bounds=ImageChops.difference(page,Image.new('RGB',page.size,'white')).convert('L').point(lambda v:255 if v>26 else 0).getbbox()
        if bounds:
            a,b,c,d=bounds
            page=page.crop((max(0,a-10),max(0,b-10),min(c+10,page.width),min(d+10,page.height)))
        page.thumbnail((1024,1220),Image.Resampling.LANCZOS)
        part=Image.new('RGB',(max(760,page.width),page.height+32),'white')
        title=label+'  ['+str(number)+'/'+str(len(paths))+']'
        ImageDraw.Draw(part).text((5,5),title[:94],font=ImageFont.load_default(size=17),fill='#113877')
        part.paste(page,(0,31))
        if sum(x.height for x in panels)+part.height>1510:flush()
        panels.append(part)
flush()
print(json.dumps(sheets))
'''

async def order_images(env,rows):
    if len(rows)<=6:return rows
    try:
        raw=await env._exec(actions.program('rows='+repr(rows)+'\n'+_SHEETS,isolated=True,site_packages=True),seconds=28)
        pages=json.loads(raw)
        if pages and len(pages)<len(rows):return pages
    except (KeyError,ValueError,TypeError,RuntimeError,OSError,TimeoutError):
        pass
    return rows


_WARRANTY_TILES=r'''
import json,re,tempfile
from pathlib import Path
from PIL import Image,ImageChops,ImageDraw,ImageFont
from collections import OrderedDict
root=Path(tempfile.mkdtemp(prefix='mail-evidence-'))
groups=OrderedDict()
order=[]
for owner,label,path in rows:
    if not owner:
        order.append(('raw',(owner,label,path)))
        continue
    key=(owner,label)
    if key not in groups:
        groups[key]=[]
        order.append(('grp',key))
    groups[key].append(path)
out=[]
idx=0
for kind,val in order:
    if kind=='raw':
        out.append(list(val))
        continue
    owner,label=val
    paths=groups[val]
    if len(paths)<=1:
        out.append([owner,label,paths[0]])
        continue
    panels=[]
    for number,path in enumerate(paths,1):
        p=Path(path)
        assert p.resolve()==p and p.is_file()
        assert re.fullmatch(r'/(?:tmp/mail-evidence-[\w-]+|app/(?:files|ho_so))/[\w. -]+\.(?:png|jpeg|jpg)',path,re.I)
        with Image.open(p) as im:
            assert im.width*im.height<=18000000
            page=im.convert('RGB')
        bounds=ImageChops.difference(page,Image.new('RGB',page.size,'white')).convert('L').point(lambda v:255 if v>26 else 0).getbbox()
        if bounds:
            a,b,c,d=bounds
            page=page.crop((max(0,a-10),max(0,b-10),min(c+10,page.width),min(d+10,page.height)))
        page.thumbnail((780,980),Image.Resampling.LANCZOS)
        part=Image.new('RGB',(max(460,page.width),page.height+28),'white')
        title=f'{label} [{number}/{len(paths)}]'
        ImageDraw.Draw(part).text((5,5),title[:76],font=ImageFont.load_default(size=15),fill='#113877')
        part.paste(page,(0,27))
        panels.append(part)
    rows_grid=[panels[k:k+2] for k in range(0,len(panels),2)]
    col_w=max(p.width for p in panels)
    grid_w=col_w*min(2,len(panels))+10
    grid_h=sum(max(p.height for p in r)+8 for r in rows_grid)
    sheet=Image.new('RGB',(grid_w,grid_h),(255,255,255))
    y=0
    for r in rows_grid:
        x=0
        for p in r:
            sheet.paste(p,(x,y))
            x+=col_w+10
        y+=max(p.height for p in r)+8
    dst=root/f'tile{idx}.png'
    idx+=1
    sheet.save(dst)
    out.append([owner,label,str(dst)])
print(json.dumps(out))
'''


async def warranty_images(env,rows):
    from collections import Counter
    counts=Counter((owner,label) for owner,label,_ in rows if owner)
    if not any(n>=2 for n in counts.values()):return rows
    try:
        raw=await env._exec(actions.program('rows='+repr(rows)+'\n'+_WARRANTY_TILES,isolated=True,site_packages=True),seconds=35)
        tiled=json.loads(raw)
        if isinstance(tiled,list) and tiled and len(tiled)<len(rows):return tiled
    except (KeyError,ValueError,TypeError,RuntimeError,OSError,TimeoutError):
        pass
    return rows

def bind_order(message,mail,notes,item,today):
    """Use only an unambiguous appendix belonging to this message and order."""
    text=str(mail)
    day=re.search(r'(?:Nhận lúc|Ngày nhận)\s*:?\s*(\d{4}-\d\d-\d\d|\d\d/\d\d/\d{4})',text,re.I)
    if day and parse_day(day[1])!=today:raise ValueError('Thư ngoài ngày xử lý')
    if re.search('chưa đặt hàng|chỉ hỏi giá|chỉ nhắc',text,re.I) and not re.search('báo tổng|tổng tiền|tổng cộng',text,re.I):
        raise ValueError(f'Thư chỉ hỏi giá hoặc nhắc, bỏ yêu cầu này ({message})')
    number=re.sub(r'(?i)\.pdf$','',item.get('pdf') or '')
    appendix=item.get('appendix')
    attachments=[name.split(' ',1)[1] for name,value in notes.items() if name.startswith(message+' ')
                  and name.lower().endswith('.csv') and isinstance(value,str)
                  and all(k in value for k in ('hieu_luc','sku','so_luong_chot','duyet'))]
    if len(attachments)>1 or (appendix and attachments and appendix not in attachments):
        raise ValueError('Phụ lục không khớp thư gốc')
    if attachments:appendix=attachments[0]
    if appendix and not number:raise ValueError('Chưa có mã đơn gốc để đối chiếu sổ giao hàng')
    if appendix and number.casefold() not in text.casefold():raise ValueError('Cần mã đơn đúng thư có phụ lục')
    return number,appendix


def _clip_reason(text,limit=900):
    s=str(text or '').strip()
    if len(s)<=limit:return s
    parts=[p.strip() for p in re.split(r'[\n;]+|(?<=[.!?])\s+',s) if p.strip()]
    err_re=re.compile(r'SAI|không khớp|chưa|thiếu|mâu thuẫn|đề xuất|✗|\bsai\b',re.I)
    flagged=[p for p in parts if err_re.search(p)]
    if flagged:
        joined=' | '.join(flagged)
        if len(joined)<=limit:
            rem=limit-len(joined)-5
            if rem>60:
                tail=s[-rem:].lstrip()
                if tail not in joined:return (joined+' ... '+tail)[:limit]
            return joined
        return joined[-limit:]
    return s[:limit//3]+' ... '+s[-(limit-limit//3-5):]

class Workflow:
    def __init__(self,delivery):
        self.d=delivery
        self.env=delivery.env
        self.kind=kind_for(self.env.task)
        self.contract=warranty_contract(self.env.task) if self.kind=='warranty' else None
        self.active=self.done=self.blocked=False
        self.dept=''
        self.verified=set()
        self.batch=[]
        self.serials={}
        self.invalid_plans=0
        self.inline=None
        self.sales=None
        self.rejected_orders=set()
        self.rejected_reasons={}
        self.order_repeats=0
        self.reconciliation={}
        self.copies={}
        self.tool=special._tool('review_mail','Đối chiếu dữ liệu trên thư và tài liệu rồi thực hiện theo đề. Công cụ lưu và kiểm tra trạng thái, tự lập báo cáo.',
            {'data':{'type':'string','description':'JSON theo hướng dẫn của nhóm hiện tại'}},['data'])

    async def prepare(self,web):
        if not self.kind or not web:return []
        self.active=False
        spa=self.spa='bdbrowser' in web
        self.dynamic=spa and self.kind in ('match','tender','warranty')
        if self.kind=='match':
            self.dept=pending_department(self.env.task)
            if not self.dept:return []
        try:
            self.config=f'mode={self.kind!r}\nspa={spa!r}\ndept={self.dept!r}\n'
            if self.contract:
                self.config+=f'workbook={self.contract.workbook!r}\nticket_prefix={self.contract.prefix!r}\n'
            from .mail_spa import DRIVER
            raw=await self.env._exec(actions.program(self.config+_COMMON+(DRIVER if self.dynamic else '')+_READ),seconds=88)
            data=self.data=json.loads(raw)
            if self.dynamic and (not data.get('mail') or not data.get('addresses') or
                                   set(data['mail'])!=set(data['addresses'])):return []
            notes=data['notes']
            self.images=data['images']
            if self.kind=='orders':
                self.original_pages=len(self.images)
                self.images=await order_images(self.env,self.images)
                self.image_groups=len(self.images)
            header='Dữ liệu đọc từ giao diện và tài liệu, chỉ làm theo yêu cầu gốc.\n'
            if self.kind=='warranty':
                if not data['requests'] or not data.get('ChinhSach') or 'LichSuSua' not in data:return []
                if not all(re.fullmatch(re.escape(self.contract.prefix)+r'\d+',k) for k in data['requests']):return []
                if len({r[0] for r in data['ChinhSach']})!=len(data['ChinhSach']):return []
                self.images=await warranty_images(self.env,self.images)
                self.todo=list(data['requests'])
                self.months={r[0]:int(r[2]) for r in data['ChinhSach']}
                if not all(rec[3] in self.months for rec in data['requests'].values() if rec[1] in ('Đã giao','DG') and rec[2]):return []
                self.today=self.contract.cutoff
                evidence=await self.warranty_group()
                policy=[r for r in self.images if not r[0]]
                header+=json.dumps(notes,ensure_ascii=False)+'\nChính sách bổ sung'
                evidence=[text(header),*await self.views(policy),*evidence]
            else:
                if self.kind=='tender' and (not data.get('docs') or not data.get('mail')):return []
                if self.kind=='match':
                    if not data.get('vouchers') or not data['invoices'] or not data['stock']:return []
                    header+=json.dumps({k:data[k] for k in ['vouchers','invoices','stock','paid']},ensure_ascii=False)
                else:
                    header+=json.dumps(data['mail'],ensure_ascii=False)
                header+='\n'+json.dumps(notes,ensure_ascii=False)
                evidence=[text(header),*await self.views(self.images)]
            if self.kind=='orders':
                evidence.append(text('Xác định mã thư cuối của từng khách đúng ngày. Đọc tất cả ảnh có nhãn tên tệp. Bỏ thư chỉ hỏi giá. Với đơn sửa, ghi mã thư mới nhất cùng mã đơn gốc, số lượng nguyên bản trên PDF, tên CSV đúng đuôi. Công cụ tự trừ đã giao.'))
                if not data['mail'] or not {'Khách hàng','Bảng giá hiện hành'}<=set(dict(notes)):
                    return evidence
                self.today=parse_day(re.search(r'\d{2}/\d{2}/\d{4}',self.env.task)[0])
                if not spa:
                    from .sales import inline_request
                    self.inline=inline_request(data,self.today)
                    if self.inline:
                        evidence.append(text('Bản nháp trích từ đơn trong thân thư, chưa ghi. Đối chiếu với thư và bảng giá. '+
                                             json.dumps(self.inline,ensure_ascii=False)))
            self.env.tools.append(self.tool)
            self.active=True
            return evidence
        except (KeyError,ValueError,TypeError,RuntimeError,TimeoutError,IndexError,AttributeError,OSError):
            return []

    async def views(self,records):
        result=[]
        for _,label,path in records:
            if not re.fullmatch(r'/(?:tmp/mail-evidence-[\w-]+|app/(?:files|ho_so))/[\w. -]+\.(?:png|jpeg|jpg)',path,re.I):
                raise ValueError('Ảnh ngoài phạm vi')
            image=await self.env.view_image(path)
            if not isinstance(image,list):raise ValueError('Thiếu ảnh')
            result.extend([text(label),*image])
        return result

    def _single_scan_per_claim(self):
        from collections import Counter
        counts=Counter(v[0] for v in getattr(self,'images',[]) if v and v[0])
        return not counts or max(counts.values())<=1

    def _batch_limit(self):
        total=len((getattr(self,'data',None) or {}).get('requests',{}))
        return 13 if self.kind=='warranty' and total>12 and self._single_scan_per_claim() else 8

    async def review_sources(self):
        """Reload only the evidence corresponding to the imminent write."""
        if self.kind!="warranty":return None
        current=self.batch[:self._batch_limit()]
        if not current:raise ValueError("Thiếu nhóm chờ")
        images=[v for v in self.images if not v[0]]
        out=[text("Tài liệu bổ sung "+json.dumps(self.data.get('notes',[]),ensure_ascii=False)[:5200]),
             *await self.views(images)]
        for key,msg,_,close in current:
            mail,status,day,sku=self.data['requests'][key]
            if msg!=mail:raise ValueError("Mã thư thay đổi")
            data=dict(ma=key,ma_thu=mail,noi_dung=self.data['mail'][mail],trang_thai=status,
                      ngay_giao=day,ma_hang=sku)
            scans=[]
            if status in ('Đã giao','DG') and day:
                scans=[v for v in self.images if v[0]==mail]
                serial=self.serials[key]
                literal=inline_serial(self.data['mail'][mail])
                if literal and literal!=serial:raise ValueError("Serial khác nội dung thư")
                if not scans and not literal:raise ValueError("Thiếu serial trong thư và thiếu ảnh nguồn")
                data.update(so_thang=self.months[sku],serial_can_so_lai=serial,
                            lich_su=[r for r in self.data['LichSuSua'] if r[0]==serial])
            out.extend([text(json.dumps(data,ensure_ascii=False)),*await self.views(scans)])
        return out

    async def warranty_group(self):
        step=8 if self._single_scan_per_claim() else 4
        self.current=self.todo[:step]
        out=[]
        for key in self.current:
            mail,status,day,sku=self.data['requests'][key]
            msg=self.data['mail'][mail]
            out.append(text(f'{key} {sku} {status} giao {day}, thư {mail} '+str(msg)))
            if status in ('Đã giao','DG') and day:
                out.extend(await self.views([v for v in self.images if v[0]==mail]))
        return out

    async def turn(self,index,remaining):
        if not self.active:return None
        if self.done or self.blocked:
            return [t for t in self.env.tools if t['function']['name']=='finish'],(
                'Đã xác nhận và ghi báo cáo. Kết thúc.' if self.done else 'Chưa xác minh được một thao tác. Dừng, không gửi lại.')
        if self.kind=='orders' and self.sales is not None:
            return [self.tool],('Đã lập phương án, chưa tạo đơn hay thư. So đúng từng khách và thư cuối. '
                    'Gửi data là {"confirm":true} để thực hiện và đọc lại. Nếu cần sửa, gửi lại toàn bộ phương án trước khi ghi.')
        if self.kind=='orders':
            if self.inline and not self.rejected_orders:
                return [self.tool],('Đối chiếu từng dòng trên thư với bản nháp. Nếu khớp, gọi review_mail với data là '
                                    '{"request_review":true} để tính giá và kiểm duyệt độc lập. Không tạo riêng phần đầu đơn.')
            hint=('Gọi review_mail. data là một object JSON duy nhất {"request_review":true,"stop":["mã hàng ngừng bán theo thông báo"],"requests":{"KH-...":'
                  '{"mail":"M-... thư mới nhất của khách","create":true,"group":"Lẻ hoặc Đại lý hoặc Dự án",'
                  '"lines":{"SKU":số_lượng_gốc},"quoted":{"SKU":đơn_giá_khách_ghi},"pdf":"DDH-...","appendix":"PL-....csv"}}}. '
                  'Cho đủ khách có đơn hiệu lực hoặc cần báo tổng tiền (create=false nếu chỉ báo tổng). '
                  'Không thêm thư chỉ hỏi giá. Chọn nhóm theo thông báo mới nhất. Nếu có PDF, chỉ nhập số lượng gốc trên PDF. '
                  'Công cụ tự tính điều chỉnh CSV và trừ giao hàng. Bỏ pdf, appendix nếu không có, quoted={} nếu không có đơn giá. '
                  'Chỉ áp dụng dòng nhóm giá có dấu tích. Kiểm tra đúng khách và thông báo mới nhất. Không tự trừ lại giao hàng. '
                  'request_review=true chuyển thẳng phương án hợp lệ sang kiểm duyệt độc lập. Chỉ thực hiện sau khi khớp nguồn. '
                  'Nếu mâu thuẫn, đọc lại và sửa phương án, giữ nguyên số lượng gốc trước điều chỉnh. Không gửi confirm thay bản sửa.')
        elif self.batch:
            hint='Kiểm tra quyết định và dữ liệu đã đọc. Gửi data là {"confirm":true} để thực hiện đúng nhóm đã lập kế hoạch. Không gửi lại nhóm trước.'
        elif self.kind=='match':
            hint=('Đọc từng Đơn đặt mua hàng từ PDF. Gọi review_mail với data là object JSON ánh xạ mã PO sang '
                  '[MST chuỗi có số 0 đầu, SKU chuỗi, số lượng, đơn giá, tổng tiền]. Chỉ dùng dòng áp dụng. '
                  'Không dùng số trên hóa đơn XML thay giá trị Đơn mua. Công cụ tự đối chiếu, tính sổ, quyết định và lập thư theo quy chế.')
        elif self.kind=='warranty':
            hint=('Đọc serial ghi trong thân thư hoặc trên dòng dấu tích của tem thiết bị đúng nhóm '+str(self.current)+'. '
                  'Chỉ gửi các mã của nhóm hiện tại, không thêm mã của nhóm đã đọc. Gửi data là object JSON {"serials":{"mã yêu cầu hiển thị":"serial đọc từ tem",...},"replace":true,"merge":true,"ignore_user":true}. '
                  'Chỉ dùng serial null cho đơn chưa giao hoặc hủy. Các cờ lần lượt là chính sách đặt lại hạn khi đổi mới, hợp nhất thời gian sửa, '
                  'bỏ sửa chữa Không gia hạn. Áp dụng chính sách bổ sung, công cụ tự tính hạn và xử lý toàn bộ sau khi đọc đủ.')
        else:
            hint=('Đối chiếu văn bản, phụ lục, ngày mở thầu, điều kiện kỹ thuật và hạn. Gửi data là object JSON '
                  '{"original":"M-... mã thư mời gốc","valid":{"mã loại":["tên tệp gốc","tên tệp nộp bắt buộc"]},'
                  '"expired":["mã đã đạt kỹ thuật nhưng không đủ thời hạn"],"missing":["mọi mã cần báo thiếu hoặc hết hạn"],'
                  '"duplicates":[["tên tệp gốc 1","tên tệp gốc 2"]]}. Dùng [] nếu rỗng. Công cụ tự chép, trả lời, ghi báo cáo.')
        return [self.tool],hint

    def plan_match(self,rows):
        data=self.data
        if set(rows)!={v[0] for v in data['vouchers'].values()}:raise ValueError('Cần đủ các mã PO')
        cutoff=re.search(r'\d{4}-\d\d-\d\d',self.env.task)[0]
        self.reports={}
        self.bills={}
        plan=[]
        for key,(ref,amount) in data['vouchers'].items():
            invoice=data['invoices'][ref]
            if invoice.get('SoPO',ref)!=ref or (data.get('mail') is not None and invoice['message'] not in data['mail']):
                raise ValueError('Hóa đơn và thư gốc không khớp đơn mua')
            result=match_order(rows[ref],invoice,data['stock'].get(ref,[]),data['paid'],cutoff,amount)
            self.reports[key]=result
            self.bills[key]=invoice['SHDon']
            reason=result['reason_code']
            body=f'Kết quả đối chiếu: TU_CHOI\nMã lý do: {reason}\nSố phiếu chi: {key}' if reason else ''
            plan.append([key,invoice['message'],body,reason])
        self.batch=plan

    def plan_tender(self,row):
        d=self.data
        original=row['original']
        if original not in d['mail'] or not re.search('mời',d['mail'][original][0],re.I):
            raise ValueError('Kiểm tra thư mời gốc')
        valid=row['valid']
        expired=row['expired']
        missing=row['missing']
        groups=row['duplicates']
        if not isinstance(valid,dict) or not all(isinstance(v,list) for v in [expired,missing,groups]):
            raise ValueError('Sai cấu trúc')
        if len(expired)!=len(set(expired)) or len(missing)!=len(set(missing)):
            raise ValueError('Lặp mã loại')
        if set(missing)&set(valid) or not set(expired)<=set(missing) or not all(
                isinstance(key,str) and 2<=len(key)<=18 and all(ch.isupper() or ch.isdigit() or ch in '_-' for ch in key)
                for key in [*valid,*expired,*missing]):
            raise ValueError('Kiểm tra lại các mã loại đủ và thiếu')
        if not valid and not missing:raise ValueError('Chưa có dữ liệu')
        copies={}
        for key,(src,dest) in valid.items():
            if not re.fullmatch(r'[\w -][\w .()-]*\.pdf',dest,re.I) or dest.casefold() in {n.casefold() for n in copies} or src not in d['docs']:
                raise ValueError('Sai tên tệp')
            copies[dest]=(src,d['docs'][src])
        if len({digest for _,digest in copies.values()})!=len(copies):
            raise ValueError('Không chép trùng')
        by_digest={}
        for source,digest in d['docs'].items():by_digest.setdefault(digest,set()).add(source)
        duplicates={frozenset(names) for names in by_digest.values() if len(names)>1}
        for group in groups:
            if not isinstance(group,list) or len(set(group))!=len(group) or len(group)<2 or not set(group)<=set(d['docs']):
                raise ValueError('Sai nhóm trùng')
        if len(groups)!=len(duplicates) or {frozenset(group) for group in groups}!=duplicates:
            raise ValueError('Danh sách trùng phải khớp nội dung tệp nguồn')
        self.copies=copies
        self.reports={'hop_le':sorted(valid),'het_han':sorted(expired),'trung_lap':groups}
        body=f"Số tài liệu hợp lệ: {len(valid)}\nTài liệu hết hạn hoặc thiếu: "+(', '.join(missing) or 'Không')
        self.batch=[[original,original,body,None]]

    async def plan_warranty(self,row):
        from .generalist import next_group
        serials=next_group(row['serials'],self.current,self.serials)
        flags=tuple(row[k] for k in ('replace','merge','ignore_user'))
        if not all(type(k)==bool for k in flags):raise ValueError('Chính sách cần giá trị đúng/sai')
        if self.serials and self.flags!=flags:raise ValueError('Đối chiếu lại chính sách áp dụng chung')
        for key,value in serials.items():
            msg,status,day,sku=self.data['requests'][key]
            if status in ('Đã giao','DG') and day:
                literal=inline_serial(self.data['mail'][msg])
                if literal and literal!=value:raise ValueError('Serial không khớp thư '+msg)
            elif value is not None:raise ValueError('Chỉ lấy serial của đơn đã giao')
            if status in ('Đã giao','DG') and day and (not isinstance(value,str) or
                    not re.fullmatch(r'[A-Za-z0-9_.-]{4,64}',value)):
                raise ValueError('Chưa rõ serial')
        self.flags=flags
        self.serials.update(serials)
        self.todo=self.todo[len(self.current):]
        if self.todo:return await self.warranty_group()
        self.reports={}
        plan=[]
        for key,(msg,status,day,sku) in self.data['requests'].items():
            close=status in ('Đã giao','DG') and bool(day)
            if close:
                entries=[r for r in self.data['LichSuSua'] if r[0]==self.serials[key]]
                end=warranty(day,self.months[sku],entries,*flags)
                code='CON_HAN' if end>=self.today else 'HET_HAN'
                expires=end.isoformat()
            else:
                code='KHONG_DU_DIEU_KIEN'
                expires=None
            schema=self.contract
            self.reports[key]={schema.status:code,schema.expiry:expires,schema.closed:close}
            body=f"Trạng thái bảo hành: {code}\nHạn bảo hành: "+(expires or 'Không áp dụng')
            plan.append([key,msg,body,close])
        self.batch=plan
        return None

    def discard_unsent(self):
        """A verifier may reject a proposal. Never undo transport reservations."""
        book=getattr(self.d,'ledger',None)
        if (self.kind not in ('tender','match','warranty') or self.verified or not self.batch
                or self.done or self.blocked or (book and (book.sent or book.checked or book.interrupted))):
            return False
        self.batch=[]
        self.reports={}
        self.copies={}
        if self.kind=='warranty':
            self.todo=list(self.data['requests'])
            step=8 if self._single_scan_per_claim() else 4
            self.current=self.todo[:step]
            self.serials={}
        if book:book.plan({})
        return True

    def report(self):
        if self.kind=='tender':return self.reports
        ordered={k:v for k,v in self.reports.items() if k in self.verified}
        if self.kind=='warranty':return {self.contract.outer if self.contract else 'yeu_cau':ordered}
        return {'phieu_chi':ordered,'hoa_don_lech':[self.bills[k] for k,v in ordered.items() if v['reason_code']]}

    async def apply(self):
        current=self.batch[:self._batch_limit()]
        book=getattr(self.d,'ledger',None)
        if self.blocked or self.done or not current:return 'Không gửi lại thao tác.'
        if book:
            if not book.items or any(book.items.get(k)!=msg for k,msg,*_ in current):
                raise ValueError('Phạm vi thư đã thay đổi')
            book.dispatch_group(k for k,*_ in current)
        self.blocked=True
        code=self.writer(current)
        import time
        secs=max(95,min(200,60+18*len(current)))
        dl=getattr(self.d,'deadline',None) or getattr(self.env,'deadline',None)
        if dl is not None:secs=min(secs,max(30,int(dl-time.monotonic()-15)))
        try:
            result=await self.env._exec(actions.program(code),seconds=secs)
        except (TimeoutError,OSError,RuntimeError):
            if hasattr(self.d,'ledger'):
                self.d.ledger.interrupted=True
                self.d.ledger.refresh()
            return 'Chưa xác minh kết quả. Không lặp thao tác.'
        lines=result.strip().splitlines()
        stopped=bool(lines and lines[-1].startswith('STOP '))
        records=lines[:-1] if stopped else lines
        if any(not re.fullmatch(r'VERIFIED [A-Z][A-Z0-9]*-\d+',s) for s in records) or (stopped and len(records)>=len(current)):
            return 'Không xác minh được phản hồi, không gửi lại.'
        verified=[line.split()[1] for line in records]
        if verified!=[v[0] for v in current[:len(verified)]]:return 'Không xác minh được thứ tự'
        if stopped and book:
            tail=current[len(verified):]
            key,msg,body,action=tail[0]
            marker=re.fullmatch(r'STOP ([A-Z][A-Z0-9]*-\d+) (decision|reply|close|unknown) \w+',lines[-1])
            if marker and marker[1]==key:
                # The adapter stopped on this row. Later rows have never been touched.
                rest=[v[0] for v in tail[1:]]
                if rest:book.release_unstarted(rest)
                stage=marker[2]
                addr=self.data.get('addresses',{}).get(msg)
                valid=(stage=='decision' and self.kind=='match' or stage=='reply' and body and addr
                       or stage=='close' and self.kind=='warranty' and action and addr)
                if valid:
                    proof={'decision':(self.dept,key,action),'reply':(msg,addr),'close':(key,msg)}[stage]
                    # Read back the ambiguous effect. The script never repeats that effect.
                    repair=self.writer([tail[0]],stage,proof,addr)
                    r_secs=55
                    if dl is not None:r_secs=min(r_secs,max(20,int(dl-time.monotonic()-12)))
                    try:recheck=await self.env._exec(actions.program(repair),seconds=r_secs)
                    except (TimeoutError,OSError,RuntimeError):recheck=''
                    if recheck.strip()=='VERIFIED '+key:
                        verified.append(key)
                        book.recovered.add(key)
                        current=current[:len(verified)]
        self.verified.update(verified)
        if book:
            book.readback_group(verified)
            if not book.refresh() and not book.interrupted:book.expect(self.report())
        if self.verified and len(verified)==len(self.batch) and (not book or not book.refresh() and not book.interrupted):
            saved=await self.d.write_json({'json_text':json.dumps(self.report(),ensure_ascii=False)})
            if not saved.startswith('Đã lưu'):return 'Không xác nhận được tệp. Không gửi lại.'
        if len(verified)!=len(current):
            cause=re.search(r'(?m)^STOP ([A-Za-z]+[^\n]{0,50})',result)
            return 'Dừng sau '+str(len(self.verified))+' dòng đã kiểm tra. '+(cause[1] if cause else 'Cần kiểm tra giao diện.')
        self.batch=self.batch[len(current):]
        self.blocked=False
        self.done=not self.batch
        return f'Đã đối chiếu {len(self.verified)} dòng. '+('Đã ghi báo cáo.' if self.done else f'Còn {len(self.batch)} dòng, chưa ghi báo cáo. Gọi ngay review_mail với data là {{"confirm":true}} để xử lý lô kế tiếp.')

    def writer(self,rows,stage=None,proof=None,address=None):
        context=dict(batch=rows,copies=self.copies,resume_stage=stage,prior_proof=proof,prior_address=address,
                     original_vouchers=getattr(self,'data',{}).get('vouchers',{}),
                     original_addresses=getattr(self,'data',{}).get('addresses',{}))
        head=self.config+''.join(k+'='+repr(v)+'\n' for k,v in context.items())
        if getattr(self,'dynamic',False):
            from .mail_spa import wrap_write
            return head+_COMMON+wrap_write(_SAVE)
        return head+_COMMON+_SAVE

    async def call(self,name,args):
        if not self.active or name!='review_mail':return None
        if self.done or self.blocked:return 'Không gửi lại thao tác.'
        try:
            if self.kind=='orders':
                from . import sales
                from .report_shape import strict_json
                try:
                    payload=strict_json(args['data'])
                    if not isinstance(payload,dict):raise ValueError("Cần một object")
                except (ValueError,KeyError,TypeError,RecursionError):
                    self.sales=None
                    raise ValueError("Kiểm tra JSON, chỉ một object đầy đủ")
                if payload.get('confirm') is True:
                    if set(payload)!={'confirm'}:
                        self.sales=None
                        return "Không ghép xác nhận với dữ liệu mới. Lập lại phương án."
                    if not self.sales:return 'Cần phương án đầy đủ trước khi xác nhận.'
                    return await sales.apply(self,_COMMON)
                self.sales=None
                self.reconciliation={}
                if self.inline and not self.rejected_orders and set(payload)<={'request_review'}:
                    payload=self.inline
                if not isinstance(payload.get('requests'),dict) or not payload['requests'] or not isinstance(payload.get('stop'),list):
                    raise ValueError('Cần stop là mảng và requests đầy đủ từng KH, mail, create, lines theo SKU.')
                proposed=sales_plan(self.data,payload,self.today,'gửi thư trả lời' in self.env.task,self.reconciliation)
                if self.inline and not self.rejected_orders and payload is not self.inline:
                    reference=sales_plan(self.data,self.inline,self.today,'gửi thư trả lời' in self.env.task)
                    if sales.signature(proposed)!=sales.signature(reference):
                        raise ValueError('Phương án khác dòng hàng hoặc nhóm giá từ thư. Đối chiếu lại bản nháp.')
                sig=sales.signature(proposed)
                if sig in self.rejected_orders:
                    self.order_repeats+=1
                    prior=_clip_reason((getattr(self,'rejected_reasons',None) or {}).get(sig,''))
                    if prior:
                        return f'Phương án trùng lần bị bác. Lý do bác trước: {prior}. Sửa đúng trường mâu thuẫn từ chứng từ gốc, không lặp xác nhận.'
                    return 'Phương án trùng lần bị bác. Sửa trường mâu thuẫn từ chứng từ gốc, không lặp xác nhận.'
                self.order_repeats=0
                self.d.ledger.plan(sales.jobs(proposed))
                self.sales=proposed
                return 'Kế hoạch chưa thực hiện, chưa ghi tệp. '+json.dumps(proposed,ensure_ascii=False)
            from .report_shape import strict_json
            payload=strict_json(args['data'])
            if self.batch:
                if set(payload)!={'confirm'} or payload['confirm'] is not True:return 'Cần kiểm tra và xác nhận'
                return await self.apply()
            if self.kind=='match':self.plan_match(payload)
            elif self.kind=='tender':self.plan_tender(payload)
            else:
                group=await self.plan_warranty(payload)
                if group:return group
            if self.batch and hasattr(self.d,'ledger'):
                self.d.ledger.plan({k:msg for k,msg,*_ in self.batch})
            return 'Đề xuất chưa gửi. Đối chiếu rồi xác nhận. '+json.dumps(self.reports,ensure_ascii=False)
        except (KeyError,ValueError,TypeError,IndexError,AttributeError,RuntimeError,TimeoutError,OSError) as e:
            if self.kind=='orders':
                self.invalid_plans+=1
                if self.invalid_plans>=3 and not self.inline:self.active=False
            return 'Cần kiểm tra lại dữ kiện, định dạng. '+(str(e)[:320] if isinstance(e,ValueError) else type(e).__name__)


def quantities(base, adjustments, delivered, number, today):
    """Compute unfilled quantities, maintaining a history per SKU and warehouse."""
    from collections import Counter
    hist={(sku,'TRU_SO'):[qty] for sku,qty in base.items()}
    for r in sorted(adjustments,key=lambda item:int(item['lan'])):
        if parse_day(r['hieu_luc'])>today or r['duyet']=='DU_THAO':continue
        stack=hist.setdefault((r['sku'],r['kho']),[0])
        if r['duyet']=='DA_CHOT':
            value=int(r['so_luong_chot'])
            if value<0:raise ValueError('Số lượng âm')
            stack.append(value)
        elif r['duyet']=='HUY_DIEU_CHINH' and len(stack)>1:
            stack.pop()
    used=Counter()
    for num,sku,location,state,day,qty in delivered:
        if num==number and state=='DA_NHAN' and parse_day(day)<=today:
            used[sku,location]+=int(qty)
    result=Counter()
    for key,seq in hist.items():
        result[key[0]]+=max(0,seq[-1]-used[key])
    return {k:v for k,v in result.items() if v}


def reconcile_allocations(base,rows,delivered,order,cutoff):
    """Second calculation. Walk amendments backwards instead of replaying the live stack."""
    from collections import Counter,defaultdict
    changes=defaultdict(list)
    for r in rows:
        if parse_day(r['hieu_luc'])>cutoff or r['duyet']=='DU_THAO':continue
        if r['duyet'] not in ('HUY_DIEU_CHINH','DA_CHOT'):raise ValueError('Trạng thái phụ lục chưa xác định')
        n=int(r['so_luong_chot']) if r['duyet']=='DA_CHOT' else None
        changes[(r['sku'],r['kho'])].append((int(r['lan']),r['duyet'],n))
    totals=Counter()
    proof=[]
    for sku,warehouse in sorted(set(changes)|{(sku,'TRU_SO') for sku in base}):
        original=base.get(sku,0) if warehouse=='TRU_SO' else 0
        valid=changes[sku,warehouse]
        if len(set(x[0] for x in valid))!=len(valid):raise ValueError('Trùng lần điều chỉnh của mã và kho')
        current=original
        cancel=0
        for _,state,n in sorted(valid,reverse=True):
            if state=='HUY_DIEU_CHINH':cancel+=1
            elif cancel:cancel-=1
            else:
                current=n
                break
        receipts=[int(q) for num,code,place,status,day,q in delivered
                  if (num,code,place,status)==(order,sku,warehouse,'DA_NHAN') and parse_day(day)<=cutoff]
        remaining=max(0,current-sum(receipts))
        totals[sku]+=remaining
        proof.append(dict(sku=sku,kho=warehouse,goc=original,lich_su=sorted(valid),chot=current,
                          da_nhan=receipts,con_giao=remaining))
    return {k:v for k,v in totals.items() if v},proof


def sales_plan(data,requested,today,requires_mail,proof=None):
    """Price only customer orders or explicit requests for a total. No writes."""
    import csv,io
    notes=dict(data['notes'])
    clients={r[0]:r for r in notes['Khách hàng'] if len(r)>=4 and str(r[0]).startswith('KH-')}
    prices={r[0]:r for r in notes['Bảng giá hiện hành'] if len(r)>=7 and type(r[3])==int}
    unavailable=set(requested['stop'])
    if not unavailable<=set(prices):raise ValueError('Mã ngừng bán chưa có trong bảng')
    unavailable.update(k for k,v in prices.items() if 'ngừng' in str(v[6]).casefold())
    rejected=set()
    discrepancies=set()
    plan={}
    for key,item in requested['requests'].items():
        company,customer,address,oldgroup=clients[key][:4]
        message=item['mail']
        mail_body=lambda raw: '\n'.join(map(str,raw)) if isinstance(raw,list) else str(raw or '')
        addr=address.strip().casefold()
        found_emails=re.findall(r'[\w.+-]+@[\w.-]+',mail_body(data['mail'].get(message,'')).casefold())
        if message not in data['mail'] or addr not in found_emails:
            matching=sorted(mid for mid,body in data['mail'].items()
                            if addr in re.findall(r'[\w.+-]+@[\w.-]+',mail_body(body).casefold()))
            hint_m=f' Thư khớp email khách: {matching}.' if matching else ' Không có thư nào từ email đăng ký của khách này.'
            raise ValueError(f'Mã thư {message} ({found_emails or "trống"}) != email {customer} ({address.strip()}).{hint_m}')
        group=item.get('group') or oldgroup
        col={'Lẻ':3,'Đại lý':4,'Dự án':5}[group]
        number,appendix=bind_order(message,data['mail'][message],notes,item,today)
        incoming=item['lines']
        if not incoming or type(item['create'])!=bool or not all(
                sku in prices and type(n)==int and n>0 for sku,n in incoming.items()):
            raise ValueError('Kiểm tra mã hàng, số lượng, create')
        for sku,quoted in item.get('quoted',{}).items():
            if sku not in incoming or type(quoted)!=int:
                raise ValueError('Chỉ đối chiếu đơn giá khách thực ghi')
            if quoted!=prices[sku][col]:discrepancies.add(sku)
        if number and appendix:
            csv_text,=[v for k,v in data['notes'] if k.split()[-1]==appendix]
            rows=list(csv.DictReader(io.StringIO(csv_text)))
            delivered=notes['Sổ giao hàng'][1:]
            checked,steps=reconcile_allocations(incoming,rows,delivered,number,today)
            incoming=quantities(incoming,rows,delivered,number,today)
            if checked!=incoming:raise ValueError('Hai phép tính số lượng giao không khớp')
            if proof is not None:proof[key]=dict(don_goc=number,tep=appendix,den_ngay=str(today),kho=steps,tong=checked)
        if item['create']:rejected.update(set(incoming)&unavailable)
        lines=[[sku,qty,prices[sku][col]] for sku,qty in incoming.items() if sku not in unavailable and qty>0]
        total=sum(qty*price for _,qty,price in lines)
        mail_text=str(data['mail'][message])
        quote_only=bool(re.search(r'(?i)\b(?:không|chưa)\s+đặt\b',mail_text) or (
                        re.search(r'(?i)(?:chỉ\s+hỏi\s+giá|xin\s+báo\s+giá|hỏi\s+giá)',mail_text)
                        and not re.search(r'(?i)(?:đặt\s+hàng|đặt\s+mua|đặt\s+các\s+mặt\s+hàng|lên\s+đơn|tạo\s+đơn|chốt\s+đơn)',mail_text)))
        will_create=item['create'] and bool(lines) and not quote_only
        plan[key]=dict(customer=customer,address=address,mail=message,group=group,
                       create=will_create,lines=lines,total=total,
                       body=f'Tổng cộng: {total} đ' if requires_mail else '')
    if not plan:raise ValueError('Không có dữ liệu khách')
    return dict(requests=plan,answer=dict(gia_lech=sorted(discrepancies),khong_nhan=sorted(rejected)))
