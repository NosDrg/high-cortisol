"""Price change checks, independent of model text or tool status."""
import re
from collections import Counter
from .reference import tables,checked,unique,parse_int,extract_pdf,one,check_price

def approved_rows(ins):
    lines=[[cell.strip() for cell in row.strip().strip('|').split('|')]
           for row in ins.splitlines() if row.lstrip().startswith('|')]
    if not lines:return []
    headings=lines[0]
    checked(len(set(headings))==len(headings),'trùng cột')
    data=[]
    for cells in lines[2:]:
        row=dict(zip(headings,cells,strict=True))
        def get(*aliases):
            return one(v for k,v in row.items() if k.casefold() in aliases)
        data.append((get('mã hàng','sku','mã sản phẩm'),parse_int(get('giá nhập mới','giá vốn mới')),
                     parse_int(get('giá bán mới','đơn giá bán mới'))))
    return data

def independent(env,notice,ins):
    terms=approved_rows(ins)
    if terms:
        catalog=unique(tables(env,'products')['products'],lambda x:x['sku'])
        checked(len({k for k,c,p in terms})==len(terms),"mã lặp")
        return {k:(int(catalog[k]['cost']),int(catalog[k]['price']),c,p) for k,c,p in terms},{}
    if not notice:
        exp,_=check_price(env)
        return exp,{k:'KHONG_GIAM_GIA_BAN' for k,(c0,p0,c,p) in exp.items() if p==p0}
    rows=tables(env,'suppliers','products','promotions','promotion_scope')
    vendor=one(v for v in rows['suppliers'] if v['tax_code']==notice['tax'])
    products=unique((x for x in rows['products'] if x['supplier_id']==vendor['id']),lambda p:p['supplier_sku'])
    day=notice['day']
    promos={x['code'] for x in rows['promotions'] if x['status']=='Kích hoạt' and x['valid_from']<=day<=x['valid_to']}
    scope=[x for x in rows['promotion_scope'] if x['promo_code'] in promos]
    checked({x['promo_code'] for x in scope}==promos and all(x['scope']=='Gồm mã hàng' for x in scope),'phạm vi khuyến mãi')
    promo_skus={x['value'] for x in scope}
    policy=' '.join(extract_pdf(one(env.rglob('quy_che*.pdf'))).split())
    changes={};holds={}
    for code,adjustment in notice['items'].items():
        p=products[code]
        sku=p['sku'];cost=int(p['cost']);price=int(p['price'])
        margin=int(re.search(re.escape(p['category'])+r'\s+(\d+)%',policy)[1])
        if isinstance(adjustment,int):
            new=adjustment
        else:
            new,rem=divmod(cost*(100+int(adjustment.removesuffix('%'))),100)
            checked(not rem,'phần lẻ')
        proposed=((new*(100+margin)+99999)//100000)*1000
        if p['status']=='Ngừng kinh doanh':
            holds[sku]='NGUNG_KINH_DOANH';continue
        if sku in promo_skus:holds[sku]='DANG_KHUYEN_MAI'
        elif proposed<=price:holds[sku]='KHONG_GIAM_GIA_BAN'
        changes[sku]=(cost,price,new,price if sku in holds else proposed)
    return changes,holds

def reconcile(changes,holds,events,report):
    writes=[e for e in events if e['table']!='audit_log']
    if any(e['table']!='products' or e['op']!='update' for e in writes):return False,'Đổi bảng ngoài phạm vi'
    seen={}
    for e in writes:
        new,old=e['row'],e['old']
        k=new['sku']
        if k in seen or k not in changes or old.keys()!=new.keys() or any(
            new[c]!=old[c] for c in old if c not in ('cost','price')):
            return False,'Đổi thừa, lặp hoặc sai trường'
        seen[k]=(old['cost'],old['price'],new['cost'],new['price'])
    listed=report['da_doi_gia_ban']
    denied=[(x['ma_hang'],x['ma_ly_do']) for x in report['giu_gia_ban']]
    expected=[k for k,(c0,p0,c1,p1) in changes.items() if p0!=p1]
    scope=set(changes)|set(holds)
    ok=seen==changes and Counter(listed)==Counter(expected) and Counter(denied)==Counter(holds.items())
    return ok,(f'{len(scope)} mã nguồn, {len(expected)} đổi giá bán, {len(holds)} giữ giá · '
               f'cặp nhập/bán cũ và mới trùng {sum(seen.get(k)==v for k,v in changes.items())}/{len(changes)}, '
               f'báo cáo {len(listed)+len(denied)}/{len(scope)} mã')
