"""Order-specific adapter for existing visible form helpers. Never synthesize a URL."""
import json,re
from . import actions

def signature(plan):
    """Same proposal, regardless of the sequence of its customers and product lines."""
    from .lifecycle import encode
    return encode({**plan,'requests':{key:{**r,'lines':sorted(r['lines'])}
                   for key,r in plan['requests'].items()}})

def jobs(plan):
    work={}
    for key,r in plan['requests'].items():
        if not re.fullmatch(r'KH-\d+',key):raise ValueError('Mã khách hàng không hợp lệ')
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
    book.interrupted=True
    try:
        code=wf.config+'requests='+repr(wf.sales['requests'])+'\n'+common+_WRITE
        raw=await wf.env._exec(actions.program(code),seconds=98)
        found=receipts(raw,work)
        book.confirm(found)
        if len(found)!=len(work) or not raw.rstrip().endswith('ALL_CHECKED'):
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
        return 'Chưa biết trạng thái sau khi gửi. Chỉ mở lại kiểm tra, không tạo lại đơn.'
    finally:
        book.refresh()

_WRITE=r'''
def ack(key):
    print('CHECKED '+key,flush=True)

def numbers(cells):
    return [int(re.sub(r'\D','',str(t))) for t in cells if re.fullmatch(r'\s*[\d., ]+(?:₫|đ|VND)?\s*',str(t)) and re.search(r'\d',str(t))]

def matches(rows,sku,qty,price):
    match=[row for row in rows if sku in row]
    return len(match)==1 and (numbers(match[0]).count(qty)>=1 and numbers(match[0]).count(price)>=1
                             and (qty!=price or numbers(match[0]).count(qty)>=2))

def form(page,values):
    choices=[i for i,f in enumerate(page.forms) if f['method']=='POST'
            and set(values)<={n for n,k in f['fields'] if k not in ('hidden','submit','button')}]
    return w.submit(page,one(choices),values)

def order_list():
    orders=menu('đơn hàng','đơn đặt hàng','chứng từ bán')
    return orders,{k:(u,c) for c,l in w.collect(orders) for k,u in l if re.fullmatch('DH-[0-9]+',k)}

def static_order(key,r):
    listing,old=order_list()
    form(listing,dict(customer_id=key))
    _,new=order_list()
    code=one(new.keys()-old.keys())
    url,cells=new[code]
    page=w.read(url)
    if code not in page.text or not (r['customer'] in page.text or key in page.text):
        raise ValueError('Sai khách hàng hoặc mã đơn')
    ack(key+'/order')
    for sku,qty,price in r['lines']:
        if any(sku in row for row,_ in page.rows):raise ValueError('Đã có mã hàng')
        form(page,dict(sku=sku,qty=str(qty),price=str(price)))
        page=w.read(url)
        if code not in page.text or not matches([a for a,b in page.rows],sku,qty,price):
            raise ValueError('Thiếu xác nhận dòng hàng')
        ack(key+'/line/'+sku)
    if not all(matches([a for a,b in page.rows],*line) for line in r['lines']):
        raise ValueError('Đơn chưa đủ dòng')

def goto(page,pattern):
    page.locator('nav a:visible').filter(has_text=re.compile(pattern,re.I)).click()
    page.wait_for_timeout(550)

def click(page,pattern):
    page.get_by_role('button',name=re.compile(pattern,re.I)).click()

def fill(page,names,value):
    page.locator(','.join('[name="'+s+'"]:visible' for s in names)).fill(str(value))

def spa_order(p,key,r):
    nav='đơn (?:đặt )?hàng'
    goto(p,nav)
    old=set(re.findall(r'\bDH-\d+\b',p.locator('main').inner_text()))
    click(p,r'^\+?\s*Tạo đơn$')
    modal=p.locator('dialog:visible')
    fill(modal,['customerId','customer_id'],key)
    click(modal,r'^Tạo đơn$')
    p.wait_for_timeout(650)
    goto(p,nav)
    code=one(set(re.findall(r'\bDH-\d+\b',p.locator('main').inner_text()))-old)
    def reopen():
        p.locator('main').get_by_text(code,exact=True).click()
        p.wait_for_timeout(450)
        text=p.locator('main').inner_text()
        if code not in text or not (r['customer'] in text or key in text):raise ValueError('Sai đơn')
    def rows():
        return p.locator('main tbody tr:visible').evaluate_all('rs=>rs.map(r=>Array.from(r.cells,c=>c.innerText.trim()))')
    reopen()
    ack(key+'/order')
    for sku,qty,price in r['lines']:
        if any(sku in row for row in rows()):raise ValueError('Đã có mã hàng')
        if not p.locator('[name="sku"]:visible').count():click(p,r'^\+?\s*Thêm (?:dòng|mặt) hàng$')
        fill(p,['sku'],sku)
        fill(p,['qty','quantity'],qty)
        fill(p,['price','unitPrice'],price)
        click(p,r'^Thêm$')
        p.wait_for_timeout(500)
        goto(p,nav)
        reopen()
        if not matches(rows(),sku,qty,price):raise ValueError('Chưa đọc lại được dòng hàng')
        ack(key+'/line/'+sku)
    if not all(matches(rows(),*line) for line in r['lines']):raise ValueError('Đơn chưa đủ dòng')

def spa_reply(p,r):
    goto(p,'hộp thư')
    main=p.locator('main')
    main.get_by_text(r['mail'],exact=True).click()
    p.wait_for_timeout(350)
    if r['address'].casefold() not in main.inner_text().casefold():raise ValueError('Sai địa chỉ')
    click(p,r'^Trả lời$')
    p.locator('textarea:visible').fill(r['body'])
    click(p,r'^Gửi(?: thư)?$')
    p.wait_for_timeout(600)
    goto(p,'hộp thư')
    main.get_by_text(re.compile('^(?:Thư )?Đã gửi$',re.I)).click()
    p.wait_for_timeout(400)
    rows=main.locator('tr:visible').all_inner_texts()
    if sum(r['mail'] in t and r['address'].casefold() in t.casefold() for t in rows)!=1:
        raise ValueError('Chưa đối chiếu được thư đi')

def execute(page):
    for key,r in requests.items():
        if r['create']:
            if spa:spa_order(page,key,r)
            else:static_order(key,r)
        if r['body']:
            if spa:spa_reply(page,r)
            else:reply(r['mail'],r['body'])
            ack(key+'/reply')
    print('ALL_CHECKED')
try:
    if spa:
        from bdbrowser import browser
        with browser() as p:execute(p)
    else:execute(None)
except Exception as exc:
    print('STOP '+type(exc).__name__+' '+(str(exc)[:95] if type(exc)==ValueError else ''))
'''
