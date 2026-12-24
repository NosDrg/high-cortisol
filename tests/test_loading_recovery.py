import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from braindead.web_session import recover_browser,loading_shell

EMPTY='Kho hàng Đang tải ứng dụng… LINKS: [] ROWS: [] FORMS: []'

class LoadingRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.exec=AsyncMock(return_value='BDBROWSER "Ready"')
        env=NS(web_helper=True,task='http://demo.local/erp dùng /app/.session',_exec=self.exec,tools=[])
        self.d=NS(gui=False,guided=False,browser_available=False,packet=NS(spa=False),env=env)
        self.plan=NS(need_browser=False)
        self.log={}

    async def probe(self,fn='python',value=EMPTY,left=120):
        return await recover_browser(self.d,self.plan,self.log,fn,value,left)

    def test_loading(self):
        self.assertTrue(loading_shell(EMPTY))
        self.assertTrue(loading_shell('App Đang tải ứng dụng… ---LINKS--- ---ROWS--- ---FORMS--- []'))
        for value in [EMPTY+' X',EMPTY.replace('[]','[123]'),EMPTY.replace('ROWS','FORMS'),EMPTY[30:],None,[], 'Đang tải ứng dụng']:
            self.assertFalse(loading_shell(value))

    async def test_one_read_no_echo(self):
        self.exec.return_value='BDBROWSER "DO-NOT-ECHO"'
        self.assertNotIn('DO-NOT-ECHO',await self.probe())
        self.assertIn('browser_step',await self.probe())
        self.assertTrue(self.d.packet.spa and self.plan.need_browser)
        self.exec.assert_awaited_once()
        self.assertEqual(len(self.d.env.tools),1)
        self.assertIn('read_only=True',self.exec.call_args.args[0])
        self.assertNotIn(EMPTY,self.exec.call_args.args[0])

    async def test_failure_is_bounded(self):
        self.exec.side_effect=TimeoutError()
        await self.probe()
        await self.probe()
        self.exec.assert_awaited_once()
        self.assertFalse(self.d.browser_available or self.plan.need_browser)

    async def test_no_spurious_probe(self):
        await self.probe('work_queue')
        await self.probe(left=64)
        self.d.guided=True
        await self.probe()
        self.d.guided=False
        self.d.env.task='http://demo.local/erp/save dùng /app/.session'
        await self.probe()
        self.exec.assert_not_awaited()

    async def test_not_ready(self):
        self.exec.return_value='BDBROWSER "Đang tải ứng dụng…"'
        await self.probe()
        self.assertFalse(self.d.browser_available)
        self.assertEqual(self.log.get('spa_probe'),'unavailable')
