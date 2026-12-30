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
    rates={}
    for k,v in re.findall(r"(?m)^[ \t]*([^\d\s%][^\r\n%]*?)[ \t]+(\d+(?:[.,]\d+)?)%[ \t]*\r?$",policy):
        key=" ".join(k.split()).casefold()
        rate=Decimal(v.replace(",","."))/100
        require(rate<=1 and rates.get(key,rate)==rate,"Mức hao hụt không hợp lệ hoặc mâu thuẫn")
        rates[key]=rate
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
        rate=rates.get(" ".join(book[key]["category"].split()).casefold(),Decimal(0))
        limit=int(number(before[key])*rate) if book[key]["unit"].casefold()=="kg" else 0
        delta=number(physical)-before[key]
        if delta:
            out.append(dict(ma_hang=item_code(key),so_luong=delta,
                            phan_loai="TRONG_DINH_MUC" if -limit<=delta<0 else "CHO_XU_LY"))
    return out


def count_rows(rows,extended):
    counts={}; excluded=[]
    for index,row in enumerate(rows,1):
        require(isinstance(row,list) and len(row)==(4 if extended else 2),"Thiếu cột biên bản")
        if extended:
            seq,key,n,held=row
            require(type(seq) is int and seq==index and type(held) is bool,"Sai số dòng hoặc cờ giữ hộ")
        else:
            key,n=row
            held=False
        item_code(key);number(n)
        if held:
            excluded.append(dict(dong=index,ma_ly_do="HANG_GIU_HO"))
        else:
            require(extended or key not in counts,"Mã trùng")
            counts[key]=number(counts.get(key,0)+n)
    require(counts,"Chưa đọc được hàng thuộc kho")
    return counts,excluded


def inventory_plan(rows,snapshot,cutoff,policy,extended):
    counts,excluded=count_rows(rows,extended)
    book=snapshot['book']
    missing=counts.keys()-book.keys()
    if missing:
        require(extended and snapshot.get('complete') is True and book,
                "Thiếu bằng chứng bảng tồn đầy đủ của kho")
        for seq,key,n,held in rows:
            if not held and key in missing:excluded.append(dict(dong=seq,ma_ly_do='KHONG_THUOC_KHO'))
        counts={k:v for k,v in counts.items() if k in book}
    changes=reconcile(counts,book,snapshot["transfers"],cutoff,policy)
    report={'dieu_chinh':changes}
    if extended:
        require(all(k in policy for k in ('HANG_GIU_HO','KHONG_THUOC_KHO')),'Thiếu quy tắc loại dòng')
        report['loai_khoi_bien_ban']=sorted(excluded,key=lambda x:x['dong'])
        report['tong_gia_tri_chenh_lech']=sum(
            r['so_luong']*number(book[r['ma_hang']]['cost']) for r in changes)
    return counts,report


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
        require(all(x in orders for x in ids),"Thiếu đơn mua trong dữ liệu nguồn")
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
                require(sku not in quantities,f"Trùng mã hàng {sku} trên {key}")
                require(item_code(sku) in lines,f"Kiểm tra lại mã hàng: {sku} không có trên {key} (mã trên đơn: {', '.join(sorted(lines))})")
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
            forbid_close=bool(re.search(r'(?i)không\s+(?:được\s+)?(?:bấm\s+|nhấn\s+|chọn\s+)?[“"\'\x60]?đóng\s+đơn\s+mua',policy))
            close=bool(slip['last'] and shortage and "Đóng đơn mua" in policy and not forbid_close)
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
        if not field.count() and name in ("Kho","Mã hàng","Từ ngày"):
            field=p.locator('main [aria-label="'+name+'"]:visible')
        check(field.count()==1,"Bộ lọc không duy nhất "+name)
        if field.evaluate("e=>e.tagName")=="SELECT":
            labels=[s.strip() for s in field.locator("option").all_inner_texts()]
            hit=[s for s in labels if s==value or s.endswith("("+value+")") or s.startswith(value+' · ')]
            check(len(hit)==1,"Không rõ lựa chọn bộ lọc "+name)
            field.select_option(label=hit[0])
        else:
            if name=="Từ ngày" and field.get_attribute('type')=='date':
                value=datetime.strptime(value,'%d-%m-%Y').date().isoformat()
            field.fill(value)
            try:field.blur()
            except Exception:pass
        p.wait_for_timeout(2000)
        if name=="Mã hàng":
            try:p.wait_for_function("v=>(document.body.innerText||'').includes(v)",arg=str(value),timeout=3000)
            except Exception:pass
    more=p.get_by_role("button",name=re.compile("^Tải thêm"))
    for _ in range(15):
        if not more.count() or not more.first.is_visible() or not more.first.is_enabled():break
        shown=re.search(r"Đang hiện\s*([\d.]+)\s*/\s*([\d.]+)",text(p),re.I)
        if shown and shown[1]==shown[2]:break
        n=p.locator("main table tbody tr:visible").count()
        more.first.click()
        p.wait_for_function(
            "n=>{const r=document.querySelectorAll('main table tbody tr').length;"
            "if(r>n)return true;"
            "const m=(document.body.innerText||'').match(/Đang hiện\\s*([\\d.]+)\\s*\\/\\s*([\\d.]+)/i);"
            "return Boolean(m&&m[1]===m[2]);}",
            arg=n,timeout=6000)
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
    try:
        field.first.wait_for(state="hidden",timeout=7000)
    except Exception:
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
        try:submit(p,note,r"^Lập phiếu$")
        except (OSError,RuntimeError,TimeoutError,ValueError):pass
        after=open_order(p,key)
        check(no in text(p),"Thiếu số phiếu trên đơn mua")
        for item,line in before['lines'].items():
            check(after["lines"][item]["received"]==line["received"]+edit["qty"].get(item,0),"Số thực nhận không khớp")
    if edit['close']:
        press(p,"Đóng đơn mua")
        reason=p.locator('textarea:visible,input[type="text"]:visible')
        check(reason.count()==1 and "lý do" in text(p).lower(),"Không xác định được lý do")
        put(reason,"Bên bán giao lần cuối theo phiếu "+no+", không giao phần thiếu.")
        try:submit(p,reason,r"^(?:Đóng đơn(?: mua)?|Xác nhận(?: đóng đơn)?)$")
        except (OSError,RuntimeError,TimeoutError,ValueError):pass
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
    elif "kiểm kê" in text and "điều chỉnh" in text and set(keys) in (
            {"dieu_chinh"},{"dieu_chinh","loai_khoi_bien_ban","tong_gia_tri_chenh_lech"}):
        columns={"ma_hang","so_luong","phan_loai"}
        if "loai_khoi_bien_ban" in keys:columns.update(("dong","ma_ly_do"))
    else:
        return None
    # A different result format must be handled before committing on the web.
    block=re.search(r"\x60\x60\x60json\s*(.*?)\x60\x60\x60",task,re.S)
    if not block or set(re.findall(r'"([^"]+)"\s*:',block[1]))!=set(keys)|columns:
        return None
    if any(v is not list for k,v in keys.items() if k not in ("tong_gia_tri_nhap","tong_gia_tri_chenh_lech")):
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
        self.extended=not self.incoming and "loai_khoi_bien_ban" in actions.json_shape(t)
        inventory=not self.incoming
        self.spa='bdbrowser' in web
        try:
            scan=f"spec={spec!r}\nlimit={_ORDER_BUDGET}\n"+_MANIFEST
            paths=check_sources(spec,json.loads(await self.env._exec(actions.program(scan,isolated=True),seconds=8)))
            self.policy=await self.env._exec("pdftotext -layout "+shlex.quote(spec["policy"])+" -",seconds=10)
            if self.policy.startswith('Exit ') or not 150<len(self.policy)<14000:return []
            markers=("DON_MUA_KHONG_HOP_LE","GIAO_THIEU","GIAO_THUA") if self.incoming else ("TRONG_DINH_MUC","CHO_XU_LY")
            if not all(word in self.policy for word in markers):return []
            if self.extended and not all(word in self.policy for word in ('KHONG_THUOC_KHO','HANG_GIU_HO')):return []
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
        if self.extended:
            schema=('Nhập mảng mọi dòng [số thứ tự,"mã hàng",số lượng,giữ hộ true/false] theo thứ tự trên biên bản, '
                    'kể cả dòng không thuộc kho và mã xuất hiện nhiều lần. Chỉ bật true khi chứng từ ghi giữ hộ.')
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
        import time as _t
        dl=getattr(self.d,'deadline',None)
        rem=max(0,int(dl-_t.monotonic()-15)) if dl else 0
        secs=max(98,min(180,rem)) if rem>=98 else (max(30,rem) if rem>0 else 98)
        raw=await self.env._exec(actions.program(code),seconds=secs)
        from .report_shape import strict_json
        response=strict_json(raw)
        if not response.get("ok"):
            if write and hasattr(self.d,'ledger'):
                book=self.d.ledger
                partial=response.get('verified',[])
                ids=[v['po' if self.incoming else 'key'] for v in arguments['plan']]
                if isinstance(partial,list) and partial==ids[:len(partial)] and len(partial)<len(ids):
                    n=len(partial)
                    if response.get('stopped')==ids[n] and not getattr(self,'recovery_used',False):
                        self.recovery_used=True
                        item=arguments['plan'][n]
                        try:
                            observed=await self.query(dict(edit=item,before=self.before),'inspect_'+operation)
                        except (OSError,TimeoutError,RuntimeError,ValueError,KeyError,TypeError):observed=None
                        if observed==ids[n]:
                            book.recovered.add(ids[n])
                            prefix=partial+[ids[n]]
                            if len(prefix)==len(ids):return prefix
                            # The interrupted entry was proven saved. Only the untouched suffix can be submitted.
                            try:
                                rest=await self.query({**arguments,'plan':arguments['plan'][n+1:]},operation,True)
                                require(isinstance(rest,list) and rest==ids[n+1:],"Thiếu xác nhận lô tiếp theo")
                            except (OSError,TimeoutError,RuntimeError,ValueError,KeyError,TypeError):
                                book.readback_group(prefix)
                                raise
                            return prefix+rest
                    if response.get('stopped')==ids[n] and ids[n+1:]:book.release_unstarted(ids[n+1:])
                    book.readback_group(partial)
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
            extended=getattr(self,'extended',False)
            counts,_=count_rows(rows,extended)
            numbers=getattr(self,'numbers',[])
            if numbers and numbers==list(range(1,len(numbers)+1)):
                require(len(rows)==len(numbers),"Thiếu dòng trên biên bản")
            self.before=await self.query(dict(keys=list(counts),warehouse=self.warehouse,cutoff=self.cutoff,
                                              record=self.record,extended=extended),"stock")
            book=self.before['book']
            counts,self.result=inventory_plan(rows,self.before,self.cutoff,self.policy,extended)
            changes=self.result['dieu_chinh']
            self.plan=[dict(warehouse=self.warehouse,record=self.record,key=x['ma_hang'],qty=x['so_luong'],
                            old=book[x['ma_hang']]['qty']) for x in changes]
        self.source_rows=rows
        self.lines={x['po' if self.incoming else 'key']:x for x in self.plan}
        require(len(self.lines)==len(self.plan),"Mã thao tác trùng")
        if hasattr(self.d,'ledger'):self.d.ledger.plan(self.lines)
        return "Đối chiếu số liệu nguồn với kế hoạch trước khi xác nhận.\n"+json.dumps(dict(plan=self.plan,report=self.result,before=self.before),ensure_ascii=False)[:8300]

    async def call(self,name,args):
        if not self.active or name not in ("plan_stock","confirm_stock"):return None
        if self.sent:return "Không gửi lại thay đổi."
        try:
            if name=="plan_stock":
                self.plan=self.result=None
                self.attempts+=1
                from .report_shape import strict_json
                return await self.plan_it(strict_json(args["rows_json"]))
            if self.plan is None or args.get("confirm") is not True:return "Cần kế hoạch được xác nhận."
            book=getattr(self.d,'ledger',None)
            if book:
                require(book.items==self.lines and self.plan==list(self.lines.values()),"Kế hoạch thay đổi, chưa ghi")
                if self.plan:book.dispatch_group(self.lines)
            self.sent=True
            if self.plan:
                completed=await self.query(dict(plan=self.plan,before=self.before),"receive" if self.incoming else "adjust",True)
                if book:
                    require(isinstance(completed,list) and completed==list(self.lines)[:len(completed)],
                            "Sai mã hoặc thứ tự xác nhận sau lưu")
                    book.readback_group(completed)
                    require(completed==list(self.lines),"Còn thiếu thao tác đã xác nhận")
                else:
                    require(completed==list(self.lines) or completed==len(self.plan),"Còn thiếu thao tác đã xác nhận")
            if book:book.expect(self.result)
            result=await self.d.write_json({"json_text":json.dumps(self.result,ensure_ascii=False)})
            self.done=result.startswith("Đã lưu")
            if not self.done:
                self.active=False
                return result+" Không gửi lại thay đổi. Báo cáo đã xác minh "+str(self.result)
            return "Đã đối chiếu trên ứng dụng. "+result+" "+str(self.result)
        except (KeyError,IndexError,TypeError,AttributeError,ValueError,TimeoutError,RuntimeError,OSError) as exc:
            if not self.sent:self.plan=self.result=None
            if not self.sent and self.attempts<3 and not isinstance(exc,(RuntimeError,TimeoutError,OSError)):
                return "Đối chiếu chưa thành công. Đọc kỹ lại ảnh/chứng từ gốc, sửa đúng mã hoặc số lượng rồi gọi lại plan_stock. "+str(exc)[:320]
            self.active=False
            self.env.tools=[t for t in getattr(self.env,"tools",[]) if t["function"]["name"] not in ("plan_stock","confirm_stock")]
            return ("Đã dừng. "+("Có thể đã ghi một phần. Kiểm tra lại trước khi tiếp tục, không gửi trùng." if self.sent else "Chưa ghi, dùng Python để xử lý qua giao diện.")+
                    " "+str(exc)[:750]+" Kế hoạch trước khi dừng "+str(self.plan)[:1500])


_VERIFY=r'''
def verify_saved(edit,before,read_po,read_stock):
    if 'po' in edit:
        key=edit['po']
        old=before[key]
        current,body=read_po(key)
        if edit.get('close') or not edit['qty']:return None
        if not re.search(r'(?<![\w/-])'+re.escape(edit['no'])+r'(?![\w/-])',body):return None
        if current.get('status')!='open' or current.get('warehouse')!=old['warehouse']:return None
        if any(current.get(k)!=old.get(k) for k in ('supplier','tax')):return None
        if current['lines'].keys()!=old['lines'].keys():return None
        for sku,line in old['lines'].items():
            if current['lines'][sku]!={**line,'received':line['received']+edit['qty'].get(sku,0)}:return None
        return key
    key=edit['key']
    qty,body=read_stock(edit['warehouse'],key)
    if qty!=edit['old']+edit['qty']:return None
    if not any(all(re.search(r'(?<![\w/-])'+re.escape(code)+r'(?![\w/-])',line)
                       for code in (key,edit['warehouse'],edit['record'])) for line in body.splitlines()):return None
    return key
'''

_EXECUTE=_VERIFY+r'''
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
            elif operation in ('inspect_adjust','inspect_receive'):
                def _read_stock(wh,k):
                    qty=stocked(p,wh,[k])[k]['qty']
                    slips=browse(p,"Phiếu kho",{"Kho":wh,"Mã hàng":k})
                    links=dict(p.locator("main table tbody a:visible").evaluate_all("els=>els.map(a=>[a.innerText.trim(),a.href])"))
                    lines=[]
                    rec=params['edit'].get('record','')
                    for r in slips:
                        line=' '.join(r)
                        if wh in line and rec and rec in line and r and r[0] in links:
                            url=links[r[0]]
                            if urlsplit(url).netloc==urlsplit(p.url).netloc:
                                p.goto(url,wait_until='domcontentloaded')
                                p.locator("main").get_by_text(r[0],exact=False).first.wait_for()
                                p.wait_for_timeout(160)
                                if re.search(r'(?<![\w/-])'+re.escape(k)+r'(?![\w/-])',text(p)):
                                    lines.append(line+' '+k)
                    return qty,'\n'.join(lines)
                output=verify_saved(params['edit'],params['before'],lambda k:(open_order(p,k),text(p)),_read_stock)
            elif operation in ("adjust","receive"):
                for edit in params["plan"]:
                    if operation=="adjust":
                        adjust(p,edit)
                        verified.append(edit['key'])
                    else:
                        receive(p,edit,params['before'][edit["po"]])
                        verified.append(edit["po"])
                output=verified
            else: raise ValueError("Sai công cụ")
            result=dict(ok=True,value=output)
        except Exception as exc:
            stage=[frame.name for frame in traceback.extract_tb(exc.__traceback__) if frame.filename=="<stdin>"][-2:]
            visible=text(p)
            info=(str(exc)[:100] if type(exc)==ValueError else type(exc).__name__)+" "+str(stage)+" Mã đã xác minh "+str(verified)
            result=dict(ok=False,info=info+"\n"+visible[:250]+"\n"+visible[-260:],verified=verified)
            if operation in ('adjust','receive') and 'edit' in globals():result['stopped']=edit.get('po',edit.get('key'))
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
def stocked(p,warehouse,keys,extended=False):
    filters={"Kho":warehouse}
    if len(keys)==1 and not extended:filters["Mã hàng"]=keys[0]
    rows=browse(p,"Hàng tồn",filters)
    h=headers(p)
    check(len(set(h))==len(h),"Tiêu đề tồn kho trùng")
    book={}
    for raw in rows:
        check(len(h)==len(raw),"Dòng tồn kho thiếu cột")
        row=dict(zip(h,raw))
        key=cell(row,"mã hàng","mã vật tư","mã vt")
        check(re.search(r'(?<![\w-])'+re.escape(warehouse)+r'(?![\w-])',cell(row,"kho","mã kho")),"Sai kho")
        if key not in keys:continue
        check(key not in book,"Trùng SKU trong kho")
        book[key]=dict(qty=_money(cell(row,"tồn","số lượng","tồn kho","số lượng tồn")),
                       category=cell(row,"nhóm hàng","nhóm","nhóm vt"),unit=cell(row,"đơn vị","đvt"))
        if extended:book[key]['cost']=_money(cell(row,"giá vốn","đơn giá vốn"))
    check(bool(book) if extended else set(book)==set(keys),"Thiếu mã kiểm kê "+str(set(keys)-set(book)))
    return book
def inventory(p,data):
    warehouse=data["warehouse"]
    book=stocked(p,warehouse,data["keys"],data.get('extended',False))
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
    return dict(book=book,transfers=transfers,complete=True)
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
    try:submit(p,ref,r"^Lập phiếu$")
    except (OSError,RuntimeError,TimeoutError,ValueError):pass
    p.reload(wait_until="domcontentloaded")
    actual=stocked(p,warehouse,[key])[key]["qty"]
    check(actual==before+edit["qty"],"Chưa xác minh được tồn sau điều chỉnh")
'''

# Some sites in the kit serve HTML forms rather than a JavaScript shell.
# bdweb keeps the origin, navigation and hidden form fields in the container.
_STATIC=_VERIFY+r'''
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
def confirm_view(page,action,expected):
    # Several interfaces first render a non-mutating preview. The second
    # POST is permitted only for the exact operation just reviewed.
    if page is None or 'Xác nhận thao tác' not in page.text:return
    check(action in page.text.casefold(),'Sai loại chứng từ xác nhận')
    pairs=[tuple(row) for row,_ in page.rows]
    check(len(pairs)==len(expected) and all(len(row)==2 for row in pairs)
          and dict(pairs)==expected,'Bảng xác nhận khác kế hoạch đã duyệt')
    i=one([i for i,form in enumerate(page.forms) if form['method']=='POST'],'Không rõ biểu mẫu xác nhận')
    check(all(t in ('hidden','submit') for _,t in page.forms[i]['fields']),'Biểu mẫu xác nhận còn ô nhập')
    label,name,value=one(page.buttons[i],'Không rõ nút xác nhận')
    check(label=='Xác nhận','Không có nút xác nhận đúng')
    saved=w.submit(page,i,{name:value} if name else {})
    check(saved is not None and 'Xác nhận thao tác' not in saved.text,'Chưa qua bước xác nhận')
def send_form(page,fields,action,expected):
    try:
        preview=call(page,'POST',fields)
        confirm_view(preview,action,expected)
    except (OSError,RuntimeError,TimeoutError) as exc:
        # Never repeat a write with an unknown outcome. Workflow.query will
        # inspect the affected ID once and only resume an untouched suffix.
        raise ValueError('Mất phản hồi khi ghi '+action+' ('+type(exc).__name__+')') from exc
def available(page,method):
    return {k for f in page.forms if f["method"]==method for k,typ in f["fields"] if typ!="hidden"}
def criteria(page,fields):
    opts=available(page,'GET')
    chosen={k:value for names,value in fields for k in names if k in opts}
    return call(page,'GET',chosen) if chosen else page
def stock(warehouse,keys,extended=False):
    home=w.read()
    try:
        page=menu(home,"tồn kho","hàng tồn")
    except ValueError:
        page=menu(home,"kho")
        opts=available(page,'GET')
        check(bool(re.search(r'(?i)tồn\s*kho|hàng\s*tồn|số\s*lượng\s*tồn|mã\s*(?:hàng|vật\s*tư|vt)',page.text))
              and (bool(page.rows) or bool(opts&{'kho','ma_kho','vt','ma_vt','ma_hang','sku'})),
              "Trang Kho không phải bảng tồn kho")
    filters=[(('kho','ma_kho'),warehouse)]
    if len(keys)==1 and not extended:
        filters.append((('vt','ma_vt','ma_hang','sku'),next(iter(keys))))
    page=criteria(page,filters)
    book={}
    rows=w.collect(page,limit=120,require_complete=True) if extended else w.collect(page,limit=120)
    for row,_ in rows:
        i=next((n for n,val in enumerate(row) if val in keys),None)
        if i is None or not re.match(re.escape(warehouse)+r'(?![\w-])',row[0]):continue
        key=row[i]
        check(key not in book,"Mã hàng không duy nhất")
        book[key]=dict(qty=amt(row[i+4]),unit=row[i+2],category=row[i+3])
        if extended:book[key]['cost']=amt(row[i+5])
    if not book and getattr(page,'html',''):
        # Grouped static layout: one heading per warehouse followed by a table without a warehouse column.
        from html.parser import HTMLParser
        class WhTables(HTMLParser):
            def __init__(self):
                super().__init__()
                self.wh=None;self.found=False;self.in_table=0;self.in_tr=False;self.in_td=False
                self.cell=[];self.row=[];self.rows=[];self.buf=[]
            def _flush_heading(self):
                txt=' '.join(''.join(self.buf).split())
                self.buf=[]
                if txt and not self.in_table:
                    m=re.search(r'(?<![\w-])(KHO-[A-Z0-9-]+)(?![\w-])',txt)
                    if m:
                        self.wh=m[1]
                        if self.wh==warehouse:self.found=True
            def handle_starttag(self,tag,attrs):
                if tag in ('h1','h2','h3','h4','h5','h6','section','div','p','caption','table'):
                    self._flush_heading()
                if tag=='table':self.in_table+=1
                elif tag=='tr' and self.in_table:self.in_tr=True;self.row=[]
                elif tag=='td' and self.in_tr:self.in_td=True;self.cell=[]
            def handle_endtag(self,tag):
                if tag=='td' and self.in_td:
                    self.row.append(' '.join(''.join(self.cell).split()))
                    self.in_td=False
                elif tag=='tr' and self.in_tr:
                    if self.row and self.wh==warehouse:self.rows.append(self.row)
                    self.in_tr=False
                elif tag=='table' and self.in_table:self.in_table-=1
                elif tag in ('h1','h2','h3','h4','h5','h6','p','caption','strong','b','span','div') and not self.in_table:
                    self._flush_heading()
            def handle_data(self,data):
                if self.in_td:self.cell.append(data)
                elif not self.in_table:self.buf.append(data)
        wt=WhTables()
        wt.feed(page.html)
        wt._flush_heading()
        if wt.found:
            for row in wt.rows:
                if len(row)<(6 if extended else 5) or row[0] not in keys:continue
                key=row[0]
                check(key not in book,"Mã hàng không duy nhất")
                book[key]=dict(qty=amt(row[4]),unit=row[2],category=row[3])
                if extended:book[key]['cost']=amt(row[5])
    check(bool(book) if extended else set(keys)==set(book),"Thiếu mã trong tồn kho")
    return book,page
def transfers(data):
    warehouse=data['warehouse']
    try:
        page=menu(w.read(),"chứng từ kho","phiếu kho","danh sách phiếu kho")
    except ValueError:
        page=menu(menu(w.read(),"kho"),"chứng từ kho","phiếu kho","danh sách phiếu kho")
    cutoff=datetime.strptime(data['cutoff'],'%d/%m/%Y')
    opts=available(page,'GET')
    if opts:
        fmt="%d.%m.%Y" if "tu" in opts and 'vt' in opts else "%d/%m/%Y"
        since=(cutoff+timedelta(days=1)).strftime(fmt)
        page=criteria(page,[(("kho","ma_kho"),warehouse),(("tu","tu_ngay","ngay_tu"),since)])
    slips=[]
    for row,links in w.collect(page,limit=125):
        if len(row)<3 or not re.match(re.escape(warehouse)+r"(?:\s|$)",row[2]):continue
        raw_dates=[v for v in row if re.fullmatch(r"\d\d[./-]\d\d[./-]\d{4}|\d{4}-\d\d-\d\d",v)]
        date=one(raw_dates,"Ngày chứng từ chưa rõ")
        if re.fullmatch(r"\d{4}-\d\d-\d\d",date):
            y,m,d=date.split("-")
            date=f"{d}/{m}/{y}"
        else:
            date=re.sub(r"[.-]","/",date)
        if datetime.strptime(date,"%d/%m/%Y")<=cutoff:continue
        typ=row[1].casefold()
        check(typ in ("nhập kho","xuất kho"),"Loại phiếu chưa rõ")
        doc=w.read(one({url for code,url in links if code==row[0]},"Liên kết phiếu chưa rõ"))
        check(row[0] in doc.text and warehouse in doc.text,"Sai chứng từ")
        # Some outbound documents append an empty adjustment input to each row.
        has_adjust=bool(re.search(r'(?:SL|Số lượng)\s+Điều chỉnh\b',doc.text,re.I))
        lines=[]
        for cells,_ in doc.rows:
            check(len(cells)==4 or (has_adjust and len(cells)==5 and not cells[4].strip()),
                  "Không xác định được cột số lượng hoặc điều chỉnh")
            qty=amt(cells[3])
            check(cells[0] and qty>0,"Chưa xác minh số lượng")
            lines.append([cells[0],qty])
        check(lines,"Chưa xác minh số lượng")
        slips.append(dict(id=row[0],date=date,type="in" if typ=="nhập kho" else "out",lines=lines))
    return slips
def adjust(edit):
    key,warehouse=edit['key'],edit['warehouse']
    current,page=stock(warehouse,[key])
    check(current[key]['qty']==edit['old'] and edit['old']+edit['qty']>=0,"Kiểm tra tồn kho trước sửa")
    tag="DC["+warehouse+"/"+key+"]"
    expected={'Kho':warehouse,'Mã hàng':key,'Số lượng':str(edit['qty']),'Số biên bản kiểm kê':edit['record']}
    if tag in available(page,'POST'):
        fields={'MOI[SO_BB]':edit['record'],tag:str(edit['qty'])}
        editor=page
    else:
        editor=menu(page,"điều chỉnh kiểm kê","lập phiếu điều chỉnh kiểm kê","lập chứng từ điều chỉnh kiểm kê")
        fields=dict(ma_kho=warehouse,ma_hang=key,so_luong=str(edit['qty']),so_bien_ban=edit['record'])
        if {'warehouse_id','sku','qty','count_ref'}<=available(editor,'POST'):
            fields=dict(warehouse_id=warehouse,sku=key,qty=str(edit['qty']),count_ref=edit['record'])
    send_form(editor,fields,'lập chứng từ điều chỉnh kiểm kê',expected)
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
    states=("HU","Đã hủy","DO","Đã đóng","CG","NP","ND","Chờ giao","Nhận một phần","Đã nhận đủ","Đã đặt")
    cells=[v.strip() for v in row if v.strip()]
    state=cells[-1]
    if state not in states:
        # A legacy grid may display all options ("NP DO"). Only the
        # selected option of the exact order is a saved status.
        from html.parser import HTMLParser
        class Selected(HTMLParser):
            active=False
            def handle_starttag(self,tag,attrs):
                a=dict(attrs)
                if tag=='select':self.active=(a.get('name')=='TT['+key+']')
                if self.active and tag=='option' and 'selected' in a:chosen.append(a.get('value'))
            def handle_endtag(self,tag):
                if tag=='select':self.active=False
        chosen=[]
        Selected().feed(filtered.html)
        state=one(chosen,"Không rõ trạng thái đang chọn")
    if state in ("HU","Đã hủy","DO","Đã đóng"):
        return dict(status="closed" if state in ("DO","Đã đóng") else "cancelled"),None
    check(state in states,"Trạng thái lạ")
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
        expected={'Số chứng từ':key,'Số phiếu giao hàng':no,'Kho nhập':before['warehouse']}
        expected.update({'Số lượng nhập '+sku:str(qty) for sku,qty in edit['qty'].items() if qty})
        send_form(page,fields,'lập phiếu nhập kho theo đơn mua',expected)
        after,page=po(key)
        check(page and re.search(r'(?<![\w/-])'+re.escape(no)+r'(?![\w/-])',page.text),"Không tìm thấy phiếu vừa nhập")
        check(verify_saved(dict(edit,close=False),{key:before},lambda k:(after,page.text),None)==key,
              "Đơn, kho, nhà cung cấp hoặc số thực nhận không khớp")
    if edit["close"]:
        reason="Giao lần cuối theo phiếu "+no
        status="TT["+key+"]"
        if status in available(page,"POST"):
            fields={status:"DO","LYDO["+key+"]":reason}
        elif "reason" in available(page,"POST"):fields={"reason":reason}
        else:fields={"ly_do_dong":reason}
        send_form(page,fields,'đóng đơn mua',{'Số chứng từ':key,'Lý do':reason})
        check(po(key)[0]['status']=="closed","Chưa xác minh đóng đơn")
verified=[]
try:
    if operation=="orders":
        result={key:po(key)[0] for key in params}
    elif operation=="stock":
        book,_=stock(params["warehouse"],params["keys"],params.get('extended',False))
        result=dict(book=book,transfers=transfers(params),complete=True)
    elif operation in ('inspect_adjust','inspect_receive'):
        def read_po(key):
            current,page=po(key)
            return current,page.text if page else ''
        def read_stock(wh,key):
            values,page=stock(wh,[key])
            return values[key]['qty'],'\n'.join(' '.join(cells) for cells,_ in page.rows)
        result=verify_saved(params['edit'],params['before'],read_po,read_stock)
    else:
        for item in params["plan"]:
            if operation=="adjust":
                adjust(item)
                verified.append(item["key"])
            elif operation=="receive":
                receive(item,params["before"][item["po"]])
                verified.append(item["po"])
            else:raise ValueError("Lệnh không hợp lệ")
        result=verified
    response=dict(ok=True,value=result)
except Exception as exc:
    stage=[frame.name for frame in traceback.extract_tb(exc.__traceback__) if frame.filename=="<stdin>"][-2:]
    info=(str(exc)[:120] if type(exc)==ValueError else type(exc).__name__)+" "+str(stage)+" Mã đã xác minh "+str(verified)
    response=dict(ok=False,info=info,verified=verified)
    if operation in ('adjust','receive') and 'item' in globals():response['stopped']=item.get('po',item.get('key'))
print(json.dumps(response,ensure_ascii=False))
'''
