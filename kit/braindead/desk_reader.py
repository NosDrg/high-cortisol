"""Read a supported desktop through screenshots and mouse/keyboard only.

Group navigation locally. Every save, any separate confirmation, and the final
report still go through the ordinary isolated model review in safety.Gate.
"""
from __future__ import annotations
from collections import Counter
import asyncio,json,time
from .desk_mail import need
from .desk_pixels import one

ERRORS=(ValueError,TypeError,IndexError,KeyError,AttributeError,RuntimeError,OSError,TimeoutError)

def choose_messages(inbox,rows):
    scope={}
    messages=[]
    for ticket,(pair,opened,point) in rows.items():
        if not opened or not pair:continue
        customer,mst=pair
        need(customer not in scope,'Trùng mã khách trên bảng phiếu')
        found=[(v['stamp'],mail,v['sender']) for mail,v in inbox.items() if v['customer']==customer]
        need(found and len(set(x[0] for x in found))==len(found),'Thiếu thư hoặc trùng thời điểm')
        scope[customer]=[ticket,mst,max(found)[1]]
        messages.extend([[customer,m,to,tm] for tm,m,to in found])
    need(0<len(scope)<=4,'Chưa chốt được danh sách phiếu')
    return scope,messages

class Reader:
    def __init__(self,wf,original):
        self.wf=wf
        self.desk=wf.mail_session
        self.kind=self.desk.kind
        self.sources=[original]
        self.rows={}
        self.sent={}
        self.verified=[]
        self.diag={'layout':self.kind,'reviews':[]}
        self.waiting=None
        self.rechecks=0
        self.rejected=None
        self.rechecked=set()
        self.plan=None

    async def look(self,steps):
        result=await self.wf.execute(steps)
        images=[im for im in result if isinstance(im,dict) and im.get('type')=='image_url']
        need(self.wf.views and len(images)==len(self.wf.views),'Thiếu ảnh hoặc thao tác chưa thực hiện đủ')
        return list(zip(self.wf.views,images))

    async def view(self,*steps):
        return (await self.look(list(steps)+[['view']]))[-1]

    async def mail_pages(self,inbox,keys):
        # Page headers and senders, not coordinates, identify the attached document.
        keys=list(keys)
        for pos in range(0,len(keys),3):
            batch=keys[pos:pos+3]
            seq=[]
            for mail in batch:
                seq.extend([inbox[mail]['point'],['view'],['key','alt+Left']])
            pages=await self.look(seq)
            need(len(pages)==len(batch)+1 and pages[-1][0].layout(self.kind),'Chưa trở về đúng hộp thư')
            for key,(page,image) in zip(batch,pages):
                parser=page.certificate if self.kind=='profiles' else page.quote
                try:row=await asyncio.to_thread(parser,key,inbox[key])
                except ValueError:
                    # One read-only recovery. Do not assign a stale frame to another mail.
                    current=pages[-1][0]
                    need(current.layout(self.kind),'Hộp thư không còn hiển thị')
                    retry=await self.look([inbox[key]['point'],['wait'],['view'],['key','alt+Left']])
                    need(len(retry)==2 and retry[-1][0].layout(self.kind),'Thiếu trang chi tiết')
                    page,image=retry[0]
                    parser=page.certificate if self.kind=='profiles' else page.quote
                    row=await asyncio.to_thread(parser,key,inbox[key])
                self.sources.append(image)
                yield key,row

    async def collect(self,initial):
        inbox=await asyncio.to_thread(initial.inbox,self.kind)
        if self.kind=='supplier':
            initial.empty_supplier_outbox()
            mail=one([k for k,v in inbox.items() if v['policy']])
            need(1<len(inbox)<=7,'Chưa xác minh số báo giá')
            page,img=await self.view(inbox[mail]['point'])
            data=await asyncio.to_thread(page.request,mail,inbox[mail])
            self.sources.append(img)
            policy,img=await self.view([393,415],['wait'],['wait'])
            if not policy.policy():policy,img=await self.view(['wait'])
            need(policy.policy(),'Quy chế chưa hiện đủ trên màn hình')
            self.sources.append(img)
            page,_=await self.view(['key','ctrl+1'],['key','alt+Left'],['key','Home'])
            need(page.layout(self.kind),'Không trở lại hộp thư sau quy chế')
            offers={}
            async for key,(vendor,fields) in self.mail_pages(inbox,[k for k in inbox if k!=mail]):
                need(vendor not in offers,'Hai báo giá cùng mã')
                offers[vendor]=fields
            data.update(rule='packs_per_warehouse_net',count=len(inbox)-1,quotes=offers)
        else:
            need(not initial.sent(self.kind),'Hộp thư đã có giao dịch, cần đối chiếu trước')
            tickets,img=await self.view([186,147])
            self.sources.append(img)
            self.rows=await asyncio.to_thread(tickets.tickets)
            scope,messages=choose_messages(inbox,self.rows)
            page,_=await self.view([310,147])
            need(page.layout(self.kind),'Chưa mở lại danh sách thư')
            selected={row[2]:customer for customer,row in scope.items()}
            tickets={}
            async for key,cert in self.mail_pages(inbox,selected):
                customer=selected[key]
                tickets[customer]=scope[customer][:2]+cert
            data=dict(count=len(scope),tickets=tickets,messages=messages)
        self.desk.plan({'data':json.dumps(data,ensure_ascii=False)})
        self.plan=data
        self.desk.sources=list(self.sources)
        self.desk.evidence=data
        self.diag.update(documents=len(self.sources),items=data['count'],
                         replies=list(self.desk.letters),close=list(self.desk.close))

    async def verify_tickets(self):
        ticket_page,img=await self.view([186,147])
        actual=await asyncio.to_thread(ticket_page.tickets)
        expected={k:(info,opened and k not in self.desk.close,point)
                  for k,(info,opened,point) in self.rows.items()}
        need(actual==expected,'Trạng thái phiếu chưa khớp, không gửi lại')
        self.verified=[img]
        self.diag['tickets_checked']=True

    async def outbox(self):
        if self.kind=='profiles':
            page,img=await self.view(['key','Home'],[310,147])
            need(page.layout(self.kind),'Chưa thấy bảng thư sau lưu')
        else:
            page,img=await self.view([36,204],['key','End'])
        actual=page.sent(self.kind)
        need(Counter(actual)==Counter(self.sent.items()),'Bảng thư đi chưa khớp, không gửi lại')
        self.desk.outbox=img
        self.diag['sent_checked']=sorted(self.sent)

    async def next_action(self):
        desk=self.desk
        if self.waiting:
            key,confirm=self.waiting
            need(key in (desk.confirmations if confirm else desk.attempted),'Không có duyệt hợp lệ, chưa lưu')
            if key=='tickets':
                await self.verify_tickets()
            elif self.kind=='supplier' and not confirm:
                page,_=await self.view()
                return key,True,page.confirm(desk.letters[key],desk.report)
            else:
                self.sent[key]=desk.letters[key]['to']
                await self.outbox()
            self.waiting=None
        if 'tickets' in desk.pending():
            ticket_page,_=await self.view([186,147])
            need(await asyncio.to_thread(ticket_page.tickets)==self.rows,'Danh sách phiếu đã đổi')
            steps=[]
            for key in desk.close:
                steps.extend([self.rows[key][2],['key','Down'],['key','Enter']])
            marked,_=await self.view(*steps)
            marked.mark_check(self.rows,desk.close)
            return 'tickets',False,(72,280)
        for key in desk.letters:
            if key not in desk.pending():continue
            if self.kind=='profiles':
                inbox,_=await self.view([310,147])
                need(inbox.layout(self.kind) and Counter(inbox.sent(self.kind))==Counter(self.sent.items()),
                     'Trạng thái thư đã đổi')
            else:
                inbox,_=await self.view([36,204])
                inbox.empty_supplier_outbox()
            form,_=await self.view(['key','End'])
            (x,y),button=form.form(self.kind)
            result=await desk.call(self.wf,'fill_reply',dict(x=x,y=y,mail=key))
            need(isinstance(result,list) and desk.filled==key and self.wf.views,'Biểu mẫu chưa điền đủ')
            return key,False,button
        need(not desk.pending() and self.sent.keys()==desk.letters.keys(),'Còn thiếu thư')
        if self.kind=='profiles':
            await self.verify_tickets()
        await self.outbox()
        desk.sources=[*self.sources,*self.verified,desk.outbox]
        desk.readback=True
        return None

    def verify_screen(self,args):
        need(len(self.wf.views)==1,'Chưa có ảnh mới để kiểm tra trước lưu')
        page=self.wf.views[0]
        desk=self.desk
        key,confirm=desk.verify_button(args)
        need(self.waiting==(key,confirm),'Khác thao tác đang chờ duyệt')
        if key=='tickets':
            need(not confirm and self.rows,'Thiếu bảng phiếu ban đầu')
            page.mark_check(self.rows,desk.close)
            button=(72,280)
        elif confirm:
            need(self.kind=='supplier','Không có trang xác nhận riêng')
            button=page.confirm(desk.letters[key],desk.report)
        else:
            button=page.draft_button(self.kind,desk.letters[key],desk.report)
        need(button==(args['x'],args['y']),'Nút lưu đã đổi')

    async def stage(self,gate,planner,left,deadline):
        need(time.monotonic()+20<deadline,'Thiếu thời gian kiểm chứng')
        if gate.open_issue and self.waiting:
            # Only a rejected preflight is eligible. Never replay a click, fill or selection.
            need(self.rejected and self.waiting not in self.rechecked,'Chưa xác minh, dừng trước khi lưu')
            args,version=self.rejected
            self.rejected=None
            need(gate.d.proof.version==version and self.desk.verify_button(args)==self.waiting,
                 'Thao tác đã thay đổi sau khi duyệt')
            self.rechecked.add(self.waiting)
            self.diag.setdefault('rechecks',[]).append(list(self.waiting))
            fn='save_desk'
        else:
            fn,args=await self.prepare(gate)
        self.diag['reviews'].append([fn,args.get('key'),args.get('confirm')])
        note=await gate.dispatch(planner,fn,args,left,deadline-time.monotonic())
        need(gate.pending and gate.pending[1]==fn,str(note)[:145])

    async def prepare(self,gate):
        if gate.open_issue:
            need(self.rechecks<1 and not self.desk.pending() and self.desk.readback,
                 'Dừng khi dữ liệu kiểm duyệt chưa khớp')
            self.rechecks+=1
        result=await self.next_action()
        if result:
            key,confirm,(x,y)=result
            self.waiting=(key,confirm)
            return 'save_desk',dict(key=key,confirm=confirm,x=x,y=y)
        return 'write_json',dict(json_text=json.dumps(self.desk.report,ensure_ascii=False))
