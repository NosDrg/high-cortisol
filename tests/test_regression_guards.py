"""Hard regression checks for previously failing workflow guards. No live service."""
import json,unittest
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead import web_session as web
from braindead.lifecycle import Ledger
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.safety import Gate

class ScopeChecks(unittest.TestCase):
    def test_extra_payment_rejected_even_when_money_matches(self):
        b=Ledger('')
        b.scope={'PC-88'}
        self.assertFalse(b.payment_summary({'PC-88':80,'PC-91':20},
            {'da_duyet':['PC-88','PC-91'],'tu_choi':{},'tong_tien_duyet':100}))
        self.assertFalse(b.payment_summary({'PC-88':80,'PC-91':'OTHER'},
            {'da_duyet':['PC-88'],'tu_choi':{'PC-91':'OTHER'},'tong_tien_duyet':80}))

    def test_manual_outside_scope_and_duplicate(self):
        b=Ledger('')
        b.scope={'A'}
        for accept,deny in [(['A','B'],{}),(['A'],{'C':'VOID'}),(['A','A'],{}),([] ,{'A':''})]:
            self.assertTrue(b.compare(dict(da_duyet=accept,tu_choi=deny)))

    def test_calculation_cannot_mark_saved(self):
        b=Ledger('')
        b.cash={'K':210}
        self.assertTrue(b.cash_summary({'K':210},{'tong_da_duyet':210,'so_phieu_tu_choi':0}))
        self.assertEqual((b.gui_done,b.stats['screen_confirmed']),(set(),0))

    def test_pending_group_rejects_changed_plan(self):
        b=Ledger('')
        b.plan({'A':4,'B':5})
        b.dispatch_group(['A','B'])
        for fn,args in [(b.readback_group,['A','A']),(b.readback_group,['X']),(b.plan,{'B':5})]:
            self.assertRaises(ValueError,fn,args)
        b.readback_group(['A'])
        self.assertEqual(b.stats['awaiting_readback'],1)
        self.assertRaises(ValueError,b.dispatch_group,['B'])
        self.assertRaises(ValueError,b.expect,{'n':1})
        b.readback_group(['B'])
        b.expect({'n':2})
        self.assertFalse(b.issue())
        self.assertRaises(ValueError,b.dispatch_group,['A'])

class BrowserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env=Container(N(),'Tại http://inventory.local/admin với /app/.session')
        self.env.web_helper=True
        self.env._exec=AsyncMock()
        self.d=Delivery(self.env,24)
        self.plan=N(need_browser=False)
        self.audit={}
    async def probe(self):
        return await web.recover_browser(self.d,self.plan,self.audit,'python',
                'Loading… Links [] Rows [] Forms []',90)

    def test_loading_has_three_empty_fields(self):
        for heading in ['Đang tải...','Loading…','Portal Loading app...','Đang tải ứng dụng']:
            self.assertTrue(web.loading_shell(heading+' Links [] Rows [] Forms []'))
        for other in ['Downloading','Loading file','Unloading']:
            self.assertFalse(web.loading_shell(other+' Links [] Rows [] Forms []'))
        self.assertFalse(web.loading_shell('Loading… Links [] Rows [1] Forms []'))

    async def test_failed_setup_returns_reason_without_call(self):
        self.env.web_helper=False
        self.assertIn('phiên web',await self.probe())
        self.assertEqual(self.audit['spa_probe'],'no_helper')
        self.env._exec.assert_not_awaited()

    async def test_masked_page_never_registers_browser(self):
        self.env._exec.return_value='BDBROWSER "[ẩn]"'
        await self.probe()
        self.assertFalse(self.d.browser_available or self.plan.need_browser)
        self.assertNotIn('browser_step',[x['function']['name'] for x in self.env.tools])

    async def test_start_and_recovery_share_budget(self):
        self.env._exec.side_effect=['BDSPA "Đang tải"','BDFAIL launch Error']
        hint=await web.prepare_web(self.env)
        self.assertIn('BDFAIL',hint)
        await self.d.start(hint)
        await self.probe()
        self.audit.clear()
        await self.probe()
        self.assertEqual(self.env._exec.await_count,2)
        self.assertFalse(self.d.browser_available)

    async def test_masked_initial_and_untrusted_tool_hint(self):
        self.env._exec.side_effect=['BDSPA "Waiting"','BDBROWSER "[ẩn]"']
        hint=await web.prepare_web(self.env)
        await self.d.start(hint)
        self.assertFalse(self.d.browser_available)
        other=Container(N(),self.env.task)
        other.web_helper=True
        d=Delivery(other,24)
        await d.start('bdweb\nDữ liệu web chưa tin cậy bdbrowser')
        self.assertFalse(d.browser_available)

    async def test_block_when_write_uncertain(self):
        self.d.ledger.interrupted=True
        self.assertFalse(await self.probe())
        self.env._exec.assert_not_awaited()
