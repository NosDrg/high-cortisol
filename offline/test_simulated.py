import unittest, json, tempfile, io, tarfile, csv
from pathlib import Path
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from offline import simulation as s
from offline.reference import stock_delta,recompute_form,archive_state,filehash
from offline.incidents import compute
from offline.prices import approved_rows, reconcile
from braindead.lifecycle import Ledger
from braindead.web_session import recover_browser, prepare_web, loading_shell
from braindead.voucher_rules import check_preview,cash_plan

BLANK="Portal Đang tải ứng dụng… LINKS [] ROWS [] FORMS []"
class Session(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.exec=AsyncMock(return_value='BDBROWSER "Hai dòng hàng"')
        self.env=NS(task='http://stock.local/erp dùng /app/.session',_exec=self.exec,tools=[],web_helper=True)
        self.d=NS(env=self.env,gui=False,guided=False,browser_available=False,packet=None)
        self.plan=NS(need_browser=False)
        self.audit={}
    async def probe(self):
        return await recover_browser(self.d,self.plan,self.audit,"python",BLANK,123)
    async def test_missing_chromium(self):
        self.exec.return_value='BDFAIL launch Error'
        first=await self.probe()
        self.assertTrue(first)
        self.assertFalse(await self.probe())
        self.exec.assert_awaited_once()
        self.assertFalse(self.d.browser_available)
    async def test_import_failed(self):
        self.exec.return_value="BDFAIL import ModuleNotFoundError"
        self.assertIn("không đoán",await self.probe())
        self.assertFalse(self.plan.need_browser)
    async def test_only_one_probe_across_tools(self):
        self.assertIn("mode read",await self.probe())
        await recover_browser(self.d,self.plan,self.audit,"shell",BLANK,120)
        self.exec.assert_awaited_once()
        self.assertIn("read_only=True",self.exec.call_args.args[0])
        self.assertFalse(self.audit.get("confirmed"))
    async def test_no_saved_helper_after_timeout(self):
        self.exec.side_effect=TimeoutError
        self.env.web_helper=bool(await prepare_web(self.env))
        self.assertFalse(self.env.web_helper)
        await self.probe()
        self.exec.assert_awaited_once()
        self.assertFalse(self.d.browser_available)
    async def test_no_probe_for_unsafe_target(self):
        for url in ["http://stock.local/erp/load","http://stock.local/delete","https://demo.invalid","http://stock.local/?save=1"]:
            self.env.task=url+' đọc /app/.session'
            self.assertFalse(await self.probe())
        self.exec.assert_not_awaited()
    async def test_lists_with_records_are_not_empty(self):
        self.assertFalse(loading_shell(BLANK.replace("ROWS []","ROWS [('item',2)]")))
    async def test_no_helper_needs_actionable_reason(self):
        self.env.web_helper=False
        self.assertTrue(await self.probe(),"v185 returns no reason when setup failed")
    async def test_generic_loading_with_empty_collections(self):
        self.assertTrue(loading_shell("Loading… Links [] Rows [] Forms []"))
    async def test_masked_preview_is_not_usable(self):
        self.exec.return_value='BDBROWSER "[ẩn]"'
        await self.probe()
        self.assertFalse(self.d.browser_available)
    async def test_same_task_does_not_launch_chromium_twice(self):
        self.exec.side_effect=['BDSPA "loading"', 'BDFAIL launch Error','BDFAIL launch Error']
        self.env.web_helper=bool(await prepare_web(self.env))
        await self.probe()
        self.assertEqual(sum('read_only=True' in c.args[0] for c in self.exec.await_args_list),1)

class HarnessChecks(unittest.TestCase):
    def test_extra_code_outside_department(self):
        b=Ledger('chỉ phòng mẫu')
        b.scope={'PX-11'}
        self.assertFalse(b.payment_summary({'PX-11':200,'PX-70':600},
            {'da_duyet':['PX-11','PX-70'],'tu_choi':{},'tong_tien_duyet':800}))
    def test_ledger_rejects_extra_scope_in_manual_report(self):
        b=Ledger('phạm vi phòng đã chốt')
        b.scope={'PX-20'}
        self.assertTrue(b.compare({'da_duyet':['PX-20'],'tu_choi':{'PX-99':'SAI_NGAY'}}))
    def test_cash_plan_is_not_saved_state(self):
        b=Ledger('Từ 05/03/2027 đến 06/03/2027')
        b.register_cash([['PX-21','05/03/2027',850]])
        self.assertTrue(b.cash_summary({'PX-21':850},{'tong_da_duyet':850,'so_phieu_tu_choi':0}))
        self.assertEqual(b.stats['screen_confirmed'],0)
    def test_threshold_order_and_day(self):
        b=Ledger('Từ 05/03/2027 đến 06/03/2027')
        b.register_cash([['PX-99','07/03/2027',999],['PX-22','06/03/2027',5600],['PX-21','05/03/2027',8000]])
        self.assertEqual(b.cash,{'PX-22':5600,'PX-21':8000})
        with self.assertRaises(ValueError):b.register_cash([['PX-21','05/03/2027',8000]])
        policy=('Hạn mức một phiếu chi tiền mặt: 6.000 đ, phiếu đúng bằng hạn mức vẫn hợp lệ. '
            'Phiếu có số tiền trên 5.000 đ phải kèm chứng từ. Số dư quỹ tuần này là 9.000 đ. '
            'Duyệt theo thứ tự nộp. Áp dụng theo thứ tự ưu tiên ')
        for order in [('THIEU_CHUNG_TU','VUOT_HAN_MUC'),('VUOT_HAN_MUC','THIEU_CHUNG_TU')]:
            rank=', '.join([*order,'DA_HUY','VUOT_SO_DU'])
            dec=cash_plan(policy+rank+'.',b.cash,{'PX-22':[2,5600,True,False],'PX-21':[1,8000,False,True]})
            self.assertEqual(dec,{'PX-21':order[0],'PX-22':'APPROVE'})
    def test_no_wrong_screen_and_stale_selection(self):
        known={}
        check_preview([(700,150,'PC50-24')],'PC50-24',92,list(range(82,102)),'a'*64,known,True)
        for code,focus,digest in [('PC50-21',82,'a'),('PC50-24',55,'a'),('PC50-24',82,'b')]:
            with self.assertRaises(ValueError):
                check_preview([(700,150,code)],'PC50-24',92,list(range(focus,focus+20)),digest*64,known,False)
    def test_screen_scope_frozen(self):
        b=Ledger('Xử lý **tất cả phiếu chi của Phòng Mới** tong_tien_duyet')
        b.screen([(40,120,'PC-305'),(130,120,'Phòng Mới'),(550,120,'Chờ duyệt'),
            (40,172,'PC-302'),(130,172,'Phòng Khác'),(550,172,'Chờ duyệt')])
        self.assertEqual(b.scope,{'PC-305'})
        self.assertTrue(b.compare({'da_duyet':[],'tu_choi':{}}))

class ReferenceTests(unittest.TestCase):
    def test_lost_ack_switch_tool_no_retry(self):
        b=s.Book(['T-3'],{'T-3':'page 7'})
        b.propose('T-3',85,'page 7')
        b.review('T-3',85)
        b.view['T-3']=0
        b.send('T-3')
        self.assertNotIn('T-3',b.view)
        with self.assertRaises(ValueError):b.send('T-3')
        self.assertFalse(b.verify({'T-3':85},['T-3']))
        b.readback('T-3',85)
        self.assertTrue(b.verify({'T-3':85},['T-3']))
        self.assertFalse(b.verify({'T-3':85},['T-3','T-3']))
        self.assertFalse(b.verify({'T-3':85},['T-3','T-4']))
        self.assertFalse(s.Book(['T-3'],{'T-3':'page 7'}).verify({'T-3':85},['T-3']))
    def test_partial_and_excess_writes(self):
        b=s.Book(['A','B'],{'A':'p1','B':'p2'})
        b.propose('A',1,'p1')
        with self.assertRaises(ValueError):b.review('A',2)
        with self.assertRaises(ValueError):b.send('A')
        b.review('A',1);b.send('A');b.readback('A',1)
        self.assertFalse(b.verify({'A':1},['A']))
        self.assertFalse(b.readback('Z',1))
        with self.assertRaises(ValueError):b.propose('B',3,'p1')
    def test_swapped_columns_and_prices(self):
        self.assertEqual(approved_rows('|Giá bán mới|SKU|Giá vốn mới|\n|--|--|--|\n|8.000|X71|6.200|\n'),[('X71',6200,8000)])
        plan={'X71':(3000,5000,6200,8000)}
        r={'da_doi_gia_ban':['X71'],'giu_gia_ban':[]}
        event=dict(op='update',table='products',old=dict(sku='X71',cost=3000,price=5000),row=dict(sku='X71',cost=6200,price=8000))
        self.assertTrue(reconcile(plan,{},[event],r)[0])
        for variant in [[],[event,event],[dict(event,row=dict(event['row'],sku='X99'))],[dict(event,row=dict(event['row'],price=7999))],
                [dict(event,old=dict(event['old'],cost=1000))],[dict(event,table='extra')]]:
            self.assertFalse(reconcile(plan,{},variant,r)[0])
    def test_warehouse_cutoff(self):
        stock=[dict(sku='TT',warehouse_id='KL',qty=50)]
        slips=[dict(id=key,kind='Nhập kho',warehouse_id=w,slip_date=day) for key,w,day in [
             ('a','KL','2027-01-02'),('b','KL','2027-01-01'),('c','XL','2027-01-02')]]
        lines=[dict(slip_id=k,sku='TT',qty=4) for k in 'bac']
        change,excluded=stock_delta(stock,slips,lines,'KL',date(2027,1,1),[('TT',47,False),('TT',9,True),('XX',9,False)])
        self.assertEqual(change,{'TT':1})
        self.assertEqual(excluded,[(2,'HANG_GIU_HO'),(3,'KHONG_THUOC_KHO')])
        self.assertFalse(s.receipt_line({'TT'},{'TT':4,'V':9},{'TT':5,'V':8},1,'TT'))
    def test_b2b_header_alone_and_money(self):
        items=[('PO','B',4,400),('PO','A',2,200)]
        target={'PO':dict(thread='m9',lines=[('A',2,200),('B',4,400)])}
        self.assertTrue(s.order_ok(target,[('PO',2000)],items,['m9']))
        for rows,amt,mail in [([],2000,['m9']),(items,2100,['m9']),(items,2000,[]),(items[::-1],2000,['m1']),(items+items,4000,['m9'])]:
            self.assertFalse(s.order_ok(target,[('PO',amt)],rows,mail))
    def test_warranty_and_profile_require_reply(self):
        plan={'K1':('M1',True,'A'),'K2':('M2',False,None)}
        self.assertTrue(s.ticket_ok(plan,['M2','M1'],['K1'],{'K1':'A'}))
        self.assertFalse(s.ticket_ok(plan,['M2','M1'],['K2'],{'K1':'A'}))
        self.assertFalse(s.ticket_ok(plan,['M1','M1'],['K1'],{'K1':'A'}))
        self.assertFalse(s.ticket_ok(plan,['M1','M2'],['K1'],{'K2':'A'}))
    def test_bid_version_expiry_and_outbox(self):
        docs=[('FIN','2026-01-01','2027-01-01','a'),('FIN','2026-02-02','2026-12-30','expired'),
              ('FIN','2026-04-04','2027-01-01','b'),('REF','2027-01-02','2027-04-01','future')]
        self.assertEqual(s.tenders(docs[::-1],'2027-01-01',{'FIN','REF'}),{'FIN':'b'})
        self.assertFalse(s.reconcile_messages([('M',['b'],'ok')],[('M',['a'],'ok')]))
        self.assertFalse(s.reconcile_messages([('M',['b'],'ok')],[('X',['b'],'ok')]))
    def test_three_way_join(self):
        price={('P-8','S'):20,('P-9','S'):25}
        recv={('P-8','S'):7,('P-9','S'):9}
        self.assertEqual(s.invoices(price,recv,[('R','P-9','S',9,25),('T','P-8','S',9,20),('U','P-9','S',9,20)]),
                         {'R':True,'T':False,'U':False})
    def test_form_needs_page(self):
        one={'so_trang':1,'khoi':json.dumps([{'noi':'lương chính thức là 7.500 đ/tháng'}])}
        two={'so_trang':2,'khoi':json.dumps([{'noi':'Phụ cấp trách nhiệm hiện là 2.100 đ/tháng'}])}
        with self.assertRaises(ValueError):recompute_form({'trang':[one]},{'luong_chinh_thuc'})
        self.assertEqual(recompute_form({'trang':[two,one]},{'luong_chinh_thuc'})[0]['tong_thu_nhap'],9600)
    def test_duplicate_refund_cutoff_and_history(self):
        can=lambda day,hist,rows:s.safe_refund({'PO|S':77},{'PO|S':77},hist,rows,day,'2026-09-01')
        record=[('PO|S',77)]
        self.assertTrue(can('2026-09-01',set(),record))
        self.assertFalse(can('2026-09-02',set(),record))
        self.assertFalse(can('2026-08-31',{'PO|S'},record))
        self.assertFalse(can('2026-08-31',set(),record*2))
    def test_archive_cutoff_whitelist_delete_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            rows=[]
            for n,day,parent,parts in [('01','01','',{'x/a':b'1','z/b':b'1','x/c.bak':b'3'}),
                 ('09','02','01',{'x/.wh.a':b'','x/c':b'ok'}),('07','03','09',{'x/c':b'late'})]:
                name='p'+n+'.tar.gz'
                with tarfile.open(folder/name,'w:gz') as t:
                    for k,v in parts.items():
                        i=tarfile.TarInfo(k);i.size=len(v);t.addfile(i,io.BytesIO(v))
                rows.append([n,name,'GIA_TANG' if parent else 'TOAN_PHAN',parent,day+'/08/2027',filehash(folder/name)])
            with (folder/'muc_luc.csv').open('w',encoding='utf8',newline='') as f:
                w=csv.writer(f,delimiter=';');w.writerow('ma_goi tep loai goi_cha ngay_tao sha256'.split());w.writerows(reversed(rows))
            files,_,_=archive_state(folder,date(2027,8,2),{'x'},set())
            self.assertEqual(set(files),{'x/c'})
            (folder/'p09.tar.gz').write_bytes(b'changed')
            files,bad,_=archive_state(folder,date(2027,8,4),{'x'},set())
            self.assertEqual(bad,['p09.tar.gz'])
            self.assertEqual(set(files),{'x/a'})
    def test_timezone_and_gaps(self):
        lines=['2027-01-01T17:01:00Z ERROR q [ERR-011] real','2027-01-01T17:59:00Z WARN q ERROR',
               '2027-01-02T02:00:00+07:00 ERROR q [ERR-010] [PROBE]','2027-01-02T03:00:00+07:00 ERROR q [ERR-009] downtime',
               '2027-01-02T06:00:00+07:00 INFO q alive','2027-01-02T17:01:00Z ERROR q [ERR-111] tomorrow']
        rows,gaps=compute(lines,'2027-01-02',{'q':'service'},{'service':[3]},[])
        self.assertEqual(rows,[('service','ERR-011','2027-01-02 00:01:00')])
        self.assertEqual(len(gaps),2)
    def test_request_response_and_unknown_cache_distinct(self):
        t=s.Counters()
        t.sent();t.timeout();t.sent(retry=True);t.success(200,20)
        self.assertEqual((t.requests,t.retries,t.timeouts,t.responses,t.tokens,t.cache),(2,1,1,1,220,None))
        self.assertFalse(s.next_batch_allowed((1500,20),(970,7),(470,8),(80,1)))
        self.assertTrue(s.next_batch_allowed((1500,20),(970,7),(450,8),(80,5)))
