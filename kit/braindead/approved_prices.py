"""Approved price tables. Read visible product links, forms and values only."""
from __future__ import annotations
import json,re
from .actions import program


def table(task):
    heading=['mã hàng','tên hàng','giá nhập mới','giá bán mới']
    norm=' '.join(task.casefold().split())
    if not re.search(r'(?:đã chốt|đã xác nhận|đã duyệt|phê duyệt)\s+giá nhập mới và giá bán mới',norm):return {}
    lines=[s.strip() for s in task.splitlines() if '|' in s]
    cells=lambda s:[' '.join(c.split()) for c in s.strip('|').split('|')]
    if not 3<=len(lines)<=22:return {}
    aliases={'sku':'mã hàng','mã sp':'mã hàng','tên sản phẩm':'tên hàng','giá vốn mới':'giá nhập mới'}
    labels=[aliases.get(s.casefold(),s.casefold()) for s in cells(lines[0])]
    if len(labels)!=len(heading) or set(labels)!=set(heading):return {}
    if len(cells(lines[1]))!=4 or any(not re.fullmatch(':?-{3,}:?',s) for s in cells(lines[1])):return {}
    plan={}
    for source in lines[2:]:
        row=cells(source)
        if len(row)!=4:return {}
        sku,name,*prices=[row[labels.index(k)] for k in heading]
        if sku in plan or not name or not re.fullmatch(r'[A-Z][A-Z0-9-]{1,34}',sku):return {}
        if not all(re.fullmatch(r'[1-9]\d{0,11}|[1-9]\d{0,2}(?:\.\d{3}){1,3}',v) for v in prices):return {}
        plan[sku]=[name,*(int(v.replace('.','')) for v in prices)]
    return plan


# These programs run inside the task container with the existing form helper.
_FORMS=r'''
from bdweb import read,collect,submit
from html.parser import HTMLParser
import json,re

class Values(HTMLParser):
    def __init__(self,names):
        super().__init__()
        self.values={}
        self.names=names
    def handle_starttag(self,tag,attrs):
        x=dict(attrs)
        n=x.get("name")
        if tag!='input' or n not in self.names:return
        if n in self.values or x.get('type','text').lower() not in ('number','text') or any(
                key in x for key in ('disabled','hidden','readonly')):raise ValueError('unexpected control')
        val=x.get('value','')
        if val=='':
            self.values[n]=None
            return
        if not re.fullmatch(r'[0-9]{1,12}',val):raise ValueError('ambiguous price')
        self.values[n]=int(val)

def locate(plan):
    home=read()
    labels={'hàng hóa','danh mục hàng hóa'}
    url,=set(url for label,url in home.links if label.strip().casefold() in labels)
    links={}
    page=read(url)
    rows=collect(page,limit=120,require_complete=True) if page.next else page.rows
    for cells,anchors in rows:
        for label,href in anchors:
            if label not in plan:continue
            if label in links or plan[label][0] not in cells:raise ValueError('duplicate or wrong product')
            links[label]=href
    if set(links)!=set(plan) or len(set(links.values()))!=len(plan):raise ValueError('scope')
    return links

def detail(url,sku):
    p=read(url)
    pairs=[['GN['+sku+']','GB['+sku+']'],['cost','price'],['gia_nhap','gia_ban']]
    forms=[(i,pair) for i,f in enumerate(p.forms) for pair in pairs if f['method']=='POST' and
           sorted(n for n,t in f['fields'] if t not in ('hidden','submit','button'))==sorted(pair)]
    (index,fields),=forms
    if not re.search(r'(?<![\w-])'+re.escape(sku)+r'(?![\w-])',p.text) or plan[sku][0] not in p.text or 'giá nhập' not in p.text.lower() or 'giá bán' not in p.text.lower():
        raise ValueError('detail mismatch')
    reader=Values(fields)
    reader.feed(p.html)
    reader.close()
    vals=[reader.values[f] for f in fields]
    if all(v is None for v in vals):
        # Blank price-change inputs: read unique displayed current prices from detail page text.
        m_cost=re.findall(r'(?i)giá nhập\s*:\s*([1-9]\d{0,2}(?:[.,]\d{3})+|[1-9]\d{0,11})\s*(?:đ|₫|vnd)\b',p.text)
        m_sale=re.findall(r'(?i)giá bán\s*:\s*([1-9]\d{0,2}(?:[.,]\d{3})+|[1-9]\d{0,11})\s*(?:đ|₫|vnd)\b',p.text)
        if len(m_cost)!=1 or len(m_sale)!=1:raise ValueError('ambiguous price')
        vals=[int(re.sub(r'[.,]','',m_cost[0])),int(re.sub(r'[.,]','',m_sale[0]))]
    elif any(v is None for v in vals):
        raise ValueError('ambiguous price')
    return p,index,fields,vals

links=locate(plan)
before={k:detail(links[k],k)[-1] for k in plan}
if expected is None:
    print(json.dumps(before))
else:
    # Check all products before the first edit. Always reload between products.
    if expected!=before:raise ValueError('prices changed after review')
    done=[]
    for sku,(_,cost,sale) in plan.items():
        p,idx,fields,pair=detail(links[sku],sku)
        if pair!=expected[sku]:raise ValueError('concurrent change')
        try:
            reply=submit(p,idx,dict(zip(fields,[str(cost),str(sale)])))
            if reply is not None and 'Xác nhận thao tác' in reply.text:
                if sku not in reply.text:raise ValueError('confirmation mismatch')
                cidx,=[i for i,f in enumerate(reply.forms) if f['method']=='POST' and
                       all(t in ('hidden','submit','button') for _,t in f['fields'])]
                btns=getattr(reply,'buttons',[])
                bextra={}
                if cidx<len(btns) and len(btns[cidx])==1 and btns[cidx][0][1]:
                    bextra={btns[cidx][0][1]:btns[cidx][0][2]}
                submit(reply,cidx,bextra)
        except (OSError,TimeoutError,RuntimeError):pass
        if detail(links[sku],sku)[-1]!=[cost,sale]:raise ValueError('readback')
        done.append(sku)
        print('VERIFIED '+sku,flush=True)
    if len(done)!=len(links):raise ValueError('partial batch')
    print('READBACK_OK')
'''


def script(plan,expected=None):
    return program('import sys\nsys.path.insert(0,"/tmp")\nplan='+repr(plan)+'\nexpected='+repr(expected)+'\n'+_FORMS)


async def prepare(price,web,pdf):
    if 'bdweb' not in web or 'bdbrowser' in web or not pdf:return []
    plan=table(price.env.task)
    if not plan:return []
    try:
        policy=await price.env.shell("pdftotext -layout '"+pdf+"' -")
        text=' '.join(policy.lower().split())
        if not ('cập nhật đủ cả hai giá cho mọi mặt hàng trong bảng' in text
                and 'không tính lại' in text and 'không sửa mặt hàng khác' in text):return []
        before=json.loads(await price.env._exec(script(plan),seconds=65))
        if set(before)!=set(plan) or any(not isinstance(v,list) or len(v)!=2 or
                any(type(n)!=int or n<0 for n in v) or v[1]==plan[k][2] for k,v in before.items()):return []
    except (OSError,RuntimeError,TimeoutError,KeyError,TypeError,ValueError,AttributeError):return []
    price.items=[{'mã hàng':k,'tên hàng':plan[k][0],'giá nhập':v[0],'giá bán':v[1]} for k,v in before.items()]
    price.promos={}
    price.approved_table=plan
    price.before=before
    price.proposed={k:[cost,sale,None] for k,(_,cost,sale) in plan.items()}
    price.d.ledger.plan(price.proposed)
    price.env.tools.append(price.tools[1])
    price.enabled=True
    return [dict(type='text',text=policy+'\nCác biểu mẫu chi tiết đã đọc. Dữ liệu trước khi sửa '+
                 json.dumps(price.items,ensure_ascii=False)+'\nĐề xuất từ bảng đã chốt [nhập,bán,lý do giữ] '+
                 json.dumps(price.proposed,ensure_ascii=False)+'. Kiểm tra từng mã, nếu đúng gọi apply_notice(confirm=true).')]


async def execute(price):
    from .pricing import report
    book=price.d.ledger
    if book.interrupted or book.checked:return 'Không gửi lại. Kiểm tra giá đã lưu.'
    if not price.proposed or book.items!=price.proposed:return 'Phương án giá thay đổi. Chưa gửi.'
    book.dispatch_group(price.proposed)
    try:
        if getattr(price,'grid',None):
            from . import notice_grid
            command=notice_grid.script(price,True)
        else:command=script(price.approved_table,price.before)
        raw=await price.env._exec(command,seconds=88)
        lines=raw.splitlines()
        codes=[s[9:] for s in lines if s.startswith('VERIFIED ')]
        if codes!=list(price.proposed)[:len(codes)]:raise ValueError('unexpected receipt')
        if len(codes)==len(price.proposed) and lines!=['VERIFIED '+k for k in codes]+['READBACK_OK']:
            raise ValueError('ambiguous receipt')
        book.readback_group(codes)
        price.confirmed={k:price.proposed[k] for k in codes}
        if len(codes)!=len(price.proposed) or lines[-1]!='READBACK_OK':raise ValueError('missing readback')
        answer=report(price.confirmed)
        book.expect(answer)
        saved=await price.d.write_json({'json_text':json.dumps(answer,ensure_ascii=False)})
        if not saved.startswith('Đã lưu'):
            price.enabled=False
            return 'Giá đã được xác nhận. Chỉ sửa báo cáo. '+saved
        return f'Đã kiểm tra {len(codes)}/{len(codes)} mã, từng cặp giá nhập và bán. '+saved
    except (ValueError,RuntimeError,OSError,TimeoutError):
        book.interrupted=True
        price.error='Cần đọc lại biểu mẫu, không lặp giao dịch.'
        return price.error+' '+book.hint()
    finally:book.refresh()
