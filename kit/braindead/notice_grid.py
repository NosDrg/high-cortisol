"""Static supplier notices. Accept only a complete, unambiguous price grid."""
from __future__ import annotations
import json,re,shlex
from . import actions


def notice(source,policy,supplier,day):
    # Other exception rules require a different workflow with promotion evidence.
    if (not all(s in policy for s in ('KHONG_GIAM_GIA_BAN','1.000','biên lợi nhuận'))
            or set(re.findall(r'\b[A-Z]+(?:_[A-Z]+)+\b',policy))!={'KHONG_GIAM_GIA_BAN'}
            or 'khuyến mãi' in ' '.join(policy.casefold().split()).replace('không sửa chương trình khuyến mãi','')):
        raise ValueError('Chính sách khác quy tắc giá tối thiểu')
    normalized=' '.join(source.split())
    if not normalized.casefold().startswith(supplier.casefold()+' mã số thuế') or 'từ ngày '+day not in normalized:
        raise ValueError('Thông báo không khớp nhà cung cấp hoặc ngày')
    tax=re.search(r'Mã số thuế\s*:?\s*(\d{9,14})\b',normalized,re.I)
    if not tax:raise ValueError('Thiếu mã số thuế')
    rates={}
    for label,margin in re.findall(r'(?m)^[ \t]*([^\d\n%]+?)[ \t]+(\d{1,2})%[ \t]*$',policy):
        key=' '.join(label.casefold().split())
        if key in rates:raise ValueError('Trùng nhóm hàng')
        rates[key]=int(margin)
    if not rates:raise ValueError('Chưa đọc biên lợi nhuận')
    rows=[]
    for line in source.splitlines():
        if not re.match(r'^\s*\d{1,3}\s+',line):continue
        m=re.fullmatch(r'\s*(\d+)\s+([A-Z0-9-]{2,24})\s+.+?\s+((?:Tăng|Giảm)\s+\d{1,3}\s*%|[\d.]+)\s*',line,re.I)
        if not m or int(m[1])!=len(rows)+1:raise ValueError('Thiếu dòng hoặc bảng xuống dòng')
        rows.append(dict(code=m[2],value=m[3],promo=False))
    if not 1<=len(rows)<=40 or len({r['code'] for r in rows})!=len(rows):
        raise ValueError('Thông báo trống, trùng mã hoặc quá dài')
    return tax[1],rates,rows


_GRID=r'''
import sys,re,json
sys.path.insert(0,'/tmp')
from bdweb import read,submit,collect
from html.parser import HTMLParser

class Values(HTMLParser):
    def __init__(self,fields):
        super().__init__()
        self.fields=fields
        self.values={}
    def handle_starttag(self,tag,attrs):
        x=dict(attrs)
        n=x.get('name')
        if tag!='input' or n not in self.fields:return
        if n in self.values or x.get('type','text') not in ('text','number') or any(
                a in x for a in ('disabled','hidden','readonly')):raise ValueError('ambiguous control')
        raw=x.get('value','').strip()
        if not re.fullmatch(r'\d{1,12}|\d{1,3}([,.])\d{3}(?:\1\d{3}){0,2}',raw):
            raise ValueError('ambiguous amount')
        self.values[n]=int(re.sub(r'\D','',raw))

def menu(home,labels):
    url,={u for k,u in home.links if k.strip().casefold() in labels}
    return read(url)

def read_grid():
    home=read()
    vendors=menu(home,{'nhà cung cấp'})
    vendor,=[row[0] for row,_ in collect(vendors,require_complete=True)
             if supplier in row and tax in row and re.fullmatch(r'NCC-[A-Z0-9-]+',row[0])]
    listing=menu(home,{'hàng hóa','danh mục hàng hóa'})
    idx,=[i for i,f in enumerate(listing.forms) if f['method']=='GET' and any(k=='ncc' for k,t in f['fields'])]
    page=submit(listing,idx,{'ncc':vendor})
    if page.next:raise ValueError('incomplete grid')
    found={}
    codes=set()
    for cells,_ in page.rows:
        if not cells or not re.fullmatch(r'[A-Z][A-Z0-9-]{1,34}',cells[0]):continue
        if len(cells)!=9 or cells[4] not in (vendor+' - '+supplier,supplier+' ('+vendor+')'):
            raise ValueError('supplier column')
        sku,name,unit,category,_,code,status,_,_=cells
        if sku in found or code in codes:raise ValueError('duplicate product')
        codes.add(code)
        found[sku]=dict(zip(['mã hàng','tên hàng','nhóm hàng','mã hàng ncc','trạng thái'],
                            [sku,name,category,code,status]))
    if not found or not set(required)<=codes:raise ValueError('missing code')
    names={col+'['+key+']' for key in found for col in ('GN','GB')}
    index,=[i for i,f in enumerate(page.forms) if f['method']=='POST' and
            sorted(n for n,t in f['fields'] if t not in ('hidden','button','submit'))==sorted(names)]
    values=Values(names)
    values.feed(page.html)
    values.close()
    for sku,item in found.items():
        item['giá nhập']=values.values['GN['+sku+']']
        item['giá bán']=values.values['GB['+sku+']']
    return found,page,index

before,page,index=read_grid()
if expected is None:
    print(json.dumps(before,ensure_ascii=False))
else:
    if before!=expected:raise ValueError('catalog changed')
    after={k:dict(v) for k,v in before.items()}
    fields={}
    for k,(cost,sale,why) in targets.items():
        if before[k]['mã hàng ncc'] not in required:raise ValueError('extra SKU')
        if [cost,sale]==[before[k]['giá nhập'],before[k]['giá bán']]:continue
        after[k]['giá nhập']=cost
        after[k]['giá bán']=sale
        fields['GN['+k+']']=str(cost)
        fields['GB['+k+']']=str(sale)
    if {before[k]['mã hàng ncc'] for k in targets}!=set(required):raise ValueError('partial plan')
    if fields:
        try:submit(page,index,fields)
        except (OSError,TimeoutError,RuntimeError):pass
    if read_grid()[0]!=after:raise ValueError('price grid readback')
    for k in targets:print('VERIFIED '+k)
    print('READBACK_OK')
'''


def script(price,commit):
    ctx=dict(supplier=price.vendor,tax=price.tax,required=price.required,
             expected=price.grid if commit else None,targets=price.proposed if commit else {})
    return actions.program(''.join(k+'='+repr(v)+'\n' for k,v in ctx.items())+_GRID)


async def prepare(price,paths):
    from .pricing import plan
    task=price.env.task
    match=re.search(r'Nhà cung cấp\s+([^\n]+?)\s+vừa gửi[^\n]*?hiệu lực từ ngày (\d\d/\d\d/\d{4})',task,re.I)
    if not match or len(set(paths))!=2:return []
    try:
        texts=[await price.env.shell('pdftotext -layout '+shlex.quote(p)+' -') for p in paths]
        if any(not t.strip() or len(t)>12500 or t.startswith('Exit ') for t in texts):return []
        policy,=[x for x in texts if 'KHONG_GIAM_GIA_BAN' in x]
        source,=[x for x in texts if x!=policy]
        price.vendor=match[1].strip()
        price.tax,rates,rows=notice(source,policy,price.vendor,match[2])
        price.required=[row['code'] for row in rows]
        grid=json.loads(await price.env._exec(script(price,False),seconds=35))
        desired=plan(rows,list(grid.values()),rates)
        if set(desired)-grid.keys() or len(desired)!=len(rows):return []
        price.grid=grid
        price.items=list(grid.values())
        price.approved_table=True
        price.promos={}
        price.proposed=desired
        price.d.ledger.plan(desired)
        price.env.tools.append(price.tools[1])
        price.enabled=True
        return [dict(type='text',text=policy+'\n'+source+'\nĐối chiếu mã nhà cung cấp, MST và bảng hàng. '
                     'Giá nhập, bán và lý do giữ giá dự kiến '+json.dumps(desired,ensure_ascii=False))]
    except (OSError,RuntimeError,TimeoutError,TypeError,ValueError,KeyError,AttributeError):return []
