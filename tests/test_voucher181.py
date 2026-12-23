"""Regression checks use synthetic OCR coordinates, policies and application exports only."""
import json,unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.safety import Gate
from braindead.generalist import Planner
from braindead.lifecycle import Ledger
from braindead.vouchers import Workflow
from braindead.voucher_rules import (amount,cash_rows,selected,check_preview,limits,cash_plan,payment_rows,choice,
                                    page_links,short_status,observed_payments,check_classic,classic_edges,edit_steps,make_report)
from tools.workflow_check import voucher_flags

POLICY="""Hạn mức một phiếu chi tiền mặt: 25.000 đ, phiếu đúng bằng hạn mức vẫn hợp lệ.
Phiếu có số tiền trên 8.000 đ phải kèm chứng từ. Số dư quỹ tuần này là 26.000 đ.
Duyệt theo thứ tự nộp. Áp dụng theo thứ tự ưu tiên DA_HUY, THIEU_CHUNG_TU, VUOT_HAN_MUC, VUOT_SO_DU."""
SOURCE='Sổ quỹ từ 01/03/2026 đến 07/03/2026'
TASK='Duyệt **tất cả phiếu chi của Phòng Mẫu** trên gui.local:8000 và ghi /app/output/answer.json tong_tien_duyet'
APPROVED={'PC-12':'APPROVE','PC-15':'THIEU_KY'}
CASH=[(160,48,'Số phiếu'),(160,67,'PC123-1'),(266,67,'28/02/2026'),(373,67,'20.000 đ'),(480,67,'Chờ xử lý'),
      (160,87,'PC123-2'),(266,87,'07/03/2026'),(375,87,'25.000 đ'),(477,87,'Chờ xử lý')]
PAY=[(59,250,'Số CT'),(1032,250,'Mã LD'),(56,281,'PC-12'),(161,281,'Phòng Mẫu'),(550,280,'15.000 đ'),(981,281,'CD'),
     (56,313,'PC-13'),(161,313,'Phòng Phụ'),(550,314,'16.000 đ'),(981,314,'CD'),
     (56,345,'PC-15'),(161,345,'Phòng Mẫu'),(550,344,'35,000'),(981,344,'CD'),
     (56,377,'PC-18'),(161,378,'Phòng Mẫu'),(550,376,'24.000 đ'),(981,376,'DD')]


class Screens(unittest.TestCase):
    def test_focused_and_plain_menu_text(self):
        from braindead.voucher_rules import glyph_mask,recognize_choice
        ink=bytes((0,0,0))
        white=bytes((255,255,255))
        blue=bytes((74,105,132))
        a=glyph_mask((ink*10+white*10)*10,20,10,selected=False)
        b=glyph_mask((ink*20)*5+(white*20)*5,20,10,selected=False)
        selected=glyph_mask((white*10+blue*10)*10,20,10,selected=True)
        self.assertEqual(recognize_choice({'A':a,'B':b},selected),'A')
        self.assertIsNone(recognize_choice({'A':a,'B':a},selected))
        self.assertIsNone(recognize_choice({'A':a,'B':b},set()))
        self.assertRaises(ValueError,glyph_mask,b'bad',20,10,selected=True)

    def test_pending_department_only(self):
        self.assertEqual(payment_rows(PAY,'Phòng Mẫu'),{'PC-12':15000,'PC-15':35000})
        self.assertRaises(ValueError,payment_rows,PAY+[(58,405,'PC-15')],'Phòng Mẫu')

    def test_pagination_without_ghost_digit(self):
        self.assertEqual(page_links([(42,600,'Trang'),(83,599,'1'),(118,601,'2'),(118,606,'5')]),
                         {1:(83,599),2:(118,601)})
        self.assertEqual(page_links([(54,600,'1'),(99,607,'2')]),{})
        self.assertEqual(short_status('DD v'),'dd')
        self.assertEqual(short_status('tc'),'tc')
        self.assertFalse(short_status('cD abc'))

    def test_preserve_status_and_department(self):
        self.assertEqual(observed_payments(PAY,'Phòng Mẫu'),
                         {'PC-12':'cd','PC-13':'','PC-15':'cd','PC-18':'dd'})

    def test_merged_amount(self):
        self.assertEqual(amount('15.250.000 đ|Cước tháng (03/2025)'),15250000)
        self.assertRaises(ValueError,amount,'15.000 40.000')

    def test_controls_follow_header(self):
        self.assertEqual(edit_steps(PAY,'PC-12','APPROVE')[0],[981,281])
        self.assertEqual(edit_steps(PAY,'PC-15','THIEU_KY')[-1],['type','THIEU_KY'])
        self.assertRaises(ValueError,edit_steps,PAY,'PC-18','APPROVE')

    def test_classic_wrong_target(self):
        form=[(127,153,'Phiếu chi PC-17'),(65,205,'Duyệt phiếu'),(35,334,'Mã lý do|'),
              (301,335,'{ Từ chối phiếu |'),(112,441,'Trạng thái hiện tại: Chờ duyệt')]
        check_classic(form,'PC-17')
        self.assertRaises(ValueError,check_classic,form,'PC-88')
        self.assertRaises(ValueError,check_classic,form,'PC-1')

    def test_edges_not_heading(self):
        edges=[(55,238,82),(55,258,82),(166,326,182),(312,326,90),(166,346,182),(312,346,90)]
        self.assertEqual(classic_edges(edges),((55,248),(166,336),(312,336)))
        self.assertRaises(ValueError,classic_edges,edges[:-1])
        self.assertRaises(ValueError,classic_edges,edges+[(55,258,82)])

    def test_cash_selection(self):
        table,coords=cash_rows(CASH)
        ledger=Ledger(SOURCE)
        ledger.register_cash(table)
        self.assertEqual(ledger.cash,{'PC123-2':25000})
        self.assertEqual(coords['PC123-2'],(160,87))
        self.assertRaises(ValueError,cash_rows,CASH[:1]+CASH[6:])
        self.assertRaises(ValueError,cash_rows,CASH[:-1])
        self.assertRaises(ValueError,selected,CASH+[(780,178,'PC123-1')],'PC123-2')
        selected(CASH+[(780,178,'PC123-2')],'PC123-2')

    def test_highlight_and_preview(self):
        current=list(range(77,97))
        known={}
        check_preview([], 'PC123-2',86,current,'a'*64,known,True)
        check_preview([], 'PC123-2',86,current,'a'*64,known,False)
        for y,active,digest in [(106,current,'a'*64),(86,[],'a'*64),(86,current,'c'*64),(86,current+[110],'a'*64)]:
            self.assertRaises(ValueError,check_preview,[],'PC123-2',y,active,digest,known,False)
        self.assertRaises(ValueError,check_preview,[(704,163,'PC123-3')],'PC123-2',86,current,'a'*64,known,False)
        self.assertRaises(ValueError,check_preview,[],'PC123-3',86,current,'a'*64,known,True)

    def test_popup_not_combo(self):
        menu=[(1048,146,'|VUOT_HAN_MUC'),(1054,166,'VUOT_HAN_MUC'),(1053,188,'DA_HUY')]
        self.assertEqual(choice(menu,'VUOT_HAN_MUC',(1150,147)),(1054,166))
        self.assertRaises(ValueError,choice,menu,'OTHER',(1150,147))
        self.assertRaises(ValueError,choice,menu+[(1090,211,'DA_HUY')],'DA_HUY',(1150,147))

    def test_order_cash_and_boundaries(self):
        scope={'A':25000,'B':13500,'C':1000,'D':60000,'E':45000}
        details={'B':[3,13500,True,False],'A':[2,25000,True,False],'C':[6,1000,False,False],
                 'D':[4,60000,False,True],'E':[1,45000,False,False]}
        got=cash_plan(POLICY,scope,details)
        self.assertEqual(got,{'A':'APPROVE','B':'VUOT_SO_DU','C':'APPROVE','D':'DA_HUY','E':'THIEU_CHUNG_TU'})
        self.assertEqual(list(got),list('EABDC'))
        self.assertEqual(make_report(scope,got,'cash'),dict(tong_da_duyet=26000,so_phieu_tu_choi=3))
        self.assertEqual(cash_plan(POLICY,{'Z':8000},{'Z':[1,8000,False,False]})['Z'],'APPROVE')

    def test_no_unverified_policy(self):
        self.assertRaises(ValueError,limits,POLICY.replace('DA_HUY','OTHER'))
        self.assertRaises(ValueError,limits,POLICY+POLICY)
        self.assertRaises(ValueError,limits,POLICY.replace('theo thứ tự nộp','theo số tiền'))

    def test_no_dropped_or_inconsistent_cash(self):
        for b in ([1,100,True,False],[2,110,True,False],[2,100,1,False],[False,100,True,False]):
            self.assertRaises(ValueError,cash_plan,POLICY,{'A':100,'B':100},{'A':[1,100,True,False],'B':b})
        self.assertRaises(ValueError,cash_plan,POLICY,{'A':100,'B':100},{'A':[1,100,True,False]})
        self.assertRaises(ValueError,make_report,{'A':1},{},'payments')


class Review(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.d=Delivery(Container(NS(),TASK),24)
        self.g=Gate(self.d)
        self.p=Planner(self.d)
        self.w=self.d.workflow=Workflow(self.d)
        self.w.active=True
        self.w.scope=payment_rows(PAY,'Phòng Mẫu')
        self.w.inline=True
        self.w.book.scope=set(self.w.scope)
        self.w.before=[{'type':'text','text':'chứng từ độc lập'}]
        self.w.read=AsyncMock()
        async def apply():
            for key in self.w.result:self.w.mark(key)
            self.w.after=[{'type':'text','text':'bằng chứng sau lưu'}]
        self.w.do_inline=AsyncMock(side_effect=apply)
        self.d.write_json=AsyncMock(return_value='Đã lưu JSON')
        self.d.probe=AsyncMock(return_value='valid_structure')
        self.g.read_report=AsyncMock(return_value=json.dumps(make_report(self.w.scope,APPROVED,'payments')))

    async def submit(self,raw=APPROVED):
        return await self.g.dispatch(self.p,'propose_vouchers',dict(plan_json=json.dumps(raw)),21,400)

    async def resolve(self,values=APPROVED):
        return await self.g.resolve(self.p,dict(verdict='match',evidence='Đã so với nguồn gốc từng mã phiếu',decision_json=json.dumps(values)))

    async def test_two_independent_reviews(self):
        self.p.start([])
        tools,hint=self.p.offer(*await self.d.prepare_turn(0,400),0,400)
        self.assertEqual([x['function']['name'] for x in tools],['propose_vouchers'])
        await self.submit()
        msg=str(self.g.isolated('m')['messages'])
        self.assertIn('chứng từ độc lập',msg)
        self.assertNotIn('THIEU_KY',msg)
        await self.resolve()
        self.assertFalse(self.d.env.finished)
        self.d.write_json.assert_not_awaited()
        self.assertEqual(self.g.pending[0],'voucher_read')
        self.assertIn('bằng chứng sau lưu',str(self.g.isolated('m')['messages']))
        await self.resolve()
        self.assertTrue(self.d.env.finished)
        self.assertEqual(self.w.book.stats['confirmed'],2)
        self.assertEqual(self.g.stats['semantic_checks'],1)
        self.d.write_json.assert_awaited_once()

    async def test_observation_retry_never_repeats_click(self):
        async def action(op,**kwargs):
            if op=='click':return []
            self.w.env.screen_rows=[(150,87,'PC123-2')]
            return [dict(type='image_url',image_url=dict(url='mock'))]
        self.d.desk.action=AsyncMock(side_effect=action)
        await Workflow.read(self.w,'click',x=140,y=87)
        self.assertEqual([c.args[0] for c in self.d.desk.action.await_args_list],['click','wait'])

    async def test_mismatch_no_write(self):
        await self.submit()
        await self.resolve({'PC-12':'APPROVE'})
        self.w.do_inline.assert_not_awaited()
        self.assertTrue(self.g.open_issue)
        self.d.write_json.assert_not_awaited()

    async def test_no_bypass(self):
        await self.g.dispatch(self.p,'write_json',dict(json_text='{}'),22,300)
        await self.submit({'PC-15':'THIEU_KY'})
        self.assertFalse(self.g.pending)
        self.d.write_json.assert_not_awaited()

    async def test_hidden_menu_cannot_click_through(self):
        self.w.combo=(1102,145)
        self.w.options={'R1':(1035,203),'R2':(1055,186)}
        self.w.env.screen_rows=[(1021,174,'Từ chối'),(1035,145,'R1')]
        self.assertRaises(ValueError,self.w.menu_option,'R1')
        self.w.options={'DA_HUY':(1035,203),'THIEU_CHUNG_TU':(1055,186)}
        self.w.env.screen_rows=[(1035,185,'DA_HUY'),(1042,203,'THIEU_CHUNG_TU')]
        self.assertRaises(ValueError,self.w.menu_option,'DA_HUY')

    async def test_reject_partial_readback(self):
        await self.submit()
        await self.resolve()
        await self.resolve({'PC-12':'APPROVE'})
        self.assertTrue(self.w.blocked)
        self.assertFalse(self.d.env.finished)
        self.assertTrue(self.w.book.interrupted)
        self.d.write_json.assert_not_awaited()
        await self.submit()
        self.w.do_inline.assert_awaited_once()
        self.assertIsNone(self.g.pending)

    async def test_stale_approval(self):
        await self.submit()
        self.d.proof.version+=1
        await self.resolve()
        self.w.do_inline.assert_not_awaited()

    async def test_readback_file_differs(self):
        self.g.read_report=AsyncMock(return_value='{}')
        await self.submit()
        await self.resolve()
        await self.resolve()
        self.assertTrue(self.w.blocked)
        self.assertFalse(self.d.env.finished)

    async def test_duplicate_click_blocked(self):
        self.w.mark('PC-12')
        self.assertRaises(ValueError,self.w.mark,'PC-12')
        self.assertRaises(ValueError,self.w.mark,'PC-16')


class Export(unittest.TestCase):
    def test_payment_reconciliation(self):
        extra={'voucher':dict(mode='payments',scope=['PC-11'],sent=['PC-11'])}
        prev=dict(id='PC-11',dept='Phòng Mẫu',amount=15000,status='Chờ duyệt',reason_code=None)
        event=dict(table='payment_vouchers',op='update',row={**prev,'status':'Đã duyệt'},old=prev)
        report=dict(da_duyet=['PC-11'],tu_choi={},tong_tien_duyet=15000)
        self.assertEqual(voucher_flags(extra,[event],report,TASK),[])
        self.assertIn('voucher_ids',voucher_flags(extra,[event,event],report,TASK))
        self.assertIn('voucher_department',voucher_flags(extra,[event],report,TASK.replace('Mẫu','Khác')))
        self.assertIn('voucher_report',voucher_flags(extra,[event],{**report,'tong_tien_duyet':15001},TASK))

    def test_cash_independent_export(self):
        extra={'voucher':dict(mode='cash',scope=['A'],sent=['A']),'initial_observation':POLICY}
        prev=dict(so_phieu='A',ngay='04/03/2026',thu_tu=3,so_tien=25000,chung_tu='',da_huy=1,trang_thai='cho_xu_ly',ma_ly_do=None)
        event=dict(table='phieu_chi',op='update',row={**prev,'trang_thai':'tu_choi','ma_ly_do':'DA_HUY'},old=prev)
        report=dict(so_phieu_tu_choi=1,tong_da_duyet=0)
        self.assertEqual(voucher_flags(extra,[event],report,SOURCE),[])
        event['row']['ma_ly_do']='THIEU_CHUNG_TU'
        self.assertIn('cash_policy_conflict',voucher_flags(extra,[event],report,SOURCE))
        self.assertIn('voucher_out_of_week',voucher_flags(extra,[event],report,SOURCE.replace('07/','02/')))
