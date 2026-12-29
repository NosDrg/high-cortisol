"""Order-specific adapter for existing visible form helpers. Never synthesize a URL."""
import json,re
from . import actions

def inline_request(data,today):
    """Extract only unambiguous, itemized orders at list price; otherwise defer to review."""
    if data.get('images') or data.get('attachments'):return None
    notes=dict(data['notes'])
    if len(notes)!=len(data['notes']) or any(re.match(r'M-\d+\s',k) for k in notes):return None
    senders={}
    for row in notes.get('Khách hàng',[]):
        if len(row)<4 or not re.fullmatch(r'KH-\d+',str(row[0])):continue
        addr=str(row[2]).casefold()
        if addr in senders or row[0] in senders.values():return None
        senders[addr]=row[0]
    products={}
    for row in notes.get('Bảng giá hiện hành',[]):
        if len(row)<7 or not all(type(v)==int and v>0 for v in row[3:6]):continue
        label=' '.join((str(row[2])+' '+str(row[1])).casefold().split())
        if label in products or row[0] in products.values():return None
        products[label]=row[0]
    requests={}
    for msg,(subject,raw) in data['mail'].items():
        if not isinstance(raw,str) or len(raw)>=1900:return None
        body=' '.join(raw.casefold().split())
        stamp=re.findall(r'nhận lúc:\s*(\d{4}-\d\d-\d\d)\b',body)
        if len(stamp)!=1:return None
        if re.search(r'phụ lục|tệp đính kèm|ngừng bán|tạm ngừng|nhóm giá|thay đổi|điều chỉnh|hủy đơn|giá mới',body):return None
        if stamp[0]!=today.isoformat():continue
        if (re.match(r'^(?:nhắc |bản tin |hỏi giá )',subject.casefold()) and
                not re.search(r'(?<!chưa )đặt hàng|lên đơn|báo tổng|tổng tiền|chốt đơn|đơn đặt',body)):continue
        address=data.get('addresses',{}).get(msg,'').casefold()
        if not address or re.findall(r'\btừ:\s*([\w.+-]+@[\w.-]+)',body)!=[address]:return None
        customer=senders.get(address)
        if not customer or customer in requests:return None
        if not re.search(r'\bđặt (?:các )?(?:mặt )?hàng\b',body) or 'chưa đặt' in body:return None
        if not re.search(r'đơn giá theo bảng giá[^:]{0,65}:\s*-\s+',body):return None
        if re.search(r'\d\s*(?:đồng|vnd|₫|%)|giảm giá|chiết khấu|thay thế',body):return None
        parts=re.split(r'\s+-\s+',body)
        if len(parts)<2:return None
        lines={}
        for idx,part in enumerate(parts[1:],1):
            if idx==len(parts)-1:
                part=re.sub(r'\s+(?:nhờ (?:anh/chị |bạn )?lên đơn giúp[.!]?\s*)?(?:cảm ơn[.!]?)?$','',part)
            line=re.fullmatch(r'([1-9]\d*) (.+)',part.rstrip('.'))
            if not line:return None
            sku=products.get(line[2])
            if not sku or sku in lines:return None
            lines[sku]=int(line[1])
        requests[customer]=dict(mail=msg,lines=lines,create=True)
    return dict(stop=[],requests=requests) if requests else None

def signature(plan):
    """Same proposal, regardless of the sequence of its customers and product lines."""
    from .lifecycle import encode
    return encode({**plan,'requests':{key:{**r,'lines':sorted(r['lines'])}
                   for key,r in plan['requests'].items()}})

def jobs(plan):
    work={}
    used=set()
    for key,r in plan['requests'].items():
        if not re.fullmatch(r'KH-\d+',key):raise ValueError('Mã khách hàng không hợp lệ')
        if not re.fullmatch(r'M-\d+',r['mail']) or r['mail'] in used:
            raise ValueError('Thư gốc không hợp lệ hoặc lặp khách')
        used.add(r['mail'])
        if type(r['create'])!=bool or (r['create'] and not r['lines']):
            raise ValueError('Không tạo đơn rỗng')
        if len({x[0] for x in r['lines']})!=len(r['lines']):raise ValueError('Mã hàng bị lặp')
        if 'total' in r and (type(r['total'])!=int or r['total']!=sum(q*p for _,q,p in r['lines'])):
            raise ValueError('Tổng tiền không khớp')
        if r['create']:
            work[key+'/order']=r['mail']
            for sku,qty,price in r['lines']:
                if not re.fullmatch(r'[\w.-]+',sku) or type(qty)!=int or qty<=0 or type(price)!=int or price<0:
                    raise ValueError('Dòng hàng không hợp lệ')
                work[key+'/line/'+sku]=r['mail']
        if r['body']:work[key+'/reply']=r['mail']
    return work

def receipts(result,work):
    found=[]
    for line in result.splitlines():
        if not line.startswith('CHECKED '):continue
        item=line[8:]
        if item not in work or item in found:raise ValueError('Phản hồi thừa hoặc lặp')
        found.append(item)
    if found!=list(work)[:len(found)]:raise ValueError('Sai thứ tự xác nhận')
    return found

async def apply(wf,common):
    book=wf.d.ledger
    if wf.blocked or wf.done or book.interrupted:return 'Không gửi lại giao dịch.'
    work=jobs(wf.sales)
    if work!=book.items or book.checked:return 'Cần đọc lại trạng thái trước khi tiếp tục.'
    wf.blocked=True
    # A lost response is ambiguous. Never replay a possibly completed POST.
    if work:book.dispatch_group(work)
    try:
        from .mail_spa import DRIVER
        code=wf.config+'requests='+repr(wf.sales['requests'])+'\n'+common
        if getattr(wf,'spa',False):code+=DRIVER
        code+=_WRITE
        import time
        n_orders=len(wf.sales['requests'])
        n_lines=sum(len(r.get('lines',())) for r in wf.sales['requests'].values())
        secs=max(120,min(260,60+30*n_orders+10*n_lines))
        dl=getattr(wf.d,'deadline',None) or getattr(wf.env,'deadline',None)
        if dl is not None:secs=min(secs,max(30,int(dl-time.monotonic()-15)))
        raw=await wf.env._exec(actions.program(code),seconds=secs)
        found=receipts(raw,work)
        lines=raw.strip().splitlines()
        if work:book.readback_group(found)
        if len(found)!=len(work) or lines!=['CHECKED '+k for k in work]+['ALL_CHECKED']:
            book.interrupted=True
            failure=next((s for s in raw.splitlines() if s.startswith('STOP ')),'Không đủ chứng cứ')
            return 'Dừng. Không lặp thao tác. '+failure[:140]+' '+book.hint()
        book.interrupted=False
        book.expect(wf.sales['answer'])
        saved=await wf.d.write_json({'json_text':json.dumps(wf.sales['answer'],ensure_ascii=False)})
        wf.done=saved.startswith('Đã lưu')
        wf.verified.update(wf.sales['requests'])
        wf.blocked=False
        if not wf.done:
            wf.active=False
            return 'Đã xác nhận giao dịch. Chỉ sửa báo cáo, không gửi lại. '+str(wf.sales['answer'])
        return 'Đã đối chiếu đủ đơn, dòng hàng và thư theo yêu cầu. '+saved
    except (RuntimeError,ValueError,OSError,TimeoutError):
        book.interrupted=True
        return 'Chưa biết trạng thái sau khi gửi. Chỉ mở lại kiểm tra, không tạo lại đơn.'
    finally:
        book.refresh()

_WRITE=r'''
def ack(key):
    print('CHECKED '+key,flush=True)

def numbers(cells):
    return [int(re.sub(r'\D','',str(t))) for t in cells if re.fullmatch(r'\s*[\d., ]+(?:₫|đ|VND)?\s*',str(t)) and re.search(r'\d',str(t))]

def matches(rows,sku,qty,price,labels=None):
    match=[row for row in rows if row and sku in row]
    if len(match)!=1:return False
    row=match[0]
    if labels:
        def position(names):
            i,=[i for i,n in enumerate(labels) if n.strip().casefold() in names]
            return i
        if len(labels)!=len(row):return False
        if row[position(('sku','mã hàng','mã sp','mã sản phẩm'))]!=sku:return False
        if numbers([row[position(('sl','số lượng','s.lượng'))]])!=[qty]:return False
        if numbers([row[position(('giá','đơn giá','giá bán'))]])!=[price]:return False
        for i,n in enumerate(labels):
            if n.strip().casefold() in ('thành tiền','tổng tiền') and numbers([row[i]])!=[qty*price]:return False
        return True
    # Plain form fallback displays SKU, description, unit price, quantity, note.
    return (len(row) in (4,5) and row[0]==sku and numbers([row[2]])==[price]
            and numbers([row[3]])==[qty])

def complete(rows,r,labels=None):
    wanted={line[0] for line in r['lines']}
    if not wanted or len(wanted)!=len(r['lines']):return False
    data=[row for row in rows if len(row)>=4 and any(c.strip() for c in row)]
    if len(data)!=len(wanted) or not all(matches(data,*line,labels) for line in r['lines']):return False
    return 'total' not in r or r['total']==sum(q*p for _,q,p in r['lines'])

def same_customer(text,code,key,customer):
    exact=lambda k:re.search(r'(?<![\w-])'+re.escape(k)+r'(?![\w-])',text)
    ids=set(re.findall(r'\bKH-\d+\b',text))
    return exact(code) and (ids=={key} if ids else exact(customer))

def form(page,values):
    choices=[i for i,f in enumerate(page.forms) if f['method']=='POST'
            and set(values)<={n for n,k in f['fields'] if k not in ('hidden','submit','button')}]
    index=one(choices)
    try:return w.submit(page,index,values)
    except (TimeoutError,OSError,RuntimeError):
        # All callers must re-open and verify the exact new order or line.
        return None

def order_list():
    orders=menu('đơn hàng','đơn đặt hàng','chứng từ bán')
    rows=w.collect(orders,require_complete=True) if getattr(orders,'next',None) else w.collect(orders)
    result={}
    for cells,links in rows:
        for code,url in links:
            if not re.fullmatch('DH-[0-9]+',code):continue
            if code in result:raise ValueError('Trùng mã đơn')
            result[code]=(url,cells)
    return orders,result

def static_order(key,r):
    listing,old=order_list()
    form(listing,dict(customer_id=key))
    _,new=order_list()
    code=one(new.keys()-old.keys())
    url,cells=new[code]
    page=w.read(url)
    if not same_customer(page.text,code,key,r['customer']):
        raise ValueError('Sai khách hàng hoặc mã đơn')
    ack(key+'/order')
    for sku,qty,price in r['lines']:
        if any(sku in row for row,_ in page.rows):raise ValueError('Đã có mã hàng')
        form(page,dict(sku=sku,qty=str(qty),price=str(price)))
        page=w.read(url)
        if not same_customer(page.text,code,key,r['customer']) or not matches([a for a,b in page.rows],sku,qty,price):
            raise ValueError('Thiếu xác nhận dòng hàng')
        ack(key+'/line/'+sku)
    if not complete([a for a,b in page.rows],r):
        raise ValueError('Đơn chưa đủ dòng')

def goto(page,pattern):
    page.locator('nav a:visible').filter(has_text=re.compile(pattern,re.I)).click()
    page.wait_for_timeout(550)

def click(page,pattern):
    page.get_by_role('button',name=re.compile(pattern,re.I)).click()

def click_once(page,pattern):
    try:click(page,pattern)
    except Exception as exc:
        # Playwright defines its own TimeoutError. Continue to a read, never click again.
        if not isinstance(exc,(RuntimeError,TimeoutError,OSError)) and type(exc).__name__!='TimeoutError':raise

def fill(page,names,value):
    loc=page.locator(','.join('[name="'+s+'"]:visible' for s in names)).first
    if loc.evaluate('e=>e.tagName')=='SELECT':
        try:loc.select_option(value=str(value))
        except Exception:loc.select_option(label=re.compile(r'(?i)(?:^|\b)'+re.escape(str(value))+r'(?:\b|$)'))
    else:
        loc.fill(str(value))

def spa_order(p,key,r):
    nav='đơn (?:đặt )?hàng'
    goto(p,nav)
    old=set(re.findall(r'\bDH-\d+\b',p.locator('main').inner_text()))
    click(p,r'^\+?\s*Tạo đơn$')
    modal=p.locator('dialog:visible')
    fill(modal,['customerId','customer_id'],key)
    click_once(modal,r'^Tạo đơn$')
    p.wait_for_timeout(650)
    goto(p,nav)
    code=one(set(re.findall(r'\bDH-\d+\b',p.locator('main').inner_text()))-old)
    def reopen():
        loc=p.locator('main').get_by_text(code,exact=True).first
        loc.scroll_into_view_if_needed(timeout=6000)
        loc.click(timeout=12000)
        p.wait_for_timeout(450)
        text=p.locator('main').inner_text()
        if not same_customer(text,code,key,r['customer']):raise ValueError('Sai đơn')
    def rows():
        return p.locator('main tbody tr:visible').evaluate_all('rs=>rs.map(r=>Array.from(r.cells,c=>c.innerText.trim()))')
    def labels():
        return p.locator('main thead th:visible').all_inner_texts()
    reopen()
    ack(key+'/order')
    for sku,qty,price in r['lines']:
        if any(sku in row for row in rows()):raise ValueError('Đã có mã hàng')
        sku_sel='[name="sku"]:visible,[name="productCode"]:visible,[name="ma_hang"]:visible,[name="itemCode"]:visible,[name="code"]:visible'
        if not p.locator(sku_sel).count():
            add_btn=p.get_by_role('button',name=re.compile(r'^\+?\s*Thêm\b',re.I))
            if add_btn.count()==1:
                add_btn.first.click()
                p.wait_for_timeout(300)
            else:
                btns=p.locator('button:visible').all_inner_texts()
                raise ValueError('Không thấy nút thêm dòng: '+', '.join(b.strip()[:24] for b in btns[:8]))
        target=p.locator('dialog:visible') if p.locator('dialog:visible').count() else p
        fill(target,['sku','productCode','ma_hang','itemCode','code'],sku)
        fill(target,['qty','quantity','so_luong'],qty)
        fill(target,['price','unitPrice','unit_price','don_gia'],price)
        sub=target.locator('button[type="submit"]:visible')
        if sub.count()==1:
            try:sub.first.click()
            except Exception as exc:
                if not isinstance(exc,(RuntimeError,TimeoutError,OSError)) and type(exc).__name__!='TimeoutError':raise
        else:
            click_once(target,r'^(?:Thêm|Lưu|Xác nhận)\b')
        p.wait_for_timeout(500)
        goto(p,nav)
        reopen()
        if not matches(rows(),sku,qty,price,labels()):raise ValueError('Chưa đọc lại được dòng hàng')
        ack(key+'/line/'+sku)
    if not complete(rows(),r,labels()):raise ValueError('Đơn chưa đủ dòng')

def execute(page):
    for key,r in requests.items():
        if r['create']:
            if spa:spa_order(page,key,r)
            else:static_order(key,r)
        if r['body']:
            attempted.clear()
            try:reply(r['mail'],r['body'],r['address'])
            except Exception:
                if attempted.get('reply')!=(r['mail'],r['address']):raise
                if not check_effect('reply',attempted['reply']):raise
            ack(key+'/reply')
    print('ALL_CHECKED')
try:
    if spa:
        from bdbrowser import browser
        with browser() as page:execute(page)
    else:execute(None)
except Exception as exc:
    import traceback as _tb
    frames=_tb.extract_tb(exc.__traceback__) if exc.__traceback__ else []
    script_fr=next((fr for fr in reversed(frames) if fr.filename=='<string>'),frames[-1] if frames else None)
    ln=script_fr.lineno if script_fr else 0
    msg=str(exc).splitlines()[0][:65] if str(exc) else ''
    print('STOP '+type(exc).__name__+' '+(str(exc)[:95] if type(exc)==ValueError else f'@{ln} {msg}'))
'''
