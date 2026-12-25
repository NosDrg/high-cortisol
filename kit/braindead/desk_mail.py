"""Read visible desktop evidence, compute drafts, then verify each save separately."""
from __future__ import annotations
import json,re
from datetime import datetime
from .special import _tool
from .report_shape import strict_json

VENDOR=r'NCC-[A-Z0-9]+(?:-[A-Z0-9]+)*'
def need(valid,msg):
    if not valid:raise ValueError(msg)

def code(value,pattern):
    need(isinstance(value,str) and re.fullmatch(pattern,value),'Kiểm tra mã, MST hoặc địa chỉ thư')
    return value

def integer(value,minimum=0):
    if isinstance(value,str):
        cleaned=re.sub(r'[.,\s]+','',value.strip())
        if cleaned.isdigit():value=int(cleaned)
    need(type(value)==int and minimum<=value<10**13,'Cần số nguyên hợp lệ')
    return value

def draft(mail,to,subject,body):
    return dict(mail=code(mail,r'M-\d+'),to=code(to,r'[\w.+-]+@[\w.-]+\.[\w-]+'),subject=subject,body=body)

def quotes(data,*,breakdown=None):
    """Per-warehouse full packs, discount, then freight. Require this policy explicitly."""
    req=('rule','mail','to','date','days','demand','count','quotes')
    need(isinstance(data,dict) and all(k in data for k in req),
         'Thiếu trường bắt buộc: '+', '.join(k for k in req if not isinstance(data,dict) or k not in data))
    need(data['rule']=='packs_per_warehouse_net',f'Trường rule={data["rule"]!r} không hợp lệ, cần "packs_per_warehouse_net"')
    today=datetime.strptime(data['date'],'%Y-%m-%d').date()
    days=integer(data['days'],1)
    warehouses=data['demand']
    need(isinstance(warehouses,list) and 0<len(warehouses)<=30,'Trường demand phải là mảng số lượng theo kho')
    offers=data['quotes']
    need(isinstance(offers,dict) and offers and len(offers)==integer(data['count'],1),'Trường quotes phải có đúng count báo giá')
    costs={}
    rejected={}
    for vendor,fields in offers.items():
        code(vendor,VENDOR)
        need(isinstance(fields,list) and len(fields)==10,f'Báo giá {vendor} phải có đúng 10 phần tử')
        pack,price,threshold,pct,fee,free,lead,end,signed,sealed=fields
        pack,price,threshold=integer(pack,1),integer(price,1),integer(threshold,1)
        pct,fee,free,lead=integer(pct),integer(fee),integer(free),integer(lead)
        need(pct<100 and type(signed)==type(sealed)==bool,f'Báo giá {vendor}: kiểm tra tỷ lệ giảm, chữ ký và dấu')
        expiry=datetime.strptime(end,'%Y-%m-%d').date()
        if expiry<today:rejected[vendor]='HET_HIEU_LUC'
        elif not signed or not sealed:rejected[vendor]='THIEU_DAU_CHU_KY'
        elif lead>days:rejected[vendor]='QUA_HAN_GIAO'
        else:
            costs[vendor]=[]
            for index,qty in enumerate(warehouses,1):
                n=(integer(qty,1)+pack-1)//pack
                rate=pct if n>=threshold else 0
                net,frac=divmod(n*price*(100-rate),100)
                need(not frac,'Cần quy tắc làm tròn tiền')
                freight=fee if net<free else 0
                costs[vendor].append(net+freight)
                if breakdown is not None:
                    breakdown.setdefault(vendor,[]).append(dict(kho=index,nhu_cau=qty,so_kien=n,
                        nguong_kien=threshold,giam_phan_tram=rate,tien_sau_giam=net,
                        nguong_mien_phi=free,phi_giao=freight,thanh_tien=net+freight))
    need(costs,'Không có báo giá hợp lệ')
    total,winner=min((sum(values),key) for key,values in costs.items())
    report=dict(de_xuat=winner,tong_gia_tri=total,bi_loai=rejected)
    excluded=', '.join(sorted(rejected)) or 'Không'
    body=f'Nhà cung cấp đề xuất: {winner}\nTổng giá trị: {total} đồng\nBáo giá bị loại: {excluded}'
    msg=draft(data['mail'],data['to'],'Re: Tờ trình đề xuất nhà cung cấp',body)
    return report,{msg['mail']:msg},{},costs

def profiles(data):
    req=('count','messages','tickets')
    need(isinstance(data,dict) and all(k in data for k in req),
         'Thiếu trường gốc '+', '.join(k for k in req if not isinstance(data,dict) or k not in data)+
         '. Phải trả đúng mẫu {"count":...,"messages":[...],"tickets":{...}}')
    tickets=data['tickets']
    need(isinstance(tickets,dict) and tickets and len(tickets)==integer(data['count'],1),'Thiếu hồ sơ trong phạm vi')
    latest={}
    seen=set()
    for message in data['messages']:
        customer,mail,to,stamp=message
        code(mail,r'M-\d+')
        need(customer in tickets and mail not in seen,'Mã thư trùng hoặc ngoài phạm vi')
        seen.add(mail)
        when=datetime.strptime(stamp,'%Y-%m-%d %H:%M')
        if customer in latest:
            need(latest[customer][0]!=when,'Trùng thời gian nhận thư')
            if latest[customer][0]>when:continue
        latest[customer]=when,mail,to
    need(latest.keys()==tickets.keys(),'Đọc đủ thư mới nhất từng khách')
    customers,letters,close={},{},{}
    ids=set()
    for customer,fields in tickets.items():
        ticket,current,source,tax,sealed,address=fields
        code(customer,r'KH-\d+')
        code(ticket,r'[A-Z]+-\d+')
        for number in (current,tax):code(number,r'\d{10}(?:-?\d{3})?')
        _,mail,to=latest[customer]
        need(source==mail and ticket not in ids and type(sealed)==bool,'Sai phiên bản thư, dấu hoặc lặp phiếu')
        ids.add(ticket)
        reason='THIEU_DAU' if not sealed else 'SAI_MST' if current!=tax else None
        if reason:address=None
        else:
            need(isinstance(address,str) and 0<len(address.strip())<=500 and not re.search(r'[\x00-\x1f]',address),
                 'Đọc địa chỉ trên giấy mới nhất')
            close[ticket]=customer
        status='TU_CHOI' if reason else 'CHAP_NHAN'
        customers[customer]=dict(ket_qua=status,reason_code=reason,dia_chi_moi=address)
        body=(f'Kết quả cập nhật: {status}\nMã khách hàng: {customer}\nMã lý do: {reason or "KHONG"}'
              f'\nĐịa chỉ mới: {address or "Không"}')
        letters[mail]=dict(draft(mail,to,'Re: Cập nhật hồ sơ '+customer,body),customer=customer)
    return dict(khach_hang=customers),letters,close,{}

def fill_steps(row,x,y,body_only=False):
    fields=[row[k] for k in ('to','subject','mail','body')]
    steps=[[x,y]]
    for i,field in enumerate(fields[-1:] if body_only else fields):
        if i:steps.append(['key','Tab'])
        steps.extend([['key','ctrl+a'],['type',field]])
    return steps+[['view']]

SCHEMA={
 'supplier':('Đọc thư yêu cầu và quy chế. Khi làm tròn lên từng kho, chiết khấu rồi tính phí theo tiền sau giảm, dùng '
             '{"rule":"packs_per_warehouse_net","mail":"M-...","to":"email trưởng phòng","date":"YYYY-MM-DD",'
             '"days":hạn_giao,"demand":[số_chiếc_từng_kho],"count":số_báo_giá,"quotes":{"NCC-...":'
             '[chiếc_mỗi_kiện,đồng_mỗi_kiện,ngưỡng_số_kiện,phần_trăm_giảm,phí,ngưỡng_miễn,ngày_giao,'
             '"YYYY-MM-DD hết hạn",có_chữ_ký_bool,có_dấu_đỏ_bool]}}. Chỉ dùng khi quy định và mã lý do khớp.'),
 'profiles':('Chép dữ liệu gốc, không dùng địa chỉ cũ. {"count":số_yêu_cầu_cập_nhật_đang_mở,'
             '"messages":[["KH-...","M-...","email","YYYY-MM-DD HH:MM"] gồm cả thư cũ cùng khách],'
             '"tickets":{"KH-...":["mã phiếu","MST hồ sơ","M-... thư có giấy mới nhất","MST trên giấy",'
             'có_dấu_đỏ_bool,"địa chỉ trên giấy"]}}. Bỏ yêu cầu không liên quan, giữ số 0 đầu MST.')
}
def tools(kind):
    pos={'x':{'type':'integer'},'y':{'type':'integer'}}
    return [
        _tool('plan_desk_mail','Lập phương án từ ảnh, chưa ghi. '+SCHEMA[kind],
              {'data':{'type':'string','description':'Chuỗi JSON đầy đủ'}},['data']),
        _tool('fill_reply','Điền 4 trường thư bằng Tab từ ô Người nhận tại x,y. Chưa bấm gửi. '
              'Nếu đã điền sẵn đúng người, tiêu đề và mã, dùng body_only=true và x,y ở ô nội dung.',
              {**pos,'mail':{'type':'string'},'body_only':{'type':'boolean'}},['mail','x','y']),
        _tool('save_desk','Sau khi kiểm tra ảnh, bấm đúng nút Gửi hoặc Lưu tại x,y. key là mã M-... vừa điền '
              'hoặc tickets để lưu bảng phiếu đã chọn. Chỉ dùng confirm=true nếu xuất hiện trang Xác nhận thao tác riêng.',
              {**pos,'key':{'type':'string'},'confirm':{'type':'boolean'}},['key','x','y'])]

class Session:
    def __init__(self,kind):
        self.kind=kind
        self.report=None
        self.letters={}
        self.close={}
        self.tickets={}
        self.attempted=set()
        self.confirmations=set()
        self.filled=None
        self.last=None
        self.body_only=False
        self.sources=[]
        self.evidence=None
        self.outbox=None
        self.receipts={}
        self.drafts={}
        self.readback=False
        self.repeats=0
        self.last_read=None

    def plan(self,args):
        need(self.evidence is None,'Không thay dữ liệu đã chốt từ ảnh')
        need(not self.attempted,'Đã có thao tác lưu. Không đổi phạm vi hay gửi lại.')
        self.report=self.filled=None
        self.letters,self.close,self.tickets={},{},{}
        self.drafts.clear()
        data=strict_json(args['data'])
        self.report,self.letters,self.close,costs=(quotes if self.kind=='supplier' else profiles)(data)
        if self.kind=='profiles':self.tickets={k:fields[0] for k,fields in data['tickets'].items()}
        return 'Phương án chưa ghi. '+json.dumps(dict(report=self.report,letters=self.letters,
            close=self.close,by_warehouse=costs),ensure_ascii=False)

    def pending(self):
        return (set(self.letters)|({'tickets'} if self.close else set()))-self.attempted

    def matches(self,report,observed):
        from .queue_ui import mail_readback
        if not self.report or not self.readback or self.pending() or report!=self.report or not isinstance(observed,dict):return False
        def recipient(row,key):
            return (isinstance(row,dict) and row.get('mail')==key and isinstance(row.get('to'),str)
                    and row['to'].casefold()==self.letters[key]['to'].casefold())
        if self.kind=='supplier':
            if not recipient(observed,next(iter(self.letters))):return False
            stripped={k:v for k,v in observed.items() if k!='to'}
        else:
            if observed.keys()!=self.tickets.keys():return False
            for key,msg in self.letters.items():
                customer=msg['customer']
                actual=observed[customer]
                if not recipient(actual,key) or actual.get('ticket')!=self.tickets[customer]:return False
            stripped={k:{f:v for f,v in row.items() if f not in ('to','ticket')} for k,row in observed.items()}
        return mail_readback(self.kind,report,stripped)

    def verify_button(self,args):
        key=args['key']
        confirm=args.get('confirm',False)
        need(type(confirm)==bool and self.report and (key in self.letters or key=='tickets' and self.close),
             'Chưa có phương án cho thao tác này.')
        if confirm:
            need(not self.filled and key==self.last and key in self.attempted-self.confirmations,
                 'Không có bước xác nhận riêng đang chờ.')
        else:
            need(key in self.pending() and (key=='tickets' and not self.filled or key==self.filled),
                 'Đã thử lưu hoặc chưa điền đúng thư. Đọc lại, không gửi trùng.')
        return key,confirm

    def review_source(self):
        """Rebuild the plan from the captured input before authorizing any write."""
        if self.evidence is None:return ''
        from .lifecycle import encode
        rows={}
        if self.kind=='supplier':
            report,letters,close,costs=quotes(self.evidence,breakdown=rows)
            source=('Đối chiếu thư yêu cầu, quy chế và từng báo giá trên ảnh. Các cột của quotes lần lượt là '
                    'chiếc/kiện, giá/kiện, ngưỡng kiện, % giảm, phí giao, ngưỡng miễn, ngày giao, hạn, ký, dấu. '
                    'Mỗi kho là một phép tính độc lập theo thứ tự nhu cầu trong thư. So số kiện của CHÍNH kho đó '
                    'với ngưỡng giảm. Dưới ngưỡng giữ nguyên giá. Chỉ xét miễn phí theo tiền sau giảm của cùng kho. '
                    'Cộng thành tiền các kho sau cùng. Xác minh từng đầu vào, đơn vị, chữ ký, dấu và điều kiện '
                    'trên ảnh trước khi dùng bảng tính. Nếu quy chế hay bất cứ ô nào khác ảnh, trả conflict.\n'
                    'Bảng tính theo kho và tổng của từng nhà cung cấp hợp lệ\n'+
                    json.dumps({k:dict(cac_kho=v,tong=sum(costs[k])) for k,v in rows.items()},ensure_ascii=False)+'\n')
        else:
            report,letters,close,_=profiles(self.evidence)
            source=('Đối chiếu phiếu gốc, thời điểm thư mới nhất, MST, dấu đỏ và địa chỉ trên giấy. '
                    'Mỗi dòng tickets gồm phiếu, MST hiện tại, mã thư mới nhất, MST trên giấy, dấu, địa chỉ.\n')
        need(encode([report,letters,close])==encode([self.report,self.letters,self.close]),
             'Phương án khác dữ liệu đã đọc, chưa được lưu')
        return source+'Bản chép để kiểm tra với ảnh gốc\n'+json.dumps(self.evidence,ensure_ascii=False)+'\n'

    def check_observation(self,args,raw):
        """Require an independent transcription of the visible action, even on match."""
        key,_=self.verify_button(args)
        self.review_source()
        seen=strict_json(raw)
        if key=='tickets':
            return (isinstance(seen,dict) and set(seen)=={'close'} and isinstance(seen['close'],list)
                    and sorted(seen['close'])==sorted(self.close))
        msg=self.letters[key]
        expected=dict(mail=key,to=msg['to'])
        if self.kind=='supplier':
            expected.update(de_xuat=self.report['de_xuat'],tong_gia_tri=self.report['tong_gia_tri'])
        else:
            customer=msg['customer']
            expected.update(customer=customer,ket_qua=self.report['khach_hang'][customer]['ket_qua'])
        from .lifecycle import encode
        return encode(seen)==encode(expected)

    def approval(self,args,*,recheck=False):
        key,confirm=self.verify_button(args)
        evidence=self.review_source()
        payload=dict(button=args)
        if key=='tickets':
            scope=('Chỉ kiểm nút Lưu phiếu. Đọc bảng ban đầu và ảnh cuối. Chọn đúng tất cả phiếu được chấp nhận '
                   'chuyển từ MP sang DO, giữ nguyên các phiếu còn lại. Phiếu chưa lưu. '
                   'Soạn thư, gửi thư và xuất tệp là các bước sau, mỗi bước có lượt kiểm riêng. '
                   'Không yêu cầu ảnh biểu mẫu hoặc thư đi tại đây. ')
            payload.update(close=self.close,khach_hang=self.report['khach_hang'])
            schema='Chép đúng các mã phiếu được chọn trên ảnh cuối vào decision_json theo mẫu {"close":["YC-..."]}.'
        else:
            scope=('Chỉ kiểm xác nhận gửi trên trang Xác nhận thao tác riêng. Đối chiếu cả bản nháp trước đó. '
                   if confirm else 'Chỉ kiểm thao tác lưu hoặc gửi bản nháp hiện tại. ')
            scope+=('So người nhận, tiêu đề, mã thư mới nhất của người yêu cầu và từng dòng có dấu với ảnh. '
                    'Tránh gửi trùng. Chưa cần bằng chứng đã gửi, các thư khác và tệp kết quả sẽ được kiểm riêng. ')
            payload.update(reply=self.letters[key],subject_rule='Giữ tiêu đề trả lời tự điền đúng thư gốc'
                           if self.body_only else 'Đúng tiêu đề đã lập')
            if self.kind=='supplier':
                payload.update(report=self.report)
                schema=('decision_json chỉ có mail, to, de_xuat, tong_gia_tri (số nguyên đồng). '
                        'Chép giá trị đang hiển thị trên tờ trình, không thay bằng giá tự ước tính.')
            else:
                schema='decision_json chỉ có mail, to, customer (mã KH-...), ket_qua. Chép từ bản nháp trên ảnh.'
        if recheck:
            scope=('Kiểm lại độc lập trên ảnh mới. Chưa bấm nút. Giữ nguyên yêu cầu về căn cứ, '
                   'trả conflict nếu còn sai và unknown nếu thiếu dữ liệu. ')+scope
        return (scope+'\n'+evidence+'Thao tác cần kiểm trên ảnh cuối\n'+json.dumps(payload,ensure_ascii=False)
                +'\n'+(schema if self.evidence is not None else 'Thiếu căn cứ thì trả unknown.'))

    def hint(self,left):
        if not self.report:
            return ('Gộp đọc theo ảnh. Mở thư trưởng phòng rồi PDF, dùng ctrl+1 về tab thư, alt+Left về danh sách. '
                    'Mở lần lượt các mã báo giá, ảnh ở ngay trong thư. Dùng view rồi alt+Left sau mỗi thư. '
                    'Ghi số liệu từng NCC vào note. ' if self.kind=='supplier' else
                    'Trong bảng Phiếu yêu cầu đọc MST ngay tại cột Nội dung, MP là mở. Không kéo hoặc mở từng phiếu khi bảng đã đủ. '
                    'Từ hộp thư bấm mã thư mới nhất, xem giấy ngay dưới nội dung, view rồi alt+Left. Gộp nhiều khách một lượt. ') + (
                    'Chỉ đọc, chưa lưu. Đọc đủ ảnh thì gọi plan_desk_mail. Dành ít nhất nửa số bước để lưu và đối chiếu.')
        todo=sorted(self.pending())
        if self.filled:
            return 'Kiểm ảnh vừa điền và bấm save_desk với key='+self.filled+'. Chưa chắc thì xem lại, không bấm gửi bằng work_queue.'
        hint='Còn cần thao tác '+str(todo)+'. '
        if self.last in self.attempted-self.confirmations:
            hint+='Nếu vừa hiện trang Xác nhận thao tác riêng, kiểm kỹ rồi gọi save_desk key='+self.last+' confirm=true. '
        if 'tickets' in todo:
            hint+='Chỉ đổi MP thành DO ở cột TT trên từng dòng '+str(self.close)+'. Chụp bảng trước, dùng save_desk key=tickets để Lưu rồi kiểm tra. '
        if any(m in todo for m in self.letters):
            hint+='Mở hộp thư, End để xem form Soạn thư hoặc Trả lời ở cuối trang. Dùng fill_reply khi thấy ô. '
        if not todo:
            hint+='Dùng work_queue mở lại hộp thư đã gửi và bảng phiếu, kiểm đủ từng mã, không gửi lại. '
            if self.readback:hint+='Khi trạng thái khớp, gọi write_json với '+json.dumps(self.report,ensure_ascii=False)
        if left<=5:hint+=' Dành hai bước cuối để xác minh và xuất báo cáo.'
        return hint

    async def call(self,wf,fn,args):
        from .queue_ui import validate,label
        try:
            if fn=='plan_desk_mail':return self.plan(args)
            if fn=='fill_reply':
                key=args['mail']
                need(key in self.letters and key in self.pending() and self.filled in (None,key),'Thư chưa có kế hoạch hoặc đã thử gửi')
                only=args.get('body_only',False)
                need(type(only)==bool,'Sai chế độ điền')
                steps=fill_steps(self.letters[key],args['x'],args['y'],only)
                validate(steps,True)
                self.filled=None
                self.last=None
                self.body_only=only
                result=await wf.execute(steps)
                if isinstance(result,list) and wf.history[-1][1]=='OK' and wf.history[-1][0]==len(steps):
                    self.filled=key
                    self.drafts[key]=result[-1]
                    result.insert(0,label('Kiểm tra 4 trường trước khi bấm Gửi hoặc Lưu.'))
                return result
            if fn=='save_desk':
                key,confirm=self.verify_button(args)
                steps=[[args['x'],args['y']],['view']]
                validate(steps,True)
                (self.confirmations if confirm else self.attempted).add(key)
                self.last=key
                self.filled=None
                self.readback=False
                result=await wf.execute(steps)
                if isinstance(result,list) and result[-1].get('type')=='image_url':
                    self.receipts[key]=result[-1]
                return result
        except (TypeError,ValueError,KeyError,IndexError,AttributeError,RecursionError,RuntimeError,OSError,TimeoutError) as exc:
            return ('Chưa xác minh. Không gửi lại. Đọc lại ảnh. ' if fn=='save_desk' else 'Kiểm tra dữ liệu và biểu mẫu. ')+(
                str(exc)[:180] if type(exc)==ValueError else 'Cần đủ trường như mô tả.')
