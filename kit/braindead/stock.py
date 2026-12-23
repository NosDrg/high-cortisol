"""Warehouse reconciliation. Only user-visible controls, never service APIs."""
from __future__ import annotations

import json
import re
import shlex
from datetime import datetime
from decimal import Decimal
from . import actions, special


def require(condition,message):
    if not condition:
        raise ValueError(message)


def day(value):
    return datetime.strptime(value,"%d/%m/%Y").date()


def number(value):
    require(type(value) is int and 0<=value<10**12,"Cần số nguyên không âm")
    return value


def item_code(s):
    require(type(s) is str and re.fullmatch(r"[A-Z0-9][A-Z0-9_./-]{0,49}",s),"Mã cần đọc lại")
    return s


def reconcile(counts,book,transfers,cutoff,policy):
    rates={k.strip().casefold():Decimal(v.replace(",","."))/100 for k,v in
           re.findall(r"(?m)^[ \t]*(\D[^\n%]*?)[ \t]{2,}(\d+(?:[.,]\d+)?)%[ \t]*$",policy)}
    require(rates and "TRONG_DINH_MUC" in policy and "CHO_XU_LY" in policy,"Thiếu quy chế hao hụt")
    before={key:number(book[key]["qty"]) for key in counts}
    seen=set()
    for entry in transfers:
        ident=entry["id"]
        require(ident not in seen,"Trùng phiếu")
        seen.add(ident)
        if day(entry["date"])<=day(cutoff):
            continue
        require(entry["type"] in ("in","out"),"Chưa rõ loại phiếu")
        sign=1 if entry["type"]=="in" else -1
        for key,qty in entry["lines"]:
            if key in before:
                before[key]-=sign*number(qty)
    out=[]
    for key,physical in counts.items():
        rate=rates.get(book[key]["category"].casefold(),Decimal(0))
        limit=int(number(before[key])*rate) if book[key]["unit"].casefold()=="kg" else 0
        delta=number(physical)-before[key]
        if delta:
            out.append(dict(ma_hang=item_code(key),so_luong=delta,
                            phan_loai="TRONG_DINH_MUC" if -limit<=delta<0 else "CHO_XU_LY"))
    return out


def receiving(sheets,orders,policy,total_required):
    """Split by purchase order, handling damage, shortfall and partial closes."""
    reject,changes,plans=[],[],[]
    total=0
    require("DON_MUA_KHONG_HOP_LE" in policy and "GIAO_THIEU" in policy and
            "GIAO_THUA" in policy,"Quy trình không khớp")
    used=set()
    for slip in sheets:
        no=item_code(slip["no"])
        groups=slip["orders"]
        require(type(groups) is list and groups and type(slip["last"]) is bool,"Cần đúng các đơn trên phiếu")
        ids=[item_code(g["po"]) for g in groups]
        require(len(ids)==len(set(ids)) and used.isdisjoint(ids),"Kiểm tra đơn trùng")
        used.update(ids)
        if any(orders[x]["status"] in ("cancelled","closed","absent") for x in ids):
            reject.append(dict(phieu_giao=no,ma_ly_do="DON_MUA_KHONG_HOP_LE"))
            continue
        if "SAI_NCC" in policy:
            norm=lambda s:" ".join(s.casefold().split())
            require(slip['supplier'] and re.fullmatch(r'[0-9-]{9,16}',slip['tax']),"Cần tên và MST bên giao")
            require(all(orders[x]['tax'] and orders[x]['supplier'] for x in ids),"Chưa đủ dữ liệu bên bán")
            if any(orders[x]['tax']!=slip['tax'] or norm(orders[x]['supplier'])!=norm(slip['supplier']) for x in ids):
                reject.append(dict(phieu_giao=no,ma_ly_do="SAI_NCC"))
                continue
        for g in groups:
            key=g['po']
            order=orders[key]
            lines=order['lines']
            require(order['status']=='open' and lines and g['lines'],"Đơn chưa sẵn sàng")
            quantities={}
            for sku,taken,bad in g["lines"]:
                require(item_code(sku) in lines and sku not in quantities,"Kiểm tra lại mã hàng")
                line=lines[sku]
                good=number(taken)-number(bad)
                needed=number(line["ordered"])-number(line["received"])
                require(good>=0 and needed>=0 and (not bad or "HONG" in policy),"Số lượng không hợp lệ")
                qty=min(good,needed)
                quantities[sku]=qty
                total+=qty*number(line['price'])
                for kind,diff in (("HONG",bad),("GIAO_THUA",good-needed),("GIAO_THIEU",needed-qty)):
                    if diff>0:
                        changes.append(dict(phieu_giao=no,ma_hang=sku,loai=kind,so_luong=diff))
            shortage=any(x['ordered']>x['received']+quantities.get(k,0) for k,x in lines.items())
            close=bool(slip['last'] and shortage and "Đóng đơn mua" in policy)
            plans.append(dict(po=key,no=no,qty={k:v for k,v in quantities.items() if v},close=close))
    result={"chenh_lech":changes,"tu_choi":reject}
    if total_required:
        result["tong_gia_tri_nhap"]=total
    return plans,result


_WEB=r'''
import sys, json, re
from urllib.parse import urlsplit
sys.path.insert(0,'/tmp')
from bdbrowser import browser,text,_money
def check(ok,why):
    if not ok: raise ValueError(why)
def nav(p,menu):
    link=p.locator('nav a:visible').filter(has_text=menu)
    url=link.evaluate("a=>a.href")
    check(urlsplit(url).netloc==urlsplit(p.url).netloc,"Nguồn liên kết không khớp")
    p.goto(url,wait_until="domcontentloaded")
    p.locator("main h1:visible").filter(has_text=menu).first.wait_for()
    p.locator('main table:visible').first.wait_for()
def browse(p,menu,filters):
    nav(p,menu)
    for name,value in filters.items():
        if name=='Tìm':field=p.get_by_placeholder('Tìm trong danh sách…',exact=True)
        elif name=="Kho" and menu=="Hàng tồn":field=p.locator("main select:visible")
        else:
            field=p.get_by_label(name,exact=True)
            if not field.count():field=p.get_by_placeholder(name,exact=True)
        if field.evaluate("e=>e.tagName")=="SELECT":
            field.select_option(label=value)
        else:field.fill(value)
        p.wait_for_timeout(1400)
    more=p.get_by_role("button",name=re.compile("^Tải thêm"))
    for _ in range(15):
        if not more.count():break
        n=p.locator("main table tbody tr:visible").count()
        more.first.click()
        p.wait_for_function("n=>document.querySelectorAll('main table tbody tr').length>n",arg=n,timeout=5500)
        p.wait_for_timeout(120)
    count=re.search(r"Đang hiện\s*([\d.]+)\s*/\s*([\d.]+)",text(p),re.I)
    check(count and count[1]==count[2],"Chưa tải hết bảng "+menu)
    return table_rows(p)
def table_rows(p):
    return p.locator("main table tbody tr:visible").evaluate_all("rows=>rows.map(r=>[...r.cells].map(c=>c.innerText.trim()))")
def put(field,value):
    field.fill(str(value))
    check(field.input_value()==str(value),"Không khớp giá trị trên ô nhập")
def choose(field,warehouse):
    options=field.locator("option").all_inner_texts()
    label,=[x for x in options if x.endswith("("+warehouse+")") or x==warehouse]
    field.select_option(label=label)
    check(field.locator("option:checked").inner_text().strip()==label,"Sai kho nhận")
def press(p,name):
    p.get_by_role("button",name=name,exact=True).click()
    p.wait_for_timeout(480)
def submit(p,field,pattern):
    form=field.locator("xpath=ancestor::form[1]")
    if not form.count(): form=p.locator("dialog:visible, [role=dialog]:visible, .modal:visible")
    check(form.count()==1,"Không thấy biểu mẫu")
    button=form.get_by_role("button",name=re.compile(pattern,re.I))
    check(button.count()==1,"Nút lưu chưa rõ")
    button.click()
    p.wait_for_timeout(1250)
    check(not field.count() or not field.first.is_visible(),"Biểu mẫu chưa đóng, cần xác minh")
def open_order(p,key):
    listing=browse(p,'Đơn mua',{'Tìm':key})
    if not any(row[0]==key for row in listing):
        check(re.search(r"Đang hiện\s*0\s*/\s*0",text(p)),"Không rõ mã đơn")
        return dict(status='absent')
    p.locator("main table tbody").get_by_role("link",name=key,exact=True).click()
    return order(p,key)
def order(p,key):
    p.get_by_text("Đơn mua "+key,exact=True).first.wait_for()
    p.wait_for_timeout(200)
    state=text(p)
    status=re.search(r"\nTrạng thái\s*\n(?:[^\w]+\n)?(Đã hủy|Đã đóng|Chờ giao|Nhận một phần|Đã nhận đủ)\b",state)
    check(status,"Không đọc được trạng thái đơn")
    if status[1] in ("Đã hủy","Đã đóng"):return dict(status="cancelled" if status[1]=="Đã hủy" else "closed")
    supplier=re.search(r"\nNhà cung cấp\n([^\n]+)\s+\(NCC-[\w-]+\)\n",state)
    warehouse=re.search(r"\nKho nhận\n[^\n]*\((KHO-[\w-]+)\)",state)
    tax=re.search(r"\nMã số thuế\n([\d-]+)",state)
    check(supplier and tax and warehouse,"Chưa xác minh nhà cung cấp và kho")
    lines={}
    for row in p.locator("main table:visible").first.locator("tbody tr:visible").evaluate_all("rs=>rs.map(r=>[...r.cells].map(c=>c.innerText.trim()))"):
        code,_,_,qty,received,remaining,price=row
        check(code not in lines and _money(qty)==_money(received)+_money(remaining),"Lỗi dòng đặt hàng")
        lines[code]=dict(ordered=_money(qty),received=_money(received),price=_money(price))
    check(lines,"Chưa thấy dòng hàng")
    return dict(status="open",supplier=supplier[1].strip(),tax=tax[1],warehouse=warehouse[1],lines=lines)
def receive(p,edit,before):
    key,no=edit["po"],edit["no"]
    current=open_order(p,key)
    check(current==before and no not in text(p),"Đơn đã thay đổi hoặc trùng phiếu")
    if edit['qty']:
        press(p,"Nhập kho")
        note=p.locator('input[name="deliveryNote"]:visible')
        put(note,no)
        choose(p.locator('select[name="warehouseId"]:visible'),before["warehouse"])
        for item,line in before['lines'].items():
            field=p.locator('input[name="q:'+item+'"]:visible')
            if item in edit["qty"]:
                check(not field.input_value(),"Ô thực nhập không trống")
                put(field,edit["qty"][item])
            elif field.count():check(not field.input_value(),"Có dòng nhập ngoài phiếu")
        submit(p,note,r"^Lập phiếu$")
        after=open_order(p,key)
        check(no in text(p),"Thiếu số phiếu trên đơn mua")
        for item,line in before['lines'].items():
            check(after["lines"][item]["received"]==line["received"]+edit["qty"].get(item,0),"Số thực nhận không khớp")
    if edit['close']:
        press(p,"Đóng đơn mua")
        reason=p.locator('textarea:visible,input[type="text"]:visible')
        check(reason.count()==1 and "lý do" in text(p).lower(),"Không xác định được lý do")
        put(reason,"Bên bán giao lần cuối theo phiếu "+no+", không giao phần thiếu.")
        submit(p,reason,r"^(?:Đóng đơn(?: mua)?|Xác nhận(?: đóng đơn)?)$")
        check(open_order(p,key)["status"]=="closed","Chưa xác nhận đóng đơn mua")
'''


def evidence(value):
    return {"type":"text","text":value}


# The web adapter can re-check at most this many purchase orders in one call.
# This is an execution budget, never a reason to take the first N documents.
_ORDER_BUDGET = 20
_FILE = re.compile(r"/app/files/(?:[\w-][\w. -]*/)*[\w-][\w. -]*\.(?:pdf|png|jpe?g)",re.I)
_PATH = re.compile(
    r"""(?<![\w./\\])(?:[\x60'"“‘](/app/files/[^\x60'"”’\r\n]*)[\x60'"”’]"""
    r"""|(/app/files/[^\s\x60'"“”‘’\[\](),:;!?*|]*))""")
_RECEIPT = r"(?:phiếu (?:giao(?: nhận)?|bàn giao)|chứng từ giao|biên bản giao nhận)(?: hàng)?\b"


def sources(task):
    """Bind only declared documents for a supported action and output contract."""
    if "/app/.session" not in task or special._desktop(task):
        return None
    targets=actions.targets(task)
    if len(targets)!=1 or not re.fullmatch(r"/app/output/[\w-][\w.-]*\.json",targets[0],re.I):
        return None
    text=" ".join(task.casefold().split())
    incoming=bool(re.search(_RECEIPT,text) and "nhập kho" in text)
    keys=actions.json_shape(task)
    if incoming:
        if not ({"chenh_lech","tu_choi"}<=set(keys)<={"chenh_lech","tu_choi","tong_gia_tri_nhap"}):
            return None
        columns={"phieu_giao","ma_hang","loai","so_luong","ma_ly_do"}
    elif "kiểm kê" in text and "điều chỉnh" in text and set(keys)=={"dieu_chinh"}:
        columns={"ma_hang","so_luong","phan_loai"}
    else:
        return None
    # A different result format must be handled before committing on the web.
    block=re.search(r"\x60\x60\x60json\s*(.*?)\x60\x60\x60",task,re.S)
    if not block or set(re.findall(r'"([^"]+)"\s*:',block[1]))!=set(keys)|columns:
        return None
    if any(v is not list for k,v in keys.items() if k!="tong_gia_tri_nhap"):
        return None
    paths=list(dict.fromkeys(q or b.rstrip(".…") for q,b in _PATH.findall(task)))
    paths=[p for p in paths if p!="/app/files/"]
    if len(paths)!=2:
        return None
    count=None
    if incoming:
        dirs=[p for p in paths if re.fullmatch(r"/app/files/(?:[\w-][\w. -]*/)+",p)]
        if len(dirs)!=1:
            return None
        source=dirs[0]
        counts=set(re.findall(r"\b(\d+)\s+(?:bản (?:chụp|scan|sao) )?"+_RECEIPT,text))
        if len(counts)>1 or re.search(r"(?:chỉ xử lý|bỏ qua|ngoại trừ|trừ riêng)\s+(?:\d+ )?"+_RECEIPT,text):
            return None
        if counts:
            count=int(counts.pop())
            if not 1<=count<=_ORDER_BUDGET:
                return None
        elif not re.search(r"(?:tất cả|toàn bộ|mọi) (?:các )?"+_RECEIPT,text):
            return None
    else:
        # Identify the role from the surrounding instruction, never the basename.
        policies=[p for p in paths if re.search(
            r"(?:quy chế|quy trình|chính sách|quy định)[^/\n]{0,100}"+re.escape(p),task,re.I)]
        if len(policies)!=1:
            return None
        source=next(p for p in paths if p!=policies[0])
        if not _FILE.fullmatch(source):
            return None
    policy=next(p for p in paths if p!=source)
    if not _FILE.fullmatch(policy) or not policy.lower().endswith(".pdf"):
        return None
    return dict(incoming=incoming,source=source,policy=policy,count=count)


_MANIFEST=r'''
from pathlib import Path
import json
src=Path(spec["source"])
policy=Path(spec["policy"])
for p in (src,policy):
    if not p.is_relative_to('/app/files') or p.resolve(strict=True)!=p:
        raise ValueError('Unsupported source')
if not policy.is_file():
    raise ValueError('Missing policy')
paths=[]
for p in src.iterdir() if spec['incoming'] else [src]:
    if len(paths)>=limit or p.resolve(strict=True)!=p or not p.is_file() or p==policy:
        raise ValueError("Incomplete or ambiguous evidence")
    paths.append(str(p))
print(json.dumps(sorted(paths)))
'''


def check_sources(spec,paths):
    require(type(paths) is list and 1<=len(paths)<=_ORDER_BUDGET,"Thiếu nguồn hoặc quá ngân sách đọc")
    if spec["count"] is not None:
        require(len(paths)==spec["count"],"Số chứng từ khác yêu cầu")
    require(len(set(paths))==len(paths),"Trùng nguồn")
    for path in paths:
        require(_FILE.fullmatch(path) and path!=spec["policy"],"Sai đường dẫn")
        require((path.rsplit("/",1)[0]+"/" if spec["incoming"] else path)==spec["source"],"Nguồn ngoài phạm vi")
    return paths


class Workflow:
    def __init__(self,delivery):
        self.d=delivery
        self.env=delivery.env
        self.active=False
        self.plan=self.result=None
        self.done=False
        self.sent=False
        self.attempts=0
        self.keys=[]

    async def prepare(self,web):
        t=self.env.task
        if not web:return []
        spec=sources(t)
        if not spec:return []
        self.incoming=spec["incoming"]
        inventory=not self.incoming
        self.spa='bdbrowser' in web
        try:
            scan=f"spec={spec!r}\nlimit={_ORDER_BUDGET}\n"+_MANIFEST
            paths=check_sources(spec,json.loads(await self.env._exec(actions.program(scan,isolated=True),seconds=8)))
            self.policy=await self.env._exec("pdftotext -layout "+shlex.quote(spec["policy"])+" -",seconds=10)
            if self.policy.startswith('Exit ') or not 150<len(self.policy)<14000:return []
            markers=("DON_MUA_KHONG_HOP_LE","GIAO_THIEU","GIAO_THUA") if self.incoming else ("TRONG_DINH_MUC","CHO_XU_LY")
            if not all(word in self.policy for word in markers):return []
            view=[evidence("Quy định từ "+spec["policy"]+"\n"+self.policy)]
            if inventory:
                self.warehouse=re.search(r'\((KHO-[A-Z0-9-]+)\)',t)[1]
                self.cutoff=re.search(r'Cuối ngày (\d\d/\d\d/\d{4})',t,re.I)[1]
                self.record=re.search(r'biên bản kiểm kê số ([A-Z0-9/-]+)',t,re.I)[1]
            else:
                self.n=len(paths)
                view.append(evidence(f"Đã kiểm đếm {self.n} phiếu từ {spec['source']}. Đối chiếu đủ, không bỏ phiếu."))
            for path in paths:
                view.append(evidence("Nguồn "+path))
                if path.lower().endswith(".pdf"):
                    content=await self.env._exec("pdftotext -layout "+shlex.quote(path)+" -",seconds=12)
                    require(len(content)>90 and not content.startswith('Exit '),"Chưa đọc PDF")
                    view.append(evidence(content))
                    if inventory:
                        self.numbers=[int(n) for n in re.findall(r"(?m)^\s*(\d{1,2})[ \t]{2,}\S",content)]
                else:
                    image=await self.env.view_image(path)
                    require(isinstance(image,list),"Chưa có ảnh")
                    view.extend(image)
        except (ValueError,TypeError,AttributeError,TimeoutError,RuntimeError,OSError):
            return []
        schema=('Mảng đầy đủ phiếu theo thứ tự ảnh. Mỗi phiếu là {"no":"số phiếu giao","supplier":"tên bên giao","tax":"MST bên giao giữ số 0",'
               '"last":false,"orders":[{"po":"mã đơn mua","lines":[["mã hàng",số thực nhận,số hỏng]]}]}. '
               'last chỉ true khi bên bán giao lần cuối, không giao phần thiếu. Nếu cột viết tay, dùng số thực nhận, không dùng số giao in sẵn. '
               'Mỗi dòng có 3 phần tử. Nhập 0 khi không có hàng hỏng.' if self.incoming else
               'Mảng mọi dòng biên bản theo thứ tự, mỗi dòng là ["mã hàng",số lượng kiểm kê]. Nối mã xuống dòng, không bỏ dòng.')
        self.read_tool=special._tool("plan_stock","Đối chiếu và tính theo quy chế, chưa ghi. "+schema,
            {"rows_json":{"type":"string","description":"Chuỗi JSON. "+schema}},["rows_json"])
        self.commit_tool=special._tool("confirm_stock","Chỉ xác nhận sau khi khớp dữ liệu đã đọc. Ghi qua biểu mẫu và đọc lại, tự lập báo cáo.",
            {"confirm":{"type":"boolean"}},["confirm"])
        self.env.tools.extend([self.read_tool,self.commit_tool])
        self.active=True
        return view

    async def turn(self,index,remaining):
        if not self.active:return None
        if self.done:
            return [t for t in self.env.tools if t["function"]["name"]=="finish"],"Đã đối chiếu kết quả. Báo cáo các bước đã xác minh và kết thúc."
        if self.plan is not None:
            return [self.commit_tool,self.read_tool],"Đối chiếu từng dòng nguồn và kế hoạch. Gọi confirm_stock(confirm=true) để thực hiện qua giao diện nếu khớp. Nếu sai hãy đọc và nhập lại kế hoạch đầy đủ."
        return [self.read_tool],"Đọc các chứng từ đã cung cấp, gửi đủ từng mã cho plan_stock. Công cụ sẽ đọc bảng của phần mềm, đối chiếu và tính toán."

    async def query(self,arguments,operation,write=False):
        mode="False" if write else "True"
        code=_WEB+_INVENTORY+"\nparams="+repr(arguments)+"\n"+_EXECUTE.replace("READ_MODE",mode).replace("ACTION",repr(operation))
        if not self.spa:
            code="params="+repr(arguments)+"\noperation="+repr(operation)+"\n"+_STATIC
        raw=await self.env._exec(actions.program(code),seconds=98)
        response=json.loads(raw)
        if not response.get("ok"):
            raise RuntimeError(response.get("info","Lỗi web")[:750])
        return response["value"]

    async def plan_it(self,rows):
        require(type(rows) is list and 0<len(rows)<120,"Cần danh sách đủ chứng từ")
        if self.incoming:
            require(len(rows)==self.n,"Thiếu phiếu giao")
            ids=[item_code(g["po"]) for slip in rows for g in slip["orders"]]
            require(0<len(ids)<=_ORDER_BUDGET and all(re.fullmatch(r"DMH-\d+",x) for x in ids),"Kiểm tra mã đơn mua")
            require(len({item_code(s["no"]) for s in rows})==self.n,"Trùng số phiếu giao")
            self.before=await self.query(ids,"orders")
            self.plan,self.result=receiving(rows,self.before,self.policy,"tong_gia_tri_nhap" in self.env.task)
        else:
            counts={item_code(key):number(n) for key,n in rows}
            require(len(counts)==len(rows),"Mã trùng")
            numbers=getattr(self,'numbers',[])
            if numbers and numbers==list(range(1,len(numbers)+1)):
                require(len(counts)==len(numbers),"Thiếu dòng trên biên bản")
            self.before=await self.query(dict(keys=list(counts),warehouse=self.warehouse,cutoff=self.cutoff,record=self.record),"stock")
            book,transfers=self.before["book"],self.before["transfers"]
            changes=reconcile(counts,book,transfers,self.cutoff,self.policy)
            self.plan=[dict(warehouse=self.warehouse,record=self.record,key=x['ma_hang'],qty=x['so_luong'],
                            old=book[x['ma_hang']]['qty']) for x in changes]
            self.result={"dieu_chinh":changes}
        self.source_rows=rows
        self.lines={str(s["no"]):[o["po"] for o in s["orders"]] for s in rows} if self.incoming else counts
        if hasattr(self.d,'ledger'):self.d.ledger.plan(self.lines)
        return "Đối chiếu số liệu nguồn với kế hoạch trước khi xác nhận.\n"+json.dumps(dict(plan=self.plan,report=self.result,before=self.before),ensure_ascii=False)[:8300]

    async def call(self,name,args):
        if not self.active or name not in ("plan_stock","confirm_stock"):return None
        if self.sent:return "Không gửi lại thay đổi."
        try:
            if name=="plan_stock":
                self.plan=self.result=None
                self.attempts+=1
                return await self.plan_it(json.loads(args["rows_json"]))
            if self.plan is None or args.get("confirm") is not True:return "Cần kế hoạch được xác nhận."
            self.sent=True
            if self.plan:
                completed=await self.query(dict(plan=self.plan,before=self.before),"receive" if self.incoming else "adjust",True)
                require(completed==len(self.plan),"Còn thiếu thao tác đã xác nhận")
            if hasattr(self.d,'ledger'):
                self.d.ledger.confirm(self.lines)
                self.d.ledger.expect(self.result)
            result=await self.d.write_json({"json_text":json.dumps(self.result,ensure_ascii=False)})
            self.done=result.startswith("Đã lưu")
            if not self.done:
                self.active=False
                return result+" Không gửi lại thay đổi. Báo cáo đã xác minh "+str(self.result)
            return "Đã đối chiếu trên ứng dụng. "+result+" "+str(self.result)
        except (KeyError,IndexError,TypeError,AttributeError,ValueError,TimeoutError,RuntimeError,OSError) as exc:
            if not self.sent and self.attempts<3 and not isinstance(exc,(RuntimeError,TimeoutError,OSError)):
                return "Đối chiếu chưa thành công. Đọc lại từng mã và kiểm tra số liệu. "+str(exc)[:180]
            self.active=False
            self.env.tools=[t for t in getattr(self.env,"tools",[]) if t["function"]["name"] not in ("plan_stock","confirm_stock")]
            return ("Đã dừng. "+("Có thể đã ghi một phần. Kiểm tra lại trước khi tiếp tục, không gửi trùng." if self.sent else "Chưa ghi, dùng Python để xử lý qua giao diện.")+
                    " "+str(exc)[:750]+" Kế hoạch trước khi dừng "+str(self.plan)[:1500])


_EXECUTE=r'''
import traceback
p=None
verified=[]
operation=ACTION
try:
    with browser(read_only=READ_MODE) as p:
        try:
            if operation=="orders":
                output={k:open_order(p,k) for k in params}
            elif operation=="stock":
                output=inventory(p,params)
            elif operation in ("adjust","receive"):
                for edit in params["plan"]:
                    if operation=="adjust":
                        adjust(p,edit)
                        verified.append(edit['key'])
                    else:
                        receive(p,edit,params['before'][edit["po"]])
                        verified.append(edit["po"])
                output=len(verified)
            else: raise ValueError("Sai công cụ")
            result=dict(ok=True,value=output)
        except Exception as exc:
            stage=[frame.name for frame in traceback.extract_tb(exc.__traceback__) if frame.filename=="<stdin>"][-2:]
            visible=text(p)
            info=(str(exc)[:100] if type(exc)==ValueError else type(exc).__name__)+" "+str(stage)+" Mã đã xác minh "+str(verified)
            result=dict(ok=False,info=info+"\n"+visible[:250]+"\n"+visible[-260:])
except Exception as exc:
    result=dict(ok=False,info=type(exc).__name__)
print(json.dumps(result,ensure_ascii=False))
'''

_INVENTORY=r'''
from datetime import datetime,timedelta
def headers(p):
    return [s.strip().casefold() for s in p.locator('main table:visible').first.locator('thead th:visible').all_inner_texts()]
def cell(row,*fields):
    for key in fields:
        if key in row:return row[key]
    raise ValueError("Thiếu cột "+fields[0])
def stocked(p,warehouse,keys):
    filters={"Kho":warehouse}
    if len(keys)==1:filters["Mã hàng"]=keys[0]
    rows=browse(p,"Hàng tồn",filters)
    h=headers(p)
    book={}
    for raw in rows:
        row=dict(zip(h,raw))
        key=cell(row,"mã hàng","mã vật tư","mã vt")
        check(warehouse in cell(row,"kho","mã kho"),"Sai kho")
        if key not in keys:continue
        check(key not in book,"Trùng SKU trong kho")
        book[key]=dict(qty=_money(cell(row,"tồn","số lượng","tồn kho","số lượng tồn")),
                       category=cell(row,"nhóm hàng","nhóm","nhóm vt"),unit=cell(row,"đơn vị","đvt"))
    check(set(book)==set(keys),"Thiếu mã kiểm kê "+str(set(keys)-set(book)))
    return book
def inventory(p,data):
    warehouse=data["warehouse"]
    book=stocked(p,warehouse,data["keys"])
    cutoff=datetime.strptime(data["cutoff"],"%d/%m/%Y")
    start=(cutoff+timedelta(days=1)).strftime("%d-%m-%Y")
    rows=browse(p,"Phiếu kho",{"Kho":warehouse,"Từ ngày":start})
    h=headers(p)
    links=dict(p.locator("main table tbody a:visible").evaluate_all("els=>els.map(a=>[a.innerText.trim(),a.href])"))
    transfers=[]
    for raw in rows:
        if len(raw)!=len(h):
            check(not any(data["keys"][0] in v for v in raw) and len(rows)==1 and "Đang hiện 0 / 0" in text(p),"Thiếu ô")
            break
        row=dict(zip(h,raw))
        code=cell(row,"số phiếu")
        key=cell(row,"loại").lower()
        stamp=cell(row,"ngày")
        check(datetime.strptime(stamp,"%d-%m-%Y")>cutoff and warehouse==cell(row,"kho"),"Bộ lọc phiếu sai")
        check(key in ("nhập kho","xuất kho"),"Có phiếu khác cần xem riêng")
        url=links[code]
        check(urlsplit(url).netloc==urlsplit(p.url).netloc,"Liên kết phiếu sai")
        p.goto(url,wait_until='domcontentloaded')
        p.locator("main").get_by_text(code,exact=False).first.wait_for()
        p.wait_for_timeout(160)
        check(warehouse in text(p) and code in text(p),"Sai phiếu kho")
        lines=[]
        for grid in p.locator("main table:visible").all():
            detail=[s.strip().casefold() for s in grid.locator('thead th:visible').all_inner_texts()]
            if not set(detail).intersection(("mã hàng","mã vt","mã")):continue
            for cells in grid.locator("tbody tr:visible").evaluate_all("rs=>rs.map(r=>[...r.cells].map(c=>c.innerText.trim()))"):
                record=dict(zip(detail,cells))
                item=cell(record,"mã hàng","mã vt","mã")
                count=_money(cell(record,"số lượng","sl","số lượng nhập","số lượng xuất"))
                lines.append([item,count])
        check(lines,"Không thấy các dòng hàng")
        transfers.append(dict(id=code,date=stamp.replace("-","/"),type="in" if key=="nhập kho" else "out",lines=lines))
    return dict(book=book,transfers=transfers)
'''

_INVENTORY+=r'''
def adjust(p,edit):
    key=edit["key"]
    warehouse=edit["warehouse"]
    before=stocked(p,warehouse,[key])[key]["qty"]
    check(before==edit["old"] and before+edit["qty"]>=0,"Số dư khác trước")
    press(p,"+ Điều chỉnh kiểm kê")
    choose(p.locator('select[name="warehouseId"]:visible'),warehouse)
    put(p.locator('input[name="sku"]:visible'),key)
    put(p.locator('input[name="quantity"]:visible'),edit["qty"])
    ref=p.locator('input[name="countRef"]:visible')
    put(ref,edit["record"])
    submit(p,ref,r"^Lập phiếu$")
    p.reload(wait_until="domcontentloaded")
    actual=stocked(p,warehouse,[key])[key]["qty"]
    check(actual==before+edit["qty"],"Chưa xác minh được tồn sau điều chỉnh")
'''

# Some sites in the kit serve HTML forms rather than a JavaScript shell.
# bdweb keeps the origin, navigation and hidden form fields in the container.
_STATIC=r'''
import sys,re,json,traceback
from datetime import datetime,timedelta
sys.path.insert(0,"/tmp")
import bdweb as w

def check(ok,what):
    if not ok:raise ValueError(what)
def amt(s):
    s=re.sub(r'\s*(?:₫|đ|VND)\s*$', '', s.strip())
    check(re.fullmatch(r"\d+|\d{1,3}(?:[., ]\d{3})+",s),"Không phải số nguyên")
    return int(re.sub(r"\D","",s))
def one(values,what):
    check(len(values)==1,what)
    return next(iter(values))
def menu(page,*labels):
    dest={url for text,url in page.links if text.casefold().lstrip('+ ') in labels}
    return w.read(one(dest,"Không xác định menu "+labels[0]))
def call(page,method,fields):
    found=[i for i,f in enumerate(page.forms) if f["method"]==method and
           set(fields)<={k for k,typ in f['fields'] if typ!='hidden'}]
    idx=one(found,"Biểu mẫu chưa rõ "+str(list(fields)))
    return w.submit(page,idx,fields)
def available(page,method):
    return {k for f in page.forms if f["method"]==method for k,typ in f["fields"] if typ!="hidden"}
def criteria(page,fields):
    opts=available(page,'GET')
    chosen={k:value for names,value in fields for k in names if k in opts}
    return call(page,'GET',chosen) if chosen else page
def stock(warehouse,keys):
    page=menu(w.read(),"tồn kho","hàng tồn")
    page=criteria(page,[(('kho','ma_kho'),warehouse)])
    book={}
    for row,_ in w.collect(page,limit=32):
        i=next((n for n,val in enumerate(row) if val in keys),None)
        if i is None or not re.match(re.escape(warehouse)+r'(?:\b|$)',row[0]):continue
        key=row[i]
        check(key not in book,"Mã hàng không duy nhất")
        book[key]=dict(qty=amt(row[i+4]),unit=row[i+2],category=row[i+3])
    check(set(keys)==set(book),"Thiếu mã trong tồn kho")
    return book,page
def transfers(data):
    warehouse=data['warehouse']
    page=menu(w.read(),"chứng từ kho","phiếu kho")
    cutoff=datetime.strptime(data['cutoff'],'%d/%m/%Y')
    fmt="%d.%m.%Y" if "tu" in available(page,'GET') and 'vt' in available(page,'GET') else "%d/%m/%Y"
    since=(cutoff+timedelta(days=1)).strftime(fmt)
    page=criteria(page,[(("kho","ma_kho"),warehouse),(("tu","tu_ngay","ngay_tu"),since)])
    slips=[]
    for row,links in w.collect(page,limit=125):
        if len(row)<3 or not re.match(re.escape(warehouse)+r"(?:\s|$)",row[2]):continue
        date=one([v for v in row if re.fullmatch(r"\d\d[./-]\d\d[./-]\d{4}",v)],"Ngày chứng từ chưa rõ")
        date=re.sub(r"[.-]","/",date)
        if datetime.strptime(date,"%d/%m/%Y")<=cutoff:continue
        typ=row[1].casefold()
        check(typ in ("nhập kho","xuất kho"),"Loại phiếu chưa rõ")
        doc=w.read(one({url for code,url in links if code==row[0]},"Liên kết phiếu chưa rõ"))
        check(row[0] in doc.text and warehouse in doc.text,"Sai chứng từ")
        lines=[[cells[0],amt(cells[3])] for cells,_ in doc.rows if len(cells)==4]
        check(lines,"Chưa xác minh số lượng")
        slips.append(dict(id=row[0],date=date,type="in" if typ=="nhập kho" else "out",lines=lines))
    return slips
def adjust(edit):
    key,warehouse=edit['key'],edit['warehouse']
    current,page=stock(warehouse,[key])
    check(current[key]['qty']==edit['old'] and edit['old']+edit['qty']>=0,"Kiểm tra tồn kho trước sửa")
    tag="DC["+warehouse+"/"+key+"]"
    if tag in available(page,'POST'):
        call(page,'POST',{'MOI[SO_BB]':edit['record'],tag:str(edit['qty'])})
    else:
        editor=menu(page,"điều chỉnh kiểm kê","lập phiếu điều chỉnh kiểm kê","lập chứng từ điều chỉnh kiểm kê")
        call(editor,'POST',dict(ma_kho=warehouse,ma_hang=key,so_luong=str(edit['qty']),so_bien_ban=edit['record']))
    after,_=stock(warehouse,[key])
    check(after[key]['qty']==edit['old']+edit['qty'],"Tồn sau sửa chưa khớp")
def po(key):
    page=menu(w.read(),"đơn mua","đơn mua hàng")
    filtered=criteria(page,[(("loc","q","tim","tu_khoa"),key)])
    hits=[(cells,links) for cells,links in w.collect(filtered,limit=95) if cells and cells[0]==key]
    if not hits and filtered is not page:
        hits=[(cells,links) for cells,links in w.collect(page,limit=95) if cells and cells[0]==key]
    if not hits:
        raise ValueError("Chưa thấy đúng số đơn, cần kiểm tra lại trên trang")
    row,links=one(hits,"Mã đơn không duy nhất")
    state=row[-1]
    if state in ("HU","Đã hủy","DO","Đã đóng"):
        return dict(status="closed" if state in ("DO","Đã đóng") else "cancelled"),None
    check(state in ("CG","NP","ND","Chờ giao","Nhận một phần","Đã nhận đủ"),"Trạng thái lạ")
    doc=w.read(one({url for label,url in links if label==key},"Liên kết đơn chưa rõ"))
    check(key in doc.text,"Không ở đơn yêu cầu")
    warehouse=re.search(r"Kho nhận.{0,78}?\b(KHO-[A-Z0-9-]+)",doc.text)
    if not warehouse:warehouse=re.search(r"\b(KHO-[A-Z0-9-]+)",row[2])
    check(warehouse,"Thiếu kho nhận")
    tax=re.search(r"Mã số thuế[: ]+([0-9-]{9,16})",doc.text)
    supplier=re.sub(r"^NCC-\d+\s*[-·]\s*|\s*\(NCC-\d+\)$","",row[1]).strip()
    lines={}
    for cells,_ in doc.rows:
        if len(cells)<7 or not cells[3].isdigit():continue
        sku=cells[0]
        n,r,remaining,cost=map(amt,cells[3:7])
        check(sku not in lines and n-r==remaining,"Số lượng trên đơn không khớp")
        lines[sku]=dict(ordered=n,received=r,price=cost)
    check(lines,"Chưa đọc dòng đơn")
    return dict(status="open",supplier=supplier,tax=tax[1] if tax else "",warehouse=warehouse[1],lines=lines),doc
def select_value(page,field,key):
    from html.parser import HTMLParser
    class Options(HTMLParser):
        current=False
        active=False
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag=='select':self.current=attrs.get('name')==field
            if tag=='option' and self.current:
                self.active='disabled' not in attrs
                self.value=attrs.get('value')
                self.label=''
        def handle_data(self,data):
            if self.active:self.label+=data
        def handle_endtag(self,tag):
            if tag=='option' and self.active:
                if re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',self.label) or self.value==key:
                    choices.add(self.value or self.label.strip())
                self.active=False
            if tag=='select':self.current=False
    choices=set()
    p=Options()
    p.feed(page.html)
    return one(choices,'Không có đúng một kho trên biểu mẫu')
def receipt_fields(page,edit,before):
    opts=available(page,'POST')
    variants=[('MOI[SO_PG]','MOI[KHO]','NHAP[',']'),('so_phieu_giao','kho_nhap','nhap_',''),
              ('delivery_ref','warehouse_id','qty_','')]
    ref,wh,prefix,suffix=one([v for v in variants if {v[0],v[1]}<=opts],
                             'Không xác định được biểu mẫu nhận hàng')
    fields={ref:edit['no'],wh:select_value(page,wh,before['warehouse'])}
    for key,qty in edit['qty'].items():
        field=prefix+key+suffix
        check(field in opts and key in before['lines'] and type(qty)==int and qty>=0,'Sai trường số lượng')
        fields[field]=str(qty)
    check(any(n>0 for n in edit['qty'].values()),'Phiếu không có số lượng dương')
    return fields
def receive(edit,before):
    key,no=edit['po'],edit['no']
    current,page=po(key)
    check(current==before and no not in page.text,"Đơn đã thay đổi")
    if edit["qty"]:
        fields=receipt_fields(page,edit,before)
        call(page,'POST',fields)
        after,page=po(key)
        check(no in page.text,"Không tìm thấy phiếu vừa nhập")
        for item,line in before['lines'].items():
            check(after["lines"][item]["received"]==line["received"]+edit["qty"].get(item,0),"Số thực nhận không khớp")
    if edit["close"]:
        reason="Giao lần cuối theo phiếu "+no
        status="TT["+key+"]"
        if status in available(page,"POST"):
            fields={status:"DO","LYDO["+key+"]":reason}
        elif "reason" in available(page,"POST"):fields={"reason":reason}
        else:fields={"ly_do_dong":reason}
        call(page,'POST',fields)
        check(po(key)[0]['status']=="closed","Chưa xác minh đóng đơn")
verified=[]
try:
    if operation=="orders":
        result={key:po(key)[0] for key in params}
    elif operation=="stock":
        book,_=stock(params["warehouse"],params["keys"])
        result=dict(book=book,transfers=transfers(params))
    else:
        for item in params["plan"]:
            if operation=="adjust":
                adjust(item)
                verified.append(item["key"])
            elif operation=="receive":
                receive(item,params["before"][item["po"]])
                verified.append(item["po"])
            else:raise ValueError("Lệnh không hợp lệ")
        result=len(verified)
    response=dict(ok=True,value=result)
except Exception as exc:
    stage=[frame.name for frame in traceback.extract_tb(exc.__traceback__) if frame.filename=="<stdin>"][-2:]
    info=(str(exc)[:120] if type(exc)==ValueError else type(exc).__name__)+" "+str(stage)+" Mã đã xác minh "+str(verified)
    response=dict(ok=False,info=info)
print(json.dumps(response,ensure_ascii=False))
'''
