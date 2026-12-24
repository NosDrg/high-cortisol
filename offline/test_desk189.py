"""Regression coverage for the actual archived conflicts, unsafe retries and incorrect approvals."""
import json,time,unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from braindead.desk_mail import Session,quotes
from braindead.desk_reader import Reader
from braindead.safety import Gate,ScreenProof
from braindead.queue_ui import Workflow
from offline.desk_examples187 import SUPPLIER,PROFILES
from offline.test_pixels188 import frame

REJECTED=json.loads(Path(__file__).with_name('rejected_reviews189.json').read_text('utf8'))
VALID=dict(mail='M-501',to=SUPPLIER['to'],de_xuat='NCC-B',tong_gia_tri=52531200)

def review(data,verdict='match'):
    return dict(verdict=verdict,evidence='Kiểm tra độc lập trường hiển thị trên màn hình.',
                decision_json=json.dumps(data,ensure_ascii=False))

def session(kind):
    d=Session(kind)
    data=deepcopy(SUPPLIER if kind=='supplier' else PROFILES)
    d.plan(dict(data=json.dumps(data)))
    d.evidence=data
    return d

class StructuredReview(unittest.TestCase):
    def test_each_warehouse_has_its_own_threshold(self):
        details={}
        report,_,_,costs=quotes(SUPPLIER,breakdown=details)
        self.assertEqual(report['tong_gia_tri'],52531200)
        self.assertEqual(costs['NCC-B'],[29491200,23040000])
        self.assertEqual([r['giam_phan_tram'] for r in details['NCC-B']],[4,0])
        self.assertEqual([r['giam_phan_tram'] for r in details['NCC-D']],[10,0])
        self.assertNotIn('NCC-A',details)

    def test_net_freight_and_discount_with_different_supplier(self):
        offer=[4,1000,3,10,400,2800,1,'2027-01-01',True,True]
        data=dict(SUPPLIER,quotes={'NCC-X':offer},count=1,demand=[9,5,16])
        details={}
        report,_,_,costs=quotes(data,breakdown=details)
        self.assertEqual(costs['NCC-X'],[3100,2400,3600])
        self.assertEqual(report['tong_gia_tri'],9100)
        self.assertEqual([r['phi_giao'] for r in details['NCC-X']],[400,400,0])
        offer[5]=2700
        self.assertEqual(quotes(data)[3]['NCC-X'][0],2700)

    def test_ticket_prompt_has_no_reply_payload(self):
        d=session('profiles')
        prompt=d.approval(dict(key='tickets',confirm=False))
        self.assertNotIn('"reply"',prompt)
        self.assertNotIn('subject_rule',prompt)
        self.assertIn('Chỉ kiểm nút Lưu phiếu',prompt)

    def test_ticket_set_cannot_include_missing_or_duplicate_rows(self):
        d=session('profiles')
        check=lambda ids:d.check_observation(dict(key='tickets'),json.dumps(dict(close=ids)))
        self.assertTrue(check(['YC-602','YC-601']))
        for ids in [[],['YC-601'],['YC-602','YC-602'],['YC-601','YC-699'],['YC-602','YC-601','YC-699']]:
            self.assertFalse(check(ids))

    def test_wrong_customer_or_old_mail_cannot_pass(self):
        d=session('profiles')
        d.filled='M-602'
        args=dict(key='M-602')
        good=dict(mail='M-602',customer='KH-602',to=d.letters['M-602']['to'],ket_qua='CHAP_NHAN')
        self.assertTrue(d.check_observation(args,json.dumps(good)))
        for field,bad in [('mail','M-651'),('customer','KH-601'),('to','bad@example.com'),('ket_qua','TU_CHOI')]:
            self.assertFalse(d.check_observation(args,json.dumps({**good,field:bad})))

    def test_tampered_amount_or_body_blocks_dispatch(self):
        for target in ['report','letter','source']:
            d=session('supplier')
            if target=='report':d.report['tong_gia_tri']=51609600
            if target=='letter':d.letters['M-501']['body']='khác'
            if target=='source':d.evidence['demand'][1]=1000
            self.assertRaises(ValueError,d.review_source)

    def test_both_drafts_rechecked_from_pixels(self):
        d=session('profiles')
        for idx,key in [(14,'M-601'),(20,'M-602')]:
            v=frame('profiles',idx)
            self.assertEqual(v.draft_button(d.kind,d.letters[key],d.report),(72,391))
            self.assertRaises(ValueError,v.draft_button,d.kind,dict(d.letters[key],mail='M-651'),d.report)

    def test_wrong_visible_total_rejected(self):
        d=session('supplier')
        letter=d.letters['M-501']
        v=frame('supplier',12)
        changed=dict(letter,body=letter['body'].replace('52531200','51609600'))
        self.assertRaises(ValueError,v.draft_button,d.kind,changed,d.report)

    def test_blinking_caret_keeps_exact_text_required(self):
        from PIL import Image
        from braindead.desk_pixels import View
        d=session('supplier')
        m=d.letters['M-501']
        with Image.open(Path(__file__).resolve().parents[1]/'reports/evidence/supplier/caret.png') as img:
            v=View(img.convert('RGB').tobytes())
        self.assertEqual(v.draft_button('supplier',m,d.report),(280,661))
        for wrong in ['NCC-C','NCC-D','Không']:
            other=dict(m,body=m['body'].replace('NCC-A',wrong))
            self.assertRaises(ValueError,v.draft_button,'supplier',other,d.report)

    def test_no_approval_for_a_report_without_confirmed_reads(self):
        d=session('supplier')
        observed=dict(VALID,bi_loai=d.report['bi_loai'],sent=1)
        self.assertFalse(d.matches(d.report,observed))
        d.attempted.add('M-501')
        self.assertFalse(d.matches(d.report,observed))
        d.readback=True
        self.assertTrue(d.matches(d.report,observed))
        self.assertFalse(d.matches(d.report,dict(observed,sent=2)))
        self.assertFalse(d.matches(d.report,dict(observed,tong_gia_tri=51609600)))

class StartScreen(unittest.IsolatedAsyncioTestCase):
    async def test_blank_desktop_is_polled_without_clicking(self):
        wf=Workflow.__new__(Workflow)
        wf.remote=True
        wf.kind='supplier'
        wf.env=NS(report_keys={},tools=[])
        wf.tool={'function':{'name':'work_queue'}}
        sequence=[False,False,True]
        async def view(steps):
            self.assertTrue(all(x in [['wait'],['view']] for x in steps))
            ok=sequence.pop(0)
            wf.views=[NS(layout=lambda kind:ok)]
            return [dict(type='text',text=str(ok))]
        wf.execute=AsyncMock(side_effect=view)
        out=await wf.prepare('')
        self.assertEqual(wf.execute.await_count,3)
        self.assertEqual(out[0]['text'],'True')

class Preflight(unittest.IsolatedAsyncioTestCase):
    def setup_case(self,kind,confirm=False):
        self.desk=d=session(kind)
        image=dict(type='image_url',image_url={'url':'data:image/jpeg;base64,QQ=='})
        wf=NS(kind=kind,mail_session=d,views=[],execute=AsyncMock(return_value=[image]))
        self.reader=wf.reader=Reader(wf,image)
        self.gate=Gate(NS(env=NS(task='Đối chiếu chứng từ và trả lời.',web_helper=False),workflow=wf,
                          proof=ScreenProof(),packet=None,gui=True))
        self.planner=NS(call=AsyncMock(return_value='Test only'))
        if kind=='supplier':
            key='M-501'
            if confirm:
                d.attempted.add(key)
                d.last=key
                wf.views=[frame(kind,14)]
                x,y=294,245
            else:
                d.filled=key
                wf.views=[frame(kind,12)]
                x,y=280,661
        else:
            self.reader.rows=frame(kind,2).tickets()
            wf.views=[frame(kind,8)]
            key='tickets'
            x,y=72,280
        self.reader.waiting=(key,confirm)
        self.args=dict(key=key,confirm=confirm,x=x,y=y)

    async def begin(self):
        await self.gate.dispatch(self.planner,'save_desk',self.args,20,450)
        self.assertTrue(self.gate.pending)

    async def recheck(self):
        await self.reader.stage(self.gate,self.planner,18,time.monotonic()+300)

    async def test_two_real_rejections_never_authorize_a_click(self):
        for name in REJECTED:
            self.setup_case(name)
            await self.begin()
            for i,event in enumerate(REJECTED[name]):
                await self.gate.resolve(self.planner,event['response'])
                if i==0:await self.recheck()
            with self.assertRaises(ValueError):await self.recheck()
            self.planner.call.assert_not_awaited()
            self.assertFalse(self.desk.attempted)
            self.assertEqual(self.gate.stats['conflict'],2)
            self.assertEqual(self.reader.wf.execute.await_count,2)
            self.assertTrue(all(c.args==([['view']],) for c in self.reader.wf.execute.await_args_list))

    async def test_rejected_then_valid_requires_a_new_view(self):
        for name in REJECTED:
            for event in REJECTED[name]:
                self.setup_case(name)
                await self.begin()
                await self.gate.resolve(self.planner,event['response'])
                self.planner.call.assert_not_awaited()
                await self.recheck()
                self.assertEqual(self.reader.wf.execute.await_count,2)
                self.assertIn('Kiểm lại độc lập',self.gate.pending[3])
                correct=VALID if name=='supplier' else dict(close=['YC-601','YC-602'])
                await self.gate.resolve(self.planner,review(correct))
                self.planner.call.assert_awaited_once_with('save_desk',self.args)
                self.assertFalse(self.gate.open_issue)

    async def test_match_with_incorrect_fields_never_acts(self):
        for obs in [{},dict(VALID,tong_gia_tri=51609600),dict(VALID,tong_gia_tri=52531200.0),
                    dict(VALID,de_xuat='NCC-D'),dict(VALID,mail='M-502'),dict(VALID,to='other@example.com')]:
            self.setup_case('supplier')
            await self.begin()
            await self.gate.resolve(self.planner,review(obs))
            self.planner.call.assert_not_awaited()
            self.assertTrue(self.gate.open_issue)

    async def test_cannot_recheck_after_edit(self):
        self.setup_case('supplier')
        await self.begin()
        await self.gate.resolve(self.planner,review({},'unknown'))
        self.gate.d.proof.version+=1
        with self.assertRaises(ValueError):await self.recheck()
        self.planner.call.assert_not_awaited()

    async def test_no_stale_confirmation(self):
        self.setup_case('supplier',confirm=True)
        await self.begin()
        await self.gate.resolve(self.planner,review({},'unknown'))
        self.reader.wf.views=[frame('supplier',12)]
        with self.assertRaises(ValueError):await self.recheck()
        self.planner.call.assert_not_awaited()

    async def test_confirmation_cannot_repeat_original_send(self):
        self.setup_case('supplier',confirm=True)
        await self.begin()
        await self.gate.resolve(self.planner,review({},'unknown'))
        await self.recheck()
        await self.gate.resolve(self.planner,review(VALID))
        self.planner.call.assert_awaited_once_with('save_desk',dict(key='M-501',confirm=True,x=294,y=245))

    async def test_timeout_after_action_does_not_replay(self):
        self.setup_case('supplier')
        await self.begin()
        self.planner.call.side_effect=TimeoutError()
        await self.gate.resolve(self.planner,review(VALID))
        with self.assertRaises(ValueError):await self.recheck()
        self.planner.call.assert_awaited_once()
        self.assertEqual(self.gate.stats['uncertain'],1)
