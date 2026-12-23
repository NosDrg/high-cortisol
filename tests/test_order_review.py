"""B2B independent review can follow a full proposal directly. Synthetic data only."""
import json,unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from datetime import date
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate
from braindead.mailroom import Workflow

class CheckOrder(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=Delivery(Container(SimpleNamespace(),'Ghi đơn vào hệ thống. Ghi /app/output/answer.json'),24)
        self.w=d.workflow=Workflow(d)
        self.w.active=True
        self.w.kind='orders'
        self.w.data={'mail':{'M-9':['Đặt','a@example.test Nhận lúc: 2025-05-04 Đặt hộp']},'notes':[
            ('Khách hàng',[['KH-3','A','a@example.test','Lẻ']]),
            ('Bảng giá hiện hành',[['BOX','Box','cái',120,100,105,'Đang bán']])]}
        self.w.today=date(2025,5,4)
        self.w.config='spa=False\n'
        self.g=Gate(d)
        self.p=Planner(d)
        d.env._exec=AsyncMock(return_value='CHECKED KH-3/order\nCHECKED KH-3/line/BOX\nALL_CHECKED')
        d.write_json=AsyncMock(return_value='Đã lưu báo cáo.')
        self.data=dict(request_review=True,stop=[],requests={'KH-3':dict(mail='M-9',create=True,lines={'BOX':3})})

    async def request(self,data=None,left=8):
        return await self.g.dispatch(self.p,'review_mail',dict(data=json.dumps(self.data if data is None else data)),left,210)

    async def test_preview_and_audit(self):
        await self.request({**self.data,'request_review':False})
        self.assertIsNone(self.g.pending)
        await self.request()
        self.assertEqual(self.g.pending[0],'action')
        self.assertIn('BOX',str(self.g.isolated('model')))
        self.w.env._exec.assert_not_awaited()
        await self.g.resolve(self.p,dict(verdict='match',evidence='Đã đối chiếu đủ bảng giá và dòng hàng.'))
        self.w.env._exec.assert_awaited_once()
        self.assertTrue(self.w.done)

    async def test_unchanged_plan_rejected_changed_plan_rechecked(self):
        await self.request()
        await self.g.resolve(self.p,dict(verdict='conflict',evidence='Sai nhóm giá trong chứng từ mới.'))
        self.assertIsNone(self.w.sales)
        await self.request({'confirm':True})
        await self.request()
        self.assertIsNone(self.g.pending)
        self.assertEqual(self.g.stats['requested'],1)
        self.data['requests']['KH-3']['group']='Dự án'
        await self.request()
        self.assertIsNotNone(self.g.pending)
        self.assertEqual(self.g.stats['requested'],2)
        self.w.env._exec.assert_not_awaited()

    async def test_repeat_after_rejection_stops_before_unrelated_calls(self):
        await self.request()
        await self.g.resolve(self.p,dict(verdict='conflict',evidence='Không khớp đơn hàng với chứng từ khách'))
        await self.request()
        self.assertFalse(self.g.stuck)
        await self.request()
        self.assertTrue(self.g.stuck)
        self.assertEqual(self.g.stats['requested'],1)
        self.assertEqual(self.g.stats['prevented_repeats'],2)
        self.w.env._exec.assert_not_awaited()

    async def test_late_request_no_write(self):
        await self.request(left=1)
        self.assertIsNone(self.g.pending)
        self.w.env._exec.assert_not_awaited()

    async def test_cannot_confirm_previous_after_bad_input(self):
        await self.request({**self.data,'request_review':False})
        await self.g.dispatch(self.p,'review_mail',{'data':'{"requests":{},"requests":{}}'},10,120)
        await self.request({'confirm':True})
        self.assertIsNone(self.g.pending)
        self.assertIsNone(self.w.sales)
        self.w.env._exec.assert_not_awaited()
