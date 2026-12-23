from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, patch
import json
import tempfile
import unittest

from braindead.engine import Engine
from braindead.delivery import Delivery
from braindead.actions import Container


def response(name,args,i):
    tool=N(id=f"c{i}",function=N(name=name,arguments=json.dumps(args)))
    m=N(content="",tool_calls=[tool])
    return N(id=f"r{i}",choices=[N(finish_reason="tool_calls",message=m)],
             usage=N(prompt_tokens=20,completion_tokens=5))


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env=Container(N(), "Ghi /app/output/answer.json")
        self.env.check_outputs=AsyncMock(return_value="Kiểm tra lại: missing")
        self.delivery=Delivery(self.env,24)
        self.env.shell=AsyncMock(return_value="SAVED_JSON")

    async def test_probes_and_reserves_final_turns(self):
        for i in (9,14,15,18,20,21,22,23):
            tools,hint=await self.delivery.prepare_turn(i,100)
            if i==15 or i>=20:
                self.assertEqual({t['function']['name'] for t in tools},{"python","write_json"})
            self.assertTrue(hint)
        self.env.check_outputs.return_value="OUTPUT_OK"
        tools,_=await self.delivery.prepare_turn(23,80)
        self.assertIn("finish",[t["function"]["name"] for t in tools])
        self.env.shell.assert_not_called()

    async def test_unknown_state_does_not_invent_a_file(self):
        self.env.check_outputs.return_value="Chưa xác minh: application output"
        tools,hint=await self.delivery.prepare_turn(23,90)
        self.assertIn("Chưa thể",hint)
        self.assertNotIn("application output",hint)
        self.env.shell.assert_not_called()

    async def test_only_json_and_no_arbitrary_path(self):
        for payload in ({"json_text":"bad"},{"json_text":"null"},{"json_text":"{}"},
                        {"json_text":'{"x":NaN}'},{"json_text":"[]","path":"/tmp/x"}):
            await self.delivery.call("write_json",payload)
        self.env.shell.assert_not_called()
        await self.delivery.call("write_json",{"json_text":'{"tong":0}'})
        self.assertTrue(self.env.acted)
        self.assertIn("/app/output/answer.json",self.env.shell.call_args.args[0])
        self.assertFalse(self.env.finished)

    async def test_xlsx_and_gui_only(self):
        for text in ("Ghi /app/output/kq.xlsx","DISPLAY=:99"):
            env=Container(N(),text)
            env.check_outputs=AsyncMock(return_value="Kiểm tra lại: missing")
            d=Delivery(env,24)
            tools,_=await d.prepare_turn(23,40)
            names=[t["function"]["name"] for t in tools]
            if env.artifacts:
                self.assertEqual(names,["python"])
            else:
                self.assertIn("gui",names)
                self.assertFalse(d.json_path)
                env.acted=True
                self.assertIn("Chưa thể",await d.call("finish",{"summary":"ok"}))
                self.assertFalse(env.finished)
                env.check_outputs.assert_not_awaited()

    async def test_24th_step_produces_recorded_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            client=N(chat=N(completions=N(create=AsyncMock())))
            c=client.chat.completions.create
            actions=[response("python",{"code":f"print({i})"},i) for i in range(23)]
            c.side_effect=actions+[response("write_json",{"json_text":'{"sum":3}'},23)]
            engine=Engine(client=client,models=["vnptai-hackathon-2026/v-swift"],
                          environment=N(),context=N(),logs=Path(tmp),
                          instruction="Ghi /app/output/answer.json")
            saved=False
            async def check():
                return "OUTPUT_OK" if saved else "Kiểm tra lại: missing"
            async def shell(script):
                nonlocal saved
                if "SAVED_JSON" in script:
                    saved=True
                    return "SAVED_JSON"
                return "ok"
            engine.env.check_outputs=check
            engine.env.shell=shell
            with patch("braindead.engine.request_slot",new_callable=AsyncMock):
                await engine.run()
            self.assertEqual(c.await_count,24)
            self.assertEqual(engine.trace["extra"]["output_check"],"valid_structure")
            self.assertEqual(engine.trace["extra"]["status"],"step_budget")
            self.assertTrue(saved)


    async def test_narrow_json_when_only_json_missing(self):
        self.env.acted=True
        self.env.check_outputs.return_value="Kiểm tra lại: /app/output/answer.json missing file UNTRUSTED"
        tools,hint=await self.delivery.prepare_turn(22,80)
        self.assertEqual(["write_json"],[t["function"]["name"] for t in tools])
        self.assertNotIn("UNTRUSTED",hint)
        await self.delivery.call("write_json",{"json_text":""})
        self.env.shell.assert_not_called()
        self.env.acted=False
        tools,_=await self.delivery.prepare_turn(23,80)
        self.assertIn("python",[t["function"]["name"] for t in tools])

    async def test_gui_steps_requires_a_screen(self):
        env=Container(N(),"DISPLAY=:99")
        d=Delivery(env,24)
        self.assertIn("gui_steps",[t["function"]["name"] for t in env.tools])
        self.assertIn("Chưa thể",await d.call("gui_steps",{"fields":["text"]}))
        env.call=AsyncMock(return_value=[{"type":"image_url"}])
        await d.call("gui",{"operation":"screenshot"})
        self.assertTrue(env.gui_seen)
        self.assertFalse(d.interacted)

    async def test_report_keys_and_type(self):
        sample = chr(96)*3 + 'json\n{"sku":[{"code":"<x>"}],"total":<int>}\n'+chr(96)*3
        env = Container(N(), "Ghi /app/output/answer.json\n" + sample)
        env.shell=AsyncMock(return_value="SAVED_JSON")
        d=Delivery(env,24)
        for fake in ('{"test":1}', '{"sku":[]}', '{"sku":{},"total":0}'):
            self.assertIn("Chưa thể",await d.call("write_json",{"json_text":fake}))
        env.shell.assert_not_called()
        await d.call("write_json",{"json_text":'{"sku":[{"code":"A"}],"total":1}'})
        env.shell.assert_awaited_once()

    async def test_same_pixels_hint(self):
        env=Container(N(),"DISPLAY=:99")
        d=Delivery(env,24)
        env.call=AsyncMock(return_value=[{"type":"image_url","image_url":{"url":"data:img"}}])
        await d.call("gui",{"operation":"screenshot"})
        self.assertFalse(d.same_screen)
        result=await d.call("gui",{"operation":"click","x":65,"y":99})
        self.assertTrue(d.same_screen)
        self.assertIn("giống hệt",result[0]["text"])
        rejected=await d.call("gui",{"operation":"click","x":65,"y":99})
        self.assertIn("Chưa thể",rejected)
        self.assertEqual(env.call.await_count,2)
        await d.call("gui",{"operation":"click","x":65,"y":103})
        self.assertEqual(env.call.await_count,3)

    async def test_web_session_already_loaded(self):
        env=Container(N(),"Web")
        env.shell=AsyncMock()
        env.web_helper=True
        self.assertIn("tự động",await env.call("shell",{"command":"cat /app/.session"}))
        env.shell.assert_not_called()

    def test_dynamic_id_example(self):
        sample="Check REF-20 and REF-12. "+chr(96)*3+'json\n{"REF-...":{"value":0}}\n'+chr(96)*3
        env=Container(N(),sample+" Ghi /app/output/answer.json")
        self.assertEqual(env.report_keys,{"REF-20":dict,"REF-12":dict})
