"""Screen-only voucher handling. Separate inventory, independent decisions and post-save proof."""
from __future__ import annotations
import json,re
from . import queue_ui,special,voucher_screen
from .desk import plain,point,row_targets,text,tool_image
from .report_shape import strict_json
from .voucher_rules import (cash_rows,limits,cash_plan,payment_rows,edit_steps,choice,
                            normalize_label,short_status,visible_conflicts,contains_key,decisions,make_report,require)

ERRORS=(TypeError,ValueError,KeyError,IndexError,OSError,RuntimeError,TimeoutError,RecursionError)
_SCHEMA="Chuỗi JSON object có khóa là từng mã phiếu đúng phạm vi, không thêm mã hay tổng."
_DECISION=' Mỗi giá trị là chuỗi "APPROVE" nếu duyệt, hoặc đúng MÃ_LÝ_DO nếu từ chối.'
_DETAILS=' Giá trị là mảng [thứ tự nộp dạng số, số tiền nguyên, có chứng từ true/false, có dấu ĐÃ HỦY true/false]. Đọc giữa từng ảnh, không suy thứ tự từ số phiếu.'



# Locate the three actual HTML controls. OCR sometimes joins the label and button.
_EDGE_SCAN=r"""
import subprocess,json,itertools
pixels=subprocess.check_output(['convert',path,'-depth','8','rgb:-'],timeout=4)
assert len(pixels)==1280*720*3
edges=[]
for y in range(145,475):
    x=0
    line=pixels[y*3840:y*3840+1770]
    for color,group in itertools.groupby(zip(line[::3],line[1::3],line[2::3])):
        length=sum(1 for _ in group)
        if 55<=length<=245 and 70<=color[0]<=180 and max(color)-min(color)<=3:
            edges.append((x+length//2,y,length))
        x+=length
print(json.dumps(edges[:45]))
"""


# OCR an ambiguous active cell again at a higher resolution, with a single text line.
_CELL=r"""
import os,subprocess
buf=subprocess.check_output(['convert',path,'-crop',crop,'+repage','-resize','450%','-colorspace','gray',
      '-threshold','55%','-bordercolor','white','-border','14','png:-'],timeout=4)
print(subprocess.check_output(['tesseract','stdin','stdout','-l','eng','--psm','7',
      '-c','tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ_'],input=buf,
      env={**os.environ,'OMP_THREAD_LIMIT':'1'},timeout=5,stderr=subprocess.DEVNULL).decode().strip())
"""


async def cell_text(env,x,y,w,h):
    from .actions import program
    path=env.screen_path
    require(path and re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',path) and 0<x<x+w<=1280 and 0<y<y+h<=800,'Vị trí ô ngoài màn hình')
    params='path='+repr(path)+'\ncrop='+repr(f'{w}x{h}+{x}+{y}')+'\n'
    return (await env._exec(program(params+_CELL,isolated=True),seconds=12)).strip()


_BUTTON_OCR=r"""
import os,statistics,subprocess
raw=subprocess.check_output(['convert',path,'-crop',crop,'+repage','-colorspace','Gray','-depth','8','gray:-'],timeout=4)
invert=['-negate'] if raw and statistics.median(raw)<165 else []
buf=subprocess.check_output(['convert',path,'-crop',crop,'+repage',*invert,'-resize','350%','-colorspace','Gray',
      '-contrast-stretch','0.5%x0.5%','-bordercolor','white','-border','14','png:-'],timeout=4)
print(subprocess.check_output(['tesseract','stdin','stdout','-l','vie+eng','--psm','7'],input=buf,
      env={**os.environ,'OMP_THREAD_LIMIT':'1'},timeout=5,stderr=subprocess.DEVNULL).decode('utf8','replace').strip())
"""


async def button_text(env,x,y,w,h):
    from .actions import program
    path=env.screen_path
    require(path and re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',path) and 0<=x<x+w<=1280 and 0<=y<y+h<=800,'Vị trí nút ngoài màn hình')
    params='path='+repr(path)+'\ncrop='+repr(f'{w}x{h}+{x}+{y}')+'\n'
    return (await env._exec(program(params+_BUTTON_OCR,isolated=True),seconds=12)).strip()


async def locate_controls(env,key):
    from .actions import program
    from .voucher_rules import classic_edges,check_classic
    check_classic(env.screen_rows,key)
    path=env.screen_path
    require(path and re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',path),'Cần ảnh mới của biểu mẫu')
    raw=await env._exec(program('path='+repr(path)+'\n'+_EDGE_SCAN,isolated=True),seconds=9)
    return classic_edges(json.loads(raw))



class Workflow:
    kind='voucher'
    active=False
    done=False
    blocked=False
    def __init__(self,d):
        self.d=d
        self.env=d.env
        self.book=d.ledger
        self.desk=d.desk
        self.mode=self.desk.kind or queue_ui.detect(self.env.task)
        self.history=d.screen_queue.history
        self.before=[]
        self.after=[]
        self.sent=set()
        self.failed=0
        self.info={'mode':self.mode,'phase':'open','sent':[]}
        self.tool=special._tool('propose_vouchers','Xử lý một nhóm đầy đủ sau kiểm tra độc lập. Tự đọc lại và ghi báo cáo.',
           {'plan_json':{'type':'string','description':_SCHEMA+(_DETAILS if self.mode=='cash' else _DECISION)}},['plan_json'])

    @property
    def rows(self):
        return self.env.screen_rows

    async def read(self,op='screenshot',**kwargs):
        self.env.screen_rows=[]
        capture=self.desk.action
        if callable(getattr(getattr(self.env,'env',None),'exec',None)):
            async def capture(op,**kwargs):
                return await voucher_screen.frame(self,op,**kwargs)
        out=await capture(op,**kwargs)
        if not tool_image(out) or not self.rows:
            # Retry observation only, including after an ambiguous GUI response.
            self.env.screen_rows=[]
            out=await capture('wait')
            self.info['rereads']=self.info.get('rereads',0)+1
        require(tool_image(out) and self.rows,'Không đọc được màn hình '+op+' '+str(self.info.get('frame_error','')))
        return tool_image(out)[-1]

    async def click(self,pt):
        require(pt,'Không có vị trí bấm')
        return await self.read('click',x=pt[0],y=pt[1])

    async def group(self,steps):
        result=await self.d.screen_queue.execute(steps)
        require(tool_image(result) and self.history[-1][1]=='OK','Thao tác chưa xác nhận')
        return tool_image(result)[-1]

    async def prepare(self):
        if (self.mode not in ('payments','cash') or not self.d.json_path or not getattr(self.env,'screen_ocr',False)):
            return []
        opening=await self.read()
        if self.mode=='cash' and not point(self.rows,r'^so phieu$'):
            opening=await self.read('wait')
        self.before=[text('Bảng gốc, kiểm tra đủ mọi mã thuộc phạm vi trước khi lập phương án.'),opening]
        if self.mode=='cash':await self.open_cash()
        else:await self.open_payments()
        self.active=True
        self.info.update(phase='plan',scope=list(self.scope))
        self.env.tools.append(self.tool)
        return self.before

    async def verify_cash(self,key,initial=False):
        from .voucher_rules import check_preview
        path=self.env.screen_path
        require(path and re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',path),'Cần ảnh phiếu hiện tại')
        active,digest=self.frame['active'],self.frame['digest']
        check_preview(self.rows,key,self.coords[key][1],active,digest,self.previews,initial)

    async def open_cash(self):
        path=re.search(r'/app/files/[\w-]+\.pdf',self.env.task)
        require(path,'Thiếu đường dẫn quy chế')
        self.policy=await self.env.call('document',dict(path=path[0],page=1,mode='auto'))
        require(isinstance(self.policy,str),'Không thấy quy chế dạng chữ')
        self.reasons=limits(self.policy)[-1]
        table,self.coords=cash_rows(self.rows)
        from .lifecycle import Ledger
        provisional=Ledger(self.env.task)
        provisional.register_cash(table)
        self.scope=provisional.cash
        require(len(self.scope)<=8,'Quá nhiều phiếu cho một lần đối chiếu')
        self.before.append(text(self.policy))
        self.previews={}
        self.split=point(self.rows,r'^trang thai$')[0]+51
        require(380<self.split<690,'Vị trí bảng không phù hợp')
        panel=[(x,y,t) for x,y,t in self.rows if x>850]
        self.approve=point(panel,r'^(?:duyet|chap thuan)$')
        self.reject=point(panel,r'^(?:tu choi|khong chap thuan)$')
        require(self.approve and self.reject and self.approve[0]>900 and self.approve[1]<self.reject[1],'Thiếu nút')
        for key in self.scope:
            await self.select_cash(key,True)
            image=voucher_screen.picture(self.frame['receipt'])
            self.before.extend([text('Chứng từ '+key),image])
        reason=[(x,y) for x,y,t in self.rows if x>920 and self.approve[1]<y<self.reject[1]
                and normalize_label(t) in {normalize_label(r) for r in self.reasons}]
        require(len(reason)==1,'Không thấy ô lý do')
        self.combo=(self.reject[0]+81,reason[0][1])
        await self.click(self.combo)
        try:
            self.options={code:choice(self.rows,code,self.combo) for code in self.reasons}
            self.samples={code:self.mask(pt[1],False) for code,pt in self.options.items()}
        finally:
            await self.read('key',key='Escape')
        self.book.register_cash(table)

    async def scan_table(self):
        """Read the rest of the list. Keep the statuses of the requested department as evidence."""
        from .voucher_rules import observed_payments,page_links
        expected=next((int(m[1]) for x,y,s in self.rows if x>950 and (m:=re.fullmatch(r'(\d+) dong',plain(s)))),None)
        seen={}
        origin=row_targets(self.rows,self.dept)
        previous=set()
        end=False
        method='page'
        pages=0
        number=1
        try:
            for page in range(15):
                visible=observed_payments(self.rows,self.dept)
                current=set(visible)
                require(current,'Không thấy mã khi cuộn bảng')
                pages+=1
                for key,status in visible.items():
                    if key not in seen or status:
                        if seen.get(key) and status:require(seen[key]==status,'Trạng thái thay đổi trong lúc đọc')
                        seen[key]=status
                links=page_links(self.rows)
                if expected and len(seen)==expected:
                    end=True
                    break
                if self.inline and number+1 in links:
                    await self.click(links[number+1])
                    number+=1
                    previous=set()
                    continue
                if current==previous:
                    if method=='page' and page==1 and (expected is None or len(seen)<expected):
                        method='scroll'
                    else:
                        end=True
                        break
                previous=current
                if method=='page':
                    try:
                        await self.read('key',key='Page_Down')
                        continue
                    except ValueError:
                        method='scroll'
                await self.read('scroll',x=416,y=555,amount=4)
        finally:
            if number>1:
                # Locate the link in the current viewport, never reuse a previous page coordinate.
                first=page_links(self.rows).get(1)
                if not first:
                    await self.read('key',key='End')
                    first=page_links(self.rows).get(1)
                if first:
                    await self.click(first)
                else:
                    # The active page number may be drawn differently from the other link.
                    # Only retrace page transitions that were actually initiated by this scan.
                    for _ in range(number-1):
                        await self.read('key',key='alt+Left')
                    await self.read('wait')
            if row_targets(self.rows,self.dept)!=origin:
                await self.read('key',key='Home')
        self.info.update(pages=pages,table_pages=number,observed_rows=len(seen),listed_rows=expected)
        require(not expected or len(seen)==expected,'Số phiếu không khớp tổng dòng trên phần mềm')
        require(end and pages>0,'Chưa đọc đến cuối bảng')
        require(self.scope.keys()==self.book.scope,'Còn phiếu chờ khác khi cuộn')
        require(await self.restore_list(),'Chưa về danh sách ban đầu')
        statuses={k:v for k,v in seen.items() if v}
        require({k for k,v in statuses.items() if v in ('cd','cho duyet')}==self.scope.keys(),'Thiếu dòng chờ')
        summary='Đã kiểm tra '+str(number)+' trang danh sách. Nhận dạng '+str(len(seen))+' mã trên '+str(pages)+' khung hình'
        if expected:summary+=' (giao diện ghi '+str(expected)+' dòng)'
        self.before.append(text(summary+'. Trạng thái OCR tại từng dòng '+self.dept+' nhận dạng được, dùng để phân biệt chữ C và D trong ảnh. '+json.dumps(statuses)))

    async def restore_list(self):
        for stage in range(3):
            try:
                if payment_rows(self.rows,self.dept)==self.scope:
                    return True
            except ValueError:
                pass
            if stage==0:
                await self.read('wait')
            elif stage==1:
                await self.read('key',key='Home')
                if not row_targets(self.rows,self.dept) and any(contains_key(self.rows,key,95,235) for key in self.scope):
                    await self.back()
                    await self.read('wait')
        return False

    async def open_payments(self):
        match=re.search(r"phiếu chi của (phòng [^\n*]+?)\*\*",self.env.task,re.I)
        require(match,'Chưa rõ phòng')
        self.dept=match[1]
        if not row_targets(self.rows,self.dept):
            await self.read('wait')
        self.inline=bool(point(self.rows,r'^ma ld$'))
        if not self.inline:
            require(point(self.rows,r'^phong ban$') and point(self.rows,r'^phieu chi noi bo$'),'Bố cục khác')
        self.info['layout']='inline' if self.inline else 'classic'
        self.scope=payment_rows(self.rows,self.dept)
        require(self.scope.keys()==self.book.scope,'Danh sách chưa thống nhất')
        if self.inline:
            self.before.append(text('Đọc chú thích TT trên ảnh chứng từ. CD nghĩa là Chờ duyệt. DD là Đã duyệt, TC là Từ chối. Chỉ xét dòng CD đúng phòng. Không yêu cầu ảnh phiếu đã xử lý.'))
        await self.scan_table()
        self.before.append(text('Các dòng chờ nhận dạng từ bảng gốc, đối chiếu với ảnh '+json.dumps(self.scope)))
        await self.click(point(self.rows,r'^quy che.*(?:phieu chi|pdf)'))
        try:
            policy=await self.read('wait')
            if not any(180<y<670 and len(t)>15 for x,y,t in self.rows):
                policy=await self.read('wait')
            require(any(180<y<670 and len(t)>15 for x,y,t in self.rows),'Quy chế chưa tải xong')
            require(not row_targets(self.rows,self.dept),'Quy chế chưa mở')
            self.before.extend([text('Quy chế PDF trên giao diện. Đọc chính xác thứ tự ưu tiên và các mốc.'),policy])
            if any(625<y<686 and len(t)>10 for x,y,t in self.rows):
                last=await self.read('key',key='End')
                self.before.extend([text('Cuối quy chế. Kiểm tra các điều sau và thứ tự ưu tiên nếu có.'),last])
        finally:
            await self.read('key',key='ctrl+1')
            if not row_targets(self.rows,self.dept):await self.read('wait')
        for key in self.scope:
            require(await self.restore_list(),'Danh sách thay đổi')
            await self.open_detail(key)
            try:
                bottom=await self.read('key',key='End')
                require(contains_key(self.rows,key,90,675),'Sai mã trên chứng từ')
                self.before.extend([text('Ảnh toàn chứng từ '+key),bottom])
            finally:
                await self.read('key',key='Home')
                await self.back()
        require(await self.restore_list(),'Cần danh sách ban đầu')

    async def open_detail(self,key):
        await self.click(row_targets(self.rows,self.dept).get(key))
        def matches():
            return contains_key(self.rows,key,110,240) and any(
                plain(self.dept) in plain(t) for x,y,t in self.rows if 120<y<570)
        if not matches():
            await self.read('wait')
        if not matches() and row_targets(self.rows,self.dept).get(key):
            # A list can remain visible if an application ignored a navigation click.
            # Re-open a detail only on a confirmed, still pending list row.
            await self.click(row_targets(self.rows,self.dept)[key])
            if not matches():await self.read('wait')
        require(matches(),'Sai phòng hoặc mã phiếu')


    async def back(self):
        link=point(self.rows,r'danh sach$') or point([(x,y,t) for x,y,t in self.rows if x<140 and 92<y<165],r'^phieu chi$')
        if link:return await self.click(link)
        if any(contains_key(self.rows,k,95,260) for k in self.scope):
            return await self.read('key',key='alt+Left')
        raise ValueError('Không thấy liên kết quay về bảng phiếu')

    async def turn(self,index,remaining):
        return [self.tool],('Đọc các ảnh và quy chế, gửi propose_vouchers một lần cho toàn bộ nhóm. '+
                            _SCHEMA+(_DETAILS if self.mode=='cash' else _DECISION)+
                            ' Mã và số tiền trên bảng cần đối chiếu '+json.dumps(self.scope))

    def propose(self,gate,fn,args):
        require(not self.sent and not self.blocked and fn=='propose_vouchers' and set(args)=={'plan_json'},'Chỉ lập kế hoạch một lần trước khi gửi')
        raw=strict_json(args['plan_json'])
        if self.mode=='cash':
            self.result=cash_plan(self.policy,self.scope,raw)
        else:
            require(isinstance(raw,dict) and all(isinstance(v,str) and re.fullmatch(r'APPROVE|[A-Z]+(?:_[A-Z]+){1,6}',v) and len(v)<48 for v in raw.values()),'Mã từ chối không hợp lệ')
            self.result=decisions(raw,self.scope,raw.values())
        self.book.plan(self.result)
        self.info['phase']='review'
        return gate.enqueue('voucher',fn,{},'Tự đối chiếu phạm vi từ bảng gốc. Loại phiếu ngoài tuần, ngoài phòng hoặc đã xử lý. Đối chiếu cả bảng trạng thái OCR đã chụp (cho duyet/cd vs da duyet/dd/tu choi/tc) để tránh nhìn nhầm chữ C và D mờ trên ảnh bảng. Tính lại từng quyết định theo quy chế và ảnh. Chưa thao tác. '
            'Trả verdict match nếu đủ nguồn và xác định được toàn bộ phương án. Bắt buộc decision_json là '+_SCHEMA+_DECISION,
            gate.clean(self.before))

    def mark(self,key):
        require(key in self.scope and key not in self.sent,'Không gửi lặp')
        self.sent.add(key)
        self.info['sent'].append(key)
        self.book.interrupted=True
        self.book.refresh()

    async def select_cash(self,key,initial=False):
        await self.click(self.coords[key])
        try:
            await self.verify_cash(key,initial)
        except ValueError:
            await self.read('wait')
            await self.verify_cash(key,initial)

    def mask(self,y,selected):
        from .voucher_rules import glyph_mask
        import zlib,base64
        require(self.frame['band'],'Thiếu ảnh ô lý do')
        area=zlib.decompress(base64.b64decode(self.frame['band'],validate=True))
        x=self.reject[0]-87-900
        start=y-10-90
        require(0<=x<=380-159 and 0<=start<=200-17 and len(area)==380*200*3,'Ô lý do ngoài vùng đọc')
        glyph=b''.join(area[(380*j+x)*3:(380*j+x+159)*3] for j in range(start,start+17))
        return glyph_mask(glyph,159,17,selected=selected)

    def menu_option(self,reason):
        """Never click through an absent or shifted popup."""
        found={}
        for label,pt in self.options.items():
            try:loc=choice(self.rows,label,self.combo)
            except ValueError:continue
            require(abs(pt[1]-loc[1])<=3,'Thứ tự menu thay đổi')
            found[label]=loc
        require(len(found)>=2,'Chưa xác nhận menu đang mở')
        return found.get(reason,self.options[reason])

    async def confirm_reason(self,reason):
        from .voucher_rules import recognize_choice
        found=recognize_choice(self.samples,self.mask(self.combo[1],True))
        if found is None:
            found=recognize_choice(self.samples,self.mask(self.combo[1],False))
        if found is not None:
            require(found==reason,'Mã trong ô không khớp mục đã chọn')
            return
        if any(x>925 and abs(y-self.combo[1])<8 and normalize_label(t)==normalize_label(reason)
               for x,y,t in self.rows):return
        value=await cell_text(self.env,self.reject[0]-87,self.combo[1]-9,158,18)
        require(normalize_label(value)==normalize_label(reason),'Sai lý do vừa chọn')

    async def find_cash_button(self,reason,target):
        pat=r'^(?:duyet|chap thuan)$' if reason=='APPROVE' else r'^(?:tu choi|khong chap thuan)$'
        loose=r'\b(?:duyet|chap thuan)\b' if reason=='APPROVE' else r'\b(?:tu choi|khong chap thuan)\b'
        panel=[(x,y,t) for x,y,t in self.rows if x>850]
        for rx in (pat,loose):
            matches=[(x,y) for x,y,t in panel if re.search(rx,plain(t))]
            if len(matches)==1:return matches[0]
            if len(matches)>1 and target:
                near=[(x,y) for x,y in matches if abs(x-target[0])<=16 and abs(y-target[1])<=36]
                if len(near)==1:return near[0]
        if target and self.env.screen_path and re.fullmatch(r'/tmp/t2-view-[\w-]+\.png',self.env.screen_path):
            x,y=max(0,target[0]-80),max(0,target[1]-18)
            w,h=min(160,1280-x),min(36,800-y)
            try:
                txt=await button_text(self.env,x,y,w,h)
                if re.search(loose,plain(txt)):return target
            except ERRORS:
                pass
        return None

    async def set_reason(self,key,reason):
        require(reason in self.options,'Mã lý do không có trong danh sách')
        await self.click(self.combo)
        await self.click(self.menu_option(reason))
        for attempt in range(2):
            current=await self.find_cash_button(reason,self.reject)
            if current and max(abs(x-y) for x,y in zip(current,self.reject))<=5:
                break
            if not attempt:await self.read('wait')
        else:raise ValueError('Nút từ chối chưa sẵn sàng')
        await self.verify_cash(key)
        await self.confirm_reason(reason)

    async def do_cash(self):
        for key,reason in self.result.items():
            await self.select_cash(key)
            self.info['preview']=[s for x,y,s in self.rows if x>570 and 65<y<375 and re.fullmatch(r'PC[0-9-]+',s)]
            target=self.approve if reason=='APPROVE' else self.reject
            current=await self.find_cash_button(reason,target)
            if not current:
                await self.read('wait')
                current=await self.find_cash_button(reason,target)
            if current and not self.sent and max(abs(a-b) for a,b in zip(current,target))>5:
                if reason=='APPROVE':self.approve=current
                else:self.reject=current
                target=current
            tol_ok=bool(current and abs(current[0]-target[0])<=16 and abs(current[1]-target[1])<=36) if key in self.info.get('preview',[]) else bool(current and max(abs(a-b) for a,b in zip(current,target))<=5)
            require(tol_ok,f'Vị trí nút thay đổi ({current} vs {target})')
            target=current
            if reason!='APPROVE':
                await self.set_reason(key,reason)
                self.after.extend([text('Mã vừa chọn trước khi từ chối '+key),voucher_screen.picture(self.frame['summary'])])
            self.mark(key)
            shot=await self.click(target)
            self.after.extend([text('Sau khi xử lý '+key),voucher_screen.picture(self.frame['summary'])])

    async def reread_saved_table(self):
        """When no filter is visible, use a positive save notice and a fresh table.
        Do not type into an unidentified field, resubmit, or rely on draft rows.
        """
        from .voucher_rules import observed_payments,same_line,amount
        require(self.sent==self.scope.keys()==self.result.keys(),'Chưa đủ phiếu đã gửi')
        def notice():
            return any(re.search(r'^(?:da luu(?: thanh cong)?|luu thanh cong|cap nhat thanh cong)(?:[.! ]|$)',plain(t))
                       for x,y,t in self.rows if 90<y<680)
        persisted=notice()
        fresh=await self.read('wait')
        require(persisted or notice(),'Thiếu bằng chứng lưu, không gửi lại')
        require(not any(re.search(r'chua luu|loi khi luu|luu that bai',plain(t)) for _,_,t in self.rows),
                'Bảng có thay đổi chưa lưu')
        observed=observed_payments(self.rows,self.dept)
        require(not visible_conflicts(self.rows,self.result),'Trạng thái sau lưu khác quyết định')
        for key,decision in self.result.items():
            positions=[y for x,y,s in self.rows if x<165 and 94<y<685 and s==key]
            require(len(positions)==1,'Thiếu hoặc lặp mã sau lưu')
            line=same_line(self.rows,positions[0])
            require(amount(' '.join(t for _,_,t in line))==self.scope[key],'Sai số tiền sau lưu')
            if decision=='APPROVE':
                require(observed.get(key) in ('dd','da duyet'),'Chưa xác nhận duyệt')
            else:
                require(observed.get(key) in ('tc','tu choi') and any(
                    x>550 and normalize_label(t)==normalize_label(decision) for x,_,t in line),'Sai lý do sau lưu')
        self.info['readback']='saved_table'
        self.after.extend([text('Thông báo lưu và bảng vừa đọc lại. Đối chiếu từng mã, phòng, số tiền, TT và lý do.'),fresh])

    async def do_inline(self):
        require(await self.restore_list(),'Danh sách đã thay đổi')
        header=point(self.rows,r'^so ct$')
        bar=point(self.rows,r'ctrl\s*\+\s*s')
        require(header and bar and 25<header[1]-bar[1]<60,'Không có thanh lưu')
        steps=[]
        status_x={}
        for key,reason in self.result.items():
            items=edit_steps(self.rows,key,reason)
            status_x[key]=items[0][0]
            steps+=items
        field=point(self.rows,r'^ma ld$')
        await self.group(steps)
        await self.read()
        self.info["draft_labels"]=[[x,y,t[:32]] for x,y,t in self.rows if x>900 and 350<y<680 and re.fullmatch(r"[A-Za-z_ ]{2,30}",t)]
        for key,reason in self.result.items():
            matches=[y for x,y,t in self.rows if key==t and x<160]
            require(len(matches)==1,'Không thấy dòng đã sửa')
            cells=[s for x,y,s in self.rows if x>900 and abs(y-matches[0])<10]
            expected='dd' if reason=='APPROVE' else 'tc'
            if not any(short_status(t)==expected for t in cells):
                value=await cell_text(self.env,status_x[key]-11,matches[0]-8,23,17)
                require(short_status(value)==expected,'Cần kiểm tra ô trạng thái')
            if reason!='APPROVE' and not any(normalize_label(t)==normalize_label(reason) for t in cells):
                value=await cell_text(self.env,field[0]-20,matches[0]-9,132,19)
                require(normalize_label(value)==normalize_label(reason),'Cần kiểm tra mã lý do')
        for key in self.result:self.mark(key)
        await self.click((header[0]+6,bar[1]))
        saved=await self.read('wait')
        self.after.extend([text('Bảng sau khi lưu'),saved])
        for key in self.result:
            search=point(self.rows,r'^loc\b')
            apply=point(self.rows,r'^ap dung$')
            if not search or not apply:
                await self.read('key',key='Home')
                search=point(self.rows,r'^loc\b')
                apply=point(self.rows,r'^ap dung$')
            if not (search and apply and 145<apply[0]-search[0]<350 and abs(search[1]-apply[1])<10):
                return await self.reread_saved_table()
            await self.group([[(search[0]+apply[0])//2,apply[1]],['key','ctrl+a'],['type',key],list(apply)])
            shot=await self.read()
            require(contains_key(self.rows,key,92,685),'Chưa thấy mã sau lọc')
            require(not visible_conflicts(self.rows,self.result),'Trạng thái sau lưu khác quyết định')
            self.after.extend([text('Lọc lại '+key+'. Đọc TT theo chú thích bảng. DD là đã duyệt, TC là từ chối, CD là còn chờ.'),shot])

    async def do_classic(self):
        for key,reason in self.result.items():
            await self.open_detail(key)
            approve,field,reject=await locate_controls(self.env,key)
            if reason!='APPROVE':
                await self.group([list(field),['key','ctrl+a'],['type',reason]])
                await self.read()
                require(contains_key(self.rows,key),'Sai phiếu trước từ chối')
            self.mark(key)
            shot=await self.click(approve if reason=='APPROVE' else reject)
            self.after.extend([text('Ngay sau khi xử lý '+key),shot])
            if not point(self.rows,r'^phong ban$'):
                await self.read('wait')
            if not point(self.rows,r'^phong ban$'):
                await self.back()
            if not point(self.rows,r'^phong ban$'):
                await self.read('wait')
            if not point(self.rows,r'^phong ban$'):
                await self.read('key',key='Home')
            require(point(self.rows,r'^phong ban$'),'Không thấy danh sách sau thao tác')
        self.after.extend([text('Danh sách sau xử lý'),await self.read()])

    async def resolve(self,gate,kind,ok,decision,reason):
        try:
            other=strict_json(decision.get('decision_json','{}'))
            ok=ok and other==self.result
        except ERRORS:ok=False
        if not ok:
            self.failed+=1
            self.blocked=bool(self.sent) or self.failed>=3
            gate.stats['conflict']+=1
            gate.open_issue=True
            return 'Chưa khớp kết quả kiểm tra độc lập. '+str(reason)[:460]
        gate.stats['approved']+=1
        gate.open_issue=False
        try:
            if kind=='voucher':
                self.info['phase']='apply'
                await self.read()
                if self.mode=='cash':
                    require(set(self.previews)==self.scope.keys(),'Chưa đối chiếu hết ảnh từng phiếu')
                    await self.do_cash()
                elif self.inline:await self.do_inline()
                else:await self.do_classic()
                require(self.sent==self.scope.keys(),'Chưa gửi đủ')
                self.info['phase']='readback'
                return gate.enqueue('voucher_read','propose_vouchers',{},'Đây là ảnh thật sau thao tác. Xác minh trạng thái đã lưu của từng mã trên bảng hoặc chi tiết và mã lý do nếu hiện. Không xác nhận ảnh nháp. '
                     'Bắt buộc decision_json là '+_SCHEMA+_DECISION+' Kiểm tra so với phương án đã duyệt trước đó '+json.dumps(self.result)+
                     '. Chỉ trả match nếu đã xử lý đúng toàn bộ nhóm. Không cần xét lại quy chế.',self.after)
            require(kind=='voucher_read' and self.sent==self.scope.keys(),'Chưa có bằng chứng sau lưu')
            report=make_report(self.scope,self.result,self.mode)
            self.book.confirm(self.sent)
            self.book.gui_done.update(self.sent)
            self.book.interrupted=False
            self.book.expect(report)
            msg=await self.d.write_json({'json_text':json.dumps(report,ensure_ascii=False)})
            require(msg.startswith('Đã lưu') and await self.d.probe()=='valid_structure' and not await gate.completion_problem(),'Chưa đọc lại được báo cáo')
            self.env.ui_verified=self.d.proof.confirmed=True
            self.info['phase']='verified'
            self.done=self.env.finished=True
            return msg
        except ERRORS as exc:
            self.blocked=True
            self.book.problem=str(exc)[:110] if type(exc)==ValueError else type(exc).__name__
            self.book.refresh()
            self.info['error']=self.book.problem
            return 'Dừng an toàn, không gửi lặp. '+self.book.problem
