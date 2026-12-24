"""Pricing and warehouse workflows on synthetic data and simulated forms."""
from datetime import date
import io,json,sys,unittest
from contextlib import redirect_stdout
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,patch
from braindead import pricing,approved_prices,notice_grid,stock,vouchers
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate

VENDOR='Công ty Mẫu'
NOTICE=VENDOR+' Mã số thuế: 1234567890\nTừ thông báo từ ngày 21/05/2027\n1 WX001 Mặt hàng một Tăng 5%\n2 WX002 Mặt hàng hai Giảm 10%'
POLICY='Quy định biên lợi nhuận, làm tròn 1.000\nNước 20%\nKHONG_GIAM_GIA_BAN'
COUNT='Quy chế\n Gạo   2%\nTRONG_DINH_MUC CHO_XU_LY HANG_GIU_HO KHONG_THUOC_KHO'
def catalog(code='S1',external='WX001',sale=12000):
    return {'mã hàng ncc':external,'mã hàng':code,'giá nhập':10000,'giá bán':sale,'nhóm hàng':'Nước','trạng thái':'DB'}
def price(value):
    return pricing.plan([dict(code='WX001',value=value,promo=False)],[catalog()],{'nước':20})['S1']

class Pricing(unittest.IsolatedAsyncioTestCase):
    def test_percentage_and_currency(self):
        for v in ['Tăng 5%','+5%',10500,'10.500 đ','10500']:
            self.assertEqual(price(v),[10500,13000,None])
        for v in ('giảm 5 %','−5%'):
            self.assertEqual(price(v),[9500,12000,'KHONG_GIAM_GIA_BAN'])
        for v in ['10.50','5%',True,'-10500','9,333.444','10e3','tăng -5%']:
            self.assertRaises(ValueError,price,v)

    def test_reordered_headers(self):
        task='Đã chốt giá nhập mới và giá bán mới\n|Giá bán mới|SKU|Giá vốn mới|Tên hàng|\n|---|---|---|---|\n|14.000|X-40|11.000|A|'
        self.assertEqual(approved_prices.table(task),{'X-40':['A',11000,14000]})
        self.assertFalse(approved_prices.table(task.replace('SKU','Tên hàng')))

    def test_policy_and_identity(self):
        tax,rates,rows=notice_grid.notice(NOTICE,POLICY,VENDOR,'21/05/2027')
        self.assertEqual((tax,rates,len(rows)),('1234567890',{'nước':20},2))
        for source,policy in [(NOTICE.replace('2 WX','3 WX'),POLICY),(NOTICE.replace('WX002','WX001'),POLICY),
               (NOTICE.replace('21/','20/'),POLICY),(NOTICE,POLICY+' DANG_KHUYEN_MAI'),(NOTICE,POLICY+' khuyến mãi')]:
            self.assertRaises(ValueError,notice_grid.notice,source,policy,VENDOR,'21/05/2027')

    def test_static_grid_full_readback_and_no_other_product(self):
        state={'S1':[10000,12000],'S2':[10000,12000],'S3':[1200,1400]}
        calls=[]
        def grid():
            fields=[(col+'['+k+']','number') for k in state for col in ('GN','GB')]
            rows=[([k,'Mặt hàng','cái','Nước','NCC-12 - '+VENDOR,'WX00'+k[-1],'DB','',''],[]) for k in state]
            html=''.join(f'<input name="{col}[{k}]" value="{v}">' for k,pair in state.items() for col,v in zip(('GN','GB'),pair))
            return N(rows=rows,next=None,forms=[dict(method='POST',fields=fields)],html=html)
        def read(url='home'):
            return {'home':N(links=[('Nhà cung cấp','vendors'),('Hàng hóa','items')]),
                    'vendors':N(rows=[(['NCC-12',VENDOR,'1234567890'],[])]),
                    'items':N(forms=[dict(method='GET',fields=[('ncc','input')])])}[url]
        def submit(page,idx,fields):
            if page.forms[idx]['method']=='GET':
                self.assertEqual(fields,{'ncc':'NCC-12'})
                return grid()
            calls.append(fields)
            for k in ['S1','S2']:state[k]=[int(fields[x+'['+k+']']) for x in ('GN','GB')]
            raise TimeoutError()
        def run(snapshot=None,targets=None):
            ctx=dict(expected=snapshot,targets=targets,required=['WX001','WX002'],supplier=VENDOR,tax='1234567890')
            web=N(read=read,submit=submit,collect=lambda p,**kw:p.rows)
            out=io.StringIO()
            with patch.dict(sys.modules,bdweb=web),patch.object(sys,'path',sys.path[:]),redirect_stdout(out):
                exec(notice_grid._GRID,ctx)
            return out.getvalue()
        snapshot=json.loads(run())
        _,rates,rows=notice_grid.notice(NOTICE,POLICY,VENDOR,'21/05/2027')
        plan=pricing.plan(rows,list(snapshot.values()),rates)
        self.assertRaises(ValueError,run,snapshot,dict(plan,S3=[1,2,None]))
        self.assertFalse(calls)
        self.assertIn('READBACK_OK',run(snapshot,plan))
        self.assertEqual(state,{'S1':[10500,13000],'S2':[9000,12000],'S3':[1200,1400]})
        self.assertEqual(len(calls),1)
        self.assertRaises(ValueError,run,snapshot,plan)
        self.assertEqual(len(calls),1)

    def setup_group(self):
        d=Delivery(Container(N(),'ghi /app/output/result.json'),24)
        p=d.price
        p.enabled=True
        p.proposed={'R7':[4000,5000,None],'R8':[7000,8000,None]}
        d.ledger.plan(p.proposed)
        d.write_json=AsyncMock(return_value='Đã lưu JSON')
        d.env._exec=AsyncMock()
        return d,p,Gate(d)

    async def test_lost_response_read_only_not_reposted(self):
        d,p,g=self.setup_group()
        d.env._exec.side_effect=[TimeoutError(),'Đã đối chiếu R7 4000 5000\nĐã đối chiếu R8 7000 8000']
        await p.call('apply_notice',{'confirm':True})
        self.assertEqual(d.ledger.sent,{'R7','R8'})
        self.assertTrue(d.ledger.interrupted)
        g.web_needs_read=True
        await g.dispatch(Planner(d),'apply_notice',{'confirm':True},6,150)
        self.assertFalse(d.ledger.interrupted or g.web_needs_read)
        self.assertIn('read_only=True',d.env._exec.await_args.args[0])
        self.assertEqual(d.ledger.checked,{'R7','R8'})
        d.write_json.assert_awaited_once()

    async def test_rejected_photo_reopens_transcription(self):
        d,p,g=self.setup_group()
        p.items=[]
        g.enqueue('action','apply_notice',{},'giá mới')
        await g.resolve(Planner(d),dict(verdict='conflict',evidence='Giá nhập chưa khớp dòng gốc'))
        self.assertFalse(p.proposed or d.ledger.items)
        tools,_=await d.prepare_turn(3,100)
        self.assertEqual([v['function']['name'] for v in tools],['plan_notice'])
        d.env._exec.assert_not_awaited()

    async def test_changed_plan_or_mixed_receipt_never_commits(self):
        d,p,g=self.setup_group()
        p.approved_table={'R7':['A',4000,5000],'R8':['B',7000,8000]}
        p.before={'R7':[10,20],'R8':[10,20]}
        p.proposed['R7'][0]=4001
        await p.call('apply_notice',{'confirm':True})
        d.env._exec.assert_not_awaited()
        p.proposed['R7'][0]=4000
        d.env._exec.return_value='VERIFIED R7\nSTOP incomplete\nVERIFIED R8\nREADBACK_OK'
        await p.call('apply_notice',{'confirm':True})
        self.assertTrue(d.ledger.interrupted)
        self.assertFalse(p.confirmed)
        d.write_json.assert_not_awaited()

    async def test_unknown_receipt_and_wrong_price(self):
        for raw in ['Đã đối chiếu R7 4000 5000\nĐã đối chiếu R7 4000 5000','Đã đối chiếu R7 4000 5001','Đã đối chiếu R70 4000 5000']:
            d,p,g=self.setup_group()
            d.env._exec.return_value=raw
            await p.call('apply_notice',{'confirm':True})
            self.assertTrue(d.ledger.interrupted)
            self.assertFalse(d.ledger.checked)
            d.write_json.assert_not_awaited()
            for _ in range(2):await g.dispatch(Planner(d),'apply_notice',{'confirm':True},6,150)
            self.assertTrue(g.stuck)
            self.assertEqual(d.env._exec.await_count,2)

class Inventory(unittest.IsolatedAsyncioTestCase):
    def sample(self):
        rows=[[1,'G',93,False],[2,'G',33,True],[3,'X',8,False],[4,'G',5,False],[5,'D',11,False]]
        book={'G':dict(qty=110,unit='kg',category='Gạo',cost=500),
              'D':dict(qty=10,unit='gói',category='Đồ',cost=600)}
        tx=[dict(id='I',date='11/06/2027',type='in',lines=[['G',10]]),
            dict(id='O',date='10/06/2027',type='out',lines=[['G',20]])]
        return rows,dict(book=book,transfers=tx,complete=True)
    def test_later_movements_only_and_exclusions(self):
        rows,data=self.sample()
        counts,report=stock.inventory_plan(rows,data,'10/06/2027',COUNT,True)
        self.assertEqual(counts,{'G':98,'D':11})
        self.assertEqual(report['tong_gia_tri_chenh_lech'],-400)
        self.assertEqual([x['ma_ly_do'] for x in report['loai_khoi_bien_ban']],['HANG_GIU_HO','KHONG_THUOC_KHO'])
        self.assertEqual([x['so_luong'] for x in report['dieu_chinh']],[-2,1])
        self.assertEqual(report['dieu_chinh'][0]['phan_loai'],'TRONG_DINH_MUC')

    def test_single_space_and_conflicting_rates(self):
        rows,data=self.sample()
        policy=COUNT.replace('Gạo   ','Gạo ')
        _,result=stock.inventory_plan(rows,data,'10/06/2027',policy,True)
        self.assertEqual(result['dieu_chinh'][0]['phan_loai'],'TRONG_DINH_MUC')
        self.assertRaises(ValueError,stock.inventory_plan,rows,data,'10/06/2027',policy+'\nGạo 3%',True)
        self.assertRaises(ValueError,stock.inventory_plan,rows,dict(data,complete=False),'10/06/2027',COUNT,True)
        self.assertRaises(ValueError,stock.count_rows,rows[::-1],True)

    async def test_refuse_count_only_or_wrong_key(self):
        for ack in (2,['D','G'],['G','G'],['G'],['G','D']):
            rows,data=self.sample()
            d=Delivery(Container(N(),'ghi /app/output/result.json'),24)
            d.write_json=AsyncMock(return_value='Đã lưu')
            w=stock.Workflow(d)
            w.active=True
            w.extended=True
            w.incoming=False
            w.cutoff='10/06/2027'
            w.warehouse='KHA'
            w.record='K38'
            w.policy=COUNT
            w.query=AsyncMock(side_effect=[data,ack])
            await w.plan_it(rows)
            await w.call('confirm_stock',{'confirm':True})
            await w.call('confirm_stock',{'confirm':True})
            self.assertEqual(w.query.await_count,2)
            self.assertEqual(d.write_json.await_count,int(ack==['G','D']))
            self.assertEqual(d.ledger.interrupted,ack!=['G','D'])
            if ack==['G']:self.assertEqual(d.ledger.checked,{'G'})

    def test_status_selected_not_last_grid_cell(self):
        key='DMH-456'
        choose='<select name="TT[DMH-456]"><option value="NP">NP</option><option selected value="DO">DO</option></select>'
        listing=N(forms=[],html=choose,rows=[([key,'land','KHO-1','NP DO',''],[])])
        w=N(read=lambda *args:N(links=[('Đơn mua','page')]) if not args else listing,collect=lambda p,**kw:p.rows)
        ctx={}
        with patch.dict(sys.modules,bdweb=w),patch.object(sys,'path',sys.path[:]):
            exec(stock._STATIC.split('verified=[]')[0],ctx)
            self.assertEqual(ctx['po'](key)[0],{'status':'closed'})
            listing.html=choose.replace(' selected','')
            self.assertRaises(ValueError,ctx['po'],key)

    async def test_missing_filter_requires_real_save_and_unchanged_scope(self):
        w=vouchers.Workflow.__new__(vouchers.Workflow)
        rows=[(80,300,'PC-31'),(225,300,'Phòng X'),(550,300,'42.000 đ'),(962,300,'TC'),(1090,300,'SAI_MST')]
        w.dept='Phòng X'
        w.scope={'PC-31':42000}
        w.result={'PC-31':'SAI_MST'}
        w.sent=set(w.scope)
        w.info={}
        w.after=[]
        w.read=AsyncMock(return_value='fresh')
        w.env=N(screen_rows=rows)
        with self.assertRaises(ValueError):await w.reread_saved_table()
        rows.append((260,155,'Đã lưu thành công'))
        await w.reread_saved_table()
        self.assertEqual(w.info['readback'],'saved_table')
        rows[3]=(962,300,'CD')
        with self.assertRaises(ValueError):await w.reread_saved_table()
        rows[3]=(962,300,'TC')
        rows[4]=(1090,300,'OTHER')
        with self.assertRaises(ValueError):await w.reread_saved_table()
