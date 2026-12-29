"""Visible controls for mail workflows on dynamic pages. Runs inside the task only."""
from textwrap import indent

DRIVER=r'''
from urllib.parse import urlsplit
from bdbrowser import browser,text,table,_rows

def ui_one(loc):
    if loc.count()!=1:raise ValueError('Ambiguous control')
    return loc

def col(row,*names):
    found=[row[n].strip() for n in names if n in row]
    if len(found)!=1:raise ValueError('Missing or repeated column: '+names[0])
    return found[0]

def menu_name(*names):
    labels=[re.sub(r'^[^\w]*','',v).strip() for v in page.locator('nav a:visible').all_inner_texts()]
    title,=[x for x in labels if x.casefold() in names]
    return title

def grid(*names):
    return table(page,menu_name(*names))

def exact_id(key,body):
    return bool(re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',body))

def opened(key):
    main=page.locator('main')
    loc=main.get_by_text(key,exact=True)
    if loc.count()>1:
        for scope in ('a:visible,button:visible','tbody tr td:first-child'):
            cand=main.locator(scope).get_by_text(key,exact=True)
            if cand.count()==1:
                loc=cand
                break
    link=ui_one(loc)
    link.click()
    page.wait_for_timeout(410)
    content=main.inner_text()
    if not exact_id(key,content) or '[ẩn]' in text(page):raise ValueError('Wrong detail')
    return content

def button(label,where=None):
    loc=(page if where is None else where).get_by_role('button',name=re.compile(r'^[^\w]*(?:'+label+r')$',re.I))
    ui_one(loc).click()
    page.wait_for_timeout(360)

def indexed(rows,pattern,*labels):
    found={}
    for row in rows:
        code=col(row,*labels)
        if not re.fullmatch(pattern,code) or code in found:raise ValueError('Missing or duplicate ID')
        found[code]=row
    return found

def trim_status(s):
    return re.sub(r'^[^\w]+','',s).strip()

def cash_rows():
    return indexed(grid('chi tiền','phiếu chi'),r'PC-\d+','số phiếu','mã phiếu')

def payment_values(row):
    ref=one(re.findall(r'\bPO-\d+\b',col(row,'nội dung','diễn giải')))
    raw=col(row,'số tiền','thành tiền')
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:[., ]\d{3})+)\s*(?:₫|đ|VND)?',raw):raise ValueError('Amount format')
    return [ref,int(re.sub(r'\D','',raw))]

def collect_match():
    for key,row in cash_rows().items():
        if col(row,'bộ phận','phòng ban','phòng')!=dept:continue
        flag=trim_status(col(row,'trạng thái','tình trạng'))
        if flag in ('Từ chối','Đã duyệt'):continue
        if flag!='Chờ duyệt':raise ValueError('Unknown voucher state')
        ref,money=payment_values(row)
        out['vouchers'][key]=[ref,money]
        doc=Path('/app/files/don_mua')/(ref+'.pdf')
        if not doc.is_file() or doc.resolve()!=doc:raise ValueError('PO')
        evidence(doc,doc.name)
    needed={v[0] for v in out['vouchers'].values()}
    slips=indexed(grid('phiếu kho','chứng từ kho'),r'[\w-]+','số phiếu','mã phiếu')
    for code,row in slips.items():
        ref=col(row,'đơn đặt','đơn mua','số đơn')
        if ref not in needed:continue
        kind=col(row,'loại','loại phiếu').casefold()
        if kind not in ('nhập kho','xuất kho','xuất trả','xuất trả nhà cung cấp'):
            raise ValueError('Unknown movement')
        if not exact_id(ref,opened(code)):raise ValueError('Cross-PO')
        lines=_rows(page)
        if not lines:raise ValueError('Missing stock rows')
        for item in lines:
            sku=col(item,'sku','mã hàng','mã sản phẩm','mã vật tư')
            qty=col(item,'số lượng','sl','thực nhập','thực xuất')
            if not sku or not qty.isdecimal():raise ValueError('Invalid stock')
            out['stock'].setdefault(ref,[]).append([1 if kind=='nhập kho' else -1,sku,int(qty)])
        grid('phiếu kho','chứng từ kho')

def ticket_rows():
    return indexed(grid('phiếu yêu cầu','yêu cầu hỗ trợ','hỗ trợ','phiếu hỗ trợ'),
                   re.escape(ticket_prefix)+r'\d+','số phiếu','mã phiếu','mã yêu cầu','số yêu cầu','mã')

def ticket_status(row):
    return trim_status(col(row,'tình trạng','trạng thái'))

def collect_warranty():
    rows=ticket_rows()
    for key,row in rows.items():
        subject=' '.join(row.values()).casefold()
        if 'yêu cầu kiểm tra bảo hành' not in subject or re.search('không phải|không yêu cầu',subject):continue
        flag=ticket_status(row)
        if flag in ('Đã đóng','Đóng','DO'):continue
        if flag not in ('Mở','MP'):raise ValueError('Unknown ticket state')
        body=opened(key)
        order=one(re.findall(r'\bDH-\d+\b',body))
        msg=one(re.findall(r'\bM-\d+\b',body))
        detail=opened(order)
        status=re.search(r'(?:Tình trạng|Trạng thái)\s*:?\s*[^\w]*(Đã giao|Đang giao|Đã hủy|Mới|Chờ giao)',detail)
        if not status:raise ValueError('Delivery state')
        stamp=re.search(r'Ngày giao(?: hàng)?\s*:?\s*(\d{2,4}[-./]\d\d[-./]\d{2,4})',detail)
        if status[1]=='Đã giao' and not stamp:raise ValueError('Missing date')
        sku=one(col(r,'sku','mã hàng','mã sản phẩm') for r in _rows(page))
        out['requests'][key]=[msg,status[1],stamp[1] if stamp else None,sku]
        ticket_rows()

def inbox_rows():
    return indexed(grid('hộp thư','thư','thư điện tử'),r'M-\d+','số thư','mã thư','mã')

def sender(row):
    return one(re.findall(r'[\w.+-]+@[\w.-]+',col(row,'người gửi','từ','địa chỉ gửi')))

def read_sources():
    if mode=='match':collect_match()
    if mode=='warranty':collect_warranty()
    needed={v[0] for v in out['requests'].values()}
    mail=inbox_rows()
    if not mail or not needed<=mail.keys():raise ValueError('Missing messages')
    for key,item in mail.items():
        if mode=='warranty' and key not in needed:continue
        body=opened(key)
        addr=sender(item)
        if addr.casefold() not in re.findall(r'[\w.+-]+@[\w.-]+',body.casefold()):raise ValueError('Sender')
        out.setdefault('addresses',{})[key]=addr
        out['mail'][key]=[col(item,'tiêu đề','chủ đề'),body[:2600]]
        links=page.locator('main a:visible').evaluate_all('els=>els.map(a=>[a.innerText.trim(),a.href])')
        seen=set()
        for name,url in links:
            if not re.search(r'\.(pdf|csv|png|jpe?g|xml|txt|xlsx)$',name,re.I):continue
            u,base=urlsplit(url),urlsplit(page.url)
            if (u.scheme,u.netloc)!=(base.scheme,base.netloc) or url in seen:raise ValueError('Attachment')
            seen.add(url)
            result=page.request.get(url,max_redirects=0,timeout=5000)
            if not result.ok:raise ValueError('Unreadable attachment')
            raw=result.body()
            if not 0<len(raw)<=16000000:raise ValueError('Attachment size')
            file_from_message(name,raw,key)
        if not seen and any(re.search(r'\.(?:pdf|xml|csv|xlsx|png|jpe?g)\b',v,re.I)
                            for k,v in item.items() if k in ('tệp kèm','đính kèm','tệp đính kèm')):
            raise ValueError('Attachment not opened')
        inbox_rows()

def outbox(key,addr):
    inbox_rows()
    tab=page.locator('main').get_by_text(re.compile('^(?:Thư )?Đã gửi$',re.I))
    ui_one(tab).click()
    page.wait_for_timeout(430)
    rows=_rows(page)
    hits=[r for r in rows if col(r,'trả lời thư','trả lời thư số','mã thư gốc','in reply to')==key]
    if len(hits)>1:raise ValueError('Duplicate reply')
    if not hits:return False
    recipient=col(hits[0],'người nhận','đến','địa chỉ nhận')
    if re.findall(r'[\w.+-]+@[\w.-]+',recipient.casefold())!=[addr.casefold()]:raise ValueError('Wrong recipient')
    return True

def reply(key,body,expected_address=None):
    addr=expected_address or original_addresses[key]
    if outbox(key,addr):raise ValueError('Previous reply')
    row=inbox_rows()[key]
    if sender(row).casefold()!=addr.casefold():raise ValueError('Changed sender')
    detail=opened(key)
    if addr.casefold() not in re.findall(r'[\w.+-]+@[\w.-]+',detail.casefold()):raise ValueError('Address')
    button('Trả lời')
    dialog=page.locator('dialog:visible,[role=dialog]:visible')
    modal=ui_one(dialog if dialog.count() else page.locator('main form:visible'))
    def read_field(names):
        return ui_one(modal.locator(','.join('input[name="'+n+'"]:visible' for n in names))).input_value().strip()
    if read_field(('to','recipient')).casefold()!=addr.casefold() or read_field(('inReplyTo','in_reply_to','reply_to'))!=key:
        raise ValueError('Wrong reply link')
    if not read_field(('subject','title')):raise ValueError('Subject')
    box=ui_one(modal.locator('textarea:visible'))
    box.fill(body)
    if box.input_value().replace('\r\n','\n')!=body:raise ValueError('Body')
    attempted['reply']=(key,addr)
    button('Gửi(?: thư)?',modal)
    if not outbox(key,addr):raise ValueError('Reply not observed')

def open_ticket(key,msg):
    row=ticket_rows()[key]
    if ticket_status(row) not in ('Mở','MP') or set(re.findall(r'\bM-\d+\b',opened(key)))!={msg}:
        raise ValueError('Ticket changed')

def close_ticket(key,msg):
    open_ticket(key,msg)
    attempted['close']=(key,msg)
    button('Đóng (?:yêu cầu|phiếu)')
    if not check_effect('close',(key,msg)):raise ValueError('Close not observed')

def decide(dept,key,reason):
    row=cash_rows()[key]
    if (col(row,'bộ phận','phòng ban','phòng')!=dept or ticket_status(row)!='Chờ duyệt'
            or payment_values(row)!=original_vouchers[key]):raise ValueError('Voucher changed')
    body=opened(key)
    if dept not in body or 'Chờ duyệt' not in body:raise ValueError('Changed status')
    trigger='Từ chối' if reason else '(?:Phê )?[Dd]uyệt(?: chi)?'
    reason_sel='select:visible,input[name="reasonCode"]:visible,input[name="reason"]:visible,input[name="reason_code"]:visible,input[name="ma_ly_do"]:visible'
    def fill_reason(where):
        field=ui_one(where.locator(reason_sel))
        if field.evaluate('e=>e.tagName')=='SELECT':field.select_option(value=reason)
        else:field.fill(reason)
        if field.input_value()!=reason:raise ValueError('Reason')
    if reason and hasattr(page,'locator') and page.locator('main').locator(reason_sel).count():
        fill_reason(page.locator('main'))
        attempted['decision']=(dept,key,reason)
        button(trigger)
    else:
        attempted['decision']=(dept,key,reason)
        button(trigger)
        if hasattr(page,'locator'):
            modal=page.locator('dialog:visible,[role=dialog]:visible')
            if modal.count()!=1:
                modal=page.locator('main form:visible')
            if modal.count()==1:
                if reason and modal.locator(reason_sel).count():
                    fill_reason(modal)
                confirm=modal.get_by_role('button',name=re.compile(r'^[^\w]*(?:'+trigger+r'|Xác nhận(?: duyệt| từ chối)?|Lưu)$',re.I))
                if confirm.count()==1:
                    confirm.click()
                    page.wait_for_timeout(450)
    if not check_effect('decision',(dept,key,reason)):raise ValueError('Decision not observed')

def check_effect(stage,proof):
    if stage=='reply':return outbox(*proof)
    if stage=='close':
        key,msg=proof
        return ticket_status(ticket_rows()[key]) in ('Đóng','Đã đóng','DO') and set(re.findall(r'\bM-\d+\b',opened(key)))=={msg}
    if stage=='decision':
        dept,key,reason=proof
        row=cash_rows()[key]
        return (col(row,'bộ phận','phòng ban','phòng')==dept and payment_values(row)==original_vouchers[key]
            and ticket_status(row)==('Từ chối' if reason else 'Đã duyệt')
            and (not reason or col(row,'mã lý do','lý do')==reason))
    return False
'''

def wrap_write(script):
    return DRIVER+'\nwith browser(read_only=False) as page:\n'+indent(script,'    ')
