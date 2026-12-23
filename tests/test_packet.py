"""Scanned collections. No browser, credentials or service needed."""
import contextlib,io,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image, ImageDraw
from braindead import packet
from braindead.actions import Container
from braindead.delivery import Delivery

class PacketTests(unittest.IsolatedAsyncioTestCase):
    def test_scope(self):
        task="Đọc /app/ho_so/ và /app/Khách hàng/."
        for p in ["/app/ho_so","/app/Khách hàng/","/tmp/set-3"]:
            self.assertEqual(packet.source_kind(p,task,False),"folder")
        self.assertEqual(packet.source_kind("Danh sách hồ sơ",task,True),"menu")
        for p in ["/tmp","/app","/app/ho_so/..","/app/ho_so/other","/app/.session",
                  "/tmp/.config","/app/output/","/app/other","http://local/","../x","Hộp thư"]:
            self.assertRaises(ValueError,packet.source_kind,p,task,False)

    async def test_pages_not_redownloaded(self):
        env=Container(SimpleNamespace(),"Đọc hồ sơ /app/cases/ và lưu /app/output/tong.json")
        d=Delivery(env,24,general_only=True)
        await d.start("")
        tools,_=await d.prepare_turn(2,550)
        self.assertIn("read_packet",[t["function"]["name"] for t in tools])
        sheets=[[f"/tmp/packet-abc/sheet-{i}.jpg",[f"#{i}"]] for i in range(7)]
        env._exec=AsyncMock(return_value=json.dumps([[[1,"docs","/app/cases/docs.pdf",None]],[],sheets]))
        env.view_image=AsyncMock(return_value=[dict(type="image_url",image_url={"url":"fake"})])
        for n,expected in [(1,5),(6,2)]:
            res=await d.call("read_packet",dict(source="/app/cases/",start=n,note=""))
            self.assertEqual(sum(x["type"]=="image_url" for x in res),expected)
            if n==1:self.assertIn("start=6",res[0]["text"])
        env._exec.assert_awaited_once()
        self.assertTrue(env.acted)

    def test_actual_panel_and_duplicate(self):
        with tempfile.TemporaryDirectory() as root:
            src=Path(root).resolve()/"source"
            src.mkdir()
            for n in range(3):
                image=Image.new("RGB",(450,1000),"white")
                ImageDraw.Draw(image).text((100,300),str(n%2+11),fill="black")
                image.save(src/(str(n)+".png"))
            source=packet._RENDER.replace('dir="/tmp"','dir='+repr(root))
            out=io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(source,dict(kind="folder",source=str(src)))
            manifest,notes,panels=json.loads(out.getvalue())
            self.assertEqual([row[3] for row in manifest],[None,None,1])
            self.assertEqual(len(panels),1)
            self.assertEqual(panels[0][1],["#1","#2"])
            with Image.open(panels[0][0]) as sheet:
                self.assertLess(sheet.height,300)
