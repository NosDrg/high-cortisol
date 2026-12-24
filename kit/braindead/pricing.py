"""Plan and verify explicit supplier notice updates against the visible catalog."""
from __future__ import annotations
import json,re
from . import special
from .actions import program


def amount(s):
    if not re.fullmatch(r"(?:\d{1,12}|\d{1,3}([., ])\d{3}(?:\1\d{3}){0,2})\s*[đ₫]?",str(s)):
        raise ValueError("Đơn vị tiền không hợp lệ")
    return int(re.sub(r"\D","",str(s)))


def plan(lines, items, margins):
    if type(lines) is not list or not lines:
        raise ValueError("Thiếu các dòng thông báo")
    changes={}
    for line in lines:
        if not isinstance(line,dict) or set(line)!={"code","value","promo"} or type(line["promo"]) is not bool:
            raise ValueError("Cần code, value và promo kiểu boolean")
        matches=[r for r in items if r.get("mã hàng của ncc",r.get("mã hàng ncc"))==line["code"]]
        if len(matches)!=1:raise ValueError("Mã NCC không khớp duy nhất. Kiểm tra lại ảnh.")
        item=matches[0]
        key=item["mã hàng"]
        if key in changes:raise ValueError("Mã lặp")
        old=amount(item["giá nhập"])
        previous=amount(item["giá bán"])
        value=line["value"]
        if isinstance(value,str):
            value=value.strip().replace('−','-')
            rate=re.fullmatch(r"(tăng|giảm|\+|-)\s*(\d{1,3})\s*%",value,re.I)
            if rate:value=('+' if rate[1].casefold() in ('tăng','+') else '-')+rate[2]+'%'
            elif '%' not in value:value=amount(value)
        if isinstance(value,str) and re.fullmatch(r"[-+]\d{1,3}%",value):
            cost,rem=divmod(old*(100+int(value[:-1])),100)
            if rem:raise ValueError("Kết quả không nguyên. Kiểm tra lại mã hoặc %.")
        elif type(value) is int:
            cost=value
        else:raise ValueError("value phải là số nguyên đồng hoặc chuỗi có dấu như +5% hay -3%")
        if cost<1:raise ValueError("Kiểm tra số tiền")
        markup=margins[item["nhóm hàng"].strip().casefold()]
        target=((cost*(100+markup)+99999)//100000)*1000
        reason=None
        if "ngừng kinh doanh" in item["trạng thái"].lower():
            reason="NGUNG_KINH_DOANH"
            cost=old
        elif line["promo"]:
            reason="DANG_KHUYEN_MAI"
        elif target<=previous:
            reason="KHONG_GIAM_GIA_BAN"
        changes[key]=[cost,previous if reason else target,reason]
    return changes


def report(confirmed):
    return {"da_doi_gia_ban":sorted(k for k,v in confirmed.items() if v[2] is None),
            "giu_gia_ban":[dict(ma_hang=k,ma_ly_do=v[2]) for k,v in sorted(confirmed.items()) if v[2]]}


class Pricing:
    def __init__(self,delivery):
        self.d=delivery
        self.env=delivery.env
        self.enabled=False
        self.error=""
        self.attempts=0
        self.confirmed={}
        self.proposed={}
        self.uncertain={}
        self.tools=[
            special._tool("plan_notice","Đọc đúng các dòng trên ảnh, đối chiếu phạm vi khuyến mãi. Chỉ lập kế hoạch, chưa sửa. Mỗi dòng gồm code là mã NCC, value là số tiền nhập mới nguyên hoặc chuỗi phần trăm có dấu, promo là boolean đang khuyến mãi đúng ngày. Công cụ tính giá theo quy chế.",{"lines_json":{"type":"string","description":"Mảng JSON đầy đủ các dòng thông báo."}},["lines_json"]),
            special._tool("apply_notice","Sau khi đối chiếu kế hoạch với ảnh, sửa qua giao diện và đọc lại. Tự ghi báo cáo chỉ từ mã đã xác nhận. Lặp lại chỉ cho các mã chưa xác minh.",{"confirm":{"type":"boolean"}},["confirm"])]

    async def prepare(self,web):
        t=self.env.task
        if '"da_doi_gia_ban"' not in t or '"giu_gia_ban"' not in t:return []
        if 'bdbrowser' not in web:
            from . import approved_prices
            policy=re.findall(r'/app/files/[\w/-]+\.pdf',t)
            if len(policy)==2 and 'bdweb' in web:
                from . import notice_grid
                return await notice_grid.prepare(self,policy)
            return await approved_prices.prepare(self,web,policy[0]) if len(policy)==1 else []
        pdf=re.search(r'/app/files/[\w/-]+\.pdf',t)
        pic=re.search(r'/app/files/[\w/-]+\.png',t)
        date=re.search(r'hiệu lực từ ngày (\d\d/\d\d/\d{4})',t)
        supplier=re.search(r'Nhà cung cấp\s+(.+?) vừa gửi',t)
        if not all([pdf,pic,date,supplier]):return []
        policy=await self.env.shell("pdftotext -layout '"+pdf[0]+"' -")
        self.margins={label.strip().casefold():int(rate) for label,rate in
                      re.findall(r"(?m)^\s*([^\d\n%]+?)\s+(\d+)%\s*$",policy)}
        if not self.margins or not all(k in policy for k in ("NGUNG_KINH_DOANH","DANG_KHUYEN_MAI","KHONG_GIAM_GIA_BAN","1.000")):
            return []
        src="day="+repr(date[1])+"\nsupplier="+repr(supplier[1])+"\n"+_GET
        try:
            raw=await self.env._exec(program(src),seconds=72)
            if raw.startswith("Exit "):
                lines=re.findall(r'File "<stdin>", line (\d+)',raw)
                self.error="line "+str(lines[-1:])+" "+re.sub(r"[^a-zA-Z0-9 ._-]","",raw.splitlines()[-1])[:105]
                return []
            data=json.loads(raw)
            self.items=data["items"]
            self.promos=data["promos"]
            if not self.items or self.promos is None or not all(
                r["nhóm hàng"].casefold() in self.margins for r in self.items):
                return []
            image=await self.env.view_image(pic[0])
            if not isinstance(image,list):return []
        except (ValueError,KeyError,TypeError,TimeoutError,RuntimeError,OSError):
            return []
        self.enabled=True
        catalog=[[r.get("mã hàng của ncc",r.get("mã hàng ncc")),r['mã hàng'],r['tên hàng'],r['nhóm hàng'],r['trạng thái']] for r in self.items]
        self.env.tools.extend(self.tools)
        return [{"type":"text","text":policy+"\nDữ liệu chỉ đọc từ bảng đúng NCC [mã NCC,mã SP,tên,nhóm,trạng thái] "+
                 json.dumps(catalog,ensure_ascii=False)+"\nChương trình khuyến mãi theo ngày (kiểm tra phạm vi, trạng thái trên chi tiết) "+
                 json.dumps(self.promos,ensure_ascii=False)[:7800]+"\nẢnh thông báo. Đọc tất cả các dòng, khớp mã NCC. Gọi plan_notice sau đó apply_notice để thực hiện và tự lập báo cáo. Không dùng mã Python tự sửa."},*image]

    async def call(self,name,args):
        if getattr(self,'approved_table',None):
            if name!='apply_notice' or args.get('confirm') is not True:return "Cần kiểm tra bảng đã chốt."
            from . import approved_prices
            return await approved_prices.execute(self)
        if name=="plan_notice":
            if self.confirmed or self.uncertain:return "Đã cập nhật một phần. Giữ nguyên kế hoạch, xác minh tiếp các mã còn lại."
            try:
                from .report_shape import strict_json
                lines=strict_json(args["lines_json"])
                if isinstance(self.promos,dict):
                    for line in lines:
                        if line.get("code") not in self.promos:
                            raise ValueError("Chưa khớp mã NCC, cần đọc lại ảnh")
                        line["promo"]=self.promos[line["code"]]
                self.proposed=plan(lines,self.items,self.margins)
                if hasattr(self.d,'ledger'):self.d.ledger.plan(self.proposed)
                return "Đề xuất [nhập, bán, lý do nếu giữ]. Kiểm tra lại theo ảnh và quy chế, nếu khớp gọi apply_notice(confirm=true).\n"+json.dumps(self.proposed,ensure_ascii=False)
            except (ValueError,KeyError,TypeError,AttributeError) as e:
                self.proposed={}
                return "Chưa thể tính giá. "+str(e)[:160]
        self.attempts+=1
        if not self.proposed or args.get("confirm") is not True:
            return "Chưa có kế hoạch đã xác nhận. Đối chiếu kỹ theo thông báo."
        book=getattr(self.d,'ledger',None)
        if book and not book.items:book.plan(self.proposed)
        if book and self.proposed!=book.items:return "Phạm vi giá đã thay đổi. Không gửi."
        pending={k:v[:2] for k,v in self.proposed.items() if k not in self.confirmed and v[2]!="NGUNG_KINH_DOANH"}
        failure=""
        for k,v in self.proposed.items():
            if v[2]=="NGUNG_KINH_DOANH" and k not in self.confirmed:
                self.confirmed[k]=v
                if book:book.confirm([k])
        reading=bool(self.uncertain)
        group=self.uncertain.copy() if reading else dict(list(pending.items())[:5])
        if group:
            if not reading:
                self.recovery_used=False
                if book:book.dispatch_group(group)
            self.uncertain=group.copy()
            found=[]
            try:
                raw=await self.env._exec(program("changes="+repr(group)+"\nread_only="+repr(reading)+"\n"+_APPLY),seconds=90)
                for line in raw.splitlines():
                    if line.startswith("Đã đối chiếu "):
                        parts=line.split()
                        if (len(parts)!=6 or parts[3] not in group or parts[3] in found or
                                list(map(int,parts[4:]))!=group[parts[3]]):
                            raise ValueError("Sai xác nhận giá")
                        found.append(parts[3])
                    elif line.startswith("STOP "):
                        failure=line[:220]
                        marker=re.fullmatch(r'STOP at=([A-Za-z0-9_./-]+) \w+.*',line)
                        ordered=list(group)
                        if (not reading and book and marker and len(found)<len(ordered)
                                and found==ordered[:len(found)] and marker[1]==ordered[len(found)]):
                            # The writer stops at the first exception. No later SKU was attempted.
                            rest=ordered[len(found)+1:]
                            if rest:book.release_unstarted(rest)
                            for sku in rest:self.uncertain.pop(sku)
                        break
                    elif line.strip():raise ValueError("Phản hồi không rõ")
                if failure and len(found)==len(group):found=[]
            except (TimeoutError,ValueError,OSError,RuntimeError):
                found=[]
                failure="Phản hồi thiếu hoặc không khớp."
            if book:book.readback_group(found)
            if reading and book:
                book.recovered.update(found)
                book.refresh()
            for key in found:
                self.confirmed[key]=self.proposed[key]
                self.uncertain.pop(key)
            if self.uncertain:
                self.error=failure or 'Thiếu xác nhận'
                return self.error+' Chỉ đọc lại giá các mã chưa rõ, không gửi lại. '+', '.join(self.uncertain)
        if self.confirmed and len(self.confirmed)==len(self.proposed):
            if book:book.expect(report(self.confirmed))
            saved=await self.d.write_json({"json_text":json.dumps(report(self.confirmed),ensure_ascii=False)})
            if isinstance(saved,str) and not saved.startswith('Đã lưu'):
                self.enabled=False
                return 'Đã đọc lại đủ giá. Chỉ sửa báo cáo, không gửi lại. '+saved
        self.error=failure
        left=len(self.proposed)-len(self.confirmed)
        return f"Đã kiểm tra {len(self.confirmed)}/{len(self.proposed)} mã. "+failure+(" Gọi tiếp apply_notice(confirm=true) cho phần còn lại." if left else " Đã hoàn tất. Gọi finish.")

_GET=r"""
import sys,json,os
sys.path.insert(0,"/tmp")
from bdbrowser import browser, snapshot, catalog, table, detail
with browser(read_only=True) as p:
    import re
    from datetime import datetime
    from bdbrowser import text,_money
    from urllib.parse import urlsplit
    suppliers=table(p,"Nhà cung cấp")
    found=[x["mã"] for x in suppliers if x["tên nhà cung cấp"].casefold()==supplier.casefold()]
    if len(found)!=1:raise ValueError("supplier match")
    nav=p.locator("nav:visible a:visible").filter(has_text="Hàng hóa")
    url=nav.evaluate("a=>a.href")
    assert urlsplit(url).netloc==urlsplit(p.url).netloc
    p.goto(url,wait_until="domcontentloaded")
    control=p.locator('input[placeholder="Mã nhà cung cấp"]:visible')
    control.fill(found[0])
    p.wait_for_timeout(2000)
    items=table(p,"Hàng hóa")
    if not items or not all("("+found[0]+")" in r["nhà cung cấp"] for r in items):
        raise ValueError("supplier filter")
    hrefs=p.locator("main table tbody a:visible").evaluate_all("els=>els.map(a=>[a.innerText.trim(),a.href])")
    links=dict(hrefs)
    assert all(k in links and urlsplit(links[k]).netloc==urlsplit(p.url).netloc for k in (it["mã hàng"] for it in items))
    details={}
    day=datetime.strptime(day,"%d/%m/%Y").date()
    for item in items:
        key=item['mã hàng']
        p.goto(links[key],wait_until='domcontentloaded')
        p.locator('main').get_by_text("Mặt hàng "+key,exact=True).first.wait_for(state='visible',timeout=6500)
        p.wait_for_timeout(250)
        state=text(p)
        assert key in state and item["mã hàng của ncc"] in state
        active=False
        rows=p.locator("main table tbody tr:visible").evaluate_all("els=>els.map(r=>r.innerText)")
        for row in rows:
            if 'kích hoạt' not in row.casefold():continue
            dates=[datetime.strptime(s.replace('-','/'),'%d/%m/%Y').date() for s in re.findall(r'\d{2}[-/]\d{2}[-/]\d{4}',row)]
            if len(dates)!=2:raise ValueError('Promotion date not visible')
            active |= dates[0]<=day<=dates[1]
        details[item["mã hàng của ncc"]]=active
    with open('/tmp/bdcatalog.json','w',encoding='utf8') as f:
        json.dump(dict(items=items,promos=[],links=links),f,ensure_ascii=False)
    print(json.dumps(dict(items=items,promos=details),ensure_ascii=False))
"""

_APPLY=r"""
import sys,json
sys.path.insert(0,"/tmp")
from bdbrowser import browser,update_prices,_money,text,_field,_save_price
from urllib.parse import urlsplit
import re
def check(p,key):
    p.locator("main").get_by_text(key,exact=False).first.wait_for(state="visible",timeout=6500)
    p.get_by_role("button",name="Đổi giá",exact=True).first.wait_for(state="visible",timeout=6500)
    visible=text(p)
    if not re.search(r"(?<![\w-])"+re.escape(key)+r"(?![\w-])",visible):raise ValueError("Sai mã đang mở")
    lab=[]
    for field in ("Giá nhập","Giá bán"):
        v=re.search(r"(?im)^"+field+r"\s+([\d., ]+)\s*[₫đ]",visible)
        if not v:raise ValueError("Không thấy giá trong chi tiết")
        lab.append(_money(v[1]))
    return tuple(lab)

try:
    with open("/tmp/bdcatalog.json",encoding="utf8") as f:cache=json.load(f)
    with browser(read_only=read_only) as p:
        for key,pair in changes.items():
            item,=[r for r in cache["items"] if r["mã hàng"]==key]
            before=tuple(_money(item[k]) for k in ("giá nhập","giá bán"))
            url=cache["links"][key]
            assert urlsplit(url).netloc==urlsplit(p.url).netloc
            p.goto(url,wait_until="domcontentloaded")
            actual=check(p,key)
            if actual!=tuple(pair):
                if read_only:continue
                if actual!=before or item["mã hàng của ncc"] not in text(p):raise ValueError("Dòng hàng đã đổi")
                p.get_by_role("button",name="Đổi giá",exact=True).click()
                p.locator('input[name="cost"]:visible').wait_for(state="visible")
                fields=[_field(p,label) for label in ("Giá nhập","Giá bán")]
                for field,old,new in zip(fields,before,pair):
                    raw=field.input_value().strip()
                    if raw and _money(raw)!=old:raise ValueError("Dữ liệu trước sửa không khớp")
                    if old!=new:
                        field.fill(str(new))
                        if _money(field.input_value())!=new:raise ValueError("Giá nhập không hợp lệ")
                _save_price(p)
                p.wait_for_timeout(950)
                p.reload(wait_until="domcontentloaded")
                if check(p,key)!=tuple(pair):raise ValueError("Chưa đối chiếu sau lưu")
            print("Đã đối chiếu",key,*pair,flush=True)
except Exception as e:
    print("STOP","at="+str(globals().get('key','?')),type(e).__name__)
"""
