"""Mock the vision model and GUI transport. Exercise real task routing and review gates."""
import unittest,ast,json,base64
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from pathlib import Path
from braindead import desk_mail,queue_ui
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate
from offline.desk_examples187 import PROFILES,SUPPLIER

ROOT=Path(__file__).resolve().parents[1]
def task(kind):
    name={'supplier':'d5.chon-nha-cung-cap.s0101','profiles':'d5.cap-nhat-thong-tin-khach.s0102'}[kind]
    return (ROOT/'kit/tasks/public'/name/'instruction.md').read_text(encoding='utf8')

class DeskRules(unittest.TestCase):
    def test_vendor_cost_and_exclusions(self):
        result,letters,closed,costs=desk_mail.quotes(SUPPLIER)
        self.assertEqual(result,dict(de_xuat='NCC-B',tong_gia_tri=52531200,bi_loai={'NCC-A':'HET_HIEU_LUC'}))
        self.assertEqual(costs,{'NCC-B':[29491200,23040000],'NCC-C':[35020800,27360000],'NCC-D':[32832000,24320000]})
        self.assertEqual(letters['M-501']['body'].splitlines(),[
             'Nhà cung cấp đề xuất: NCC-B','Tổng giá trị: 52531200 đồng','Báo giá bị loại: NCC-A'])
        self.assertEqual(closed,{})
    def test_only_same_vendor_full_offer_and_alphabetical_tie(self):
        data=deepcopy(SUPPLIER)
        data['quotes']['NCC-Z']=data['quotes']['NCC-B']
        data['count']+=1
        self.assertEqual(desk_mail.quotes(data)[0]['de_xuat'],'NCC-B')
    def test_charges_freight_after_discount(self):
        data=deepcopy(SUPPLIER)
        data['quotes']['NCC-B'][5]=30000000
        self.assertEqual(desk_mail.quotes(data)[3]['NCC-B'],[30691200,24240000])
    def test_missing_vendor_or_policy_cannot_proceed(self):
        for data in (dict(SUPPLIER,count=5),dict(SUPPLIER,rule='net_total'),dict(SUPPLIER,demand=[True,10])):
            self.assertRaises(ValueError,desk_mail.quotes,data)
    def test_no_award_if_all_invalid(self):
        data=deepcopy(SUPPLIER)
        for row in data['quotes'].values():row[-1]=False
        self.assertRaises(ValueError,desk_mail.quotes,data)
    def test_invalid_reasons_separate_from_price(self):
        for col,value,reason in [(-1,False,'THIEU_DAU_CHU_KY'),(-2,False,'THIEU_DAU_CHU_KY'),(6,11,'QUA_HAN_GIAO')]:
            data=deepcopy(SUPPLIER)
            data['quotes']['NCC-C'][col]=value
            self.assertEqual(desk_mail.quotes(data)[0]['bi_loai']['NCC-C'],reason)
    def test_readback_accepts_letters_not_arbitrary_ids(self):
        report=desk_mail.quotes(SUPPLIER)[0]
        for winner,ok in [('NCC-B',True),('NCC-5',True),('NCC-A',False),('NCC-B ',False),('C-B',False)]:
            trial=dict(report,de_xuat=winner)
            self.assertEqual(queue_ui.mail_readback('supplier',trial,dict(trial,mail='M-501',sent=1)),ok)
    def test_profile_chronology_and_scope(self):
        for rows in (PROFILES['messages'],PROFILES['messages'][::-1]):
            result,letters,closed,_=desk_mail.profiles(dict(PROFILES,messages=rows))
            self.assertEqual(set(letters),{'M-602','M-601'})
            self.assertEqual(closed,{'YC-601':'KH-601','YC-602':'KH-602'})
            self.assertEqual(result['khach_hang']['KH-602']['dia_chi_moi'],'312 Lê Duẩn, Thanh Khê, Đà Nẵng')
            self.assertEqual(len(letters['M-601']['body'].splitlines()),4)
    def test_old_certificate_not_allowed(self):
        data=deepcopy(PROFILES)
        data['tickets']['KH-602'][2]='M-651'
        self.assertRaises(ValueError,desk_mail.profiles,data)
    def test_profile_rejected_without_ticket_close(self):
        data=deepcopy(PROFILES)
        data['tickets']['KH-602'][4]=False
        data['tickets']['KH-601'][3]='0100000000'
        result,letters,closed,_=desk_mail.profiles(data)
        self.assertFalse(closed)
        self.assertIn('Mã lý do: THIEU_DAU',letters['M-602']['body'])
        self.assertIn('Mã lý do: SAI_MST',letters['M-601']['body'])
        self.assertTrue(all(not x['dia_chi_moi'] for x in result['khach_hang'].values()))
        self.assertTrue(all(v['body'].endswith('Địa chỉ mới: Không') for v in letters.values()))
    def test_incomplete_or_duplicate_scope(self):
        for data in (dict(PROFILES,count=3),dict(PROFILES,messages=PROFILES['messages'][:1]),
                     dict(PROFILES,messages=PROFILES['messages']*2)):
            self.assertRaises(ValueError,desk_mail.profiles,data)
    def test_stale_profile_response_rejected(self):
        s=desk_mail.Session('profiles')
        s.plan({'data':json.dumps(PROFILES)})
        s.attempted.update(s.pending())
        s.readback=True
        obs={msg['customer']:dict(s.report['khach_hang'][msg['customer']],mail=k,to=msg['to'],sent=1,
            closed=True,ticket=s.tickets[msg['customer']]) for k,msg in s.letters.items()}
        self.assertTrue(s.matches(s.report,obs))
        for changes in (dict(mail='M-651'),dict(to='wrong@example.net'),dict(ticket='YC-699'),dict(sent=2),dict(closed=False)):
            self.assertFalse(s.matches(s.report,{**obs,'KH-602':dict(obs['KH-602'],**changes)}))

    def test_right_mail_wrong_recipient_rejected(self):
        s=desk_mail.Session('supplier')
        s.plan({'data':json.dumps(SUPPLIER)})
        s.attempted.update(s.pending())
        obs=dict(s.report,mail='M-501',sent=1,to=SUPPLIER['to'])
        self.assertFalse(s.matches(s.report,obs))
        s.readback=True
        self.assertTrue(s.matches(s.report,obs))
        self.assertFalse(s.matches(s.report,dict(obs,to='different@sample.vn')))

class DeskFlow(unittest.IsolatedAsyncioTestCase):
    async def start(self,kind):
        d=self.d=Delivery(Container(NS(),task(kind)),24)
        self.n=0
        self.payloads=[]
        async def execute(code,**kwargs):
            actions=ast.literal_eval(next(s[8:] for s in code.splitlines() if s.startswith('payload=')))
            self.payloads.append(actions)
            image=base64.b64encode(str(len(self.payloads)).encode()).decode()
            return json.dumps([len(actions),'OK',[image]])
        d.env._exec=AsyncMock(side_effect=execute)
        self.g=Gate(d)
        self.p=Planner(d)
        first=await d.start('')
        self.p.start(first)
        self.g.begin(first)
        self.assertEqual(self.g.mail_kind,kind)
        self.s=d.workflow.mail_session
        self.assertIsNotNone(self.s)
        self.assertTrue(d.ledger.protected)
        self.assertEqual(await self.names(),{'work_queue','plan_desk_mail'})
        self.data=SUPPLIER if kind=='supplier' else PROFILES

    async def names(self):
        tools,_=self.p.offer(*await self.d.prepare_turn(self.n,480),self.n,480)
        return {t['function']['name'] for t in tools}

    async def call(self,fn,**args):
        self.assertIn(fn,await self.names())
        self.n+=1
        return await self.g.dispatch(self.p,fn,args,25-self.n,480)
    async def plan(self):
        await self.call('work_queue',steps_json='[[211,234],["view"]]',note='Đọc nguồn')
        res=await self.call('plan_desk_mail',data=json.dumps(self.data))
        self.assertTrue(self.s.report,res)
        self.assertTrue(self.s.sources)
        self.assertNotIn('write_json',await self.names())

    async def review(self,obs=None,verdict='match'):
        self.n+=1
        self.assertIsNotNone(self.g.pending)
        return await self.g.resolve(self.p,dict(evidence='Đối chiếu mã, thư, giá trị và trạng thái trên ảnh.',verdict=verdict,
                                     decision_json=json.dumps(obs or {})))

    async def save(self,key,confirm=False):
        await self.call('save_desk',x=110,y=245,key=key,confirm=confirm)
        self.assertEqual(self.g.pending[0],'batch')
        self.assertIn(key,str(self.g.isolated('offline')))
        result=await self.review()
        self.assertIsInstance(result,list)
        self.assertIn(key,self.s.attempted)

    async def finish(self,observed):
        self.assertFalse(self.s.pending())
        self.assertNotIn('write_json',await self.names())
        await self.call('work_queue',steps_json='[[300,144],["view"]]',note='Đọc lại danh sách đã gửi')
        raw=json.dumps(self.s.report,ensure_ascii=False)
        self.d.env.shell=AsyncMock(return_value='SAVED_JSON')
        self.g.read_report=AsyncMock(return_value=raw)
        self.d.probe=AsyncMock(return_value='valid_structure')
        await self.call('write_json',json_text=raw)
        self.assertEqual(self.g.pending[0],'save')
        return await self.review(observed)

    async def test_supplier_complete_with_separate_confirmation(self):
        await self.start('supplier')
        await self.plan()
        await self.call('fill_reply',mail='M-501',x=522,y=407)
        self.assertEqual(sum(a['type']=='type' for a in self.payloads[-1]),4)
        await self.save('M-501')
        await self.save('M-501',True)
        msg=await self.finish(dict(self.s.report,mail='M-501',sent=1,to=SUPPLIER['to']))
        self.assertTrue(self.d.env.finished,msg)
        self.d.env.shell.assert_awaited_once()
        self.assertLessEqual(self.n,24)
    async def test_profile_complete(self):
        await self.start('profiles')
        await self.plan()
        await self.call('work_queue',steps_json='[[1010,360],["key","Down"],["key","Enter"]]',note='Chọn đúng trạng thái')
        await self.save('tickets')
        for key in ('M-601','M-602'):
            await self.call('fill_reply',mail=key,x=280,y=433)
            await self.save(key)
        observed={key:dict(row,mail=key.replace('KH-','M-'),sent=1,closed=True,ticket=self.s.tickets[key],
                           to=self.s.letters[key.replace('KH-','M-')]['to'])
                  for key,row in self.s.report['khach_hang'].items()}
        msg=await self.finish(observed)
        self.assertTrue(self.d.env.ui_verified,msg)
        self.assertLessEqual(self.n,24)
    async def test_no_early_json_even_after_click(self):
        await self.start('profiles')
        await self.plan()
        await self.g.dispatch(self.p,'write_json',{'json_text':json.dumps(self.s.report)},12,100)
        self.assertIsNone(self.g.pending)
        self.assertFalse(self.d.env.finished)
    async def test_missing_ticket_save_does_not_unlock(self):
        await self.start('profiles')
        await self.plan()
        for key in ('M-602','M-601'):
            await self.call('fill_reply',mail=key,x=234,y=433,body_only=True)
            await self.save(key)
        self.assertEqual(self.s.pending(),{'tickets'})
        self.assertNotIn('write_json',await self.names())
    async def test_rejected_review_writes_nothing_and_can_revise(self):
        await self.start('supplier')
        await self.plan()
        await self.call('fill_reply',mail='M-501',x=555,y=399)
        await self.call('save_desk',key='M-501',x=300,y=622)
        n=len(self.payloads)
        await self.review(verdict='conflict')
        self.assertEqual(len(self.payloads),n)
        self.assertFalse(self.s.attempted)
        self.assertIn('plan_desk_mail',await self.names())
    async def test_stale_button_cannot_send(self):
        await self.start('supplier')
        await self.plan()
        await self.call('fill_reply',mail='M-501',x=555,y=399)
        await self.call('save_desk',key='M-501',x=300,y=622)
        self.d.proof.version+=1
        await self.review()
        self.assertFalse(self.s.attempted)
    async def test_transport_error_keeps_message_reserved(self):
        await self.start('supplier')
        await self.plan()
        await self.call('fill_reply',mail='M-501',x=555,y=399)
        await self.call('save_desk',key='M-501',x=300,y=622)
        self.d.env._exec=AsyncMock(side_effect=TimeoutError())
        await self.review()
        self.assertEqual(self.s.attempted,{'M-501'})
        self.assertRaises(ValueError,self.s.verify_button,dict(key='M-501'))
        self.assertNotIn('write_json',await self.names())
    async def test_no_duplicate_and_wrong_mail_does_not_pass(self):
        await self.start('supplier')
        await self.plan()
        await self.call('fill_reply',mail='M-501',x=522,y=407)
        await self.save('M-501')
        self.assertRaises(ValueError,self.s.verify_button,dict(key='M-501'))
        await self.finish(dict(self.s.report,mail='M-505',sent=1,to=SUPPLIER['to']))
        self.d.env.shell.assert_not_awaited()
        self.assertFalse(self.d.env.finished)
    async def test_no_general_fallback_or_raw_typing(self):
        await self.start('profiles')
        self.p.revise(dict(steps=['Đổi cách làm'],facts='',mode='general'))
        self.assertTrue(self.d.guided)
        self.assertNotIn('gui',await self.names())
        n=len(self.payloads)
        await self.call('work_queue',steps_json='[["type","a"]]',note='Điền')
        self.assertEqual(len(self.payloads),n)
    async def test_unchanged_screen_blocks_repeated_click(self):
        await self.start('supplier')
        args=dict(steps_json='[[330,330]]',note='Mở thư')
        await self.call('work_queue',**args)
        self.d.same_screen=True
        n=len(self.payloads)
        self.assertIn('ctrl+1',await self.call('work_queue',**args))
        self.assertEqual(n,len(self.payloads))
