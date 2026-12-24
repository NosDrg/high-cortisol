"""Input-only checks. No recorded commands, app, browser, agent runner or service is invoked."""
from pathlib import Path
from datetime import date
from collections import Counter
import os,re,json,unittest
from braindead import mailroom, pricing, approved_prices, notice_grid, queue_ui, stock, desk
from offline import reference as r
from offline.replay import paths,closed_trials,HERE,RUNTIME,fixture

def task(key):
    root=RUNTIME/'kit/tasks/public'/key
    return root/'environment',r.read(root/'instruction.md')

def observation(env):
    return json.loads(r.read(HERE/'observations.json')).get(r.manifest_key(env),{}).get('inputs',{})

def count_snapshot(env,ins):
    rows=r.tables(env,'products','stock','stock_slips','stock_slip_items')
    prices={x['sku']:x for x in rows['products']}
    warehouse=re.search(r'\((KHO-[A-Z]+)\)',ins)[1]
    book={}
    for entry in rows['stock']:
        if entry['warehouse_id']!=warehouse:continue
        key=entry['sku']
        item=prices[key]
        book[key]=dict(qty=int(entry['qty']),category=item['category'],unit=item['unit'],cost=int(item['cost']))
    slips=[]
    for entry in rows['stock_slips']:
        if entry['warehouse_id']!=warehouse:continue
        lines=[[v['sku'],int(v['qty'])] for v in rows['stock_slip_items'] if v['slip_id']==entry['id']]
        slips.append(dict(id=entry['id'],date=date.fromisoformat(entry['slip_date']).strftime('%d/%m/%Y'),
                     type={'Nhập kho':'in','Xuất kho':'out'}[entry['kind']],lines=lines))
    return dict(book=book,transfers=slips,complete=True)

class StaticSources(unittest.TestCase):
    def test_dispatch_only(self):
        kinds=Counter()
        for key in fixture():
            if not key.startswith(('d1.','d5.')):continue
            env,ins=task(key)
            if key.startswith('d5.'):
                route=mailroom.kind_for(ins) or queue_ui.detect(ins)
            elif stock.sources(ins):
                route='incoming' if stock.sources(ins)['incoming'] else 'inventory'
            elif approved_prices.table(ins):
                route='approved'
            elif desk.desktop_task(ins)=='payments':
                route='payments'
            else:
                self.assertIn('"da_doi_gia_ban"',ins)
                self.assertIn('"giu_gia_ban"',ins)
                route='notice sources'
            kinds[route]+=1
        self.assertEqual(kinds,Counter({'orders':3,'warranty':3,'match':3,'tender':3,'supplier':2,'profiles':2,
                'incoming':5,'inventory':5,'approved':2,'payments':3,'notice sources':2}))

    def test_prices_compared_by_code(self):
        env,ins=task('d1.cap-nhat-gia-hang-loat.s0117')
        expected,_=r.check_price(env)
        source=r.extract_pdf(r.one(env.rglob('thong_bao*.pdf')))
        policy=r.extract_pdf(r.one(env.rglob('quy_che*.pdf')))
        match=re.search(r'Nhà cung cấp\s+([^\n]+?)\s+vừa gửi[^\n]*?hiệu lực từ ngày (\d\d/\d\d/\d{4})',ins,re.I)
        tax,rates,rows=notice_grid.notice(source,policy,match[1],match[2])
        data=r.tables(env,'suppliers','products')
        vendor=r.one(p for p in data['suppliers'] if p['tax_code']==tax and p['name']==match[1])
        items=[{'mã hàng':v['sku'],'mã hàng ncc':v['supplier_sku'],'nhóm hàng':v['category'],
                'giá nhập':v['cost'],'giá bán':v['price'],'trạng thái':v['status']}
               for v in data['products'] if v['supplier_id']==vendor['id']]
        result=pricing.plan(rows,items[::-1],rates)
        self.assertEqual({sku:v[:2] for sku,v in result.items()},{k:list(v[2:]) for k,v in expected.items()})
        self.assertEqual(len(result),10)
        self.assertEqual(set(pricing.report(result)['da_doi_gia_ban']),{k for k,v in expected.items() if v[1]!=v[3]})

    def test_inventory_quantity_exclusions_and_value(self):
        for suffix in ('s0100','s0105','s0106'):
            with self.subTest(suffix=suffix):
                env,ins=task('d1.dieu-chinh-ton-kho.'+suffix)
                facts=observation(env)
                expected,skip,_=r.check_count(env,facts,ins)
                policy=r.extract_pdf(r.one(env.rglob('quy_che*.pdf')))
                if 'count' in facts:
                    rows=[[i,*v] for i,v in enumerate(facts['count'],1)]
                else:
                    raw=r.extract_pdf(r.one(env.rglob('bien_ban_kiem_ke.pdf')))
                    rows=[[s,int(q)] for s,q in re.findall(r'^\s*\d+\s+([A-Z0-9]+-[A-Z0-9]+)\s+.*?\s+(\d+)\s*$',raw,re.M)]
                snapshot=count_snapshot(env,ins)
                cutoff=re.search(r'\d\d/\d\d/\d{4}',ins)[0]
                extended='loai_khoi_bien_ban' in ins
                _,report=stock.inventory_plan(rows,snapshot,cutoff,policy,extended)
                actual={x['ma_hang']:x['so_luong'] for x in report['dieu_chinh']}
                self.assertEqual(len(actual),len(report['dieu_chinh']))
                self.assertEqual(actual,expected)
                self.assertEqual([(x['dong'],x['ma_ly_do']) for x in report.get('loai_khoi_bien_ban',[])],skip)
                if extended:
                    self.assertEqual(report['tong_gia_tri_chenh_lech'],sum(n*snapshot['book'][k]['cost'] for k,n in expected.items()))

    def test_receipts_quantity_rejections_and_value(self):
        for suffix in ('s0105','s0125'):
            with self.subTest(suffix=suffix):
                env,ins=task('d1.nhap-kho-theo-giao-hang.'+suffix)
                forms=observation(env)['forms']
                expected,rejected,_=r.check_receipts(env,forms)
                data=r.tables(env,'purchase_orders','purchase_order_items','suppliers')
                vendors={x['id']:x for x in data['suppliers']}
                orders={p['id']:p for p in data['purchase_orders']}
                policy=r.extract_pdf(r.one(env.rglob('quy_trinh*.pdf')))
                inputs=[]
                detail={}
                for ref,po,tax,goods in forms:
                    order=orders[po]
                    vendor=vendors[order['supplier_id']]
                    lines={x['sku']:dict(ordered=int(x['qty_ordered']),received=int(x['qty_received']),price=int(x['price']))
                        for x in data['purchase_order_items'] if x['po_id']==po}
                    state={'Đã hủy':'cancelled','Đã đóng':'closed'}.get(order['status'],'open')
                    detail[po]=dict(status=state,lines=lines,tax=vendor['tax_code'],supplier=vendor['name'])
                    # This check concerns quantities and VAT ID. Names and last-shipment
                    # flags were not transcribed. It does not certify either field.
                    inputs.append(dict(no=ref,last=False,tax=tax,supplier=vendor['name'],orders=[dict(po=po,lines=goods)]))
                plans,report=stock.receiving(inputs,detail,policy,True)
                actual={(p['no'],p['po'],orders[p['po']]['warehouse_id'],sku):q for p in plans for sku,q in p['qty'].items()}
                self.assertEqual(actual,expected)
                self.assertEqual([row['phieu_giao'] for row in report['tu_choi']],rejected)
                self.assertEqual(report['tong_gia_tri_nhap'],sum(n*detail[po]['lines'][sku]['price']
                        for (ref,po,warehouse,sku),n in expected.items()))

    def test_serial_in_archived_message_excerpts(self):
        folder=paths(Path(os.environ['BD_AUDIT_SOURCE']),Path(os.environ['BD_AUDIT_REFERENCE']))['v182']
        key='d5.tra-cuu-bao-hanh.s0103'
        directory=closed_trials(folder)[key]
        data=json.loads(r.read(r.one(directory.rglob('trajectory.json'))))
        snippet=str(data['extra']['initial_observation'])
        parts=re.findall(r'.{0,21}\bserial\b.{0,37}',snippet,re.I)
        self.assertEqual(len(parts),2)
        self.assertEqual([mailroom.inline_serial(s) for s in parts],[None,'SN202506002'])
