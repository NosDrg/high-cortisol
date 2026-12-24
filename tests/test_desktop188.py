"""No network. Generic cases for the screen reader's scope, recovery and commit gates."""
from types import SimpleNamespace as NS
import base64,json,time,unittest,zlib
from unittest.mock import AsyncMock
from braindead.desk_reader import choose_messages,Reader
from braindead.desk_mail import Session,profiles,quotes
from braindead.desk_pixels import View,unpack

def mail(customer,stamp):
    return dict(customer=customer,stamp='2026-10-09 '+stamp,sender='team@example.test')

def sample():
    box={'M-37':mail('KH-84','09:33'),'M-99':mail('KH-84','09:22'),
         'M-19':mail('KH-97','12:35'),'M-38':mail('KH-72','08:30')}
    rows={'YC-42':(('KH-84','0100000067'),True,[419,70]),'YC-18':(None,True,[420,90]),
          'YC-22':(('KH-97','0100000083'),False,[415,108])}
    return box,rows

class Scope(unittest.TestCase):
    def test_scope_by_ticket_not_by_guessed_mail(self):
        scope,msg=choose_messages(*sample())
        self.assertEqual(scope,{'KH-84':['YC-42','0100000067','M-37']})
        self.assertEqual({x[1] for x in msg},{'M-37','M-99'})

    def test_timestamp_not_order_or_largest_number(self):
        box,rows=sample()
        self.assertEqual(choose_messages(dict(reversed(box.items())),rows)[0]['KH-84'][2],'M-37')
        box['M-99']['stamp']='2026-10-10 08:10'
        self.assertEqual(choose_messages(box,rows)[0]['KH-84'][2],'M-99')

    def test_duplicate_ticket_owner(self):
        box,rows=sample()
        rows['YC-999']=rows['YC-42']
        self.assertRaises(ValueError,choose_messages,box,rows)

    def test_ambiguous_timestamp(self):
        box,rows=sample()
        box['M-99']['stamp']=box['M-37']['stamp']
        self.assertRaises(ValueError,choose_messages,box,rows)

    def test_missing_customer(self):
        box,rows=sample()
        rows['YC-500']=(('KH-000','0000000000'),True,[120,130])
        self.assertRaises(ValueError,choose_messages,box,rows)

    def test_reject_empty_scope(self):
        self.assertRaises(ValueError,choose_messages,{},{})

    def test_bad_frame(self):
        self.assertRaises(ValueError,View,b'')
        self.assertRaises(ValueError,unpack,base64.b64encode(zlib.compress(b'123')))
        empty=View(bytes(1280*720*3))
        self.assertFalse(empty.layout('profiles'))
        self.assertFalse(empty.layout('supplier'))
        self.assertRaises(ValueError,empty.inbox,'profiles')
        self.assertRaises(ValueError,empty.form,'supplier')

    def test_unrelated_mail_cannot_be_silently_inserted(self):
        scope,msg=choose_messages(*sample())
        data=dict(tickets={'KH-84':scope['KH-84']+['0100000067',True,'New Street']},
                  count=1,messages=msg)
        desk=Session('profiles')
        desk.plan(dict(data=json.dumps(data)))
        desk.evidence=data
        data['tickets']['KH-85']=data['tickets']['KH-84']
        self.assertRaises(ValueError,desk.plan,dict(data=json.dumps(data)))
        self.assertEqual(list(desk.letters),['M-37'])

    def test_changed_supplier_data_changes_outcome(self):
        row=[5,1100,3,5,200,3000,10,'2027-07-01',True,True]
        data=dict(mail='M-30',to='buy@example.test',rule='packs_per_warehouse_net',
                  date='2027-06-01',days=10,demand=[6,12],count=2,
                  quotes={'NCC-J':row,'NCC-R':[5,1200,*row[2:]]})
        first=quotes(data)[0]
        self.assertEqual(first,dict(de_xuat='NCC-J',tong_gia_tri=5535,bi_loai={}))
        row[6]=11
        second=quotes(data)[0]
        self.assertEqual(second['de_xuat'],'NCC-R')
        self.assertEqual(second['bi_loai'],{'NCC-J':'QUA_HAN_GIAO'})

    def test_reject_when_mst_differs_even_with_seal(self):
        scope,msg=choose_messages(*sample())
        row=scope['KH-84']+['0100000066',True,'New Street']
        answers,letters,close,_=profiles(dict(count=1,tickets={'KH-84':row},messages=msg))
        self.assertFalse(close)
        self.assertEqual(answers['khach_hang']['KH-84']['reason_code'],'SAI_MST')
        self.assertEqual(set(letters),{'M-37'})

class FlowSafety(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.wf=NS(mail_session=Session('profiles'),execute=AsyncMock())
        self.reader=Reader(self.wf,{})
        self.reader.waiting=('M-29',False)
        self.gate=NS(pending=None,dispatch=AsyncMock(),open_issue=False)

    async def test_no_application_action_after_rejected_review(self):
        self.gate.open_issue=True
        with self.assertRaises(ValueError):await self.reader.stage(self.gate,None,18,time.monotonic()+120)
        self.wf.execute.assert_not_awaited()
        self.gate.dispatch.assert_not_awaited()

    async def test_no_optimistic_success_after_a_missing_receipt(self):
        with self.assertRaises(ValueError):await self.reader.next_action()
        self.wf.execute.assert_not_awaited()

    async def test_no_resend_if_outbox_different(self):
        self.reader.sent={'M-29':'office@example.test'}
        page=NS(layout=lambda k:True,sent=lambda k:[('M-29','office@example.test')]*2)
        self.reader.view=AsyncMock(return_value=(page,{}))
        with self.assertRaises(ValueError):await self.reader.outbox()
        self.assertIsNone(self.wf.mail_session.outbox)
        self.wf.execute.assert_not_awaited()

    async def test_short_budget_cannot_stage(self):
        with self.assertRaises(ValueError):await self.reader.stage(self.gate,None,10,time.monotonic()+5)
        self.gate.dispatch.assert_not_awaited()

    async def test_detect_wrong_ticket_closed(self):
        _,rows=sample()
        self.reader.rows=rows
        self.wf.mail_session.close={'YC-42':'KH-84'}
        self.reader.view=AsyncMock(return_value=(NS(tickets=lambda:rows),{}))
        with self.assertRaises(ValueError):await self.reader.verify_tickets()
        self.assertFalse(self.reader.verified)
