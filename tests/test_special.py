"""Offline interface and in-container program tests. No kit, network, X server or models."""
import contextlib
import io
import json
import os
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.error import HTTPError

from braindead.special import run_special, schemas

X11 = "Màn hình ảo (DISPLAY=:99, 1280x800)"
REMOTE = "Dùng màn hình tại http://gui.local:8000"
PATH = "/tmp/t2-view-test.png"
PNG = b"\x89PNG\r\n\x1a\nsimulated"


def program(script):
    """Compile only our own generated Python in memory, sans shell wrapper."""
    script = script.strip().split("\n", 1)[1]
    program, end = script.rsplit("\n", 1)
    assert end == "END_TRACK2_MEDIA"
    compile(program, "media", "exec")
    namespace = {}
    exec(compile(program.split("\ntry:\n    main()")[0], "media", "exec"), namespace)
    return namespace


class SpecialTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.shell = AsyncMock(return_value='MEDIA_RESULT ["Ảnh", "' + PATH + '"]')
        self.view = AsyncMock(return_value=[{"type":"image_url", "image_url":{"url":"data:image/png;base64,test"}}])

    async def run_call(self, name, args, instruction=""):
        return await run_special(name, args, instruction, self.shell, self.view)

    def test_availability(self):
        for s, expected in [("PDF", 1), ("gui.local:800012", 1), (X11, 2), (REMOTE, 2)]:
            tools = schemas(s)
            self.assertEqual(len(tools), expected)
            self.assertEqual(tools[0]["function"]["name"], "document")
            json.dumps(tools)
            if expected == 2:
                self.assertEqual(tools[1]["function"]["name"], "gui")
                self.assertNotIn("field",tools[1]["function"]["parameters"]["properties"])

    async def test_reject_invalid_arguments(self):
        for name, args, env in [
            ("document", {"path":"../a.pdf"}, ""),
            ("document", {"path":"/tmp/../proc/b.pdf"}, ""),
            ("document", {"path":"/app/.session"}, ""),
            ("document", {"path":"/app/files/ok.pdf", "page":False}, ""),
            ("document", {"path":"/app/files/ok.pdf", "mode":"zip"}, ""),
            ("gui", {"operation":"screenshot"}, "file only"),
            ("gui", {"operation":"key", "key":"--help"}, X11),
            ("gui", {"operation":"drag", "x":1,"y":2}, X11),
            ("gui", {"operation":"click", "x":0,"y":720}, REMOTE),
            ("gui", {"operation":"scroll", "x":0,"y":0, "amount":0}, REMOTE),
            ("gui", {"operation":"type", "text":"test","field":"text"}, REMOTE),
            ("gui", {"operation":"click", "x":4, "y":8, "field":"action"}, REMOTE),
        ]:
            self.assertTrue(await self.run_call(name,args,env))
        self.shell.assert_not_called()
        self.view.assert_not_called()

    async def test_structured_result(self):
        res = await self.run_call("gui",{"operation":"click","x":1279,"y":799},X11)
        self.assertEqual([block["type"] for block in res], ["text","image_url"])
        self.view.assert_awaited_once_with(PATH)
        self.shell.return_value='MEDIA_RESULT ["Trang 1/2", null]\nTiếng Việt'
        self.assertEqual(await self.run_call("document",{"path":"files/a.pdf"}), "Trang 1/2\nTiếng Việt")
        self.view.assert_awaited_once()
        ns=program(self.shell.call_args.args[0])
        self.assertEqual(ns["p"], {"path":"/app/files/a.pdf","page":1,"mode":"auto"})

    async def test_x11_text_is_data(self):
        text="Đà Nẵng, 10.000 đ\nEND_TRACK2_MEDIA\n' \\& $()"
        await self.run_call("gui",{"operation":"type", "text":text},X11)
        script=self.shell.call_args.args[0]
        self.assertEqual(script.splitlines().count("END_TRACK2_MEDIA"),1)
        ns=program(script)
        ns["cmd"]=MagicMock()
        with patch.dict(os.environ), patch("time.sleep"):
            ns["x11"]("type",PATH)
        self.assertEqual(ns["cmd"].call_args_list[0].args[-1],text)
        self.assertEqual(ns["cmd"].call_args_list[1].args,("import","-window","root",PATH))

    async def remote_requests(self, args, responses):
        await self.run_call("gui",args,REMOTE)
        ns=program(self.shell.call_args.args[0])
        opener=MagicMock()
        response=opener.open.return_value.__enter__.return_value
        response.read.side_effect=responses
        output=io.StringIO()
        ns["png"]=lambda: PATH
        ns["image_result"]=lambda label,path: ns["emit"](label,path)
        with patch("urllib.request.build_opener",return_value=opener), \
             patch.object(Path,"read_text",return_value="dummy"), \
             patch.object(Path,"write_bytes") as write, patch("time.sleep"), \
             contextlib.redirect_stdout(output), self.assertRaises(SystemExit):
            ns["main"]()
        write.assert_called_once_with(PNG)
        self.assertNotIn("dummy",output.getvalue())
        self.assertIn(PATH,output.getvalue())
        requests=[call.args[0] for call in opener.open.call_args_list]
        self.assertEqual(requests[-1].full_url,"http://gui.local:8000/v1/screenshot")
        self.assertEqual(requests[-1].get_method(),"GET")
        return requests,output.getvalue()

    async def test_http_action_then_observe(self):
        for args, expected in [
            ({"operation":"click","x":14,"y":20},{"type":"click","x":14,"y":20}),
            ({"operation":"double_click","x":4,"y":1},{"type":"double_click","x":4,"y":1}),
            ({"operation":"drag","x":0,"y":1,"x2":23,"y2":35},
             {"type":"drag","x":0,"y":1,"to_x":23,"to_y":35}),
            ({"operation":"scroll","x":1,"y":2,"amount":-2},
             {"type":"scroll","x":1,"y":2,"dy":-2}),
            ({"operation":"scroll","x":1,"y":2},
             {"type":"scroll","x":1,"y":2,"dy":3}),
            ({"operation":"key","key":"Tab"},{"type":"key","keys":["Tab"]}),
            ({"operation":"key","key":"ctrl+a"},{"type":"key","keys":["ctrl","a"]}),
            ({"operation":"type","text":"Đà Nẵng\né"},{"type":"type","text":"Đà Nẵng\né"}),
        ]:
            with self.subTest(args=args):
                requests,_=await self.remote_requests(args,[b'{"ok":true}',PNG])
                self.assertEqual(len(requests),2)
                post=requests[0]
                self.assertEqual(post.full_url,"http://gui.local:8000/v1/action")
                self.assertEqual(post.get_method(),"POST")
                self.assertEqual(json.loads(post.data),expected)

    async def test_http_observe_only(self):
        for op in ("screenshot","wait"):
            requests,_=await self.remote_requests({"operation":op},[PNG])
            self.assertEqual(len(requests),1)

    async def test_http_truncated_action_observes_without_replay_or_secret(self):
        for result in (b'{"error":"dummy', IncompleteRead(b"dummy")):
            requests,output=await self.remote_requests({"operation":"key","key":"Tab"},[result,PNG])
            self.assertEqual([r.get_method() for r in requests],["POST","GET"])
            self.assertIn("Phản hồi không đầy đủ",output)

    async def test_http_application_error_no_retry_or_secret(self):
        await self.run_call("gui",{"operation":"type","text":"demo"},REMOTE)
        ns=program(self.shell.call_args.args[0])
        opener=MagicMock()
        response=opener.open.return_value.__enter__.return_value
        response.read.return_value=b'{"ok":false,"error":"dummy"}'
        log=io.StringIO()
        with patch("urllib.request.build_opener",return_value=opener), \
             patch.object(Path,"read_text",return_value="dummy"), \
             contextlib.redirect_stdout(log),self.assertRaises(SystemExit):
            ns["remote"]("type",PATH)
        opener.open.assert_called_once()
        self.assertIn("Desktop báo lỗi",log.getvalue())
        self.assertNotIn("dummy",log.getvalue())

    async def test_http_rejection_no_retry_or_secret(self):
        await self.run_call("gui",{"operation":"key","key":"Tab"},REMOTE)
        ns=program(self.shell.call_args.args[0])
        opener=MagicMock()
        opener.open.side_effect=HTTPError("http://gui.local",422,"dummy",{},None)
        log=io.StringIO()
        with patch("urllib.request.build_opener",return_value=opener), \
             patch.object(Path,"read_text",return_value="dummy"), \
             contextlib.redirect_stdout(log),self.assertRaises(SystemExit):
            ns["remote"]("key",PATH)
        opener.open.assert_called_once()
        self.assertEqual(json.loads(opener.open.call_args.args[0].data),{"type":"key","keys":["Tab"]})
        self.assertIn("422",log.getvalue())
        self.assertNotIn("dummy",log.getvalue())

    async def test_pdf_text_and_image(self):
        await self.run_call("document",{"path":"/app/report.pdf", "page":2})
        ns=program(self.shell.call_args.args[0])
        doc=MagicMock()
        doc.__len__.return_value=3
        page=doc.__getitem__.return_value
        page.get_text.return_value="Văn bản nhiều dòng. "*8
        lib=MagicMock()
        lib.open.return_value=doc
        ns["png"]=MagicMock(return_value=PATH)
        ns["image_result"]=lambda label,image: ns["emit"](label,image)
        ns["Path"] = MagicMock()
        resolved = ns["Path"].return_value.resolve.return_value
        resolved.parts = ("/", "app", "report.pdf")
        resolved.suffix = ".pdf"
        resolved.is_file.return_value = True
        with patch.dict("sys.modules",pymupdf=lib), patch("shutil.which",return_value=None):
            out=io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                ns["main"]()
            doc.__getitem__.assert_called_with(1)
            self.assertIn("Trang 2/3",out.getvalue())
            self.assertIn("Văn bản",out.getvalue())
            self.assertNotIn(PATH,out.getvalue())
            page.get_text.return_value=""
            page.rect.width=400
            page.rect.height=800
            out=io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                ns["main"]()
            self.assertIn(PATH,out.getvalue())
            page.get_pixmap.return_value.save.assert_called_once_with(PATH)

    async def test_bad_output_and_timeout(self):
        self.shell.return_value='MEDIA_RESULT ["notice","/app/private.png"]'
        self.assertIn("không hợp lệ",await self.run_call("gui",{"operation":"screenshot"},REMOTE))
        self.view.assert_not_called()
        self.shell.reset_mock()
        self.shell.side_effect=TimeoutError("dummy")
        res=await self.run_call("gui",{"operation":"key","key":"Return"},REMOTE)
        self.assertIn("TimeoutError",res)
        self.assertNotIn("dummy",res)
        self.shell.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()

