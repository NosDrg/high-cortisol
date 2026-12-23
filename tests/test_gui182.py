import unittest,json
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead import voucher_screen
from braindead.vouchers import Workflow

class VisualTests(unittest.IsolatedAsyncioTestCase):
    async def test_wait_after_lost_snapshot(self):
        calls=[]
        async def run(source,seconds):
            code=source.split('\n',1)[1].rsplit('\n',1)[0]
            compile(code,'frame','exec')
            calls.append(code.splitlines()[0])
            if len(calls)==1:return 'failure'
            return json.dumps(dict(rows=[[80,90,'PC-123'],[100,43,'session=private']],screen="abc"))
        w=Workflow.__new__(Workflow)
        w.info={}
        w.d=N(interacted=False)
        w.env=N(env=N(exec=run),_exec=run)
        w.desk=N(action=AsyncMock(),steps=[])
        w.mode="cash"
        await w.read('click',x=80,y=90)
        self.assertEqual(len(calls),2)
        self.assertIn("'click'",calls[0])
        self.assertEqual(calls[1],"action=None")
        self.assertEqual(w.rows,[[80,90,'PC-123']])
    async def test_block_chrome_address_and_unknown_keys(self):
        w=N(mode="payments")
        with self.assertRaises(ValueError):
            await voucher_screen.frame(w,"click",x=265,y=59)
        with self.assertRaises(ValueError):
            await voucher_screen.frame(w,"key",key="ctrl+l")
    async def test_selection_waits_before_any_action(self):
        w=Workflow.__new__(Workflow)
        w.coords={'PC900-3':(210,87)}
        w.click=AsyncMock()
        w.read=AsyncMock()
        w.verify_cash=AsyncMock(side_effect=[ValueError(),None])
        await w.select_cash('PC900-3',True)
        w.click.assert_awaited_once_with((210,87))
        w.read.assert_awaited_once_with('wait')

