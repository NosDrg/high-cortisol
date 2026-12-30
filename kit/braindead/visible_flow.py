"""Reviewed desktop paths. Read only pixels and use ordinary application controls."""
from datetime import datetime
import base64,io,re,unicodedata
from . import safety,desk_mail
from .reviewed import require,encode

def plain_rows(v):
    return [y+10 for y in range(220,507,24) if v.pixel(14,y)==b'TTT' and v.pixel(14,y+21)==b'\xa8\xa8\xa8']

def select(d):
    w=d.workflow
    if not d.gui or not getattr(w,'is_screen',False) or not w.active:return
    if w.kind=='viewer' and 'Số lượng nhận thiếu' in d.env.task and 'làm tròn xuống đồng' in d.env.task and not d.env.artifacts:return viewer
    if not w.remote or not w.views:return
    view=w.views[-1]
    if w.kind=='profiles' and w.mail_session and plain_rows(view):return profiles
    if w.kind=='credit' and set(d.env.report_keys)=={'da_duyet','tu_choi'} and 'quy chế bán chịu' in d.env.task.casefold():return credit
    header_green=(view.pixel(1100,100)==bytes((20,83,45))
                  or any(green(view,x,y) for y in (95,100,105) for x in range(1000,1200,20)))
    if not header_green:return
    if w.kind=='supplier' and w.mail_session and view.pixel(500,288)==bytes((229,231,235)):return supplier

def number(n):
    if isinstance(n,str):
        cleaned=re.sub(r'[.,\s]+','',n.strip())
        if cleaned.isdigit():n=int(cleaned)
    require(type(n)==int and 0<=n<10**14,'Số liệu ngoài phạm vi')
    return n

async def see(s,*actions):
    result=await s.wf.execute(list(actions))
    imgs=safety.pictures(result)
    require(s.wf.history[-1][1]=='OK' and imgs and (not s.wf.remote or len(imgs)==len(s.wf.views)),'Thiếu ảnh xác nhận')
    return imgs

def position(pt):
    require(len(pt)==2 and all(type(n)==int for n in pt) and 0<pt[0]<1280 and 0<pt[1]<800,'Tọa độ không hợp lệ')
    return pt

def reconcile(data):
    vat=number(data['vat'])
    require(vat<=100 and data['invoice'] and data['invoice'].keys()==data['received'].keys(),'Không đủ hai bảng')
    short=[]
    subtotal=billed=0
    for name,fields in data['invoice'].items():
        qty,price,charge=map(number,fields)
        received=number(data['received'][name])
        require(name.strip()==name and 0<len(name)<=100 and qty>=received and charge==qty*price,'Sai hàng hóa hoặc đơn giá')
        if received<qty:short.append((name,qty-received))
        subtotal+=received*price
        billed+=charge
    require(len(short)==1 and billed==number(data['subtotal']),'Thiếu đúng một dòng và khớp tổng tiền hàng')
    return [short[0][0],str(short[0][1]),str(subtotal*(100+vat)//100)]

def _is_blank(img):
    try:
        from PIL import Image,ImageStat
        url=img.get('image_url',{}).get('url','')
        if ',' not in url:return False
        im=Image.open(io.BytesIO(base64.b64decode(url.split(',',1)[1]))).convert('L')
        st=ImageStat.Stat(im)
        return st.extrema[0][1]<=8 or st.stddev[0]<2.0
    except Exception:
        return False

def _ocr_button(rows):
    if not rows:return None
    for row in rows:
        try:
            x,y,text=row
            plain=''.join(c for c in unicodedata.normalize('NFKD',str(text).replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c)).lower()
            if 'luu dap an' in plain and type(x)==int and type(y)==int and 0<x<1280 and 0<y<800:
                return [x,y]
        except (ValueError,TypeError):pass
    return None

async def viewer(s,opening):
    first=safety.pictures(opening)[-1]
    for _ in range(3):
        if not _is_blank(first):break
        first=(await see(s,['wait'],['view']))[-1]
    prompt='Bước này CHỈ tìm tọa độ nút Trang sau/Trang tiếp để lật sang trang 2 (CHƯA cần tính hay trả lời đáp án biểu mẫu cuối). Trả {"next":[x,y]} theo pixel thật trên màn hình 1280x800 (0 < x < 1280, 0 < y < 800; KHÔNG dùng thang chuẩn hóa 0-1000), đặt ready=true khi thấy nút chuyển trang.'
    layout=await s.ask('viewer_next',prompt,[first])
    try:
        pt=position(layout['next'])
    except (ValueError,KeyError,TypeError):
        bad=layout.get('next') if isinstance(layout,dict) else layout
        layout=await s.ask('viewer_next',prompt+f' Lần trước tọa độ {bad} không hợp lệ; phải là pixel thật trong khoảng 0 < x < 1280 và 0 < y < 800.',[first])
        pt=position(layout['next'])
    require(pt[1]<100 or pt[1]>550,'Chưa nhận diện thanh công cụ')
    second=(await see(s,pt))[-1]
    require(second!=first,'Chưa sang trang hai')
    pages=[first,second]
    try:
        third=(await see(s,pt))[-1]
        if third!=second:pages.append(third)
    except ValueError:pass
    ocr_save=_ocr_button(getattr(s.env,'screen_rows',None))
    if not ocr_save:
        ocr_save=_ocr_button(await _ocr_view(s,pages[-1]))
    def valid(x):
        req=('vat','subtotal','invoice','received')
        require(isinstance(x,dict) and all(k in x for k in req),
                'Thiếu trường bắt buộc: '+', '.join(k for k in req if not isinstance(x,dict) or k not in x)+
                '. Phải trả đúng 4 khóa {"vat":...,"subtotal":...,"invoice":{...},"received":{...}}')
        reconcile(x)
        return {k:x[k] for k in req}
    data=await s.pair('invoice_reconcile','Chép 2 bảng với tên hàng nguyên văn và thuế suất, đối chiếu số dòng. Chỉ trả JSON đúng 4 khóa: {"vat":phần_trăm,"subtotal":tiền_hàng_trước_thuế_trên_hóa_đơn,"invoice":{"tên":[lượng_hóa_đơn,đơn_giá,thành_tiền]},"received":{"tên":lượng_nhận_đạt}}. KHÔNG trả tên trường biểu mẫu đích.',pages,valid)
    answer=reconcile(data)
    form_prompt='Bước này CHỈ xác định tọa độ pixel thật trên màn hình 1280x800 (0 < x < 1280, 0 < y < 800; KHÔNG dùng thang 0-1000 và KHÔNG cần tính lại hóa đơn). Đặt ready=true ngay khi thấy ô nhập "Tên mặt hàng nhận thiếu" và nút "Lưu đáp án". Kiểm tra đủ 3 trường theo đúng thứ tự đề. Trả {"first":[x,y],"save":[x,y]}.'
    if ocr_save:
        form_prompt+=f' Gợi ý OCR nút Lưu đáp án tại {ocr_save}.'
    form_hint=''
    for attempt in range(2):
        form=await s.ask('viewer_form',form_prompt+form_hint,[pages[-1]])
        field=position(form['first'])
        button=ocr_save if (attempt==0 and ocr_save) else position(form['save'])
        require(abs(field[1]-button[1])>35,'Vị trí nút Lưu')
        steps=[field]
        for i,value in enumerate(answer):
            if i:steps.append(['key','Tab'])
            steps.extend([['key','Home'],['key','shift+End'],['key','BackSpace'],['key','ctrl+a'],['key','ctrl+k'],['type',value]])
        draft=(await see(s,*steps))[-1]
        if attempt==0 and not ocr_save:
            found=_ocr_button(getattr(s.env,'screen_rows',None))
            if found and abs(field[1]-found[1])>35:button=found
        plan=dict(values=answer,save=button)
        try:
            await s.verify('viewer_draft',plan,pages+[draft],'Tính lại tiền từ số nhận đạt. Kiểm tra 3 ô đã nhập trên ảnh cuối và tọa độ nút Lưu đáp án. Giá trị trả về đều là chuỗi, tiền không dấu chấm.')
            break
        except ValueError as exc:
            if attempt:raise
            ev=getattr(s,'_last_evidence','')
            form_hint=f' Lần kiểm tra bản nháp trước báo lỗi: {str(exc)[:180]}. '+(f'Chi tiết kiểm duyệt: {ev}. ' if ev else '')+'Hãy kiểm tra lại tọa độ first và save.'
    s.book.plan({'form':answer})
    s.reserve(['form'])
    stored=await see(s,button,['view'],['wait'],['view'])
    await s.verify('viewer_saved',dict(values=answer,saved=True),stored,'Chỉ kiểm tra ảnh sau khi lưu: xác nhận đã hiện thông báo "Đã lưu đáp án" và 3 ô hiển thị khớp đúng 3 giá trị chuỗi đã nhập. KHÔNG tính lại hay kiểm tra lại đơn giá từ trí nhớ vì trang hóa đơn không hiển thị ở màn hình này.')
    s.observed(['form'])
    s.env.ui_verified=True

def green(v,x,y):
    r,g,b=v.pixel(x,y)
    return g>90 and g>r*2 and abs(g-b)<25

def form_y(v):
    # Standard mail view appends a row to the sent table after each commit.
    for y in range(448,663):
        if v.red[y*1280+43:y*1280+215]==bytes([118])*172 and v.red[y*1280+287:y*1280+451]==bytes([118])*164:
            if v.red[(y+20)*1280+44:(y+20)*1280+215]==bytes([118])*171:return y+10
    raise ValueError('Không tìm thấy đồng thời hai ô thư')

def _zoom_strip(views,box,scale=3,*,nearest=True):
    from PIL import Image
    x0,y0,x1,y1=box
    sw,sh=int(round((x1-x0)*scale)),int(round((y1-y0)*scale))
    gap=6
    out=Image.new('RGB',(sw,len(views)*sh+gap*max(0,len(views)-1)),(220,220,220))
    resampling=getattr(Image,'Resampling',Image)
    mode=resampling.NEAREST if nearest else resampling.LANCZOS
    for idx,v in enumerate(views):
        im=Image.frombytes('RGB',(1280,720),v.rgb).crop((x0,y0,x1,y1)).resize((sw,sh),mode)
        out.paste(im,(0,idx*(sh+gap)))
    buf=io.BytesIO()
    out.save(buf,format='PNG')
    return {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')}}

async def profiles(s,opening):
    # The session may start in the Inbox. Always obtain the actual ticket table first.
    tickets=(await see(s,[52,104]))[-1]
    rows=plain_rows(s.wf.views[-1])
    require(1<=len(rows)<=6,'Cần xem thêm trang phiếu')
    evidence=['Danh sách yêu cầu',tickets]
    for y in rows:
        detail,back=await see(s,[32,y],['view'],[52,104],['view'])
        require(plain_rows(s.wf.views[-1])==rows,'Danh sách phiếu thay đổi')
        evidence.append(detail)
    inbox=(await see(s,[210,104]))[-1]
    mails=plain_rows(s.wf.views[-1])
    require(1<=len(mails)<=7,'Cần xem thêm trang thư')
    baseline=form_y(s.wf.views[-1])
    evidence.extend(['Hộp thư theo thứ tự hiển thị',inbox])
    for y in mails:
        detail,back=await see(s,[32,y],['view'],[210,104],['view'])
        require(plain_rows(s.wf.views[-1])==mails,'Hộp thư thay đổi')
        evidence.append(detail)
    def valid(x):
        req=('count','messages','tickets','order')
        require(isinstance(x,dict) and all(k in x for k in req),
                'Thiếu trường bắt buộc: '+', '.join(k for k in req if not isinstance(x,dict) or k not in x)+
                '. Phải trả đúng mẫu {"count":...,"messages":[...],"tickets":{...},"order":{"YC-...":1}}')
        desk_mail.profiles(x)
        ids=[f[0] for f in x['tickets'].values()]
        require(isinstance(x['order'],dict),'Trường order phải là object {"mã phiếu": số_dòng}')
        order={k:x['order'][k] for k in ids if k in x['order']}
        require(set(order)==set(ids) and len(order)==len(ids) and all(type(i)==int and 1<=i<=len(rows) for i in order.values())
                and len(set(order.values()))==len(ids),'Sai vị trí phiếu')
        return dict(count=x['count'],messages=sorted(x['messages']),tickets=x['tickets'],order=order)
    facts=await s.pair('profile_scope',desk_mail.SCHEMA['profiles']+' Hộp thư đã gửi phải trống. Phải trả đúng mẫu JSON gốc ở cuối: {"count":<số_nguyên>,"messages":[["KH-...","M-...","email","YYYY-MM-DD HH:MM"]],"tickets":{"KH-...":["YC-...","MST hồ sơ","M-...","MST giấy",bool,"địa chỉ"]},"order":{"YC-...":<số_thứ_tự_dòng_từ_1>}}. KHÔNG trả JSON báo cáo cuối dạng {"KH-...":...} hay {"YC-...":{"ket_qua":...}}.',evidence,valid)
    report,letters,closing,_=desk_mail.profiles(facts)
    require(baseline+24*(len(letters)-1)<663 and len(letters)*2+2*len(closing)+2+s.index<=s.e.max_steps,'Không đủ chỗ hoặc lượt xác nhận')
    s.book.plan({**letters,**closing})
    await s.verify('profile_scope_check',dict(report=report,reply=sorted(letters),close=sorted(closing)),evidence,
                   'Kiểm tra phạm vi độc lập với mọi yêu cầu đang mở, từng thư mới nhất, địa chỉ, MST và con dấu. Phải chưa có phản hồi trước đó.')
    for code,cust in closing.items():
        y=rows[facts['order'][code]-1]
        current,detail=await see(s,[52,104],['view'],[32,y],['view'])
        require(plain_rows(s.wf.views[0])==rows,'Danh sách thay đổi')
        plan=dict(ticket=code,customer=cust,close=[53,357])
        await s.verify('profile_before_close',plan,[current,detail],'Điều kiện duyệt hồ sơ (MST, con dấu) đã được kiểm duyệt độc lập ở bước trước; ở bước này chỉ xác nhận màn hình đang mở đúng yêu cầu còn trạng thái Mở của khách hàng này và nút Đóng yêu cầu nằm tại tọa độ close.')
        s.reserve([code])
        result=await see(s,plan['close'],['view'],[52,104],['view'])
        await s.verify('profile_closed',dict(closed=code),result,'Phải thấy yêu cầu chuyển sang trạng thái đã đóng.')
        s.observed([code])
    ticket_state,mail_state=await see(s,[52,104],['view'],[208,103],['view'])
    require(form_y(s.wf.views[-1])==baseline,'Hộp thư đã thay đổi')
    for i,(key,row) in enumerate(sorted(letters.items())):
        y=form_y(s.wf.views[-1])
        require(y==baseline+24*i,'Số thư đã gửi không khớp')
        draft=await see(s,*desk_mail.fill_steps(row,80,y))
        draft_view=s.wf.views[-1]
        # Step through the narrow two-line textarea one visual line at a time so
        # EVERY line (including lines 2..8) appears in the unclipped top half
        # away from the bottom border that can hide underscores '_'.
        await see(s,['key','ctrl+a'],['key','Left'],['view'],
                  ['key','Down'],['key','Down'],['view'],
                  ['key','Down'],['view'],
                  ['key','Down'],['view'],
                  ['key','Down'],['view'],
                  ['key','Down'],['view'],
                  ['key','Down'],['view'],
                  ['key','Down'],['view'])
        top_views=list(s.wf.views)
        if len(top_views)>=2 and top_views[-1].rgb!=top_views[-2].rgb:
            await see(s,['key','Down'],['view'],['key','Down'],['view'],['key','Down'],['view'],['key','Down'],['view'])
            top_views.extend(s.wf.views)
        uniq_views=[]
        for v in [*top_views,draft_view]:
            if not uniq_views or v.rgb!=uniq_views[-1].rgb:
                uniq_views.append(v)
        box=(605,max(0,y-28),1015,min(720,y+44))
        zooms=[_zoom_strip(uniq_views[k:k+3],box,scale=3) for k in range(0,len(uniq_views),3)]
        expected=dict(reply=row,button=[1032,y])
        draft_prompt='Kiểm tra từng trường bằng ảnh toàn màn hình và các ảnh phóng to 3x (nguyên điểm ảnh) cuộn từng dòng qua ô nội dung (từ trên xuống dưới), đủ 4 nhãn có dấu tiếng Việt, To, mã, tiêu đề, khách hàng và nút Gửi. Bỏ qua con trỏ; lưu ý dòng nằm sát mép dưới khung textarea có thể bị viền dưới che mất nét gạch dưới (_), hãy đọc từng dòng ở ảnh mà dòng đó nằm ở NỬA TRÊN của khung để kiểm tra chính xác dấu gạch dưới (_) (vd. CHAP_NHAN, TU_CHOI, THIEU_DAU, SAI_MST) và dấu tiếng Việt.'
        try:
            await s.verify('profile_draft',expected,[mail_state,*draft,*zooms],draft_prompt)
        except ValueError as exc:
            if 'Kiểm tra giá trị chưa khớp' not in str(exc):raise
            # One clean re-check at 4x pixel-exact zoom when VLM dropped a single glyph (e.g. '_').
            tight=(615,max(0,y-24),995,min(720,y+40))
            zooms_hi=[_zoom_strip(uniq_views[k:k+3],tight,scale=4) for k in range(0,len(uniq_views),3)]
            await s.verify('profile_draft',expected,[mail_state,*draft,*zooms_hi],
                           draft_prompt+' Lần kiểm tra trước sai lệch nhỏ khi chép ký tự; đọc thật kỹ từng dòng ở nửa trên khung trên ảnh phóng to 4x rồi trả đúng nguyên văn.')
        s.reserve([key])
        post=await see(s,[1032,y],['view'])
        mail_state=(await see(s,[210,104]))[-1]
        require(form_y(s.wf.views[-1])==y+24,'Không thấy thêm đúng một thư')
        await s.verify('profile_sent',dict(mail=key,to=row['to'],subject=row['subject'],copies=1),[*post,mail_state],
                       'Đọc bảng Thư đã gửi. Kiểm tra có đúng một dòng khớp mã thư trả lời, người nhận và tiêu đề.')
        s.observed([key])
    await s.verify('profile_final',dict(sent=sorted(letters),closed=sorted(closing)),[tickets,ticket_state,mail_state],
                   'Đối chiếu bảng yêu cầu trước và sau, chỉ đóng đúng các mã đã duyệt. Có đúng từng mã trả lời một lần.')
    s.env.ui_verified=True
    await s.save(report)

async def supplier(s,opening):
    v=s.wf.views[-1]
    rows=[y for y in range(307,620,38) if v.pixel(500,y-19)==bytes((229,231,235))]
    require(2<=len(rows)<=7,'Thiếu bảng thư báo giá')
    req=await see(s,[100,rows[0]],['view'],[322,365],['wait'],['view'],['scroll',720,480,4],['view'],['key','ctrl+1'],[97,168])
    evidence=safety.pictures(opening)[-1:]+req[:-1]
    for y in rows[1:]:
        message=await see(s,[100,y],['view'],['key','End'],['view'],['key','Home'],[97,168])
        evidence.extend(message[:-1])
    outbox=await see(s,[1050,178],['view'],[324,110],['view'])
    evidence.append(outbox[0])
    def valid(x):
        req=('rule','mail','to','date','days','demand','count','quotes')
        require(isinstance(x,dict) and all(k in x for k in req),'Thiếu trường bắt buộc: '+', '.join(k for k in req if not isinstance(x,dict) or k not in x))
        require(x['count']==len(rows)-1,'Thiếu thư báo giá')
        desk_mail.quotes(x)
        return {k:x[k] for k in req}
    data=await s.pair('supplier_quotes',desk_mail.SCHEMA['supplier']+' Xem đủ mọi báo giá. Thư đã gửi phải trống.',evidence,valid)
    rows_calc={}
    report,letters,_,costs=desk_mail.quotes(data,breakdown=rows_calc)
    s.book.plan(letters)
    key,row=next(iter(letters.items()))
    calc_detail=encode({k:dict(cac_kho=v,tong=sum(costs[k])) for k,v in rows_calc.items()})
    await s.verify('supplier_calc',dict(report=report,goods=costs,reply=key),evidence,
                   'Kiểm tra từng nhà cung cấp theo bảng tính độc lập TỪNG KHO (KHÔNG gộp số kiện giữa các kho để xét chiết khấu): '+calc_detail+'. goods là mảng tổng tiền hàng sau giảm cộng phí của từng kho theo thứ tự trong thư. Kiểm tra chưa trả lời.')
    await see(s,[1154,180])
    v=s.wf.views[-1]
    require(green(v,865,598) or green(v,817,598),'Chưa thấy nút Gửi')
    draft=await see(s,*desk_mail.fill_steps(row,552,242))
    await s.verify('supplier_draft',dict(reply=row,button=[849,598]),[req[0],*draft],
                   'Đọc lại đầy đủ người nhận, mã thư, tiêu đề, 3 dòng nội dung, tọa độ nút Gửi.')
    s.reserve([key])
    sent=await see(s,[849,598],['view'],['wait'],[1050,177],['view'])
    require(s.wf.views[-1].pixel(500,312)==bytes((229,231,235)) and s.wf.views[-1].pixel(500,350)!=bytes((229,231,235)),'Chưa xác nhận đúng một dòng đã gửi')
    await s.verify('supplier_sent',dict(mail=key,to=row['to'],subject=row['subject'],sent=True),sent,
                   'Kiểm tra đã gửi thành công đúng thư trong ứng dụng, không còn hộp thoại yêu cầu xác nhận.')
    s.observed([key])
    s.env.ui_verified=True
    await s.save(report)

def _plain(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(text).replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c)).lower().split())

def credit_scope(d,today,*,ocr_orders=None):
    rows=d['orders']
    days=number(d['days'])
    gold_bonus=number(d.get('gold_bonus_pct',0))
    require(0<len(rows)==number(d['count'])<=20 and 0<=days<=365 and 0<=gold_bonus<=50,'Thiếu đơn hoặc quy định')
    times=[]
    norm_rows=[]
    for row in rows:
        require(isinstance(row,(list,tuple)) and len(row) in (4,5),'Sai định dạng dòng đơn hàng')
        order,cust,when,amount=row[:4]
        amt=number(amount)
        require(re.fullmatch(r'DH-\d+',order) and re.fullmatch(r'KH-\d+',cust) and amt>0,'Mã hoặc tiền')
        t=datetime.strptime(when,'%Y-%m-%d %H:%M')
        require(t.date()<=today,'Đơn tương lai')
        times.append(t)
        norm_rows.append([order,cust,when,amt,bool(row[4])] if len(row)==5 else [order,cust,when,amt])
    require(times==sorted(times) and len(set(times))==len(rows)==len({r[0] for r in norm_rows}),'Đơn trùng hoặc chưa rõ thứ tự')
    if ocr_orders and len(ocr_orders)==len(norm_rows):
        bad=[r[0] for r in norm_rows if r[0] not in ocr_orders]
        require(not bad,f'Mã đơn {bad} không khớp bảng hiển thị ({sorted(ocr_orders)}); đọc kỹ từng chữ số trên ảnh')
    out=dict(d)
    out['days']=days
    out['count']=number(d['count'])
    out['orders']=norm_rows
    if 'gold_bonus_pct' in d:out['gold_bonus_pct']=gold_bonus
    if 'prepaid_exempt' in d:out['prepaid_exempt']=bool(d['prepaid_exempt'])
    return out

def account(cust,row,today,days):
    req=('customer','grade','limit','debt','invoices')
    require(isinstance(row,dict) and all(k in row for k in req),'Thiếu trường bắt buộc: '+', '.join(k for k in req if not isinstance(row,dict) or k not in row))
    require(cust==row['customer'] and row['grade'] and isinstance(row['invoices'],dict),'Khách hàng')
    total=0
    late=False
    for inv,record in row['invoices'].items():
        gross,due,applied=record
        gross,applied=number(gross),number(applied)
        require(re.fullmatch(r'HD-\d+',inv) and gross>=applied,'Phân bổ hóa đơn')
        row['invoices'][inv]=[gross,due,applied]
        total+=gross-applied
        if gross>applied and (today-datetime.strptime(due,'%Y-%m-%d').date()).days>days:late=True
    row['debt']=number(row['debt'])
    row['limit']=number(row['limit'])
    today_applied=number(row.get('today_applied',0))
    if 'today_applied' in row:row['today_applied']=today_applied
    require(row['debt']==total or (today_applied>0 and row['debt']==total+today_applied),
            'Tổng hóa đơn trừ tiền phân bổ lệch số dư (nếu có khoản thu đã ghi nhận ngày hôm nay chưa trừ vào dư nợ chốt đầu ngày, ghi tổng đó vào today_applied)')
    return [total,row['limit'],late]

def decide_credit(scope,accounts,today):
    scope=credit_scope(scope,today)
    balances={k:account(k,row,today,scope['days']) for k,row in accounts.items()}
    require(set(balances)=={r[1] for r in scope['orders']},'Thiếu thông tin khách')
    gold_bonus=number(scope.get('gold_bonus_pct',0))
    prepaid_exempt=bool(scope.get('prepaid_exempt',True))
    any_past_due={
        k:any(g>a and (today-datetime.strptime(due,'%Y-%m-%d').date()).days>0 for g,due,a in row['invoices'].values())
        for k,row in accounts.items()
    }
    plan={}
    for row in scope['orders']:
        code,cust,_,amount=row[:4]
        prepaid=bool(row[4]) if len(row)>=5 else False
        previous,limit,late=balances[cust]
        if prepaid and prepaid_exempt:
            plan[code]=dict(customer=cust,previous=previous,amount=amount,reason=None)
            continue
        is_gold='vang' in _plain(accounts[cust]['grade'])
        bonus=gold_bonus if (is_gold and not late and not any_past_due[cust]) else 0
        reason='NO_QUA_HAN' if late else 'VUOT_HAN_MUC' if (previous+amount)*100>limit*(100+bonus) else None
        if not reason:balances[cust][0]+=amount
        plan[code]=dict(customer=cust,previous=previous,amount=amount,reason=reason)
    return plan

def _ocr_point(rows,pattern,*,x_min=0,x_max=1280,y_min=0,y_max=800,rightmost=False):
    hits=[]
    for row in rows or ():
        try:
            bx,by,text=row
            plain=_plain(text)
            if type(bx)==int and type(by)==int and max(1,x_min)<=bx<x_max and y_min<=by<=y_max and re.search(pattern,plain,re.I):
                hits.append([bx,by])
        except (ValueError,TypeError):pass
    if not hits:return None
    return max(hits,key=lambda pt:pt[0]) if rightmost else hits[0]

_SPLIT_OCR=r"""
import csv,io,subprocess,os,json
def read_words(path, *, convert_limit=4, ocr_limit=10):
    pic=subprocess.run(["convert",path,"-resize","175%","-colorspace","Gray","-contrast-stretch","1%x1%","png:-"],
                       timeout=convert_limit,check=True,capture_output=True).stdout
    tsv=subprocess.run(["tesseract","stdin","stdout","-l","vie+eng","--psm","11","tsv"],
            input=pic,capture_output=True,timeout=ocr_limit,check=True,env={**os.environ,"OMP_THREAD_LIMIT":"1"}).stdout
    words=[]
    for r in csv.DictReader(io.StringIO(tsv.decode("utf8","replace")),delimiter="\t",quoting=csv.QUOTE_NONE):
        txt=r.get("text","").strip()
        if not txt or r.get("level")!="5":continue
        x0,y0,w,h=(int(r[k])/1.75 for k in ("left","top","width","height"))
        words.append([round(x0),round(y0),round(x0+w),round(y0+h),txt[:60]])
    lines=[]
    for side in (True,False):
        part=sorted([w for w in words if ((w[0]+w[2])/2<205)==side],key=lambda w:((w[1]+w[3])/2,w[0]))
        cur=[]
        cy=None
        for w in part:
            wy=(w[1]+w[3])/2
            if cy is not None and abs(wy-cy)<=10:cur.append(w)
            else:
                if cur:lines.append(sorted(cur,key=lambda t:t[0]))
                cur=[w];cy=wy
        if cur:lines.append(sorted(cur,key=lambda t:t[0]))
    return lines
"""

async def _ocr_in(s):
    """Run word-box OCR on the current live remote desktop screenshot."""
    from . import screen_reader, queue_ui
    if not getattr(s.env,'screen_ocr',False):
        s.env.screen_ocr=await screen_reader.setup(s.env)
    if not getattr(s.env,'screen_ocr',False):return []
    prog=(queue_ui._TRANSPORT+'\n'+_SPLIT_OCR+
          "import tempfile\n"
          "try:\n"
          "    raw=invoke(None)\n"
          "    with tempfile.NamedTemporaryFile(dir='/tmp',suffix='.png') as f:\n"
          "        f.write(raw);f.flush()\n"
          "        print(json.dumps(read_words(f.name),ensure_ascii=False))\n"
          "except Exception:\n"
          "    print('[]')\n")
    try:
        lines=await s.script(prog,seconds=20)
        return lines if isinstance(lines,list) else []
    except (ValueError,TypeError,RuntimeError,OSError,TimeoutError):
        return []

def _ocr_find(lines,pattern,*,x_min=0,x_max=1280,y_min=85,y_max=720,rightmost=False):
    """Find exact center of phrase span matching pattern (case-insensitive) across word-box lines."""
    hits=[]
    for words in lines or ():
        if len(words)==3 and type(words[0])==int and type(words[1])==int and isinstance(words[2],str):
            bx,by,txt=words
            if max(1,x_min)<=bx<x_max and y_min<=by<=y_max and re.search(pattern,_plain(txt),re.I):
                hits.append([bx,by])
            continue
        if not words or not isinstance(words[0],(list,tuple)):continue
        ordered=sorted(words,key=lambda w:w[0])
        parts=[];spans=[];pos=0
        for w in ordered:
            if len(w)<5:continue
            pw=_plain(w[4])
            if not pw:continue
            if parts:pos+=1
            parts.append(pw)
            spans.append((pos,pos+len(pw),w))
            pos+=len(pw)
        joined=' '.join(parts)
        for m in re.finditer(pattern,joined,re.I):
            ms,me=m.span()
            matched=[w for s0,e0,w in spans if e0>ms and s0<me]
            if not matched:continue
            cx=round((min(w[0] for w in matched)+max(w[2] for w in matched))/2)
            cy=round((min(w[1] for w in matched)+max(w[3] for w in matched))/2)
            if max(1,x_min)<=cx<x_max and y_min<=cy<=y_max:
                hits.append([cx,cy])
    if not hits:return None
    return max(hits,key=lambda pt:pt[0]) if rightmost else hits[0]

def _ocr_order_codes(lines,*,x_min=205,y_min=260,y_max=700):
    found=[]
    for words in lines or ():
        if len(words)==3 and type(words[0])==int and type(words[1])==int and isinstance(words[2],str):
            if words[0]>=x_min and y_min<=words[1]<=y_max:
                for m in re.findall(r'\bDH-\d+\b',words[2]):
                    if m not in found:found.append(m)
            continue
        for w in words or ():
            if len(w)<5:continue
            cx=(w[0]+w[2])/2;cy=(w[1]+w[3])/2
            if cx>=x_min and y_min<=cy<=y_max:
                for m in re.findall(r'\bDH-\d+\b',str(w[4])):
                    if m not in found:found.append(m)
    return found

def _blue_buttons(v,*,x_min=220,x_max=500,y_min=90,y_max=685):
    """Detect solid white-on-blue action buttons directly from raw 1280x720 RGB bytes."""
    rgb=getattr(v,'rgb',None)
    if not rgb or len(rgb)!=1280*720*3:return []
    bands=[]
    for y in range(max(0,y_min),min(720,y_max)):
        base=y*1280*3
        xs=[]
        for x in range(max(0,x_min),min(1280,x_max),2):
            i=base+x*3
            r,g,b=rgb[i],rgb[i+1],rgb[i+2]
            if b>166 and b>r+92 and b>g+50:xs.append(x)
        if len(xs)<16 or not 42<=(xs[-1]-xs[0])<=230:continue
        if not bands or y>bands[-1][-1][0]+2:bands.append([])
        bands[-1].append((y,xs[0],xs[-1]))
    out=[]
    for band in bands:
        if 14<=len(band)<=48:
            cx=(min(a[1] for a in band)+max(a[2] for a in band))//2
            cy=(band[0][0]+band[-1][0])//2
            out.append([cx,cy])
    return sorted(out,key=lambda pt:(pt[1],pt[0]))

def _is_classic_credit(v,rows):
    if v is not None and (v.pixel(1100,100)==bytes((20,83,45))
                          or any(green(v,x,y) for y in (95,100,105) for x in range(1000,1200,20))):
        return False
    if _ocr_point(rows,r'cho duyet',x_min=700,y_min=90,y_max=280,rightmost=True):
        return False
    has_side_credit=_ocr_point(rows,r'duyet cong no|don hang',x_min=1,x_max=205,y_min=140,y_max=550)
    has_side_other=_ocr_point(rows,r'khach hang|hoa don|khoan thu',x_min=1,x_max=205,y_min=140,y_max=600)
    if not (has_side_credit and has_side_other):
        return False
    return bool(_ocr_point(rows,r'quy che|pdf',x_min=205,y_min=90,y_max=340)
                and _ocr_point(rows,r'cho duyet',x_min=205,x_max=900,y_min=160,y_max=320))

async def _ocr_view(s,view):
    """Run screen_reader.read_screen on live desktop screenshot without passing huge base64 in argv."""
    from . import screen_reader, queue_ui
    if not getattr(s.env,'screen_ocr',False):
        s.env.screen_ocr=await screen_reader.setup(s.env)
    if not getattr(s.env,'screen_ocr',False):
        s._last_ocr_err='ocr_setup_false'
        return []
    if getattr(s.wf,'remote',False):
        prog=(queue_ui._TRANSPORT+'\n'+screen_reader._FUNCTIONS+
              "import tempfile\n"
              "try:\n"
              "    raw=invoke(None)\n"
              "    with tempfile.NamedTemporaryFile(dir='/tmp',suffix='.png') as f:\n"
              "        f.write(raw);f.flush()\n"
              "        print(json.dumps(read_screen(f.name),ensure_ascii=False))\n"
              "except Exception as e:\n"
              "    print(json.dumps({'err':type(e).__name__+':'+str(e)[:80]}))\n")
    else:
        url=(view or {}).get('image_url',{}).get('url','') if isinstance(view,dict) else ''
        if url.startswith('data:image/png;base64,'):
            b64=url.split(',',1)[1]
            if len(b64)>=60000:
                s._last_ocr_err='b64_too_large'
                return []
            prog=(screen_reader._FUNCTIONS+
                  f"import base64,tempfile\nwith tempfile.NamedTemporaryFile(dir='/tmp',suffix='.png') as f:\n"
                  f"    f.write(base64.b64decode({b64!r}));f.flush()\n"
                  f"    try:print(json.dumps(read_screen(f.name),ensure_ascii=False))\n"
                  f"    except Exception as e:print(json.dumps({{'err':type(e).__name__+':'+str(e)[:80]}}))\n")
        else:
            prog=(screen_reader._FUNCTIONS+
                  "import os,subprocess,tempfile\n"
                  "os.environ['DISPLAY']=':99'\n"
                  "try:\n"
                  "    raw=subprocess.check_output(['import','-window','root','png:-'],timeout=10,stderr=subprocess.DEVNULL)\n"
                  "    with tempfile.NamedTemporaryFile(dir='/tmp',suffix='.png') as f:\n"
                  "        f.write(raw);f.flush()\n"
                  "        print(json.dumps(read_screen(f.name),ensure_ascii=False))\n"
                  "except Exception as e:\n"
                  "    print(json.dumps({'err':type(e).__name__+':'+str(e)[:80]}))\n")
    try:
        rows=await s.script(prog,seconds=20)
        if isinstance(rows,dict) and rows.get('err'):
            s._last_ocr_err=str(rows['err'])[:80]
            return []
        if isinstance(rows,list):
            cleaned=[[x,y,t] for x,y,t in rows if isinstance(x,int) and isinstance(y,int) and 0<=x<1280 and 0<=y<800 and isinstance(t,str)]
            s._last_ocr_err='ok' if cleaned else 'empty_rows'
            if cleaned:s.env.screen_rows=cleaned
            return cleaned
    except (ValueError,TypeError,RuntimeError,OSError,TimeoutError) as exc:
        s._last_ocr_err=type(exc).__name__+':'+str(exc)[:60]
    return []

def _ocr_filter_point(rows,pdf_pt):
    pt=_ocr_point(rows,r'cho duyet',x_min=700,y_min=90,y_max=280,rightmost=True)
    if pt:return pt
    # Handle tesseract --psm 11 splitting 'Chờ' and 'duyệt' into adjacent tokens on the same row.
    tokens=[]
    for row in rows or ():
        try:
            bx,by,text=row
            if type(bx)==int and type(by)==int and 200<=bx<1280 and 90<=by<=280:
                p=''.join(c for c in unicodedata.normalize('NFKD',str(text).replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c)).lower()
                tokens.append((bx,by,p))
        except (ValueError,TypeError):pass
    pairs=[]
    for x1,y1,p1 in tokens:
        if not re.search(r'\bcho\b',p1):continue
        for x2,y2,p2 in tokens:
            if abs(y2-y1)<=12 and 0<x2-x1<=90 and re.search(r'\bduyet\b',p2):
                pairs.append([(x1+x2)//2,(y1+y2)//2])
    distinct=lambda p:not pdf_pt or abs(p[0]-pdf_pt[0])>20 or abs(p[1]-pdf_pt[1])>20
    right_pairs=[p for p in pairs if p[0]>=700]
    if right_pairs:return max(right_pairs,key=lambda p:p[0])
    fb=_ocr_point(rows,r'cho duyet',x_min=200,y_min=90,y_max=280,rightmost=True)
    if fb and distinct(fb):return fb
    left_pairs=[p for p in pairs if distinct(p)]
    if left_pairs:return max(left_pairs,key=lambda p:p[0])
    return None

def _filter_active(s,v,rows=None,flt_pt=None):
    if green(v,974,180):return True
    centers=[]
    if flt_pt and len(flt_pt)==2 and isinstance(flt_pt[0],int) and isinstance(flt_pt[1],int) and flt_pt[0]>=200:
        centers.append((flt_pt[0],flt_pt[1]))
    for row in (rows or getattr(s.env,'screen_rows',None) or getattr(s.wf,'rows',None) or ()):
        try:
            bx,by,text=row
            plain=''.join(c for c in unicodedata.normalize('NFKD',str(text).replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c)).lower()
            if 'cho duyet' in plain and type(bx)==int and type(by)==int and bx>=700 and 80<=by<=280:
                centers.append((bx,by))
        except (ValueError,TypeError):pass
    for bx,by in centers:
        for dx in range(-55,56,5):
            for dy in range(-16,17,4):
                x,y=bx+dx,by+dy
                if 0<=x<1280 and 0<=y<800 and green(v,x,y):return True
    return any(green(v,x,y) for y in (150,165,172,180,188,200,210,220) for x in range(840,1200,8))

async def _credit_classic(s,opening,rows,today):
    today_str=today.strftime('%d/%m/%Y')
    side_pt=(_ocr_point(rows,r'duyet cong no',x_min=1,x_max=205,y_min=140,y_max=550)
             or _ocr_point(rows,r'don hang',x_min=1,x_max=205,y_min=140,y_max=550))
    pdf_pt=_ocr_point(rows,r'quy che|pdf',x_min=205,y_min=90,y_max=340)
    flt_pt=(_ocr_point(rows,r'don cho duyet',x_min=205,x_max=900,y_min=160,y_max=320)
            or _ocr_point(rows,r'cho duyet',x_min=205,x_max=900,y_min=160,y_max=320))
    require(side_pt and pdf_pt and flt_pt,f'Thiếu điều khiển ERP cổ điển [side={side_pt}, pdf={pdf_pt}, flt={flt_pt}]')
    raw_pdf=await see(s,pdf_pt,['wait'],['view'],
                      ['scroll',700,440,4],['view'],
                      ['scroll',700,440,4],['view'],
                      ['scroll',700,440,6],['view'],
                      ['key','ctrl+1'],['wait'],flt_pt,['wait'])
    pdf_imgs=[]
    for im in raw_pdf[:-1]:
        if not pdf_imgs or im!=pdf_imgs[-1]:pdf_imgs.append(im)
    list_img=raw_pdf[-1]
    list_lines=await _ocr_in(s)
    ocr_orders=_ocr_order_codes(list_lines)
    if not ocr_orders:
        fpt2=_ocr_find(list_lines,r'cho duyet',x_min=205,x_max=900,y_min=160,y_max=320)
        if fpt2:
            list_img=(await see(s,fpt2,['wait']))[-1]
            list_lines=await _ocr_in(s)
            ocr_orders=_ocr_order_codes(list_lines)
            flt_pt=fpt2
    ocr_hint=f' Đối chiếu chính xác từng chữ số mã đơn trên ảnh (OCR bảng đang thấy: {ocr_orders}).' if ocr_orders else ''
    scope_prompt=(
        'Đọc toàn bộ quy chế bán chịu (PDF) và danh sách đơn đã lọc "Chờ duyệt công nợ" (ảnh cuối). '
        'Trả JSON đúng mẫu: {"days":ngưỡng_quá_hạn_nghiêm_ngặt_số_nguyên_từ_0,'
        '"gold_bonus_pct":phần_trăm_nới_hạn_mức_hạng_Vàng_hoặc_0,'
        '"prepaid_exempt":true_nếu_đơn_Trả_trước_duyệt_ngay_không_tính_dư_nợ,'
        '"count":tổng_đơn_chờ_duyệt,'
        '"orders":[["DH-...","KH-...","YYYY-MM-DD HH:MM",tiền_đã_gồm_vận_chuyển,la_tra_truoc_bool]]}. '
        'Lưu ý: nếu quy chế quy định hóa đơn quá hạn là hạn thanh toán TRƯỚC hôm nay (đến hạn đúng hôm nay chưa quá hạn) thì days=0. '
        'Theo đúng thứ tự tăng dần giờ đặt, phải thấy tất cả. Kiểm tra chính xác từng chữ số mã đơn DH-... và mã khách KH-... trên ảnh.'
        +ocr_hint
    )
    scope=await s.pair('credit_scope',scope_prompt,[*pdf_imgs,list_img],lambda x:credit_scope(x,today,ocr_orders=ocr_orders))

    async def goto_list(target_oid=None):
        nonlocal side_pt,flt_pt
        await see(s,side_pt,['wait'])
        flines=await _ocr_in(s)
        sp=(_ocr_find(flines,r'duyet cong no',x_min=1,x_max=205,y_min=140,y_max=550)
            or _ocr_find(flines,r'don hang',x_min=1,x_max=205,y_min=140,y_max=550))
        if sp:side_pt=sp
        fpt=(_ocr_find(flines,r'don cho duyet',x_min=205,x_max=900,y_min=160,y_max=320)
             or _ocr_find(flines,r'cho duyet',x_min=205,x_max=900,y_min=160,y_max=320)
             or flt_pt)
        flt_pt=fpt
        imgs=await see(s,fpt,['wait'])
        llines=await _ocr_in(s)
        if not target_oid:return imgs,llines,None
        pat=r'\b'+re.escape(target_oid)+r'\b'
        pt=_ocr_find(llines,pat,x_min=205,x_max=600,y_min=240,y_max=680)
        if pt:return imgs,llines,pt
        for _ in range(3):
            imgs=await see(s,['scroll',700,440,6])
            llines=await _ocr_in(s)
            pt=_ocr_find(llines,pat,x_min=205,x_max=600,y_min=160,y_max=680)
            if pt:return imgs,llines,pt
        return imgs,llines,None

    accounts={}
    details={}
    for i,row in enumerate(scope['orders']):
        oid,cust=row[0],row[1]
        opt=_ocr_find(list_lines,r'\b'+re.escape(oid)+r'\b',x_min=205,x_max=600,y_min=240,y_max=680) if i==0 else None
        if not opt:
            _,list_lines,opt=await goto_list(oid)
        require(opt,f'Không tìm thấy liên kết đơn {oid}')
        detail=(await see(s,opt))[-1]
        details[oid]=detail
        if cust not in accounts:
            dlines=await _ocr_in(s)
            cpt=_ocr_find(dlines,r'\b'+re.escape(cust)+r'\b',x_min=205,x_max=1100,y_min=130,y_max=420)
            require(cpt,f'Không tìm thấy liên kết khách hàng {cust}')
            cust_img=(await see(s,cpt))[-1]
            clines=await _ocr_in(s)
            inv_pt=(_ocr_find(clines,r'hoa don cua khach',x_min=205,y_min=180,y_max=560)
                    or _ocr_find(clines,r'hoa don',x_min=205,y_min=220,y_max=560))
            pay_pt=(_ocr_find(clines,r'khoan thu cua khach',x_min=205,y_min=180,y_max=560)
                    or _ocr_find(clines,r'khoan thu',x_min=205,y_min=220,y_max=560))
            require(inv_pt and pay_pt and abs(inv_pt[0]-pay_pt[0])>25,f'Không tách được liên kết Hóa đơn/Khoản thu của {cust}')
            inv_top,inv_bot,pay_top,pay_bot=await see(s,inv_pt,['wait'],['view'],['scroll',700,480,8],['view'],['key','alt+Left'],['wait'],pay_pt,['wait'],['view'],['scroll',700,480,8],['view'])
            acct_imgs=[detail,cust_img,inv_top]
            if len(s.wf.views)==4:
                if s.wf.views[1].rgb!=s.wf.views[0].rgb:acct_imgs.append(inv_bot)
                acct_imgs.append(pay_top)
                if s.wf.views[3].rgb!=s.wf.views[2].rgb:acct_imgs.append(pay_bot)
            else:
                if inv_bot!=inv_top:acct_imgs.append(inv_bot)
                acct_imgs.append(pay_top)
                if pay_bot!=pay_top:acct_imgs.append(pay_bot)
            def valid(x,c=cust):
                account(c,x,today,scope['days'])
                return x
            acct_prompt=(
                f'Bước này CHỈ trích xuất dữ liệu công nợ của DUY NHẤT khách hàng {cust} đang hiển thị trên ảnh. '
                'Đặt ready=true ngay khi đọc đủ trang Khách hàng, Hóa đơn và Khoản thu của khách này, KHÔNG chờ khách khác và KHÔNG trả JSON da_duyet/tu_choi. '
                'Kiểm kê đủ toàn bộ hóa đơn (kể cả đã trả đủ), ghép TẤT CẢ khoản thu có trạng thái "Đã ghi nhận" đã phân bổ theo mã hóa đơn '
                f'(BAO GỒM CẢ khoản thu đã ghi nhận trong ngày hôm nay {today_str}; KHÔNG tính khoản thu chờ xác nhận/nháp/hủy). '
                'Trả JSON đúng mẫu: {"customer":"KH-...","grade":"hạng","limit":hạn_mức,"debt":dư_nợ_chốt_đầu_ngày_trên_trang_khách,'
                '"today_applied":tổng_khoản_thu_đã_ghi_nhận_phân_bổ_trong_ngày_hôm_nay_hoặc_0,'
                '"invoices":{"HD-...":[tiền_gốc,"YYYY-MM-DD hạn thanh toán",tổng_tiền_đã_phân_bổ_đã_ghi_nhận]}}. '
                'Nếu thiếu trang không suy đoán.'
            )
            accounts[cust]=await s.pair('credit_account',acct_prompt,acct_imgs,valid)

    require(s.index+2*len(scope['orders'])+2<=s.e.max_steps,'Không đủ lượt kiểm tra sau duyệt')
    plan=decide_credit(scope,accounts,today)
    summary_accounts={
        cust:{**info,
              'computed_debt':sum(g-a for g,_,a in info['invoices'].values()),
              'invoices':{
                  inv:{'gross':g,'due':d,'paid':a,'remaining':g-a}
                  for inv,(g,d,a) in info['invoices'].items()
              }}
        for cust,info in accounts.items()
    }
    await s.verify('credit_plan',plan,[list_img,encode(dict(scope=scope,accounts=summary_accounts))],
                   'Kiểm tra giá trị từng đơn, khách hàng và thứ tự theo scope và accounts đã xác minh. Theo Điều 2 quy chế, dư nợ thực tế = computed_debt = tổng remaining (= gross - paid) sau khi trừ MỌI khoản thu đã ghi nhận & phân bổ (kể cả khoản thu trong ngày hôm nay); remaining == 0 là hóa đơn ĐÃ THANH TOÁN, không quá hạn. previous là dư nợ thực tế cộng các đơn bán chịu đã duyệt trước trong lượt này (đơn trả trước không tính dư nợ và duyệt ngay; hạng Vàng không có hóa đơn quá hạn được cộng gold_bonus_pct% hạn mức). reason null nếu duyệt.')
    s.book.plan(plan)

    for oid,item in plan.items():
        _,_,opt=await goto_list(oid)
        require(opt,f'Không tìm thấy liên kết đơn {oid} khi thao tác')
        detail=(await see(s,opt))[-1]
        btns=_blue_buttons(s.wf.views[-1],x_min=220,x_max=560,y_min=220,y_max=685)
        if len(btns)<2:
            await see(s,['scroll',700,440,6])
            btns=_blue_buttons(s.wf.views[-1],x_min=220,x_max=560,y_min=120,y_max=685)
        reason=item['reason']
        if reason:
            dlines=await _ocr_in(s)
            lbl=_ocr_find(dlines,r'ma ly do',x_min=205,x_max=700,y_min=120,y_max=680)
            require(lbl,f'Không tìm thấy nhãn Mã lý do trên đơn {oid}')
            rej_btn=None
            if len(btns)>=2:
                below=[pt for pt in btns if pt[1]>lbl[1]]
                if below:rej_btn=below[0]
            if not rej_btn:
                rej_btn=_ocr_find(dlines,r'tu choi|khong duyet',x_min=205,y_min=lbl[1],y_max=685)
            require(rej_btn,f'Không tìm thấy nút Từ chối trên đơn {oid}')
            inp_pt=[min(max(lbl[0]+280,480),820),lbl[1]]
            confirm=await see(s,inp_pt,['key','ctrl+a'],['type',reason],['view'],rej_btn,['wait'],['view'])
        else:
            require(len(btns)>=1,f'Không tìm thấy nút Duyệt trên đơn {oid}')
            confirm=await see(s,btns[0],['wait'],['view'])
        clines=await _ocr_in(s)
        require(_ocr_find(clines,r'xac nhan thao tac',x_min=205,y_min=85,y_max=480)
                and _ocr_find(clines,r'\b'+re.escape(oid)+r'\b',x_min=205,y_min=85,y_max=580),
                f'Chưa thấy trang Xác nhận thao tác cho đơn {oid}')
        cbtns=_blue_buttons(s.wf.views[-1],x_min=220,x_max=560,y_min=140,y_max=650)
        back_pt=_ocr_find(clines,r'quay lai',x_min=205,y_min=140,y_max=650)
        if len(cbtns)>1 and back_pt:
            cbtns=[pt for pt in cbtns if abs(pt[1]-back_pt[1])<20 and pt[0]<back_pt[0]]
        require(len(cbtns)==1,f'Không xác định được duy nhất nút Xác nhận cho đơn {oid} (found={cbtns})')
        button=cbtns[0]
        target=dict(order=oid,customer=item['customer'],amount=item['amount'],reason=reason,button=button)
        await s.verify('credit_commit',target,[details[oid],detail,*confirm],
                       'Bước này kiểm tra TRƯỚC KHI BẤM nút Xác nhận trên trang "Xác nhận thao tác" (đơn chưa lưu kết quả là ĐÚNG). Kiểm tra hai ảnh chi tiết đầu cùng đúng mã đơn, khách, tiền và còn Chờ duyệt công nợ; ảnh cuối "Xác nhận thao tác" khớp đúng mã đơn, đúng hành động (duyệt khi reason=null; từ chối kèm đúng mã lý do khi reason khác null) và nút màu xanh Xác nhận nằm quanh tọa độ button (sai số vài pixel trên cùng nút vẫn hợp lệ).')
        s.reserve([oid])
        result=await see(s,button,['view'],['wait'],['view'])
        await s.verify('credit_readback',dict(order=oid,approved=not reason,reason=reason),result,
                       'Bước này kiểm tra SAU KHI ĐÃ BẤM nút Xác nhận lưu kết quả cho đơn vừa xử lý (tính hợp lệ theo quy chế/hạn mức và trạng thái Chờ duyệt công nợ ban đầu đã được kiểm duyệt ở bước trước, KHÔNG yêu cầu bảng công nợ hay quy chế trên màn hình này và KHÔNG coi trạng thái Đã duyệt/Từ chối hiện tại là đơn ngoài phạm vi). Chỉ xác minh trên màn hình sau lưu đúng mã đơn, trạng thái đã chuyển sang Đã duyệt (nếu approved=true, reason=null) hoặc Từ chối kèm đúng mã lý do (nếu approved=false).')
        s.observed([oid])

    last,_,_=await goto_list(None)
    await s.verify('credit_none_left',dict(pending=0),last,'Danh sách đã lọc Chờ duyệt công nợ phải trống (0 dòng).')
    s.env.ui_verified=True
    await s.save(dict(da_duyet=[k for k,v in plan.items() if v['reason'] is None],
                      tu_choi={k:v['reason'] for k,v in plan.items() if v['reason']}))

async def credit(s,opening):
    today=datetime.strptime(re.search(r'Hôm nay là ngày (\d\d/\d\d/\d{4})',s.env.task)[1],'%d/%m/%Y').date()
    s._last_ocr_err='preloaded'
    rows=getattr(s.env,'screen_rows',None) or getattr(s.wf,'rows',None) or ()
    open_img=next((x for x in reversed(opening or ()) if isinstance(x,dict) and x.get('type')=='image_url'),None)
    if not rows and (getattr(s.wf,'remote',False) or open_img is not None):
        rows=await _ocr_view(s,open_img)
    if s.wf.views and _is_classic_credit(s.wf.views[-1],rows):
        return await _credit_classic(s,opening,rows,today)
    pdf_pt=_ocr_point(rows,r'quy che|pdf',y_min=90,y_max=320) or [243,220]
    flt_pt=_ocr_filter_point(rows,pdf_pt) or [1110,178]
    pdf=await see(s,pdf_pt,['wait'],['view'],['scroll',700,480,4],['view'],['key','ctrl+1'],flt_pt,['wait'])
    if not _filter_active(s,s.wf.views[-1],rows,flt_pt):
        rows2=await _ocr_view(s,pdf[-1] if pdf else None)
        flt2=_ocr_filter_point(rows2,pdf_pt)
        if flt2 and flt2!=flt_pt:
            pdf[-1]=(await see(s,flt2,['wait']))[-1]
            rows=rows2
            flt_pt=flt2
    top_labels=[f"{r[2][:18]}@{r[0]},{r[1]}" for r in (rows or ()) if len(r)>=3 and isinstance(r[1],int) and 85<=r[1]<=280][:10]
    ocr_err=getattr(s,'_last_ocr_err','none')
    require(_filter_active(s,s.wf.views[-1],rows,flt_pt),f'Chưa lọc đơn chờ duyệt [rows={len(rows)}, pdf={pdf_pt}, flt={flt_pt}, top={top_labels}, err={ocr_err}]')
    scope=await s.pair('credit_scope','Đọc quy chế và danh sách đã lọc. Trả {"days":ngưỡng_quá_hạn_nghiêm_ngặt,"count":tổng_đơn_đang_chờ,"orders":[["DH-...","KH-...","YYYY-MM-DD HH:MM",tiền_đã_gồm_vận_chuyển]]}. Theo đúng thứ tự dòng, phải thấy tất cả. Chỉ khi ưu tiên NO_QUA_HAN rồi VUOT_HAN_MUC, quá hạn đúng ngưỡng và chạm hạn mức vẫn được, cộng dồn đơn duyệt theo giờ.',pdf,lambda x:credit_scope(x,today))
    accounts={}
    details={}
    for i,(oid,cust,stamp,amount) in enumerate(scope['orders']):
        v=s.wf.views[-1]
        require(_filter_active(s,v),'Mất bộ lọc')
        row_y=344+38*i
        target_pt=[105,row_y]
        if row_y>=675:
            opt=None
            for _ in range(4):
                await see(s,['scroll',500,480,4])
                llines=await _ocr_in(s)
                opt=_ocr_find(llines,r'\b'+re.escape(oid)+r'\b',x_min=20,x_max=500,y_min=160,y_max=680)
                if opt:break
            require(opt,f'Không tìm thấy dòng đơn {oid} sau khi cuộn')
            target_pt=opt
        detail=(await see(s,target_pt))[-1]
        details[oid]=detail
        require(green(s.wf.views[-1],1056,200),'Không phải đơn chờ')
        if cust not in accounts:
            pages=await see(s,[320,257],['view'],[925,202],['view'],[125,168],[1028,203],['view'])
            def valid(x):
                account(cust,x,today,scope['days'])
                return x
            accounts[cust]=await s.pair('credit_account','Bước này CHỈ trích xuất dữ liệu công nợ của DUY NHẤT khách hàng '+cust+' đang hiển thị trên ảnh. Đặt ready=true ngay khi đọc đủ các hóa đơn của khách này, KHÔNG chờ các khách khác và KHÔNG trả JSON da_duyet/tu_choi. Kiểm kê đủ toàn bộ hóa đơn, ghép khoản thu đã ghi nhận theo mã hóa đơn. Trả {"customer":"KH-...","grade":"hạng","limit":hạn_mức,"debt":dư_nợ_đầu_ngày,"invoices":{"HD-...":[tiền_gốc,"YYYY-MM-DD hạn thanh toán",tổng_tiền_đã_phân_bổ]}}. Kể cả hóa đơn đã trả đủ. Nếu thiếu trang không suy đoán.',[detail,*pages],valid)
        await see(s,[520,112],[1116,179])
    require(s.index+2*len(scope['orders'])+2<=s.e.max_steps,'Không đủ lượt kiểm tra sau duyệt')
    plan=decide_credit(scope,accounts,today)
    summary_accounts={
        cust:{**info,'invoices':{
            inv:{'gross':g,'due':d,'paid':a,'remaining':g-a}
            for inv,(g,d,a) in info['invoices'].items()
        }}
        for cust,info in accounts.items()
    }
    await s.verify('credit_plan',plan,[pdf[-1],encode(dict(scope=scope,accounts=summary_accounts))],
                   'Kiểm tra giá trị từng đơn, khách hàng và thứ tự theo scope và accounts đã xác minh. Trong accounts.invoices, remaining = gross - paid (remaining == 0 là hóa đơn ĐÃ THANH TOÁN, không quá hạn). previous là dư nợ cộng các đơn đã duyệt trước trong lượt này. reason null nếu duyệt.')
    s.book.plan(plan)
    for oid,item in plan.items():
        require(_filter_active(s,s.wf.views[-1]),'Không có danh sách chờ')
        reason=item['reason']
        detail=(await see(s,[106,344]))[-1]
        require(green(s.wf.views[-1],1056,200),'Đơn không chờ duyệt')
        if reason:
            confirm=await see(s,[1171,202],['view'],[490,303],['key','ctrl+a'],['type',reason])
            button=[840,544]
        else:
            confirm=await see(s,[1082,201])
            button=[847,518]
        require(green(s.wf.views[-1],868,button[1]+9),'Thiếu nút xác nhận')
        target=dict(order=oid,customer=item['customer'],amount=item['amount'],reason=reason,button=button)
        await s.verify('credit_commit',target,[details[oid],detail,*confirm],
              'Bước này kiểm tra TRƯỚC KHI BẤM nút xác nhận (đơn vẫn đang ở trạng thái Chờ duyệt công nợ là ĐÚNG, chưa yêu cầu đã chuyển trạng thái). So hai ảnh chi tiết phải cùng mã đơn, khách, tiền và còn chờ. Kiểm tra hộp thoại và nút xác nhận nằm quanh tọa độ button (sai số vài pixel trên cùng nút vẫn hợp lệ), lý do đúng chữ, null khi duyệt.')
        s.reserve([oid])
        result=await see(s,button,['view'],['wait'],['view'])
        await s.verify('credit_readback',dict(order=oid,approved=not reason,reason=reason),result,
                       'Bước này kiểm tra SAU KHI ĐÃ BẤM nút xác nhận lưu kết quả cho đơn vừa xử lý (tính hợp lệ theo quy chế/hạn mức và trạng thái Chờ duyệt công nợ ban đầu đã được kiểm duyệt ở bước trước, KHÔNG yêu cầu bảng công nợ hay quy chế trên màn hình này và KHÔNG coi trạng thái Đã duyệt/Từ chối hiện tại là đơn ngoài phạm vi). Chỉ xác minh trên màn hình sau lưu đúng mã đơn, trạng thái đã chuyển sang Đã duyệt (nếu approved=true, reason=null) hoặc Từ chối kèm đúng mã lý do (nếu approved=false).')
        s.observed([oid])
        last=await see(s,[525,110],[1116,179])
    await s.verify('credit_none_left',dict(pending=0),last,'Danh sách đã lọc Chờ duyệt công nợ phải trống.')
    s.env.ui_verified=True
    await s.save(dict(da_duyet=[k for k,v in plan.items() if v['reason'] is None],
             tu_choi={k:v['reason'] for k,v in plan.items() if v['reason']}))
