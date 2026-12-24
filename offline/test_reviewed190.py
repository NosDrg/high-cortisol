"""Offline tests of correctness and refusal on stale or missing evidence."""
import json,unittest,asyncio,copy,time,gzip
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from collections import Counter
from unittest.mock import AsyncMock
from offline.examples190 import visual,expected
from offline import incidents
from braindead import evidence_files as docs,expense_flow as expenses,visible_flow as desktop,reviewed,desk_mail
from braindead.engine import Engine
ROOT=Path(__file__).resolve().parents[1]
PUB=ROOT/'kit/tasks/public'

class FileChecks(unittest.TestCase):
    def test_receipt_groups_preserve_unreadable(self):
        rows={'a':['AC',100],'b':['AC',None],'c':['AG',300],'d':['AC',500]}
        self.assertEqual(docs.totals(rows,list(rows),'không đọc được',2),[['AC','không đọc được'],['AG',300]])
    def test_missing_member(self):
        with self.assertRaises(ValueError):docs.totals({'a':['A',34]},['a','b'],None,1)
    def test_false_amount(self):
        with self.assertRaises(ValueError):docs.totals({'a':['A',True]},['a'],None,1)
    def test_inventory_reconcile(self):
        self.assertEqual(desktop.reconcile(visual('viewer','')),['Đường cát trắng','4','26449200'])
    def test_duplicate_short_or_total(self):
        for field in ['received','subtotal','price','tax']:
            a=visual('viewer','')
            if field=='received':a['received']['Mì ăn liền ly']-=1
            if field=='subtotal':a['subtotal']-=1
            if field=='price':a['invoice']['Mì gói gia vị'][1]+=1
            if field=='tax':a['vat']=-1
            with self.subTest(field),self.assertRaises(ValueError):desktop.reconcile(a)
    def test_incidents_agree_with_reference(self):
        logs=PUB/'d3.phan-tich-nhat-ky.s0100/environment/logs'
        rows=[]
        for f in sorted(logs.rglob('*')):
            if f.is_file():
                buf=f.read_bytes()
                rows.extend((gzip.decompress(buf) if f.suffix=='.gz' else buf).decode('utf-8-sig').splitlines())
        day='2026-04-12'
        policy=dict(aliases={'edge-v2':'auth','node-07':'billing','svc-alpha':'gateway','svc-gamma':'notify'},
               maintenance={'auth':[3,4,5]},switches=[['edge-v2','2026-04-12 12:00:00','notify']])
        events,gaps=incidents.compute(rows,day,**policy)
        result=docs.analyze(rows,day,policy)
        self.assertEqual(result,docs.analyze(list(reversed(rows)),day,policy))
        self.assertEqual(Counter(events),Counter((r['dich_vu'],r['ma_loi'],r['thoi_diem_vn']) for r in result['su_co']))
        self.assertEqual(result['tong_loi'],14)
        self.assertEqual(result['khoang_thieu'],gaps)
    def test_timezone_change(self):
        d=docs.decode_line('2026-01-02T19:05:00Z ERROR uploader [ERR-2] test')
        self.assertEqual(str(d[0]),'2026-01-03 02:05:00+07:00')
    def test_dynamic_task_recognition(self):
        from braindead import delivery,actions
        for name,choice in [('d3.khoi-phuc-sao-luu.s0101',docs.restore),('d3.phan-tich-nhat-ky.s0100',docs.timeline),('d4.tong-theo-cua-hang.s0104',docs.stores)]:
            t=(PUB/name/'instruction.md').read_text('utf8')
            d=delivery.Delivery(actions.Container(None,t),24)
            self.assertIs(docs.select(d),choice)
            d.gui=True
            self.assertIsNone(docs.select(d))
class CreditChecks(unittest.TestCase):
    def setUp(self):
        self.today=date(2026,12,2)
        self.scope=visual('credit','"orders"')
        self.customers={k:visual('credit',k) for k in ('KH-4809','KH-1637')}
    def plan(self):return desktop.decide_credit(self.scope,self.customers,self.today)
    def test_limit_is_inclusive(self):
        x=self.plan()
        self.assertIsNone(x['DH-40100']['reason'])
        self.assertEqual(x['DH-46408']['previous'],150000000)
        self.assertEqual(x['DH-46408']['reason'],'VUOT_HAN_MUC')
        self.assertIsNone(x['DH-44456']['reason'])
    def test_overdue_exact_boundary(self):
        a=self.customers['KH-4809']['invoices']['HD-69159']
        a[1]='2026-11-17'
        self.assertIsNone(self.plan()['DH-40100']['reason'])
        a[1]='2026-11-16'
        result=self.plan()
        self.assertEqual(result['DH-40100']['reason'],'NO_QUA_HAN')
        self.assertEqual(result['DH-46408']['previous'],117933000)
    def test_overdue_has_priority(self):
        self.customers['KH-4809']['limit']=5
        self.customers['KH-4809']['invoices']['HD-69159'][1]='2026-10-08'
        self.assertEqual(self.plan()['DH-40100']['reason'],'NO_QUA_HAN')
    def test_missing_allocation_stops(self):
        self.customers['KH-1637']['invoices']['HD-66372'][2]=0
        with self.assertRaises(ValueError):self.plan()
    def test_reject_partial_or_duplicated_orders(self):
        self.scope['orders'].pop()
        with self.assertRaises(ValueError):self.plan()
        self.scope['orders'].append(self.scope['orders'][0])
        with self.assertRaises(ValueError):self.plan()
    def test_no_unsorted(self):
        self.scope['orders'].reverse()
        with self.assertRaises(ValueError):self.plan()
    def test_reject_missing_customer(self):
        self.customers.pop('KH-4809')
        with self.assertRaises(ValueError):self.plan()
    def test_not_a_working_day(self):
        holidays={date(2026,4,30),date(2026,5,1)}
        self.assertEqual(expenses.workday(date(2026,4,29),7,holidays),date(2026,5,12))
    def test_expense_deadline_first(self):
        rule=dict(due=7,holidays={date(2026,5,1)})
        record=dict(row=['DN-2222','Nguyễn Hà','Huế','01.04.2026','03.04.2026','15.04.2026','500,000'],
            receipt='DN-2222 Nguyễn Hà Huế 01/04/2026 đến 03/04/2026 99/QĐ-HB')
        self.assertEqual(expenses.calculate(record,rule,''),'QUA_HAN_NOP')
        record['row'][-2]='14.04.2026'
        self.assertEqual(expenses.calculate(record,rule,'199/QĐ-HB'),'THIEU_QUYET_DINH')
    def test_wrong_department(self):
        from braindead.report_shape import pending_department
        self.assertIsNone(pending_department('đang chờ duyệt của Phòng A và Phòng B**'))
    def test_invalid_receipt_rule(self):
        with self.assertRaises(ValueError):expenses.rules('không có phụ lục')
class Messages(unittest.TestCase):
    def test_latest_only(self):
        result,letters,closed,_=desk_mail.profiles(visual('profiles',''))
        self.assertEqual(result,expected('profiles'))
        self.assertEqual(sorted(letters),['M-601','M-602','M-603'])
        self.assertEqual(closed,{'YC-603':'KH-603'})
    def test_invalid_old_letter(self):
        x=visual('profiles','')
        x['tickets']['KH-603'][2]='M-652'
        with self.assertRaises(ValueError):desk_mail.profiles(x)
    def test_prices_and_destination(self):
        res,letters,closed,costs=desk_mail.quotes(visual('supplier',''))
        self.assertEqual(res,expected('supplier'))
        self.assertEqual(costs,{'NCC-A':[16080000,33591600],'NCC-B':[18800000,39150000]})
        self.assertEqual(list(letters),['M-501'])
    def test_missing_seal(self):
        x=visual('supplier','')
        x['quotes']['NCC-A'][-1]=False
        res=desk_mail.quotes(x)[0]
        self.assertEqual(res['bi_loai'],{'NCC-A':'THIEU_DAU_CHU_KY'})
        self.assertEqual(res['de_xuat'],'NCC-B')
class Controller(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        text=(PUB/'d6.han-muc-cong-no.s0100/instruction.md').read_text('utf8')
        self.engine=e=Engine(client=None,models=['vnptai-hackathon-2026/v-pro'],environment=NS(),instruction=text,logs=None,context=NS())
        e.deadline=time.monotonic()+100
        e.save=AsyncMock()
        self.s=reviewed.Session(e)
    async def test_no_approval_without_agreement(self):
        self.s.ask=AsyncMock(side_effect=[{'one':True},{'one':1},{'one':'1'}])
        with self.assertRaises(ValueError):await self.s.pair('case','',[])
        self.assertFalse(self.s.book.sent)
    async def test_recovery_requires_two_equal(self):
        self.s.ask=AsyncMock(side_effect=[{'n':10},{'n':11},{'n':11}])
        self.assertEqual(await self.s.pair('case','',[]),{'n':11})
        self.assertEqual(self.s.ask.await_count,3)
    async def test_false_positive_verdict(self):
        self.s.ask=AsyncMock(return_value={'approved':0})
        with self.assertRaises(ValueError):await self.s.verify('commit',{'approved':False},[],'')
    async def test_conflict_blocks_even_when_json_matches(self):
        response=NS(id='mock',usage=None,choices=[NS(finish_reason='tool_calls',message=NS(content='',tool_calls=[
            NS(id='audit',function=NS(name='audit_decision',arguments=json.dumps(dict(verdict='conflict',evidence='bad',decision_json='{}'))))]))])
        self.engine.complete=AsyncMock(return_value=response)
        with self.assertRaises(ValueError):await self.s.verify('commit',{},[],'')
        self.assertEqual(self.engine.complete.await_count,1)
        self.assertFalse(self.s.book.sent)
    async def test_no_second_write_or_premature_report(self):
        self.s.book.plan({'A':1,'B':2})
        self.s.reserve(['A'])
        with self.assertRaises(ValueError):self.s.reserve(['A'])
        with self.assertRaises(ValueError):await self.s.save({})
        self.s.observed(['A'])
        with self.assertRaises(ValueError):await self.s.save({})
        with self.assertRaises(ValueError):self.s.reserve(['A'])
    async def test_stop_before_steps(self):
        self.s.index=self.engine.max_steps
        self.engine.complete=AsyncMock()
        with self.assertRaises(ValueError):await self.s.ask('review','',[])
        self.engine.complete.assert_not_awaited()
