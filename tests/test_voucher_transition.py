from types import SimpleNamespace as N
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from braindead.vouchers import Workflow

PENDING=[(52,312,'PC-718'),(230,312,'Phòng A'),(540,312,'70.000 đ'),(787,312,'Chờ duyệt')]
DETAIL=[(213,158,'Số phiếu PC-718'),(382,183,'Phòng A')]

class Navigation(IsolatedAsyncioTestCase):
    def new(self):
        w=Workflow.__new__(Workflow)
        w.env=N(screen_rows=PENDING)
        w.dept='Phòng A'
        w.scope={'PC-718':70000}
        return w

    async def test_wait_for_details_before_second_navigation(self):
        w=self.new()
        w.click=AsyncMock()
        async def read(op):
            self.assertEqual(op,'wait')
            w.env.screen_rows=DETAIL
        w.read=read
        await w.open_detail('PC-718')
        w.click.assert_awaited_once()

    async def test_other_department_blocked(self):
        w=self.new()
        async def click(pt):
            w.env.screen_rows=[DETAIL[0],(382,183,'Phòng B')]
        w.click=AsyncMock(side_effect=click)
        w.read=AsyncMock()
        with self.assertRaises(ValueError):await w.open_detail('PC-718')
        w.click.assert_awaited_once()

    async def test_wait_for_list_without_duplicate_action(self):
        w=self.new()
        w.env.screen_rows=DETAIL
        async def read(op):
            w.env.screen_rows=PENDING
        w.read=AsyncMock(side_effect=read)
        self.assertTrue(await w.restore_list())
        w.read.assert_awaited_once_with('wait')

    async def test_ignore_other_amount(self):
        w=self.new()
        w.scope={'PC-718':78000}
        w.read=AsyncMock()
        self.assertFalse(await w.restore_list())
