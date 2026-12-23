"""Regression tests for the lifecycle, using anonymous synthetic records only."""
import json,unittest,tempfile
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.safety import Gate
from braindead.generalist import Planner
from braindead.engine import runtime_messages,Engine
from braindead.lifecycle import Ledger,difference
from braindead import packet,sales,mailroom

def setup(task='Đọc /app/docs/ và ghi /app/output/answer.json'):
    d=Delivery(Container(N(),task),24)
    return d,Planner(d),Gate(d)

def order():
    return dict(requests={'KH-8':dict(create=True,lines=[['SKU-9',3,210]],mail='M-7',body='Tổng cộng')},
                answer={'gia_lech':[],'khong_nhan':[]})

def wf(d):
    w=mailroom.Workflow(d)
    w.kind='orders'
    w.active=True
    w.sales=order()
    w.config='spa=False\n'
    d.workflow=w
    d.ledger.plan(sales.jobs(w.sales))
    d.write_json=AsyncMock(return_value='Đã lưu JSON')
    return w

class Lifecycle(unittest.IsolatedAsyncioTestCase):
    def test_scope(self):
        b=Ledger('Duyệt **tất cả phiếu chi của Phòng Công nghệ**. tong_tien_duyet')
        b.screen([(64,245,'PC-42'),(130,246,'Phòng Công nghệ'),(540,245,'CĐ'),
                  (63,276,'PC-43'),(130,277,'Phòng Nhân sự'),(540,277,'Chờ duyệt')])
        self.assertEqual(b.scope,{'PC-42'})
        self.assertIn('PC-42',b.compare(dict(da_duyet=[],tu_choi={})))
        self.assertTrue(b.compare(dict(da_duyet=['PC-42'],tu_choi={'PC-42':'NA'})))
        self.assertFalse(b.compare(dict(da_duyet=['PC-42'],tu_choi={})))

    def test_no_shortening_or_duplicate(self):
        b=Ledger('')
        b.plan({'A':1,'B':2})
        b.confirm(['A'])
        self.assertRaises(ValueError,b.plan,{'A':1})
        self.assertRaises(ValueError,b.confirm,['B','B'])
        self.assertRaises(ValueError,b.expect,{})
        b.confirm(['B'])
        b.expect({'total':0})
        self.assertTrue(b.compare({'total':False}))
        self.assertFalse(b.compare({'total':0}))

    async def test_ledger_cannot_be_cleared_by_general(self):
        d,p,g=setup()
        d.ledger.plan({'order':1,'line':2})
        d.use_general()
        d.ledger.confirm(['order'])
        self.assertIn('line',await g.dispatch(p,'finish',{},8,160))
        self.assertIn('line',await g.dispatch(p,'write_json',{'json_text':'{}'},8,160))
        self.assertFalse(d.env.finished)

    async def test_report_after_verified_actions_only(self):
        d,p,g=setup()
        w=wf(d)
        w.env._exec=AsyncMock(return_value='CHECKED KH-8/order\nSTOP Timeout')
        msg=await sales.apply(w,'')
        self.assertIn('line/SKU-9',msg)
        self.assertEqual(d.ledger.refresh(),['KH-8/line/SKU-9','KH-8/reply'])
        await sales.apply(w,'')
        self.assertEqual(w.env._exec.await_count,1)
        d.write_json.assert_not_awaited()
        self.assertTrue(await g.completion_problem())

    async def test_order_full(self):
        d,p,g=setup()
        w=wf(d)
        w.env._exec=AsyncMock(return_value=''.join('CHECKED '+k+'\n' for k in d.ledger.items)+'ALL_CHECKED')
        await sales.apply(w,'')
        self.assertEqual(len(d.ledger.checked),3)
        self.assertTrue(w.done)
        d.write_json.assert_awaited_once()
        g.read_report=AsyncMock(return_value='{"gia_lech":["A"],"khong_nhan":[]}')
        self.assertIn('gia_lech',await g.completion_problem())
        g.read_report.return_value=json.dumps(w.sales['answer'])
        self.assertEqual('',await g.completion_problem())

    async def test_lost_reply_blocks_replay(self):
        d,p,g=setup()
        w=wf(d)
        w.env._exec=AsyncMock(side_effect=TimeoutError())
        await sales.apply(w,'')
        self.assertTrue(d.ledger.interrupted)
        self.assertIn('Không gửi',await g.dispatch(p,'review_mail',{'data':'{"confirm":true}'},9,120))
        w.env._exec.assert_awaited_once()
        d.write_json.assert_not_awaited()

    async def test_source_and_retry(self):
        d,p,g=setup()
        d.workflow=N(active=True,plan=[{'item':'A'}],before={'raw_order':780},source_rows=[['S',8]])
        for _ in range(2):
            await g.dispatch(p,'confirm_stock',{'confirm':True},10,152)
            review=str(g.isolated('test'))
            self.assertIn('raw_order',review)
            self.assertIn('780',review)
            await g.resolve(p,dict(verdict='unknown',evidence='Chưa đủ dữ kiện về trạng thái'))
        await g.dispatch(p,'confirm_stock',{'confirm':True},10,152)
        self.assertTrue(g.stuck)
        self.assertIsNone(g.pending)
        self.assertEqual(g.stats['requested'],2)

    async def test_price_before(self):
        d,p,g=setup()
        d.price.items=[{'mã hàng':'A','giá bán':1234},{'mã hàng':'B','giá bán':5678}]
        d.price.proposed={'A':[111,220,None]}
        await g.dispatch(p,'apply_notice',{'confirm':True},12,222)
        self.assertIn('1234',str(g.isolated('test')))
        self.assertNotIn('5678',str(g.isolated('test')))

    def test_conflict_locations_only(self):
        self.assertEqual(difference({'T-1':{'money':100,'why':None}},
                                    {'T-1':{'money':120,'why':None}}),['T-1.money'])

    def test_unchanged_prompt(self):
        h=[{'role':'assistant','content':'abc'}]
        a=runtime_messages('fixed','installed','task',h,'45s','x')
        b=runtime_messages('fixed','installed','task',h,'30s','y')
        self.assertEqual(a[:-1],b[:-1])
        self.assertNotEqual(a[-1],b[-1])
        self.assertEqual(a[-1]['role'],'user')
        self.assertEqual(len(h),1)

    async def test_unknown_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng=Engine(client=N(),models=['vnptai-hackathon-2026/v-pro'],environment=N(),instruction='abc',
                       logs=Path(tmp),context=N())
            r=N(choices=[N(message=N(content='',tool_calls=[]),finish_reason='stop')],id='id',usage=N(prompt_tokens=13))
            await eng.add(r,'v-pro')
            metrics=eng.trace['extra']['cache']
            self.assertIsNone(metrics['cached_tokens'])
            r.usage.prompt_tokens_details={'cached_tokens':0}
            await eng.add(r,'v-pro')
            self.assertEqual(metrics['cached_tokens'],0)
            r.usage.prompt_tokens_details=N(cached_tokens=7)
            await eng.add(r,'v-pro')
            self.assertEqual((metrics['known'],metrics['unknown'],metrics['cached_tokens']),(2,1,7))

    async def test_reopen_only_before_send(self):
        d,p,g=setup()
        d.use_general()
        await d.start('bdbrowser')
        d.packet.assembled=True
        d.packet.catalog={'X':'x.pdf'}
        d.packet.own_plan=('r','f',[('a','x.pdf')],'{}')
        d.env.tools.append(packet.ASSEMBLE)
        g.enqueue('action','browser_step',{'mode':'commit'},'verify')
        await g.resolve(p,dict(verdict='conflict',evidence='Ngày hết hiệu lực không đạt'))
        offers,_=p.offer(d.env.tools,'',10,100)
        self.assertTrue(d.packet.needs_repair)
        self.assertEqual({t['function']['name'] for t in offers},{'assemble_files'})
        d.packet.locked=True
        self.assertIn('không sửa',await packet.assemble(d,{}))

    def test_rebuild_refuses_unowned_or_changed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            src=base/'original'
            out=base/'output'
            dst=out/'documents'
            src.mkdir()
            dst.mkdir(parents=True)
            (src/'a').write_bytes(b'a')
            (src/'b').write_bytes(b'b')
            (dst/'a.pdf').write_bytes(b'a')
            (dst/'b.pdf').write_bytes(b'b')
            report=out/'answer.json'
            report.write_text('{"total":2}')
            ctx=dict(root=str(src),folder=str(dst),old_plan=[('a','a.pdf'),('b','b.pdf')],plan=[('b','b.pdf')],
                     json_path=str(report),old_json='{"total":2}',new_json='{"total":1}',print=lambda *a:None)
            code=packet._REBUILD.replace('Path("/app/output")','Path('+repr(str(out))+')')
            (dst/'other').write_bytes(b'extra')
            with self.assertRaises(AssertionError):exec(code,dict(ctx))
            self.assertTrue((dst/'other').exists())
            (dst/'other').unlink()
            (dst/'b.pdf').write_bytes(b'changed')
            with self.assertRaises(AssertionError):exec(code,dict(ctx))
            (dst/'b.pdf').write_bytes(b'b')
            exec(code,dict(ctx))
            self.assertEqual([p.name for p in dst.iterdir()],['b.pdf'])
            self.assertEqual(json.loads(report.read_bytes()),{'total':1})
            self.assertEqual((src/'a').read_bytes(),b'a')

    def test_order_adapter_syntax(self):
        compile('spa=False\nrequests={}\n'+mailroom._COMMON+sales._WRITE,'order','exec')
        self.assertRaises(ValueError,sales.receipts,'CHECKED A\nCHECKED A',{'A':True})

    def test_week_filter_includes_both_boundaries(self):
        b=Ledger("từ 01/09/2026 đến 07/09/2026")
        b.register_cash([['PC01-01','31/08/2026',1],['PC02-02','01/09/2026',200],['PC03-03','07/09/2026',50]])
        self.assertEqual(b.cash,{'PC02-02':200,'PC03-03':50})
        report={'tong_da_duyet':50,'so_phieu_tu_choi':1}
        self.assertFalse(b.cash_summary({'PC03-03':50},report))
        self.assertFalse(b.cash_summary({'PC02-02':0,'PC03-03':49},report))
        self.assertFalse(b.cash_summary({'PC02-02':0,'PC03-03':50},dict(report,tong_da_duyet=51)))
        self.assertTrue(b.cash_summary({'PC02-02':0,'PC03-03':50},report))

    def test_wrong_week_and_duplicate_refused(self):
        b=Ledger("từ 01/09/2026 đến 07/09/2026")
        for data in ([['PC-9','08/09/2026',5]],[['PC-9','04/09/2026',5]]*2):
            self.assertRaises(ValueError,b.register_cash,data)

    def test_form_driven_receiving(self):
        from braindead.stock import _STATIC
        scope={}
        source=_STATIC.split('verified=[]')[0].replace('import bdweb as w','')
        source=source.replace('sys.path.insert(0,"/tmp")','')
        exec(source,scope)
        for ref,wh,key in [('delivery_ref','warehouse_id','qty_SKU'),('so_phieu_giao','kho_nhap','nhap_SKU'),
                           ('MOI[SO_PG]','MOI[KHO]','NHAP[SKU]')]:
            page=N(forms=[dict(method='POST',fields=[(ref,'input'),(wh,'select'),(key,'input')])],
                   html=f'<select name="{wh}"><option value="838">KHO-XYZ - A</option><option value="39">KHO-X - B</option></select>')
            before=dict(warehouse="KHO-X",lines={"SKU":{}})
            edit=dict(no="ARR-12",qty={"SKU":9})
            self.assertEqual(scope['receipt_fields'](page,edit,before),{wh:'39',ref:'ARR-12',key:'9'})
            self.assertRaises(ValueError,scope['receipt_fields'],page,dict(edit,qty={'bad':9}),before)
            page.html=page.html.replace('KHO-X -','KHO-Y -')
            self.assertRaises(ValueError,scope['receipt_fields'],page,edit,before)

    async def test_invalid_sales_revision_invalidates_previous(self):
        d,p,g=setup()
        w=wf(d)
        w.today='today'
        w.data={'notes':[]}
        await w.call('review_mail',{'data':'{"stop":[],"requests":{}}'})
        self.assertIsNone(w.sales)
        self.assertIn("Cần phương án",await w.call('review_mail',{'data':'{"confirm":true}'}))

