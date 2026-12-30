"""Group visible mouse and keyboard actions with explicit intermediate screenshots."""
from __future__ import annotations
import json,re,hashlib
from . import special,actions,desk
from .desk import plain as _plain
from . import desk_mail

_KEYS={"Tab","Enter","Home","End","Up","Down","Left","Right","Escape","BackSpace","Delete",
       "ctrl+a","ctrl+k","ctrl+s","ctrl+Tab","ctrl+1","ctrl+2","ctrl+3","ctrl+4","ctrl+5",
       "ctrl+6","ctrl+7","ctrl+8","ctrl+9","alt+Left","Page_Down","Page_Up","shift+Tab","shift+End","shift+Home"}
_KEY_MAP={k.lower():k for k in _KEYS}
_KEY_MAP.update({"return":"Enter","del":"Delete","bs":"BackSpace"})

def row_read(steps,remote):
    """Recognise only a top-to-bottom series of row selections and screenshots."""
    if remote:return False
    try:items=validate(steps,remote)
    except (ValueError,TypeError,IndexError):return False
    if len(items)%2 or any(a['type']!=('view' if i%2 else 'click') for i,a in enumerate(items)):return False
    # No buttons, keys, menus or editing. Inspect only the left portion of the table.
    points=items[::2]
    if any(not (20<=p['x']<420 and 45<=p['y']<660) for p in points):return False
    return all(b['y']>a['y'] and abs(b['x']-a['x'])<12 for a,b in zip(points,points[1:]))

def validate(steps,remote):
    if not isinstance(steps,list) or not 1<=len(steps)<=40:raise ValueError()
    payload=[]
    for step in steps:
        if not isinstance(step,list) or not step:raise ValueError()
        if step[0]=="click" and len(step)==3:step=step[1:]
        if step[0]=="wait" and len(step)==2 and str(step[1]) in ("1","2","3"):step=["wait"]
        if step==["screenshot"]:step=["view"]
        if len(step)==2 and type(step[0])==type(step[1])==int:
            x,y=step
            if remote and 0<=x<1280 and 0<=y<87:
                raise ValueError('Tọa độ click không hợp lệ: không click được thanh tab/trình duyệt (y < 87). Để chuyển tab hãy dùng phím tắt hợp lệ (vd. ["key","ctrl+1"], ["key","ctrl+2"], ["key","ctrl+Tab"]) và chỉ click nội dung trong vùng 87 <= y < 690.')
            if not (0<=x<1280 and (87<=y<690 if remote else 0<=y<800)):raise ValueError()
            item=dict(type="click",x=x,y=y)
        elif len(step)==4 and step[0]=="scroll":
            _,x,y,n=step
            if not all(type(i)==int for i in (x,y,n)) or not (0<=x<1280 and (87<=y<690 if remote else 0<=y<800) and 1<=abs(n)<=20):raise ValueError()
            item=dict(type="scroll",x=x,y=y,dy=n)
        elif step in (['key','space'],['key','Space']) and not remote:
            item=dict(type="key",keys=['space'])
        elif len(step) in (2,3) and step[0]=="key" and isinstance(step[1],str) and step[1].lower() in _KEY_MAP:
            canon=_KEY_MAP[step[1].lower()]
            repeat=step[2] if len(step)==3 else 1
            if type(repeat)!=int or not 1<=repeat<=30:raise ValueError()
            for _ in range(repeat):
                payload.append(dict(type="key",keys=canon.split("+")))
            if len(payload)>60:raise ValueError()
            continue
        elif len(step)==2 and step[0]=="type" and isinstance(step[1],str) and 0<len(step[1])<=1050:
            if re.search(r"[\x00-\x09\x0b-\x1f]|(?i:https?://|javascript:|file:|data:)",step[1]):raise ValueError()
            item=dict(type="type",text=step[1])
        elif step==["view"] or step==["wait"]:
            item=dict(type=step[0])
        else:raise ValueError()
        payload.append(item)
    if payload[-1]['type']!='view':payload.append(dict(type="view"))
    if sum(i['type']=='view' for i in payload)>8:raise ValueError()
    return payload

_TRANSPORT=r'''
import base64,http.client,json,os,subprocess,time
from pathlib import Path
def invoke(ui):
    conn=http.client.HTTPConnection("gui.local",8000,timeout=6)
    try:
        headers={"Authorization":"Bearer "+Path('/app/.gui_token').read_text().strip(),
                 "Content-Type":"application/json"}
        if ui:conn.request("POST","/v1/action",json.dumps(ui,ensure_ascii=False).encode(),headers)
        else:conn.request("GET","/v1/screenshot",headers=headers)
        res=conn.getresponse()
        assert res.status in (200,204),res.status
        data=res.read(5500000)
        if not ui:
            assert data.startswith(b'\x89PNG')
            return data
        if data.lstrip().startswith(b'{'):
            status=json.loads(data)
            assert not status.get('error') and status.get('ok',True) and status.get('success',True)
    finally:conn.close()
def desktop(cmd):
    return subprocess.check_output(cmd,timeout=15,stderr=subprocess.DEVNULL)
def x11(item):
    op=item['type']
    if op in ('scroll','click'):
        desktop(['xdotool','mousemove',str(item['x']),str(item['y'])])
        n=item.get('dy',0)
        desktop(['xdotool','click','--repeat',str(abs(n) or 1),'--delay','65','1' if not n else ('5' if n>0 else '4')])
    elif op=='key':
        key='+'.join('Shift' if k=='shift' else k for k in item['keys'])
        desktop(['xdotool','key','--clearmodifiers','Return' if key=='Enter' else key])
    elif op=='type':desktop(['xdotool','type','--clearmodifiers','--delay','15','--',item['text']])
'''
_RUN=_TRANSPORT+r'''
import zlib
pixels=[]
def snap():
    raw=invoke(None) if remote else desktop(['import','-window','root','png:-'])
    if globals().get('read_pixels',False):
        rgb=subprocess.run(['convert','png:-','-depth','8','rgb:-'],input=raw,capture_output=True,check=True,timeout=5).stdout
        pixels.append(base64.b64encode(zlib.compress(rgb,2)).decode('ascii'))
    out=subprocess.run(['convert','png:-','-quality','92','jpg:-'],input=raw,capture_output=True,check=True,timeout=5)
    return base64.b64encode(out.stdout).decode('ascii')
os.environ['DISPLAY']=':99'
pics=[]
for j,action in enumerate(payload):
    op=action['type']
    try:
        if op=='view':
            time.sleep(.36 if remote else .18)
            pics.append(snap())
        elif op=='wait':time.sleep(.9)
        else:
            if remote:invoke(action)
            else:x11(action)
            time.sleep((.34 if remote else .21) if op=='click' else .15)
    except Exception as e:
        print(json.dumps([j,type(e).__name__,pics,pixels]))
        break
else:print(json.dumps([len(payload),"OK",pics,pixels]))
'''

def detect(task):
    ui=special._desktop(task)
    s=desk.plain(task)
    if ui=="remote":
        if "bao gia" in s and "hop thu" in s and ("mua sam" in s or "nha cung cap" in s):return "supplier"
        if "cap nhat ho so" in s and "khach hang" in s:return "profiles"
        if re.search(r"(?:duyet|phe duyet) cong no\b",s):return "credit"
        if "don nghi" in s and "nhan su" in s and "duyet" in s:return "vacation"
    if ui=="x11":
        if "so quy" in s and "phieu chi" in s and "tien mat" in s:return "cash"
        if 'xem chung tu' in s and ('luu dap an' in s or 'hop dong lao dong' in s):return "viewer"
    return None

def label(text):
    return {'type':'text','text':text}

_ADVICE={
 'payments':'Ảnh đầu là danh sách gốc. Quy chế đã mở ở tab 2, phiếu ở tab 1. Trên từng phiếu chờ đúng phòng, đọc số tiền, dấu và chữ ký. Cuộn XUỐNG dùng số DƯƠNG (vd. ["scroll",700,450,8]), cuộn LÊN mới dùng số âm; xem cuối phiếu bằng phím End (nếu chưa cuộn thì bấm vùng trống trước rồi bấm End). Nếu thấy TT là trạng thái và Mã LD là lý do, chọn đúng trạng thái, điền mã khi từ chối và bấm nút lưu trên cùng phiếu. Nếu có hai nút riêng, chọn đúng hành động sau khi nhập lý do. Đọc lại danh sách rồi mở ngay phiếu kế tiếp. Không đổi phiếu phòng khác. Trong note ghi mã phiếu và căn cứ.',
 'supplier':'Mở thư yêu cầu, tài liệu quy chế, và các báo giá trong từng thư. Đối chiếu số lượng từng kho, phí, hiệu lực, ngày giao và dấu. Trở lại hộp thư, cuộn xuống form. Chỉ trả lời thư yêu cầu đúng một lần. Điền bằng Tab. Ghi đúng 3 dòng có dấu theo đề.',
 'profiles':'Xem Yêu cầu hỗ trợ và MST, nhớ mã KH. Trong hộp thư chỉ mở bản mới nhất từng KH. Bấm liên kết ảnh để xem dấu, MST, địa chỉ. Phân biệt MST và mã KH. Chỉ đóng yêu cầu đúng, trả lời một lần từng thư trong phạm vi. Form có 4 ô Đến, Tiêu đề, Mã thư trả lời, Nội dung rồi nút Gửi. Dùng Tab.',
 'credit':'Xem quy chế bán chịu và lọc bằng nút Chờ duyệt công nợ. Mở từng đơn và khách hàng, lấy hạn mức, hóa đơn, thu, xét thứ tự, chỉ xử lý đơn chờ. Đọc lại quyết định sau xác nhận.',
 'vacation':'Quy chế PDF đã đọc đầy đủ ở ảnh đầu nếu có, ĐANG Ở TAB 1 — KHÔNG mở lại tab PDF và không bấm thanh tab. Cuộn XUỐNG dùng số DƯƠNG (vd. ["scroll",700,450,8]), cuộn LÊN mới dùng số âm. Nếu bảng có ô Lọc thì lọc ngay theo tên phòng ban. Gộp mở chi tiết + cuộn xuống trong CÙNG 1 work_queue (vd. [[x,y],["view"],["scroll",700,450,8],["view"]]) để xem đủ hồ sơ, quỹ phép, giấy tờ và nút trong 1 lượt. Với dropdown <select> trạng thái (TT), bấm đúng giữa khung chữ nhật rồi thêm ["wait"] trước phím mũi tên (vd. [[x,y],["wait"],["key","Down"],["key","Enter"]] cho DD, hoặc ["key","Down",2] cho TC) thay vì đoán tọa độ mục thả xuống; nếu ảnh không đổi hãy dịch y lên/xuống 8–12px. Khi từ chối trên trang chi tiết, gộp nhập Mã lý do và bấm Không duyệt trong cùng 1 work_queue. Khi về danh sách sau lưu, bấm liên kết Danh sách / Nghỉ phép / Đơn nghỉ phép ở đầu trang và gộp luôn thao tác lọc lại phòng ban trong CÙNG 1 work_queue (KHÔNG dùng alt+Left sau khi bấm Lưu). Khi đã thấy "Đã lưu" hoặc "Không có thay đổi nào để lưu", không bấm Lưu lại mà về danh sách kiểm tra trạng thái thật. Bước chỉ đọc/mở đơn/về danh sách thì viết note ngắn gọn chỉ nêu thao tác xem. Sau khi lưu xong đơn cuối, mở lại bảng danh sách đã lọc để thấy trạng thái sau lưu của tất cả đơn trước khi gọi write_json. Đừng thay đổi ngoài phòng.',
 'cash':'Dựa trên vị trí từng dòng và cột ngày của bảng đang hiển thị. Chỉ xem các dòng có ngày trong tuần yêu cầu. Gộp bấm từng dòng và ["view"] để đọc chứng từ. Xử lý theo đúng thứ tự, số dư và ưu tiên lý do. Với từ chối, chọn lý do đúng trong danh sách rồi bấm từ chối, kiểm tra sau từng quyết định. Ghi tổng thực tế.',
 'viewer':'Đọc từng trang tăng dần, cuộn hoặc thu nhỏ nếu cần. Đọc nhãn và thứ tự ô bên dưới. Dùng enter_answers khi đủ dữ liệu, kiểm tra lại các giá trị đã nhập trên ảnh rồi bấm Lưu đáp án bằng work_queue trước khi kết thúc.'
}

def mail_review(kind):
    if kind=='profiles':
        return ('Đọc danh sách yêu cầu cập nhật hồ sơ ban đầu, thư mới nhất của từng khách, kết quả hồ sơ, '
                'trạng thái yêu cầu và hộp thư đã gửi. Không bỏ khách. decision_json phải là object theo mã KH-... '
                'mỗi giá trị gồm đúng các trường: mail (chuỗi "M-..." đúng thư mới nhất), '
                'sent (SỐ NGUYÊN đếm số bản thư đã gửi đúng người và đúng mã, vd. 1 — KHÔNG phải object hay chuỗi), '
                'closed (boolean true/false đã đóng đúng yêu cầu), ket_qua, reason_code, dia_chi_moi từ bằng chứng. '
                'Không đóng khi từ chối. Kiểm đủ bốn dòng tiếng Việt. ')
    if kind=='supplier':
        return ('Đọc thư gốc của trưởng phòng, quy chế, từng báo giá và thư đi. Kiểm giá giao đủ theo từng kho, '
                'phí, hiệu lực, chữ ký và dấu đỏ. Không loại nhà cung cấp chỉ vì giá cao. '
                'decision_json phải có đúng các khóa: mail (chuỗi "M-..." của thư yêu cầu), '
                'sent (SỐ NGUYÊN đếm số bản thư trả lời hợp lệ đã gửi có đúng mã, người nhận và nhãn, vd. 1 — KHÔNG phải object hay chuỗi), '
                'de_xuat (chuỗi "NCC-..."), tong_gia_tri (số nguyên đồng) và bi_loai (object {"NCC-...":"MA_LY_DO"} hoặc {}) theo chứng từ. '
                'Không thêm khóa thừa ngoài yêu cầu. ')
    return ''


def mail_readback(kind,declared,observed):
    """Compare an independent reread of the outbox and GUI against the report."""
    if not isinstance(declared,dict) or not isinstance(observed,dict):return False
    def sent_once(row):
        return (isinstance(row,dict) and isinstance(row.get('mail'),str)
                and bool(re.fullmatch(r'M-\d+',row['mail'])) and type(row.get('sent'))==int and row['sent']==1)
    if kind=='profiles':
        customers=declared.get('khach_hang')
        if (set(declared)!={'khach_hang'} or not isinstance(customers,dict) or not customers
                or customers.keys()!=observed.keys()):return False
        seen=set()
        for key,row in customers.items():
            actual=observed[key]
            if not re.fullmatch(r'KH-\d+',key) or not sent_once(actual) or actual['mail'] in seen:return False
            seen.add(actual['mail'])
            if not isinstance(row,dict) or set(row)!={'ket_qua','reason_code','dia_chi_moi'}:return False
            approved=row['ket_qua']=='CHAP_NHAN'
            if approved:
                if row['reason_code'] is not None or not isinstance(row['dia_chi_moi'],str) or not row['dia_chi_moi'].strip():return False
            elif (row['ket_qua']!='TU_CHOI' or row['reason_code'] not in ('THIEU_DAU','SAI_MST')
                    or row['dia_chi_moi'] is not None):return False
            if actual.get('closed') is not approved or {k:v for k,v in actual.items() if k not in ('sent','mail','closed')}!=row:return False
        return True
    if kind=='supplier':
        if set(declared)!={'de_xuat','tong_gia_tri','bi_loai'} or not sent_once(observed):return False
        winner,amount,excluded=(declared[f] for f in ('de_xuat','tong_gia_tri','bi_loai'))
        return bool(isinstance(winner,str) and re.fullmatch(desk_mail.VENDOR,winner)
                    and isinstance(excluded,dict) and winner not in excluded and type(amount)==int and amount>0
                    and type(observed.get('tong_gia_tri'))==int
                    and all(isinstance(key,str) and re.fullmatch(desk_mail.VENDOR,key) and
                            isinstance(v,str) and re.fullmatch(r'[A-Z][A-Z0-9_]*',v) for key,v in excluded.items())
                    and {k:v for k,v in observed.items() if k not in ('mail','sent')}==declared)
    return False


class Workflow:
    def __init__(self,d,*,generic=False):
        self.d=d
        self.env=d.env
        self.kind=None if generic else detect(self.env.task)
        self.remote=special._desktop(self.env.task)=="remote"
        self.active=False
        self.history=[]
        self.saved=False
        self.mail_session=None
        self.reader=None
        self.views=[]
        self.cash_photos={}
        self.voucher_photos={}
        self.entries=0
        self.is_screen=True
        self.tool=special._tool("work_queue",
            'Thao tác qua giao diện. steps_json là chuỗi JSON mảng thao tác, tối đa 24 thao tác và 8 ảnh. Mỗi ["click",x,y] hoặc [x,y] là bấm tọa độ thực. ["view"] chụp ảnh trung gian. ["key","Tab"], ["type","chữ"], ["scroll",x,y,6] cuộn xuống (-6 lên), ["wait"] chờ. Tự chụp cuối. Dùng ["key","ctrl+1"] về tab 1, alt+Left quay lại trang trước. Không bấm thanh địa chỉ. Chỉ gửi một lần, đọc trạng thái sau khi lưu.',
            {"steps_json":{"type":"string"},"note":{"type":"string","description":"Ghi lại dữ kiện, mã, số tiền, kết quả đã kiểm tra để dùng sau."}},["steps_json","note"])
        self.inventory=special._tool('record_queue','Đọc ảnh danh sách ban đầu. Chép MỌI phiếu theo thứ tự kể cả ngoài tuần, mỗi dòng [mã, "DD/MM/YYYY", số tiền nguyên đồng]. Chỉ lập danh sách. Không thực hiện giao dịch.',
            {"rows_json":{"type":"string","description":"Mảng JSON các dòng theo đúng thứ tự."}},["rows_json"])
        self.form=special._tool('enter_answers','Nhập từng đáp án theo đúng thứ tự từ trên xuống. Không bấm Lưu. Cần kiểm tra ảnh sau khi nhập.',
            {"values":{"type":"array","items":{"type":"string"},"minItems":2,"maxItems":4},
             "first_x":{"type":"integer"},"first_y":{"type":"integer"}},['values','first_x','first_y'])

    async def execute(self,steps):
        payload=validate(steps,self.remote)
        capture=self.remote and self.kind in ('profiles','supplier','credit')
        code=f'remote={self.remote!r}\npayload={payload!r}\nread_pixels={capture!r}\n'+_RUN
        self.views=[]
        raw=await self.env._exec(actions.program(code,isolated=True),seconds=62)
        n,msg,pics,*extra=json.loads(raw)
        if capture and msg=='OK' and n==len(payload) and extra and len(extra[0])==len(pics):
            from .desk_pixels import View, unpack
            self.views=[View(unpack(x)) for x in extra[0]]
        if type(n)!=int or type(pics)!=list or not all(isinstance(s,str) and re.fullmatch(r"[a-zA-Z0-9+/=]+",s) for s in pics):
            raise ValueError()
        self.history.append([n,msg,len(pics)])
        if pics:
            digest=hashlib.sha256(pics[-1].encode()).digest()
            self.d.same_screen=(digest==self.d.last_screen and any(a["type"] not in ("view","wait") for a in payload[:n]))
            self.d.last_screen=digest
        if n and any(a["type"] not in ("wait","view") for a in payload[:n]):
            self.d.interacted=True
            self.d.typed |= any(a["type"]=="type" for a in payload[:n])
            self.env.acted=True
        self.env.gui_seen=bool(pics)
        out=[label(f"Đã thực hiện {n}/{len(payload)} thao tác. "+("Không lặp thao tác đã gửi." if msg!="OK" else "Ảnh theo thứ tự."))]
        for i,im in enumerate(pics,1):
            out.extend([label(f"Ảnh {i}"),{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+im}}])
        if self.d.proof:
            self.d.proof.record(payload[:n],out if msg=="OK" and n==len(payload) else [])
            self.env.ui_verified=False
        return out if pics else "Chưa có ảnh kiểm tra. Dùng work_queue với [[\"view\"]], không gửi lại giao dịch."

    async def _preload_policy(self):
        """Pre-read the visible policy PDF link on remote vacation apps so policy + list are pinned upfront."""
        from . import screen_reader
        try:
            if not getattr(self.env,'screen_ocr',False):
                self.env.screen_ocr=await screen_reader.setup(self.env)
            if not getattr(self.env,'screen_ocr',False):return None
            prog=(_TRANSPORT+'\n'+screen_reader._FUNCTIONS+
                  "import tempfile\n"
                  "try:\n"
                  "    raw=invoke(None)\n"
                  "    with tempfile.NamedTemporaryFile(dir='/tmp',suffix='.png') as f:\n"
                  "        f.write(raw);f.flush()\n"
                  "        print(json.dumps(read_screen(f.name),ensure_ascii=False))\n"
                  "except Exception:\n"
                  "    print('[]')\n")
            raw=await self.env._exec(actions.program(prog,isolated=True),seconds=22)
            rows=json.loads(raw)
            if not isinstance(rows,list):return None
            pdf_pt=None
            for row in rows:
                try:
                    bx,by,txt=row
                    if type(bx)==int and type(by)==int and 1<=bx<1280 and 90<=by<=340 and re.search(r'quy che|pdf',_plain(str(txt))):
                        pdf_pt=[bx,by];break
                except (ValueError,TypeError):pass
            if not pdf_pt:return None
            res=await self.execute([pdf_pt,['wait'],['wait'],['view'],['click',700,400],['scroll',700,400,8],['view'],['scroll',700,400,8],['view'],['key','End'],['view'],['wait'],['key','ctrl+1'],['wait'],['view']])
            if not isinstance(res,list):return None
            pics=[m for m in res if isinstance(m,dict) and m.get('type')=='image_url']
            if len(pics)<2:return None
            pdf_pics=[]
            for p in pics[:-1]:
                if p not in pdf_pics:pdf_pics.append(p)
            list_pic=pics[-1]
            if pdf_pics and list_pic==pdf_pics[-1]:
                retry=await self.execute([['key','ctrl+1'],['wait'],['view']])
                rpics=[m for m in retry if isinstance(m,dict) and m.get('type')=='image_url'] if isinstance(retry,list) else []
                if rpics:list_pic=rpics[-1]
            self.d.desk.policy_view=[*pdf_pics,list_pic]
            self.d.interacted=False
            self.d.same_screen=False
            self.env.acted=False
            if self.d.proof:
                self.d.proof.submitted=False
                self.d.proof.after=None
            return [label('Quy chế nghỉ phép (đã đọc ĐẦY ĐỦ từ đầu đến cuối liên kết PDF, KHÔNG cần mở lại tab PDF hay chuyển tab 2):'),*pdf_pics,
                    label('Danh sách đơn nghỉ phép hiện tại (ĐANG Ở TAB 1 — không bấm thanh tab trình duyệt):'),list_pic]
        except (ValueError,TypeError,RuntimeError,OSError,TimeoutError):
            return None

    async def prepare(self,web):
        if not self.kind:return []
        out=[]
        if self.kind=="cash":
            path=re.search(r'/app/files/[\w-]+\.pdf',self.env.task)
            if path:
                rule=await self.env.call('document',{'path':path[0],'page':1,'mode':'auto'})
                if isinstance(rule,str):out.append(label(rule))
                elif isinstance(rule,list):out.extend(rule)
        initial=await self.execute([["view"]])
        # A cold remote desktop may initially show only the wallpaper. Keep the
        # first usable inbox as source evidence. Never click to dismiss a screen.
        if self.remote and self.kind in ('supplier','profiles'):
            for _ in range(4):
                if not self.views or self.views[-1].layout(self.kind):break
                initial=await self.execute([['wait'],['wait'],['view']])
        if not isinstance(initial,list):return []
        preloaded=None
        if self.remote and self.kind=="vacation" and ('quy che' in _plain(self.env.task) or 'pdf' in _plain(self.env.task)):
            preloaded=await self._preload_policy()
        out.extend(preloaded if preloaded else initial)
        self.active=True
        contract={'supplier':{'de_xuat','tong_gia_tri','bi_loai'},'profiles':{'khach_hang'}}
        if self.kind in contract and set(getattr(self.env,'report_keys',{}))==contract[self.kind]:
            self.mail_session=desk_mail.Session(self.kind)
            self.env.tools.extend(desk_mail.tools(self.kind))
        if not any(t['function']['name']=='work_queue' for t in self.env.tools):
            self.env.tools.append(self.tool)
        if self.kind=="viewer":self.env.tools.append(self.form)
        if self.kind=="cash" and len(re.findall(r'\b\d\d/\d\d/\d{4}\b',self.env.task))>=2:
            self.env.tools.append(self.inventory)
        return out

    async def turn(self,index,remaining):
        if not self.active:return None
        if self.mail_session:
            desk=self.mail_session
            names={'work_queue'}
            if not desk.attempted:names.add('plan_desk_mail')
            if desk.report:
                if any(k in desk.pending() for k in desk.letters):names.add('fill_reply')
                if desk.filled or 'tickets' in desk.pending() or desk.last in desk.attempted-desk.confirmations:names.add('save_desk')
                if not desk.pending() and desk.readback:names.add('write_json')
            hint=('Giao diện 1280x720. work_queue chỉ điều hướng, chọn trạng thái và chụp. Gộp nhiều view. '
                  'Không bấm Lưu hoặc Gửi bằng work_queue. '+desk.hint(self.d.max_steps-index))
            if self.d.same_screen or desk.repeats:
                hint+=' Ảnh không đổi. Không bấm lại điểm cũ. PDF đã mở ở tab mới thì ctrl+1 về thư. Dùng alt+Left về bảng.'
            return [t for t in self.env.tools if t['function']['name'] in names],hint
        hint=_ADVICE[self.kind]+" Dùng work_queue theo chuỗi ngắn. Ảnh gốc 1280x"+("720." if self.remote else "800.")+" Ghi bằng chứng vào note. Tài liệu có thể mở tab mới. Chỉ thao tác trong phần mềm bài thi."
        names={"work_queue"}
        if self.kind=="cash" and self.inventory in self.env.tools and not self.d.ledger.cash and index<4:
            return [self.inventory],"Chép bảng phiếu theo đúng thứ tự và ngày trong ảnh, đơn vị đồng. Chưa thao tác."
        if self.kind=="cash":
            if self.d.ledger.cash and not self.remote and len(self.history)==1 and len(self.d.ledger.cash)<=8:
                return [self.tool],("Đọc toàn bộ chứng từ đúng tuần trong MỘT work_queue. Chọn tâm cột ngày bên trái từng dòng từ trên xuống rồi view ngay sau từng dòng. "
                    "Mỗi dòng gồm [x,y] rồi [\"view\"]. Xác định y từ dòng có mã tương ứng, bỏ qua các dòng ngoài tuần. Xem lại mã thực sự hiện trên chứng từ. Không đụng nút bên phải. Thứ tự "+str(list(self.d.ledger.cash))+".")
            hint+=" Mỗi note bắt đầu bằng mã phiếu sắp xử lý, nêu lý do và số dư hiện tại. Khi đã biết vị trí các lý do, gộp chọn dòng, mở danh sách, chọn lý do, xác nhận và view vào một work_queue cho một phiếu. Chỉ một quyết định mỗi lượt."
        if self.kind=="viewer":
            names.add("enter_answers")
            if index>=self.d.max_steps-7 and not self.d.typed:
                hint+=" Chuyển ngay sang enter_answers khi đủ dữ liệu. Cần ít nhất hai lượt để lưu và đọc lại."
            hint+=" Tìm vị trí Trang sau, Thu nhỏ theo ảnh hiện tại. Thu nhỏ vừa đủ thấy trang, chụp, rồi lần lượt sang trang và chụp. Có thể gộp nhiều cặp bấm và view."
        if index<4 and self.kind=="vacation":
            if getattr(self.d.desk,'policy_view',None):
                hint+=" Quy chế PDF đã có ĐẦY ĐỦ ở ảnh đầu và ĐANG Ở TAB 1 — KHÔNG chuyển sang tab 2 hay mở lại PDF. Lọc ngay theo tên phòng nếu có ô Lọc; khi mở chi tiết mỗi đơn hãy gộp click mở + view + scroll(700,450,8) + view trong cùng 1 work_queue."
            else:
                hint+=" Nếu bảng cho phép sửa trực tiếp, mã trạng thái CĐ chờ duyệt. Quy chế là liên kết chữ xanh sau nhãn, hãy xác nhận vị trí từ ảnh mới nhất. Mở chi tiết qua mã NP bên trái hàng, đối chiếu trước khi chọn trạng thái. Dùng ctrl+1 quay lại tab chính nếu vừa mở tab mới."
        if index<4 and self.kind=="credit":
            hint+=" Bấm đúng đường dẫn PDF (phần gạch chân). Nếu có nút Chờ duyệt công nợ ở góc trên phải, bấm nó để lọc, không dùng bảng Đã giao."
        if self.kind in ("profiles","supplier"):
            hint+=" Chụp ảnh thư gốc, kết quả từng hồ sơ và danh sách thư đã gửi, mở lại để thấy mã trả lời và người nhận. Cuối cùng ghi JSON để đối chiếu độc lập."
            hint+=" Khi hộp thư có thanh bên, bấm mã thư bên trái bảng, tệp đính kèm ở cuối thư. Khi hộp thư dạng bảng đơn giản, xác định mã thư theo tiêu đề cột. Chỉ BẤM GỬI sau khi xem lại dữ liệu. Đừng lặp. Nội dung là chuỗi nhiều dòng, nhãn khớp nguyên văn đề."
        if self.d.json_path and not self.saved and (index>=self.d.max_steps-8 or remaining<150):
            hint+=" Sắp hết lượt. Dành ngay thời gian cho việc lưu trong ứng dụng. Gộp điền các ô và Tab. Kiểm tra rồi xác nhận, sau cùng ghi JSON."
        if self.d.interacted or (self.d.json_path and (index>=self.d.max_steps-3 or remaining<65)):
            names.add('finish')
            if self.d.json_path:
                names.add('write_json')
                if self.kind not in ('profiles','supplier') and not self.saved and (index>=self.d.max_steps-3 or remaining<65) and not self.d.ledger.refresh():
                    names={'write_json'}
                    hint="Ghi báo cáo ngay bằng write_json, chỉ nêu kết quả đã thực hiện hoặc xác minh. Không ghi dữ liệu giả."
                elif not self.saved and index>=10:hint+=" Đối chiếu đủ từng mã và từng thư trước khi chốt báo cáo. Dành hai lượt cho finish và đối chiếu."
        if self.kind=="viewer" and self.d.typed:
            hint+=" Đối chiếu lại ô nhập và bấm Lưu đáp án ở dưới các ô. Sau khi ứng dụng xác nhận đã lưu thì gọi finish."
        if self.kind in ("credit","vacation"):
            hint+=" Từ ảnh mới nhất, gộp thao tác mở, chụp, quay lại, mở mục tiếp bằng một work_queue có nhiều view. Chừa ít nhất 5 lượt để duyệt, xác minh và ghi báo cáo."
        if self.kind=='payments' and not self.saved:
            tip=getattr(self.d.desk,'list_control',None)
            if tip:
                hint+=" Sau lưu nếu vẫn ở cuối phiếu, dùng Home rồi xem liên kết Danh sách ở gần "+str(tip)+" đã thấy đầu phiếu. Kiểm tra nhãn trước khi bấm. Quay lại qua liên kết, không nhập URL. "
            names.discard('finish')
            names.add('work_queue')
        if self.d.ledger.cash and not self.saved:
            names.discard('finish')
            if not names:names={"work_queue","write_json"}
            if index>=self.d.max_steps-5:names.add("work_queue")
            hint+=" Quyết định đủ phiếu trước, cuối cùng dùng write_json để đối chiếu ảnh trạng thái và ghi tổng. Với hộp danh sách lý do, xem khi mở, gộp chọn lý do và bấm Từ chối cùng lượt. Không sửa phiếu đã ghi."
        if self.saved:
            hint="Đã lưu báo cáo. Gọi finish nếu đã xử lý đủ, không gửi lại giao dịch. Nếu xử lý thêm thì phải cập nhật lại báo cáo."
            if index>=self.d.max_steps-1:names={"finish"}
        return [t for t in self.env.tools if t["function"]["name"] in names],hint

    async def call(self,name,args):
        if self.mail_session and name in ('plan_desk_mail','fill_reply','save_desk'):
            return await self.mail_session.call(self,name,args)
        if name=='record_queue' and self.kind=='cash':
            try:
                self.d.ledger.register_cash(json.loads(args['rows_json']))
                return "Cần xử lý theo thứ tự "+str(list(self.d.ledger.cash.items()))+". Đọc từng chứng từ. Phiếu khác tuần không được đụng tới."
            except (TypeError,ValueError,KeyError,RecursionError):
                return "Chưa khớp danh sách. Kiểm tra mã, định dạng ngày DD/MM/YYYY và số tiền từng phiếu."
        if name=='write_json':
            if self.d.gui and self.kind=='vacation' and self.d.proof.version==0:
                try:
                    doc=json.loads(args.get('json_text',''))
                    claims=isinstance(doc,dict) and any(bool(v) for v in doc.values())
                except (ValueError,TypeError):
                    claims=True
                if claims:
                    return "Chưa có thao tác thay đổi nào trên bảng đơn nghỉ phép. Hãy duyệt/từ chối và bấm Lưu trên giao diện trước khi gọi write_json."
            answer=await self.d.write_json(args)
            if answer.startswith("Đã lưu"):self.saved=True
            return answer
        if name not in ('work_queue','enter_answers'):return None
        try:
            if name=='enter_answers':
                vals=args['values']
                x,y=args['first_x'],args['first_y']
                if not isinstance(vals,list) or not 2<=len(vals)<=4:
                    raise ValueError()
                steps=[[x,y]]
                for i,v in enumerate(vals):
                    if i:steps.append(["key","Tab"])
                    steps.extend([["key","Home"],["key","shift+End"],["key","BackSpace"],["key","ctrl+a"],["key","ctrl+k"],["type",v]])
                self.entries+=1
            else:
                steps=json.loads(args['steps_json'])
            if self.mail_session:
                desk=self.mail_session
                payload=validate(steps,self.remote)
                if any(a['type']=='type' or a.get('keys')==['ctrl','s'] for a in payload):
                    return 'Chỉ dùng fill_reply để điền thư và save_desk để lưu sau khi kiểm ảnh.'
                read=[a for a in payload if a['type'] not in ('wait','view')]
                if read and desk.last_read==read and self.d.same_screen:
                    desk.repeats+=1
                    return 'Không lặp thao tác không đổi ảnh. Kiểm tra tab PDF, dùng ctrl+1 về thư hoặc alt+Left về danh sách.'
                if read:
                    desk.last_read=read
                    desk.repeats=0
                    if any(a['type']!='scroll' for a in read):
                        desk.filled=None
                        desk.last=None
            inventory=list(self.d.ledger.cash) if self.kind=='cash' else []
            collect=(bool(inventory) and not self.cash_photos and row_read(steps,self.remote)
                     and len(validate(steps,self.remote))==2*len(inventory))
            result=await self.execute(steps)
            if name=='work_queue' and isinstance(result,list):
                note_l=str(args.get('note','')).lower()
                only_nav=all(a['type'] in ('scroll','view','wait') for a in validate(steps,self.remote))
                plain_ocr=_plain(' '.join(str(r[2]) for r in (getattr(self.env,'screen_rows',None) or ()) if len(r)>=3))
                has_1of1=bool(re.search(r'\b(?:trang\s+)?1\s*/\s*1\b',plain_ocr))
                if (only_nav or 'pdf' in note_l or 'zoom' in note_l) and (self.d.same_screen or has_1of1):
                    self._pdf_scroll_streak=getattr(self,'_pdf_scroll_streak',0)+1
                    if has_1of1 and (only_nav or self._pdf_scroll_streak>=2):
                        result.insert(0,label('PDF chỉ có 1 trang; dừng cuộn/zoom và quay lại xử lý danh sách.'))
                    elif self._pdf_scroll_streak>=2:
                        result.insert(0,label('Khung hình không đổi sau 2 lần cuộn/zoom (có thể chưa focus khung PDF, sai chiều cuộn hoặc đã tới cuối trang). Nhấp vào giữa khung PDF, thử đổi chiều cuộn (+6 xuống / -6 lên) hoặc nhấn Page_Down 1 lần; nếu vẫn không đổi thì dừng và quay lại xử lý danh sách.'))
                else:
                    self._pdf_scroll_streak=0
                if not only_nav and self.d.same_screen and not self.mail_session:
                    self._same_click_streak=getattr(self,'_same_click_streak',0)+1
                    if self._same_click_streak>=2:
                        result.insert(0,label('Cảnh báo: màn hình KHÔNG đổi sau 2 lần thao tác liên tiếp (tọa độ bấm có thể lệch vài pixel khỏi hộp chọn/nút). Kiểm tra lại đúng giữa khung chữ nhật trên ảnh, dịch y lên/xuống 8–12px (hoặc bấm ô bên cạnh rồi dùng Shift+Tab/Tab); với dropdown <select> thêm ["wait"] sau khi bấm rồi mới nhấn ["key","Down"] và ["key","Enter"].'))
                else:
                    self._same_click_streak=0
            if (self.mail_session and self.mail_session.report and not self.mail_session.pending()
                    and isinstance(result,list) and self.history[-1][1]=='OK' and read
                    and self.history[-1][0]==len(payload) and not self.d.same_screen):
                self.mail_session.readback=True
            if collect and isinstance(result,list):
                pics=[p for p in result if p.get('type')=='image_url']
                if len(pics)==len(inventory):
                    self.cash_photos=dict(zip(inventory,pics))
                    result.insert(0,label("Thứ tự dự kiến "+str(inventory)+". Xác minh tiêu đề và mã thực trên từng ảnh trước khi quyết định."))
            return result
        except (TypeError,ValueError,KeyError,IndexError,RuntimeError,TimeoutError,OSError) as exc:
            if isinstance(exc,ValueError) and str(exc).startswith('Tọa độ click không hợp lệ'):
                return str(exc)
            return 'Sai cú pháp hoặc chưa có ảnh. Bấm bằng [[100,200],["view"]] với x=0..1279 và y=87..689 trên desktop từ xa. Chuyển tab bằng ["key","ctrl+2"] hoặc ["key","ctrl+1"], không bấm ngoài trang. Chỉ dùng tọa độ thực của ảnh, dùng [[\"view\"]] trước để xem màn hình, không lặp thao tác.'
