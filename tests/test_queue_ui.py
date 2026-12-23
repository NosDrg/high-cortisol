import json, unittest
from unittest.mock import AsyncMock
from types import SimpleNamespace as N
from braindead.queue_ui import validate,detect,Workflow,_RUN
from braindead.actions import Container
from braindead.delivery import Delivery

class UIQueueTests(unittest.IsolatedAsyncioTestCase):
    def test_bounds(self):
        compile(_RUN,"screens","exec")
        for bad in [[[1,1]],[[1,701]],[[100,200],["key","ctrl+l"]],[["key","alt+F4"]],[["type","file:///tmp/test"]],
                    [["scroll",-10,800,100]],[["view"]]*9,[[-1,332]],[[True,123]],[["key","ctrl+o"]],[["type","a\u0000"]]]:
            self.assertRaises(ValueError,validate,bad,True)
        self.assertEqual(validate([[12,200],["type","Ở đâu\nHà Nội"],["view"]],True)[1]["text"],"Ở đâu\nHà Nội")
        self.assertEqual(validate([[1000,739]],False)[-1],{"type":"view"})

    def test_named_click(self):
        self.assertEqual(validate([["click",660,482]],True),validate([[660,482]],True))
        self.assertRaises(ValueError,validate,[["click",-3,80]],True)

    async def test_read_then_enter(self):
        d=Delivery(Container(N(),"DISPLAY=:99 Xem chứng từ hợp đồng lao động"),24)
        d.env._exec=AsyncMock(return_value=json.dumps([1,"OK",["eA=="]]))
        self.assertTrue(await d.start(""))
        self.assertTrue(d.guided)
        self.assertFalse(d.interacted)
        d.env._exec.return_value=json.dumps([8,"OK",["eA=="]])
        await d.call("enter_answers",{"values":["233","344"],"first_x":1080,"first_y":630})
        self.assertTrue(d.interacted and d.typed)
        self.assertNotIn("Enter",next(line for line in d.env._exec.await_args.args[0].splitlines() if line.startswith("payload=")))

    def test_scoping(self):
        self.assertFalse(detect("Hợp đồng lao động từ /app/files"))
        self.assertFalse(detect("DISPLAY=:99 Đơn nghỉ khác"))
        self.assertEqual(detect('http://gui.local:8000/ "tu_choi" Chờ duyệt công nợ'),"credit")
