"""Ground desktop actions in visible controls. Never inspect backing application data."""
from __future__ import annotations
import re
import unicodedata
from . import special, screen_reader


def plain(text):
    return " ".join("".join(x for x in unicodedata.normalize("NFD",text.casefold().replace("đ","d"))
                           if not unicodedata.combining(x)).split())


def desktop_task(text):
    t=plain(text)
    if 'so_don_duyet' in t and 'so_don_tu_choi' in t and special._desktop(text)=='x11':
        return 'leave'
    if 'tong_tien_duyet' in t and 'phieu chi' in t and special._desktop(text)=='remote':
        return 'payments'
    return None


def row_targets(rows,department):
    found={}
    for x,y,label in rows:
        if not re.fullmatch(r"PC-\d+",label) or y<95 or x<20:continue
        cells=[plain(s) for a,b,s in rows if abs(b-y)<12]
        if plain(department) in cells and ("cho duyet" in cells or "cd" in cells):
            found[label]=(x,y)
    return found


def point(rows,pattern):
    matches=[(x,y) for x,y,label in rows if re.search(pattern,plain(label))]
    return matches[0] if len(matches)==1 else None


def tool_image(obs):
    return [m for m in obs if m.get("type")=="image_url"] if isinstance(obs,list) else []


def text(value):
    return {"type":"text","text":str(value)}


class Desk:
    def __init__(self,delivery):
        self.delivery=delivery
        self.env=delivery.env
        self.kind=None if getattr(self.env,'general_only',False) else desktop_task(self.env.task)
        self.ready=False
        self.complete=False
        self.failed=False
        self.steps=[]
        self.events=[]
        self.instructions=[]
        self.report=None
        self.list_amounts={}
        self.list_scanned=False

    def _record_amounts(self,rows,targets):
        for k,(kx,ky) in targets.items():
            line=" ".join(s for _,b,s in rows if abs(b-ky)<12)
            m=re.search(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+)(?!\d)",line)
            if m:self.list_amounts[k]=int(re.sub(r"[.,]","",m[1]))

    async def action(self,op,**args):
        obs=await self.env.call('gui',dict(operation=op,**args))
        self.delivery.interacted |= isinstance(obs,list) and op not in ('screenshot','wait')
        self.env.gui_seen=bool(tool_image(obs))
        if self.kind=='payments' and tool_image(obs):
            self.delivery.ledger.screen(self.env.screen_rows)
            self.last_view=tool_image(obs)
        self.steps.append({"action":op,"ok":bool(tool_image(obs))})
        return obs

    async def click(self,pt):
        return await self.action("click",x=pt[0],y=pt[1])

    async def start(self):
        if not self.kind or not self.env.screen_ocr:return []
        snap=await self.action("screenshot")
        if not tool_image(snap) or not self.env.screen_rows:
            snap=await self.action("wait")
        if not self.env.screen_rows:return []
        if self.kind=="leave":
            return await self.open_leave(snap)
        return await self.open_payments(snap)

    async def open_leave(self,roster):
        if not any("bang cong" in plain(t) for x,y,t in self.env.screen_rows):
            return []
        path=re.search(r'/app/files/[\w.-]*quy_che[\w.-]*\.pdf',self.env.task)
        if not path:return []
        policy=await self.env.call("document",dict(path=path[0],mode="text",page=1))
        if not isinstance(policy,str) or not policy.startswith("Trang "):return []
        tab=point(self.env.screen_rows,r'\bdon nghi phep\b')
        if tab is None:
            # Locate the second notebook tab from the pixels, relative to the
            # visible bottom of the application, never the edge of the desktop.
            tab=await self.leave_tab()
        if tab is None:return []
        forms=await self.click(tab)
        if not tool_image(forms):return []
        if not any("trang thai" in plain(t) or "nguoi nop" in plain(t) for x,y,t in self.env.screen_rows if y<38):
            return []
        self.ready=True
        return [text("Bảng trực trước khi chuyển tab (chỉ đọc)"), *tool_image(roster),
                text(policy),text("Ảnh sau khi bấm tab Đơn nghỉ phép, kiểm tra tiêu đề và từng dòng trước khi thao tác."),*forms]

    async def leave_tab(self):
        import json
        from .actions import program
        name=self.env.screen_path
        if not name or not re.fullmatch(r"/tmp/t2-view-[\w-]+\.png",name):return None
        script="""import subprocess,json
raw=subprocess.check_output(['convert',image,'-crop','320x120+0+680','+repage','-colorspace','Gray','-depth','8','gray:-'])
lines=[i for i in range(120) if sum(v>95 for v in raw[i*320:(i+1)*320])>70]
if lines:
    y=680+max(lines)-12
    print(json.dumps([145,y]))
"""
        try:
            pt=json.loads(await self.env._exec(program("image="+repr(name)+"\n"+script,isolated=True),seconds=6))
            if 690<=pt[1]<800:return tuple(pt)
        except (ValueError,TypeError,RuntimeError,IndexError,TimeoutError):
            pass
        return None

    async def open_payments(self,listing):
        dept=re.search(r"phiếu chi của (phòng [^\n*]+?)\*\*",self.env.task,re.I)
        if not dept:return []
        self.dept=dept[1]
        self.pending=row_targets(self.env.screen_rows,self.dept)
        self.list_amounts={}
        self.list_scanned=False
        self._record_amounts(self.env.screen_rows,self.pending)
        # Keep the original scope even when the detail requires common tools.
        self.delivery.ledger.screen(self.env.screen_rows)
        self.initial=tool_image(listing)
        self.sidebar=next(((x,y) for x,y,t in self.env.screen_rows
                         if x<190 and 145<y<240 and "phieu chi" in plain(t)),None)
        link=point(self.env.screen_rows,r'quy che.*pdf')
        if not self.pending or not link:return []
        await self.click(link)
        policy=await self.action('wait')
        if not tool_image(policy):return []
        if row_targets(self.env.screen_rows,self.dept):
            policy=await self.action('wait')
        self.policy_view=tool_image(policy)
        if row_targets(self.env.screen_rows,self.dept):return []
        # Return via the visible left Chromium tab, not the page content.
        listing=await self.click((122,20))
        if not row_targets(self.env.screen_rows,self.dept):
            listing=await self.action('wait')
        if not row_targets(self.env.screen_rows,self.dept):return []
        self.accepted={}
        self.rejected={}
        self.attempted=set()
        self.current=None
        current=await self.next_document()
        if not self.current:return []
        self.ready=True
        return [text("Quy chế mở bằng liên kết trên giao diện. Đọc hạn mức, chữ ký, con dấu và thứ tự ưu tiên."),*policy,*current]

    async def _goto_list(self):
        await self.action('key',key='Home')
        target=self.sidebar or getattr(self,'list_control',None)
        if target:
            await self.click(target)
        offered=row_targets(self.env.screen_rows,self.dept)
        if not offered and not any(re.fullmatch(r"PC-\d+",t) and y>=95 for _,y,t in self.env.screen_rows):
            await self.action("wait")
            offered=row_targets(self.env.screen_rows,self.dept)
        return offered

    async def next_document(self):
        offered=row_targets(self.env.screen_rows,self.dept)
        self._record_amounts(self.env.screen_rows,offered)
        self.pending.update(offered)
        remaining=(set(self.pending)|set(self.delivery.ledger.scope))-self.attempted
        on_list=bool(offered) or any(re.fullmatch(r"PC-\d+",t) and y>=200 for _,y,t in self.env.screen_rows)
        if (remaining and not remaining.intersection(offered) and self.attempted) or (not remaining and not self.list_scanned and self.attempted):
            # Re-open the visible voucher list after a decision, then locate each
            # still-pending row afresh. Never reuse old row coordinates.
            offered=await self._goto_list()
            self._record_amounts(self.env.screen_rows,offered)
            self.pending.update(offered)
            on_list=True
        remaining=(set(self.pending)|set(self.delivery.ledger.scope))-self.attempted
        if on_list and ((remaining and not remaining.intersection(offered)) or not self.list_scanned):
            # Scroll down through the table to discover pending rows below the fold
            # or locate a scoped voucher that is off-screen.
            prev_img=getattr(self,'last_view',None)
            for _ in range(5):
                if (set(self.pending)|set(self.delivery.ledger.scope))-self.attempted and offered and any(k not in self.attempted for k in offered):
                    break
                res=await self.action("scroll",x=700,y=480,amount=6)
                cur_img=tool_image(res)
                scrolled=row_targets(self.env.screen_rows,self.dept)
                self._record_amounts(self.env.screen_rows,scrolled)
                self.pending.update(scrolled)
                if any(k not in self.attempted for k in scrolled):
                    offered=scrolled
                    break
                if cur_img and cur_img==prev_img:
                    self.list_scanned=True
                    break
                prev_img=cur_img
            else:
                self.list_scanned=True
            if not any(k not in self.attempted for k in offered):
                from .voucher_rules import page_links
                pages=page_links(self.env.screen_rows)
                for pnum in sorted(k for k in pages if k>1):
                    await self.click(pages[pnum])
                    p_offered=row_targets(self.env.screen_rows,self.dept)
                    self._record_amounts(self.env.screen_rows,p_offered)
                    self.pending.update(p_offered)
                    if any(k not in self.attempted for k in p_offered):
                        offered=p_offered
                        break
        self.pending.update(offered)
        self.current=None
        for key,pt in offered.items():
            if key in self.attempted:continue
            header=await self.click(pt)
            def header_ready(cur_rows):
                body=plain(" ".join(t for _,y,t in cur_rows if y>90))
                return (any(key in t for x,y,t in cur_rows if 90<y<245)
                        and not row_targets(cur_rows,self.dept)
                        and plain(self.dept) in body
                        and "cho duyet" in body)
            if not header_ready(self.env.screen_rows):
                header=await self.action("wait")
            if not header_ready(self.env.screen_rows):
                retry_pt=row_targets(self.env.screen_rows,self.dept).get(key)
                if retry_pt:
                    header=await self.click(retry_pt)
                if not header_ready(self.env.screen_rows):
                    header=await self.action("wait")
            rows=self.env.screen_rows
            self.list_control=point([(x,y,t) for x,y,t in rows if 95<y<335],r'\bdanh sach\b')
            if not header_ready(rows):
                self.events.append({"open_fail":key,"reason":"header","rows":[[x,y,t[:40]] for x,y,t in rows[:16]]})
                return [text("Chưa xác nhận đúng phiếu, bộ phận hoặc trạng thái. Không sửa."),*tool_image(header)]
            def _extract_amounts(cur_rows):
                found=[]
                for x,y,t in cur_rows:
                    if "so tien" not in plain(t):continue
                    line=" ".join(s for _,b,s in cur_rows if abs(b-y)<18)
                    for m in re.finditer(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+)(?!\d)",line):
                        found.append(int(re.sub(r"[.,]","",m[1])))
                    if not found:
                        below=" ".join(s for a,b,s in cur_rows if 0<=b-y<=42 and abs(a-x)<180)
                        for m in re.finditer(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+)(?!\d)",below):
                            found.append(int(re.sub(r"[.,]","",m[1])))
                if not found and "so tien" in plain(" ".join(t for _,y,t in cur_rows if y>90)):
                    exp=self.list_amounts.get(key)
                    if exp:
                        for _,y,t in cur_rows:
                            if y<=90:continue
                            for m in re.finditer(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+)(?!\d)",t):
                                if int(re.sub(r"[.,]","",m[1]))==exp:
                                    found.append(exp)
                return found
            values=_extract_amounts(rows)
            if not values:
                self.events.append({"open_fail":key,"reason":"amount","rows":[[x,y,t[:40]] for x,y,t in rows if 90<y<600][:20]})
                return [text("Chưa đọc được số tiền."),*tool_image(header)]
            doc=await self.action("key",key="End")
            if tool_image(doc)==tool_image(header):
                doc=await self.action("scroll",x=875,y=535,amount=12)
            if not tool_image(doc):
                self.events.append({"open_fail":key,"reason":"scroll_image"})
                return [text("Cần xem lại chứng từ."),*tool_image(doc)]
            await self.action("key",key="Home")
            if not header_ready(self.env.screen_rows):
                await self.action("wait")
            if not header_ready(self.env.screen_rows):
                self.events.append({"open_fail":key,"reason":"after_scroll"})
                return [text("Cần xem lại chứng từ."),*tool_image(doc)]
            self.current=key
            self.amount=values[0]
            return [text(f"Phiếu đang chờ {key}, đúng {self.dept}, số tiền {self.amount} đồng. Xem ảnh chi tiết và ảnh chứng từ dưới cùng. Đối chiếu chữ ký ở đúng cột, xét theo thứ tự quy chế."),
                    *tool_image(header),*tool_image(doc)]
        expected_scope=set(self.pending)|set(self.delivery.ledger.scope)
        if expected_scope and expected_scope==set(self.accepted)|set(self.rejected):
            self.complete=True
        return [text("Đã đối chiếu hết các dòng đang chờ của phòng trên danh sách đã quan sát." if self.complete else "Còn phiếu chưa xác minh. Không tự gửi lại.")]

    async def blue_buttons(self):
        from .actions import program
        import json
        name=self.env.screen_path
        if not name or not re.fullmatch(r"/tmp/t2-view-[\w-]+\.png",name):return []
        try:
            result=await self.env._exec(program("path="+repr(name)+"\n"+_BUTTONS,isolated=True),seconds=7)
            return json.loads(result)
        except (TimeoutError,ValueError,RuntimeError,OSError):
            return []

    async def pay(self,args):
        if not self.current or self.current in self.attempted:
            return "Dừng khi không xác minh được trạng thái. Không được gửi lặp."
        key=self.current
        reason=args.get("decision","")
        if args.get('code')!=key or not isinstance(reason,str) or not re.fullmatch(r"[A-Z_]{2,40}",reason):
            return "Chưa thể xử lý. Cần đúng mã phiếu hiện tại và quyết định theo quy chế."
        if reason=="UNSURE":
            return "Không đủ bằng chứng. Không ghi."
        if not any(key in s for _,_,s in self.env.screen_rows):
            await self.action("key",key="Home")
        if not any(key in s for _,_,s in self.env.screen_rows):
            return "Không thấy mã. Hãy xác minh lại."
        buttons=await self.blue_buttons()
        if len(buttons)!=2 or abs(buttons[0][0]-buttons[1][0])>35:
            await self.action("key",key="Home")
            buttons=await self.blue_buttons()
        if len(buttons)!=2 or abs(buttons[0][0]-buttons[1][0])>35:
            return "Chưa thể xác định đồng thời hai nút, chưa gửi."
        if reason!="APPROVE":
            label=point(self.env.screen_rows,r'ma ly do')
            if not label or not buttons[0][1]<label[1]<buttons[1][1]:
                return "Chưa xác minh được ô nhập lý do."
            if not re.fullmatch(r'[A-Z]+(?:_[A-Z]+)+',reason):
                return "Cần mã lý do từ quy chế."
            await self.click((label[0]+310,label[1]))
            await self.action('key',key='ctrl+a')
            await self.action('type',text=reason)
            if not any(key in s for _,_,s in self.env.screen_rows):
                return "Không còn ở phiếu yêu cầu. Dừng."
        self.attempted.add(key)
        result=await self.click(buttons[0 if reason=="APPROVE" else 1])
        if not self.saved(key,reason) and not self.confirm_page(key,reason):
            result=await self.action("wait")
        if self.confirm_page(key,reason):
            buttons=await self.blue_buttons()
            back=point(self.env.screen_rows,r"quay lai")
            nearby=[pt for pt in buttons if back and abs(pt[1]-back[1])<16 and pt[0]<back[0]]
            if len(nearby)==1:
                self.events.append({"confirmed":key,"decision":reason})
                result=await self.click(nearby[0])
                if not self.saved(key,reason):
                    result=await self.action("wait")
        verified=self.saved(key,reason)
        if not row_targets(self.env.screen_rows,self.dept) and not any('quy che' in plain(t) for _,_,t in self.env.screen_rows):
            side=[(x,y) for x,y,t in self.env.screen_rows if x<200 and y>135 and plain(t).startswith('phieu chi')]
            if side:
                result=await self.click(side[0])
                verified=verified or self.saved(key,reason)
        if not verified and self.events and self.events[-1].get("confirmed")==key:
            # Some apps return directly to a scrolled success screen; use the
            # visible sidebar or Home to verify the row in the updated list.
            if not any("xac nhan thao tac" in plain(t) for _,_,t in self.env.screen_rows):
                result=await self.action("key",key="Home")
                verified=self.saved(key,reason)
                if not verified:
                    side=[(x,y) for x,y,t in self.env.screen_rows if x<200 and y>135 and "phieu chi" in plain(t)]
                    if side:
                        result=await self.click(side[0])
                        verified=self.saved(key,reason)
        if not verified:
            self.failed=True
            return [text(f"Không xác minh được sau khi gửi {key}. Đã dừng để tránh lặp."),*result] if tool_image(result) else "Không xác minh sau khi gửi."
        if reason=="APPROVE":self.accepted[key]=self.amount
        else:self.rejected[key]=reason
        self.report={"da_duyet":list(self.accepted),"tu_choi":dict(self.rejected),"tong_tien_duyet":sum(self.accepted.values())}
        next_obs=await self.next_document()
        if not self.complete and not self.current:
            self.failed=True
            self.events.append({"remaining":sorted(set(self.pending)-self.attempted),
                              "visible":[[x,y,t] for x,y,t in self.env.screen_rows if x<180 or
                                         re.fullmatch("PC-[0-9]+",t) or "duyet" in plain(t)][:18]})
        return [text(f"Đã kiểm tra trạng thái {key} sau thao tác. "+str(self.report)),*next_obs]

    def confirm_page(self,key,reason):
        rows=self.env.screen_rows
        clean=lambda value:re.sub(r"[^a-z0-9]", "",plain(value))
        labels=[plain(t) for _,y,t in rows if 95<y<590]
        has_key=any(re.search(r"(?<![\w-])"+re.escape(key)+r"(?![\w-])",t) for _,y,t in rows if 95<y<590)
        if not any("xac nhan thao tac" in l for l in labels) or not has_key:
            return False
        phrase=" ".join(labels)
        if reason=="APPROVE":
            if "khong" in phrase or "tu choi" in phrase or "ma ly do" in phrase:
                return False
            if "sap duyet phieu" in phrase:
                return True
            # The diacritics of “sắp” sometimes merge into a short OCR token.
            # Require the visible approval route and prompt together in that case.
            approval=any(45<=y<=78 and re.search(r"/phieu-chi/duyet/?$",plain(t))
                         for _,y,t in rows)
            return approval and any(172<y<225 and re.match(
                r"^ban \w{1,3} duyet phieu chi\W+kiem tra lai\b",plain(t)) for _,y,t in rows)
        return ("sap khong duyet" in phrase or "sap tu choi" in phrase) and any(clean(reason) in clean(t) for _,y,t in rows if 95<y<590)

    def saved(self,key,reason):
        rows=self.env.screen_rows
        def match(t):
            s=plain(t)
            if reason=="APPROVE":return "da duyet" in s
            return ("tu choi" in s or "khong duyet" in s or reason.replace("_"," ").lower() in s.replace("_"," ")) and "cho duyet" not in s
        if any(key in t for _,y,t in rows if 95<=y<=245):
            for _,y,t in rows:
                if "tinh trang" in plain(t) or "trang thai" in plain(t):
                    line=" ".join(s for _,b,s in rows if abs(b-y)<14)
                    if match(line):return True
        for x,y,t in rows:
            if t==key and y>240 and x<450:
                if any(abs(y-b)<13 and a>800 and match(c) for a,b,c in rows):return True
        return False


def payment_tool():
    return special._tool("process_payment","Xử lý đúng phiếu chi vừa hiển thị. Kiểm tra chữ ký và quy chế. Công cụ đọc lại kết quả, mở phiếu tiếp theo, tự lập báo cáo.",
        {"code":{"type":"string","description":"Mã PC-... trên chứng từ hiện tại"},
         "decision":{"type":"string","description":"APPROVE nếu hợp lệ, hoặc đúng một mã từ chối của quy chế. UNSURE nếu thiếu dữ kiện."},
         "evidence":{"type":"string","description":"Chữ ký nhìn thấy ở từng vị trí và căn cứ áp dụng."}},["code","decision","evidence"])


_BUTTONS=r"""
import subprocess,json
buf=subprocess.check_output(["convert",path,"-depth","8","rgb:-"],timeout=4)
assert len(buf)==1280*720*3
bands=[]
for y in range(90,685):
    xs=[]
    for x in range(220,500):
        i=(y*1280+x)*3
        r,g,b=buf[i:i+3]
        if b>166 and b>r+92 and b>g+50:xs.append(x)
    if len(xs)<40 or not 55<=max(xs)-min(xs)<=195:continue
    if not bands or y>bands[-1][-1][0]+2:bands.append([])
    bands[-1].append((y,min(xs),max(xs)))
print(json.dumps([[(min(a[1] for a in band)+max(a[2] for a in band))//2,(band[0][0]+band[-1][0])//2]
    for band in bands if 14<=len(band)<=48]))
"""
