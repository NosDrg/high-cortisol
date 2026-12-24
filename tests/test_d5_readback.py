"""Exercise only our adapter code with synthetic pages and synthetic receipts."""
import io,json,re,unittest
from contextlib import redirect_stdout
from datetime import date
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,Mock
from braindead import mailroom as m, sales, packet, queue_ui
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate

def pic(tag):
    return dict(type='image_url',image_url={'url':'data:image/png;base64,'+tag})

def workflow(kind):
    d=Delivery(Container(N(),'Ngày 2026-02-15 ghi /app/output/result.json'),24)
    w=d.workflow=m.Workflow(d)
    w.active=True
    w.kind=kind
    w.config=''
    w.images=[]
    w.env._exec=AsyncMock()
    w.d.write_json=AsyncMock(return_value='Đã lưu JSON')
    return w

def warranty():
    w=workflow('warranty')
    w.today=date(2026,2,15)
    w.contract=m.WarrantyContract('book','REQ-','requests','state','end','closed',w.today)
    w.data={'requests':{'REQ-7':['M-23','Đã giao','2026-01-31','UNIT']},
            'mail':{'M-23':['S','Số serial thiết bị: SN-82X.']},'notes':[],'LichSuSua':[]}
    w.todo=w.current=['REQ-7']
    w.months={'UNIT':1}
    return w

def proposal(serial='SN-82X'):
    return {'data':json.dumps({'serials':{'REQ-7':serial},'replace':False,'merge':False,'ignore_user':False})}

class Warranty(unittest.IsolatedAsyncioTestCase):
    def test_serial_is_explicit_and_unique(self):
        self.assertEqual(m.inline_serial(['subject','Số serial thiết bị: ZX-5820.']),'ZX-5820')
        self.assertIsNone(m.inline_serial(['Serial: NOT-HERE','Serial nằm trên tem']))
        self.assertRaises(ValueError,m.inline_serial,'Serial: Z-328. Serial: S-678.')

    async def test_mismatch_does_not_advance(self):
        w=warranty()
        self.assertIn('không khớp',await w.call('review_mail',proposal('SN-883')))
        self.assertEqual((w.todo,w.batch),(['REQ-7'],[]))
        await w.call('review_mail',proposal())
        self.assertIn('SN-82X',str(await w.review_sources()))
        self.assertEqual(w.reports['REQ-7'],dict(state='CON_HAN',end='2026-02-28',closed=True))
        self.assertFalse(w.d.ledger.checked)
        w.env._exec.assert_not_awaited()
        w.env._exec.return_value='VERIFIED REQ-7'
        await w.apply()
        self.assertEqual(w.d.ledger.checked,{'REQ-7'})
        self.assertTrue(w.done)
        w.d.write_json.assert_awaited_once()
        await w.apply()
        w.env._exec.assert_awaited_once()

    async def test_missing_scan_and_no_serial(self):
        w=warranty()
        w.data['mail']['M-23'][1]='Serial nằm trên tem'
        await w.call('review_mail',proposal())
        with self.assertRaises(ValueError):await w.review_sources()
        w.env._exec.assert_not_awaited()

    async def test_conflict_allows_correction_only_before_sending(self):
        w=warranty()
        await w.call('review_mail',proposal())
        g=Gate(w.d)
        g.enqueue('batch','review_mail',{},'chưa gửi',await w.review_sources())
        await g.resolve(Planner(w.d),dict(verdict='conflict',evidence='Cần kiểm tra lại chính sách đổi thiết bị.'))
        self.assertFalse(w.batch or w.serials or w.d.ledger.items)
        self.assertEqual(w.todo,['REQ-7'])
        await w.call('review_mail',proposal())
        w.env._exec.side_effect=TimeoutError()
        await w.apply()
        self.assertFalse(w.discard_unsent())
        await w.apply()
        self.assertTrue(w.d.ledger.interrupted)
        w.env._exec.assert_awaited_once()
        w.d.write_json.assert_not_awaited()

    async def test_wrong_or_duplicate_ack_cannot_save(self):
        for record in ['VERIFIED REQ-7\nVERIFIED REQ-7','VERIFIED REQ-99','VERIFIED REQ-7\nSTOP Bad','VERIFIED REQ-7 extra']:
            w=warranty()
            await w.call('review_mail',proposal())
            w.env._exec.return_value=record
            await w.apply()
            self.assertTrue(w.blocked)
            self.assertFalse(w.verified or w.d.ledger.checked)
            w.d.write_json.assert_not_awaited()

    def test_stale_ticket_no_send_and_reply_before_close(self):
        for stale,close in [(True,True),(False,True),(False,False)]:
            events=[]
            def opened(k,msg):
                if stale:raise ValueError('closed')
                self.assertEqual(msg,'M-23')
                events.append('open '+k)
            scope=dict(mode='warranty',batch=[['REQ-7','M-23','body',close]],open_ticket=opened,
                reply=lambda k,b:events.append('reply '+k),close_ticket=lambda k,msg:events.append('close '+k))
            with redirect_stdout(io.StringIO()) as log:exec(m._SAVE,scope)
            self.assertEqual(events,[] if stale else ['open REQ-7','reply M-23']+(['close REQ-7'] if close else ['open REQ-7']))
            self.assertEqual(log.getvalue().startswith('VERIFIED REQ-7'),not stale)

    def test_outbox_timeout_rereads_and_rejects_wrong_recipient(self):
        inbox=N(url='/inbox',forms=[dict(method='POST',fields=[('to','text'),('subject','text'),
            ('reply_to','text'),('body','textarea')])])
        for addr,n in [('a@unit.example',1),('b@unit.example',1),('a@unit.example',2),('a@unit.example',0)]:
            web=N(submit=Mock(side_effect=TimeoutError),read=Mock(return_value='outbox'),
                  collect=lambda page:[(['T-4',addr,'M-23'],[])]*n if page=='outbox' else [])
            ctx={'w':web,'re':re,'messages':lambda:(inbox,{'M-23':dict(address='a@unit.example',subject='request')})}
            exec(m._COMMON[m._COMMON.index('def all_rows('):m._COMMON.index('def messages(')],ctx)
            exec(m._COMMON[m._COMMON.index('def sent('):m._COMMON.index('def tickets(')],ctx)
            if n==1 and addr=='a@unit.example':ctx['reply']('M-23','answer')
            else:self.assertRaises(ValueError,ctx['reply'],'M-23','answer')
            web.read.assert_called_once_with('/inbox')
            web.submit.assert_called_once()

class Orders(unittest.TestCase):
    def setUp(self):
        self.r=dict(mail='M-17',create=True,lines=[['A-11',2,13000]],total=26000,body='reply')
        self.ctx={'re':re}
        exec(sales._WRITE.split('def form(')[0],self.ctx)

    def test_compare_columns_rows_and_totals(self):
        labels=['Số lượng','Mã hàng','Đơn giá','Thành tiền']
        rows=[['2','A-11','13.000 đ','26.000']]
        check=self.ctx['complete']
        self.assertTrue(check(rows,self.r,labels))
        for bad in [[],rows+rows,rows+[['1','A-14','4','4']],[['13000','A-11','2','26000']],
                    [['2','A-11','13000','26001']],[['2','A-110','13000','26000']]]:
            self.assertFalse(check(bad,self.r,labels))
        self.assertFalse(check(rows,dict(self.r,total=1),labels))
        self.assertTrue(check([['A-11','Mẫu','13000','2']],self.r))

    def test_exact_customer(self):
        same=self.ctx['same_customer']
        self.assertTrue(same('DH-73 KH-4','DH-73','KH-4','Mai'))
        for text in ('DH-738 KH-4','DH-73 KH-40 Mai','DH-73 KH-4 KH-5','DH-73 MaiAnh'):
            self.assertFalse(same(text,'DH-73','KH-4','Mai'))

    def test_reject_repeated_order_mail_line_and_wrong_sum(self):
        for plan in [{'KH-1':self.r,'KH-2':self.r},{'KH-1':dict(self.r,total=1)},
                     {'KH-1':dict(self.r,lines=self.r['lines']*2,total=52000)}]:
            self.assertRaises(ValueError,sales.jobs,dict(requests=plan))
        work=sales.jobs(dict(requests={'KH-1':self.r}))
        self.assertEqual(list(work),['KH-1/order','KH-1/line/A-11','KH-1/reply'])
        self.assertRaises(ValueError,sales.receipts,'CHECKED KH-1/reply',work)
        self.assertRaises(ValueError,sales.receipts,'CHECKED KH-1/order\nCHECKED KH-1/order',work)

class SourceChecks(unittest.TestCase):
    def test_bid_group_expired_and_calendar(self):
        cat={'AA':'a.pdf','BB':'b.pdf'}
        p=N(catalog=cat,catalog_note='2028-02-28 + 2 ngày',notes={})
        self.assertIn('2028-03-01',packet.calendar_table(p))
        report=dict(hop_le=['AA'],het_han=['BB'])
        packet.check_catalog('',cat,['a.pdf'],report)
        self.assertRaises(ValueError,packet.check_catalog,'',cat,['b.pdf'],report)
        self.assertRaises(ValueError,packet.check_catalog,'',cat,['a.pdf'],dict(report,het_han=['AA']))

    def test_bid_duplicate_content_and_wrong_version(self):
        w=workflow('tender')
        w.data={'mail':{'M-1':['Thư mời thầu']},'docs':{'orig.pdf':'a','copy.pdf':'a','new.pdf':'b'}}
        plan=dict(original='M-1',valid={'AA':['new.pdf','a.pdf']},expired=['BB'],missing=['BB'],
                  duplicates=[['orig.pdf','copy.pdf']])
        self.assertRaises(ValueError,w.plan_tender,dict(plan,duplicates=[]))
        self.assertRaises(ValueError,w.plan_tender,dict(plan,duplicates=[['new.pdf','copy.pdf']]))
        self.assertRaises(ValueError,w.plan_tender,dict(plan,missing=['BB','BB']))
        w.plan_tender(plan)
        self.assertEqual(w.copies,{'a.pdf':('new.pdf','b')})
        g=Gate(w.d)
        g.begin([m.text('new.pdf'),pic('labelled')])
        self.assertEqual(g.evidence_for('review_mail')['docs'],w.data['docs'])
        self.assertIn(m.text('new.pdf'),g.source_images)

    def test_match_entry_dedup_reversal_and_cutoff(self):
        invoice=dict(MST='0123',KHHDon='AB',SHDon='01',TgTTTBSo='400',SLuong='4',DGia='100')
        line=dict(mst_ban='0123',ky_hieu='AB',so_hoa_don='01',trang_thai='DA_GHI_SO',
                  ngay_hach_toan='2026-02-10',so_tien='130',ma_dong='T-1',loai='CHI')
        paid=[line,dict(line),dict(line,ma_dong='T-2',loai='DAO',so_tien='30'),
              dict(line,ma_dong='T-3',ngay_hach_toan='2026-03-01')]
        def match(n,entries):
            return m.match_order(['0123','A',4,100,400],invoice,[[1,'A',5],[-1,'A',n]],entries,'2026-02-15',300)
        self.assertEqual(match(1,paid),dict(status='Đã duyệt',reason_code=None,con_lai=300,but_toan=['T-1','T-2']))
        self.assertEqual(match(2,paid)['reason_code'],'NHAP_THIEU')
        self.assertRaises(ValueError,match,1,paid+[dict(line,so_tien='200')])

    def test_wrong_po_or_missing_message(self):
        w=workflow('match')
        w.data=dict(vouchers={'PC-1':['PO-1',400]},mail={'M-1':[]},invoices={})
        for wrong in [dict(SoPO='PO-2',message='M-1'),dict(SoPO='PO-1',message='M-2')]:
            w.data['invoices']['PO-1']=wrong
            self.assertRaisesRegex(ValueError,'không khớp',w.plan_match,{'PO-1':['0123','A',4,100,400]})

    def test_profile_requires_exactly_one_reply_and_correct_close(self):
        reject=dict(ket_qua='TU_CHOI',reason_code='SAI_MST',dia_chi_moi=None)
        ok=dict(ket_qua='CHAP_NHAN',reason_code=None,dia_chi_moi='Số 3')
        report=dict(khach_hang={'KH-3':reject,'KH-4':ok})
        observed={'KH-3':dict(reject,mail='M-7',sent=1,closed=False),'KH-4':dict(ok,mail='M-8',sent=1,closed=True)}
        check=lambda obs:queue_ui.mail_readback('profiles',report,obs)
        self.assertTrue(check(observed))
        self.assertFalse(check({'KH-4':observed['KH-4']}))
        for bad in [dict(mail='M-8'),dict(closed=True),dict(sent=True),dict(sent=0),dict(sent=2)]:
            self.assertFalse(check({**observed,'KH-3':dict(observed['KH-3'],**bad)}))
        self.assertFalse(check({**observed,'KH-4':dict(observed['KH-4'],closed=False)}))

class Screen(unittest.IsolatedAsyncioTestCase):
    async def simulate(self,mode):
        report=dict(de_xuat='NCC-3',tong_gia_tri=100,bi_loai={'NCC-4':'HET_HAN'})
        observed=dict(report,mail='M-7',sent=1)
        if mode=='wrong_value':observed['tong_gia_tri']=101
        if mode=='duplicate':observed['sent']=2
        task='http://gui.local:8000 /app/.gui_token mua sắm báo giá hộp thư ghi /app/output/result.json'
        d=Delivery(Container(N(),task),24)
        w=d.workflow=d.screen_queue
        w.kind='supplier'
        w.active=True
        w.execute=AsyncMock(return_value=[pic('fresh')])
        g=Gate(d)
        g.begin([pic('before')])
        d.proof.record([dict(type='click')],[pic('after')])
        d.write_json=AsyncMock(return_value='Đã lưu JSON')
        d.probe=AsyncMock(return_value='valid_structure')
        g.read_report=AsyncMock(return_value=json.dumps(report if mode!='disk' else dict(report,tong_gia_tri=99)))
        p=Planner(d)
        await g.dispatch(p,'write_json',{'json_text':json.dumps(report)},5,120)
        self.assertEqual(g.pending[0],'save')
        if mode=='stale':d.proof.record([dict(type='click')],[pic('changed')])
        await g.resolve(p,dict(evidence='Đã kiểm tra thư đi và người nhận.',verdict='match',decision_json=json.dumps(observed)))
        return d

    async def test_gui_success_requires_readback(self):
        d=await self.simulate('ok')
        self.assertTrue(d.env.finished and d.env.ui_verified and d.ledger.expected)
        d.write_json.assert_awaited_once()

    async def test_stale_duplicate_or_mismatch_never_certifies(self):
        for mode in ['wrong_value','stale','duplicate','disk']:
            d=await self.simulate(mode)
            self.assertFalse(d.env.finished or d.ledger.expected)
            if mode!='disk':d.write_json.assert_not_awaited()
