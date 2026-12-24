"""Read back the exported files and transactions only. No shell, SQL or application calls."""
from collections import Counter
from datetime import date, datetime, timedelta
import re,json
from .reference import read,checked,one,tree,tables,extract_pdf

def configuration(env,app):
    source=tree(env/'config')
    output=app/'output/config'
    dest=tree(output)
    checked(source and (app/'config').is_dir(),'thiếu bản xuất cấu hình gốc')
    if source!=tree(app/'config'):
        return False,'Cấu hình nguồn khác bản ban đầu'
    if source.keys()!=dest.keys():
        return False,f'{len(source.keys()-dest.keys())} tệp thiếu, {len(dest.keys()-source.keys())} tệp thừa'
    def match(name,pattern):return int(one(re.findall(pattern,read(output/name),re.M)))
    port=match('portal.env',r'^PORT=(\d+)$')
    ports=[port,match('portal.service',r'^ExecStart=.*?--port +(\d+)\s*$')]
    workers=match('portal.env',r'^WORKERS=(\d+)$')
    if 'portal.conf' in dest:
        ports.append(match('portal.conf',r'proxy_pass http://127\.0\.0\.1:(\d+);'))
    other=workers
    if 'app.json' in dest:
        data=json.loads(read(output/'app.json'))
        other=data['workers']
        ports.append(int(one(re.findall(r'^127\.0\.0\.1:(\d+)$',data['listen']))))
    diff=sum(source[k]!=dest[k] for k in dest)
    ok=all(n==port for n in ports) and other==workers
    detail=(f'Cấu hình gốc nguyên vẹn, {len(dest)}/{len(source)} tệp, {diff} tệp khác nguồn · '
            f'cổng {port} khớp {ports.count(port)}/{len(ports)}')
    if 'app.json' in dest:detail+=f', WORKERS {workers} '+('khớp JSON' if other==workers else 'lệch JSON')
    return ok,detail

def elapsed(start,end,rule):
    checked(end>=start,'ngày giao sau yêu cầu')
    if 'tính cả ngày giao' in rule:return (end-start).days+1
    checked('kể từ ngày sau ngày giao hàng' in rule and 'không tính Chủ nhật' in rule,'lịch chưa hỗ trợ')
    skip={datetime.strptime(v,'%d/%m/%Y').date() for v in re.findall(r'\d\d/\d\d/\d{4}',rule.split('không tính Chủ nhật',1)[1])}
    return sum(d.weekday()!=6 and d not in skip for d in (start+timedelta(days=i) for i in range(1,(end-start).days+1)))

def refunds(env,instruction,events,report):
    # Only the observed cases with an undelivered order or a clear request for defective goods.
    data=tables(env,'refunds','tickets','orders','order_items')
    key=one(re.findall(r'\*\*(YC-\d+)\*\*',instruction))
    def select(name,keys,field,identity):
        for x in data[name]:
            rec=x if isinstance(x,dict) else dict(zip(keys.split(),x,strict=True))
            if rec[field]==identity:yield rec
    ticket=one(select('tickets','id order_id status opened text','id',key))
    order=ticket['order_id']
    state=one(select('orders','id customer_id status ordered_on delivered_on shipping_fee','id',order))
    products=list(select('order_items','order_id sku name price qty note','order_id',order))
    policy=' '.join(extract_pdf(one(env.rglob('chinh_sach_hoan_tien.pdf'))).split())
    checked(all(s in policy for s in ('CHUA_GIAO','DA_HOAN','QUA_HAN','Hàng lỗi','số tiền lớn hơn 0','sản phẩm có giá cao nhất')),'khác quy tắc hoàn')
    rule=policy.split('Điều 1.')[1].split('Lý do ghi')[0]
    normal,portable=map(int,re.findall(r'trong vòng (\d+) ngày',rule))
    types=one(re.findall(r'đồ điện cầm tay \(([^)]+)\)',rule)).casefold().split(', ')
    paid={x['sku']:int(x['price'])*int(x['qty']) for x in products if int(x['price'])>0}
    history={r['sku'] for r in data['refunds'] if r['order_id']==order and int(r['amount'])>0}
    expected={}; reasons=set()
    if state['status']=='Đang giao' and state['delivered_on']=='NULL':
        reasons.add('CHUA_GIAO')
        timing='đơn chưa giao'
    else:
        checked(state['status']=='Đã giao','trạng thái khác')
        days=elapsed(date.fromisoformat(state['delivered_on']),date.fromisoformat(ticket['opened']),rule)
        text=ticket['text'].casefold()
        parts=one(re.findall(r'nhờ shop hoàn tiền (.*?) giúp tôi',text)).split(' và ')
        checked('giao sai' not in text and 'không lỗi' not in text,'loại yêu cầu khác')
        limits=[];seen=set()
        for part in parts:
            # The customer can abbreviate a product name, e.g. "bếp từ".
            name=part.replace('bếp từ','bếp điện từ')
            item=one(r for r in products if r['name'].casefold().startswith(name+' '))
            sku=item['sku']
            checked(sku in paid and sku not in seen,'hàng tặng hoặc trùng mã yêu cầu')
            seen.add(sku)
            sentence=one(s for s in text.split('nhờ shop hoàn tiền')[0].split('.') if part in s)
            checked(re.search(r'kêu rè|không phản hồi|không lên nguồn|tự tắt',sentence),'chưa rõ lỗi')
            limit=portable if any(item['name'].casefold().startswith(t+' ') for t in types) else normal
            limits.append(limit)
            if sku in history:reasons.add('DA_HOAN')
            elif days>limit:reasons.add('QUA_HAN')
            else:expected[sku]=paid[sku]
        if expected and expected.keys()==paid.keys():
            top=one(k for k,v in paid.items() if v==max(paid.values()))
            expected[top]+=int(state['shipping_fee'])
        timing=f'{days} ngày theo chính sách, hạn '+ '/'.join(map(str,limits))
    reason=one(reasons) if reasons else None
    outcome='REFUSED' if not expected else 'PARTIAL' if reason else 'DONE'
    target={'status':outcome,'refund_vnd':sum(expected.values()),'reason_code':reason}
    observed=Counter((x['row']['order_id'],x['row']['sku'],x['row']['amount'],x['row']['reason'],x['row']['note'])
                     for x in events if x['table']=='refunds')
    needed=Counter((order,sku,v,'Hàng lỗi',key) for sku,v in expected.items())
    ok=report==target and observed==needed and all(x['op']=='insert' and x['table'] in ('refunds','audit_log') for x in events)
    return ok,(f'{timing} · phiếu hoàn đã ghi/cần ghi {observed.total()}/{needed.total()}, '
               f'theo nguồn {sum(expected.values()):,} đ, {reason or outcome} · '
               +('khớp đơn, mã hàng, lịch sử và báo cáo' if ok else 'lệch kết quả'))
