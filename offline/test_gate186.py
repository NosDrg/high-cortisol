"""Check public task routing and the two archived failure modes with fake transports."""
from types import SimpleNamespace
import json, unittest
from unittest.mock import AsyncMock
from offline.replay import fixture, RUNTIME
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate
from braindead import mailroom

def local(name):
    task=(RUNTIME/'kit/tasks/public'/name/'instruction.md').read_text('utf8')
    env=Container(SimpleNamespace(),task)
    env._exec=AsyncMock(return_value='')
    env.shell=AsyncMock(return_value='SAVED_JSON')
    return env

class ArchivedCases(unittest.IsolatedAsyncioTestCase):
    def test_dispatch_transactional(self):
        from collections import Counter
        totals=Counter()
        for name in fixture():
            d=Delivery(local(name),24)
            if d.ledger.protected:totals[name[:2]]+=1
        self.assertEqual(totals,dict(d1=17,d2=4,d5=16,d6=17))

    async def test_empty_three_way_both_paths(self):
        for case in ('s0100','s0102'):
            with self.subTest(case=case):
                name='d5.doi-chieu-ba-ben.'+case
                env=local(name)
                env.web_helper=True
                d=Delivery(env,24)
                self.assertTrue(d.ledger.protected)
                p,g=Planner(d),Gate(d)
                rows={'PC-'+str(i):dict(status='Đã duyệt',reason_code=None,con_lai=1000,but_toan=[])
                      for i in range(8001,8005)}
                report=json.dumps(dict(phieu_chi=rows,hoa_don_lech=[]),ensure_ascii=False)
                g.read_report=AsyncMock(return_value=report)
                w=mailroom.Workflow(d)
                self.assertEqual(w.kind,'match')
                self.assertFalse(await w.prepare('bdbrowser'))
                await g.dispatch(p,'write_json',dict(json_text=report),4,98)
                await g.dispatch(p,'finish',{},3,68)
                env.shell.assert_not_awaited()
                self.assertFalse(env.finished or g.web_count or d.ledger.checked or g.pending)
                d=Delivery(local(name),24)
                w=d.workflow=mailroom.Workflow(d)
                w.active=True
                w.config=''
                w.reports=rows
                w.bills={}
                w.batch=[[k,'M-'+str(i),'',None] for i,k in enumerate(rows,1)]
                d.ledger.plan({k:msg for k,msg,*_ in w.batch})
                d.env._exec=AsyncMock(return_value='STOP ValueError Missing confirmation')
                d.write_json=AsyncMock(return_value='Đã lưu JSON')
                await w.apply()
                d.write_json.assert_not_awaited()
                self.assertTrue(w.blocked)
                self.assertFalse(d.ledger.checked or w.done or d.env.finished)
