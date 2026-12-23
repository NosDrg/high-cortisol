"""Fixed samples for desktop evidence retention and exported operations."""
from unittest import IsolatedAsyncioTestCase
from types import SimpleNamespace as NS
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate
from braindead import queue_ui
from tools.workflow_check import lifecycle_flags,stock_checks

def pic(x):
    return {'type':'image_url','image_url':{'url':x}}

def setup():
    task='Màn hình GUI http://gui.local:8000 /app/.gui_token **tất cả phiếu chi của Phòng Bán hàng** /app/output/answer.json tong_tien_duyet'
    d=Delivery(Container(NS(),task),24)
    d.gui=True
    p=Planner(d)
    g=Gate(d)
    return d,p,g

class DesktopChecks(IsolatedAsyncioTestCase):
    def test_policy_follows_after_long_ui_session(self):
        d,p,g=setup()
        g.observe("gui",[{'type':'text','text':'Điều 4. Mức chi theo quy định'},pic('source')])
        g.observe("gui",[{'type':'text','text':'Phiếu chi PC-37'},pic('record')])
        for i in range(8):g.observe('gui',[pic(str(i))])
        g.enqueue('action','work_queue',{'note':'PC-37'},'check')
        source=g.isolated("local")["messages"][1]['content']
        self.assertIn(pic('source'),source)
        self.assertIn(pic('record'),source)
        self.assertIn(pic('7'),source)
        self.assertNotIn(pic('0'),source)

    async def test_prevent_partial_report_and_empty_report(self):
        d,p,g=setup()
        d.ledger.scope={'PC-37','PC-38'}
        for payload in ('{"da_duyet":[],"tu_choi":{}}','{"da_duyet":["PC-37"],"tu_choi":{}}'):
            err=await g.dispatch(p,'write_json',{'json_text':payload},12,122)
            self.assertIn('PC-38',err)
        self.assertFalse(d.env.finished)

    async def test_cash_registration_is_available_with_local_plan(self):
        task="Sổ quỹ DISPLAY=:99 phiếu chi tiền mặt 01/09/2025 tới 07/09/2025 /app/output/answer.json"
        d=Delivery(Container(NS(),task),24)
        d.workflow=queue_ui.Workflow(d)
        d.workflow.kind='cash'
        d.workflow.active=True
        d.env.tools.append(d.workflow.inventory)
        p=Planner(d)
        p.start([])
        tools,hint=await d.prepare_turn(0,300)
        tools,_=p.offer(tools,hint,0,300)
        self.assertEqual([t["function"]["name"] for t in tools],["record_queue"])
        await d.workflow.call("record_queue",dict(rows_json='[["PC-1","03/09/2025",123]]'))
        self.assertEqual(d.ledger.cash,{"PC-1":123})
        tools,hint=await d.prepare_turn(1,299)
        tools,_=p.offer(tools,hint,1,299)
        self.assertNotIn("work_plan",{t["function"]["name"] for t in tools})

    async def test_cash_photos_survive_recent_activity(self):
        from unittest.mock import AsyncMock
        from braindead.safety import risk
        d,p,g=setup()
        w=d.workflow=queue_ui.Workflow(d)
        w.kind='cash'
        w.remote=False
        w.active=True
        d.ledger.cash={'PC-30':500,'PC-31':200}
        w.execute=AsyncMock(return_value=[pic('detail-a'),pic('detail-b')])
        args={'steps_json':'[[100,91],["view"],[100,109],["view"]]','note':'Đọc PC-30 và PC-31'}
        self.assertFalse(risk('work_queue',args,d))
        await w.call('work_queue',args)
        self.assertEqual(w.cash_photos['PC-31'],pic('detail-b'))
        for i in range(8):g.observe('work_queue',[pic(str(i))])
        write={'steps_json':'[[100,109],[910,121],["view"]]','note':'PC-31'}
        self.assertTrue(risk('work_queue',write,d))
        await g.dispatch(p,'work_queue',write,9,155)
        self.assertIsNotNone(g.pending)
        proof=g.isolated('x')["messages"][1]['content']
        self.assertIn(pic('detail-b'),proof)
        self.assertNotIn(pic('detail-a'),proof)
        self.assertEqual(w.execute.await_count,1)

    def test_list_inspection_requires_ordered_rows(self):
        for steps in ([[101,88],[101,108]],[[106,105],["view"],[106,95]],
                      [[1010,89],["view"]],[["key","Enter"]],[[0,1]]):
            self.assertFalse(queue_ui.row_read(steps,False))
        self.assertTrue(queue_ui.row_read([[101,64],["view"],[101,84]],False))
        self.assertFalse(queue_ui.row_read([[101,95]],True))

    async def test_payment_fallback_is_guided(self):
        from unittest.mock import AsyncMock
        d,p,g=setup()
        d.desk.kind='payments'
        d.ledger.scope={'PC-81','PC-82'}
        d.desk.initial=[pic('start')]
        d.desk.policy_view=[pic('policy')]
        d.desk.last_view=[pic('item')]
        d.desk.start=AsyncMock(return_value=[])
        d.env.screen_rows=[(130,188,'Phiếu chi PC-81'),(660,289,'Số tiền')]
        d.screen_queue.execute=AsyncMock(return_value=[pic('bottom')])
        opened=await d.start('')
        self.assertEqual(d.workflow.kind,'payments')
        for image in ['start','policy','item','bottom']:self.assertIn(pic(image),opened)
        self.assertIn('PC-81',d.workflow.voucher_photos)
        p.start(opened)
        offered,hint=await d.prepare_turn(0,200)
        tools,hint=p.offer(offered,hint,0,200)
        self.assertEqual({t['function']['name'] for t in tools},{'work_queue'})

    async def test_partial_gui_answer_cannot_bypass_write_json(self):
        from unittest.mock import AsyncMock
        for label in ('cash','scope'):
            d,p,g=setup()
            if label=='cash':d.ledger.cash={'PC-80':15}
            else:d.ledger.scope={'PC-80','PC-81'}
            d.use_general()
            p.call=AsyncMock()
            for fn in ('python','shell'):
                offered=[dict(function=dict(name=fn))]
                tools,_=p.offer(offered,'',22,55)
                self.assertNotIn(fn,[t['function']['name'] for t in tools])
                refusal=await g.dispatch(p,fn,{},2,55)
                self.assertIn("write_json",refusal)
            self.assertEqual(g.stats['report_bypass_blocked'],2)
            self.assertFalse(d.env.finished)
            p.call.assert_not_awaited()

    async def test_save_is_checked_against_independent_breakdown_and_file(self):
        import json
        from unittest.mock import AsyncMock
        for kind in ('payments','cash'):
            d,p,g=setup()
            w=d.workflow=d.screen_queue
            w.kind=kind
            w.active=True
            w.execute=AsyncMock(return_value=[pic('fresh')])
            d.desk.initial=[pic('before')]
            d.desk.policy_view=[pic('policy')]
            g.source_images=[pic('before')]
            if kind=='payments':
                d.ledger.scope={'PC-1','PC-2'}
                report={'da_duyet':['PC-1'],'tu_choi':{'PC-2':'VOID'},'tong_tien_duyet':180}
                decision={'PC-1':180,'PC-2':'VOID'}
            else:
                d.ledger.cash={'PC-1':180,'PC-2':190}
                report={'tong_da_duyet':180,'so_phieu_tu_choi':1}
                decision={'PC-1':180,'PC-2':0}
            d.proof.record([dict(type='click')],[pic('after')])
            d.write_json=AsyncMock(return_value='Đã lưu JSON')
            d.probe=AsyncMock(return_value='valid_structure')
            g.read_report=AsyncMock(return_value=json.dumps(report))
            await g.dispatch(p,'write_json',{'json_text':json.dumps(report)},5,120)
            self.assertEqual(g.pending[0],'save')
            source=g.isolated('model')['messages'][1]['content']
            for frame in ['before','after','fresh']:self.assertIn(pic(frame),source)
            d.write_json.assert_not_awaited()
            await g.resolve(p,dict(evidence='Đã đọc trạng thái của cả hai phiếu.',verdict='match',decision_json=json.dumps(decision)))
            self.assertEqual(d.ledger.stats['screen_confirmed'],2)
            d.write_json.assert_awaited_once()
            self.assertTrue(d.env.finished)
            self.assertTrue(d.env.ui_verified)

    async def test_incomplete_independent_payment_map_never_writes(self):
        from unittest.mock import AsyncMock
        d,p,g=setup()
        w=d.workflow=d.screen_queue
        w.kind='payments'
        w.active=True
        w.execute=AsyncMock(return_value=[pic('fresh')])
        d.ledger.scope={'PC-1','PC-2'}
        d.proof.record([dict(type='click')],[pic('after')])
        d.write_json=AsyncMock(return_value='Đã lưu JSON')
        await g.dispatch(p,'write_json',{'json_text':'{"da_duyet":["PC-1"],"tu_choi":{"PC-2":"VOID"},"tong_tien_duyet":180}'},6,130)
        await g.resolve(p,dict(evidence='Đã xác nhận một phiếu trên màn hình.',verdict='match',decision_json='{"PC-1":180}'))
        self.assertFalse(d.env.finished)
        self.assertEqual(d.ledger.gui_done,set())
        d.write_json.assert_not_awaited()

    async def test_validate_before_independent_review(self):
        d,p,g=setup()
        d.workflow=d.screen_queue
        d.workflow.kind='payments'
        d.workflow.remote=True
        result=await g.dispatch(p,'work_queue',dict(steps_json='[[355,60],["key","ctrl+l"]]',note="Bấm lưu"),10,185)
        self.assertIn('không hợp lệ',result)
        self.assertIsNone(g.pending)
        self.assertEqual(g.stats['requested'],0)
        self.assertRaises(ValueError,queue_ui.validate,[['key','space']],True)
        self.assertEqual(queue_ui.validate([['key','space']],False)[0]['keys'],['space'])

    def test_cash_export_has_real_updates(self):
        row={'so_phieu':'PC-34','so_tien':250,'trang_thai':'duyet'}
        event={'op':'update','table':'phieu_chi','row':row,'old':dict(row,trang_thai='cho_xu_ly')}
        report={'tong_da_duyet':250,'so_phieu_tu_choi':0}
        self.assertEqual(lifecycle_flags({'visible':1,'screen_confirmed':1},[event],report,'finished'),[])
        flags=lifecycle_flags({'visible':2,'screen_confirmed':2},[event],dict(report,tong_da_duyet=0),'finished')
        self.assertIn('cash_scope_differs',flags)
        self.assertIn('cash_total_differs',flags)
        self.assertIn('unexpected_cash_change',lifecycle_flags({},[event,event],report,'finished'))
        self.assertIn('cash_denials_differ',lifecycle_flags({},[event],dict(report,so_phieu_tu_choi=1),'finished'))

    def test_payment_amounts_and_reasons(self):
        d,p,g=setup()
        d.ledger.scope={'PC-84','PC-85'}
        check=d.ledger.payment_summary
        report=dict(da_duyet=['PC-84'],tu_choi={'PC-85':'INVALID'},tong_tien_duyet=160)
        self.assertFalse(check({'PC-84':160},report))
        self.assertFalse(check({'PC-84':160,'PC-85':'OTHER'},report))
        self.assertFalse(check({'PC-84':150,'PC-85':'INVALID'},report))
        self.assertTrue(check({'PC-84':160,'PC-85':'INVALID'},report))

    def test_cash_impossible_summary(self):
        d,p,g=setup()
        d.ledger.cash={'A':120,'B':230}
        self.assertFalse(d.ledger.possible_totals({"tong_da_duyet":0,"so_phieu_tu_choi":0}))
        self.assertFalse(d.ledger.possible_totals({"tong_da_duyet":120,"so_phieu_tu_choi":2}))
        self.assertTrue(d.ledger.possible_totals({"tong_da_duyet":230,"so_phieu_tu_choi":1}))

    async def test_no_web_receipt_requires_scope_evidence(self):
        d=Delivery(Container(NS(),'Cập nhật phiếu trên web /app/output/answer.json'),24)
        d.env.web_helper=True
        p=Planner(d)
        g=Gate(d)
        err=await g.dispatch(p,'finish',{},9,245)
        self.assertIn("Cần mở lại",err)
        self.assertFalse(d.env.finished)

    def test_receipts_compare_against_three_exports(self):
        def insert(name,**data):return dict(table=name,row=data,op='insert')
        def change(name,old,**data):return dict(table=name,row=data,op='update',old=old)
        ev=[insert('stock_slips',id='S',warehouse_id='K',po_id='P'),
            insert('stock_slip_items',slip_id='S',sku='X',qty=4),
            change('stock',dict(qty=1),warehouse_id='K',sku='X',qty=5),
            change('purchase_order_items',dict(qty_received=0),sku='X',po_id='P',qty_received=4,price=13)]
        self.assertEqual(stock_checks(ev,dict(tong_gia_tri_nhap=52)),[])
        ev[2]['row']['qty']=6
        self.assertEqual(stock_checks(ev,dict(tong_gia_tri_nhap=51)),['inventory_delta','receipt_total'])

    def test_order_requires_lines(self):
        report={'gia_lech':[],'khong_nhan':[]}
        events=[dict(table='orders',op='insert',row=dict(id='A'))]
        self.assertIn('order_without_confirmed_lines',lifecycle_flags({},events,report,'finished'))
        self.assertIn('check_if_order_required',lifecycle_flags({},[],report,'finished'))
        self.assertIn('scope_count',lifecycle_flags({'required':3,'confirmed':1},[],{},'finished'))
