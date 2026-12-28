import unittest, tempfile, json, sys
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead.engine import Engine, compact, unpack
from braindead.actions import Container, targets

MODELS = ["vnptai-hackathon-2026/v-"+s for s in ("swift","pro","flash")]


def resp(tool=None, args=None, rid="ref"):
    calls=[] if tool is None else [N(id="t1",function=N(name=tool,arguments=args))]
    return N(id=rid,choices=[N(finish_reason="tool_calls" if calls else "stop",
        message=N(content=None if calls else "OK",tool_calls=calls))],
        usage=N(prompt_tokens=5,completion_tokens=4))


def result(stdout="x"):
    return N(stdout=stdout,stderr="",return_code=0)


class EngineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.create=AsyncMock()
        self.env=N(exec=AsyncMock(return_value=result()))
        self.client=N(chat=N(completions=N(create=self.create)))

    def engine(self,**kw):
        return Engine(client=self.client,environment=self.env,context=N(),secret="SECRET_1234",
            logs=self.folder,models=kw.pop("models",MODELS),instruction=kw.pop("instruction","Ghi /app/output/answer.json"),**kw)

    async def test_malformed_calls_then_success(self):
        self.create.side_effect=[resp(),resp("shell","{oops"),resp("python",'{"code":"print(23)"}'),
            resp("finish",'{"summary":"done"}',"ok1")]
        self.env.exec.side_effect=[result("SECRET_1234"),result("OUTPUT_OK")]
        engine=self.engine()
        await engine.run()
        t=(self.folder/"trajectory.json").read_text(encoding="utf8")
        self.assertNotIn("SECRET_1234",t)
        record=json.loads(t)
        self.assertEqual(record["steps"][-1]["extra"]["response_id"],"ok1")
        self.assertEqual(record["extra"]["status"],"finished")
        self.assertEqual(record["final_metrics"]["total_prompt_tokens"],20)
        self.assertEqual(self.env.exec.await_count,2)
        self.assertEqual(self.create.await_args_list[1].kwargs["model"],MODELS[1])
        self.assertFalse(self.create.await_args.kwargs["stream"])

    async def test_none_response_stops_cleanly_without_attribute_error(self):
        self.create.side_effect=[None]
        engine=self.engine()
        await engine.run()
        record=json.loads((self.folder/"trajectory.json").read_text(encoding="utf8"))
        self.assertEqual(record["extra"]["status"],"time_budget")
        self.assertTrue(record["extra"].get("model_timeout"))

    async def test_transient_401_none_key_retries_but_real_401_fails_fast(self):
        import time
        from unittest.mock import patch
        class AuthErr(Exception):
            status_code=401
        ok_resp=resp("finish",'{"summary":"ok"}',"ok401")
        self.create.side_effect=[AuthErr("Incorrect API key provided: none"),ok_resp]
        engine=self.engine()
        engine.deadline=time.monotonic()+120
        with patch("braindead.engine.asyncio.sleep",new=AsyncMock()):
            got=await engine.complete({"model":MODELS[0],"messages":[]})
        self.assertIs(got,ok_resp)
        self.assertEqual(self.create.await_count,2)

        self.create.reset_mock()
        self.create.side_effect=[AuthErr("Invalid API key sk-bad")]
        with self.assertRaises(AuthErr):
            await engine.complete({"model":MODELS[0],"messages":[]})
        self.assertEqual(self.create.await_count,1)

    async def test_d3_valid_structure_loop_nudges_finish(self):
        self.create.side_effect=[
            resp("python",'{"code":"print(1)"}'),
            resp("python",'{"code":"print(2)"}'),
            resp("finish",'{"summary":"done"}',"ok_nudge"),
        ]
        self.env.exec.side_effect=[result("1"),result("2"),result('{"ok":1}'),result("OUTPUT_OK")]
        engine=self.engine()
        engine.delivery.checked="valid_structure"
        await engine.run()
        record=json.loads((self.folder/"trajectory.json").read_text(encoding="utf8"))
        self.assertEqual(record["extra"]["status"],"finished")
        last_msgs=self.create.await_args_list[-1].kwargs["messages"]
        self.assertTrue(any("valid_structure" in str(m.get("content","")) for m in last_msgs))

    def test_compact_prunes_old_images_and_bulky_tools_but_keeps_errors(self):
        from braindead.engine import compact
        img={"type":"image_url","image_url":{"url":"data:image/png;base64,AAA"}}
        long_ok="A"*4000
        long_err="Chưa thực hiện. "+"E"*4000
        hist=[
            [{"role":"tool","content":[{"type":"text","text":"old pic"},img]}],
            [{"role":"tool","content":long_ok}],
            [{"role":"tool","content":long_err}],
            [{"role":"tool","content":"turn3"}],
            [{"role":"tool","content":"turn4"}],
            [{"role":"tool","content":"turn5"}],
            [{"role":"tool","content":[{"type":"text","text":"new pic"},img]}],
        ]
        out=compact(hist,limit=999999,keep_images=4)
        self.assertIn("[ảnh lượt cũ đã ẩn]",str(out[0]["content"]))
        self.assertIn("[đã rút gọn]",out[1]["content"])
        self.assertLess(len(out[1]["content"]),1500)
        self.assertEqual(out[2]["content"],long_err)
        self.assertIsInstance(out[-1]["content"],list)

    async def test_v211_raw_gui_redirect_to_work_queue_and_schema_error_detail(self):
        c=Container(self.env,"test")
        msg=await c.call("shell",{"bad_key":1})
        self.assertIn("thiếu command",msg)
        self.assertIn("thừa bad_key",msg)
        # Minimal schema without 'required' or 'properties' keys must not raise KeyError
        c.by_name["minimal_tool"]={}
        msg2=await c.call("minimal_tool",{"x":1})
        self.assertIn("Sai công cụ hoặc tham số",msg2)

    async def test_guardrails(self):
        c=Container(self.env,"test")
        for tool, args in [("shell",{"command":"cat /tests/x"}),("view_image",{"path":"/etc/name.png"}),
                           ("finish",{"summary":"test"}),("gui",{}),("python",{"code":"ok","extra":1})]:
            await c.call(tool,args)
        self.env.exec.assert_not_awaited()
        self.assertFalse(c.finished)

    async def test_finish_checks_real_output(self):
        c=Container(self.env,"ghi /app/output/abc.xlsx")
        self.env.exec.side_effect=[result("hello"),result("missing file")]
        await c.call("python",{"code":"print(3)"})
        await c.call("finish",{"summary":"done"})
        self.assertFalse(c.finished)

    async def test_time_limit(self):
        e=self.engine(budget=1)
        await e.run()
        self.create.assert_not_awaited()
        self.assertEqual(e.trace["extra"]["status"],"time_budget")

    def test_allowlist(self):
        for ms in ([],["outside"],MODELS+["other"]):
            with self.assertRaises(ValueError):
                self.engine(models=ms)

    def test_prune(self):
        turns=[[{"role":"assistant","content":str(i)},{"role":"tool","content":[{"type":"image_url","image_url":{"url":"img"}}]}] for i in range(6)]
        a=compact(turns)
        self.assertEqual(len(a)%2,0)
        self.assertEqual(sum(isinstance(x["content"],list) for x in a),2)
        self.assertIsInstance(turns[0][1]["content"],list)
        self.assertIsNone(unpack("[]"))

    def test_paths(self):
        self.assertEqual(targets("Ghi /app/output/test.csv và /app/output/etc/"),["/app/output/etc/","/app/output/test.csv"])
        self.assertFalse(targets("không ghi vào /app/output/"))
        tasks=Path(__file__).resolve().parents[1]/"kit"/"tasks"/"public"
        if not tasks.exists():
            self.skipTest("needs public kit")
        names=[targets(i.read_text(encoding="utf8")) for i in tasks.glob("*/instruction.md")]
        self.assertEqual(len(names),100)
        self.assertEqual(sum(map(bool,names)),92)
        self.assertEqual(sum(len(v)==2 for v in names),16)

    async def test_image(self):
        c=Container(self.env,"picture")
        self.env.exec.return_value=result("IMAGE:png:YWJj")
        image=await c.call("view_image",{"path":"/app/files/abc.png"})
        self.assertEqual(image[0]["image_url"]["url"],"data:image/png;base64,YWJj")

    async def test_rate_limit_preserves_tool_state(self):
        from unittest.mock import patch
        exc=RuntimeError("rate limit")
        exc.status_code=429
        exc.response=N(headers={"retry-after":"8"})
        self.create.side_effect=[resp("shell",'{"command":"echo test"}'), exc, exc,
                                 resp("finish",'{"summary":"ok"}',"done")]
        self.env.exec.return_value=result("ok")
        engine=self.engine(instruction="check")
        with patch("braindead.engine.request_slot", new_callable=AsyncMock), patch("braindead.engine.asyncio.sleep", new_callable=AsyncMock) as sleep:
            await engine.run()
            self.assertEqual([c.args[0] for c in sleep.await_args_list],[8,12])
        self.assertEqual(engine.trace["extra"]["status"],"finished")
        self.assertEqual(len(engine.trace["steps"]),4)
        self.assertEqual(self.env.exec.await_count,1)

    async def test_rate_limit_respects_deadline(self):
        exc=RuntimeError("rate limit")
        exc.status_code=429
        exc.response=N(headers={"retry-after":"700"})
        self.create.side_effect=exc
        with self.assertRaises(RuntimeError):
            await self.engine(instruction="check").run()
        self.create.assert_awaited_once()

    async def test_shared_request_slot_and_deadline(self):
        from unittest.mock import patch
        import asyncio, time
        from braindead.engine import request_slot, _NEXT_CALL, _INTERVAL
        with patch("braindead.engine.asyncio.sleep",new_callable=AsyncMock) as delay:
            await request_slot(time.monotonic()+60)
            first=_NEXT_CALL[asyncio.get_running_loop()]
            await request_slot(time.monotonic()+60)
            self.assertAlmostEqual(_NEXT_CALL[asyncio.get_running_loop()]-first,_INTERVAL)
            delay.assert_awaited_once()
            with self.assertRaises(TimeoutError):
                await request_slot(time.monotonic()+3)

    async def test_public_fast_step_limit(self):
        from unittest.mock import patch
        self.create.side_effect=[resp("shell",json.dumps({"command":f"echo {i}"}),f"r{i}") for i in range(25)]
        engine=self.engine(instruction="check")
        with patch("braindead.engine.request_slot",new_callable=AsyncMock):
            await engine.run()
        self.assertEqual(self.create.await_count,24)
        self.assertEqual(engine.trace["extra"]["status"],"step_budget")
        self.assertEqual(len([s for s in engine.trace["steps"] if s["source"]=="agent"]),24)

    async def test_repeat_skipped_without_reexecuting(self):
        from unittest.mock import patch
        self.create.side_effect=[resp("python",'{"code":"print(1)"}') for i in range(2)]+[
            resp("finish",'{"summary":"done"}')]
        engine=self.engine(instruction="read data")
        with patch("braindead.engine.request_slot",new_callable=AsyncMock):
            await engine.run()
        self.assertEqual(self.env.exec.await_count,1)
        p=self.create.await_args_list[-1].kwargs
        self.assertTrue(p["model"].endswith("/v-flash"))
        self.assertEqual(sum(m["role"]=="assistant" for m in p["messages"]),1)
        self.assertEqual(engine.trace["extra"]["status"],"finished")

    def test_invoice_image_history(self):
        turns=[[{"role":"assistant","content":str(i)},{"role":"tool","content":[{"type":"image_url","image_url":{"url":"img"}}]}] for i in range(7)]
        self.assertEqual(sum(isinstance(m["content"],list) for m in compact(turns,52000,keep_images=9)),7)

    async def test_review_has_own_context_and_shared_turn_budget(self):
        from unittest.mock import patch
        from braindead.shop import Workflow
        prompt="Lưu /app/output/a.json"
        e=self.engine(instruction=prompt,max_steps=4)
        plan={"REQ-8":{"items":[["P-11",45000,"Hàng lỗi"]],"reason":None}}
        proof=dict(ready=True,evidence="Quy chế cho phép xử lý mã REQ-8",decision_json=json.dumps(plan))
        e.env.prepare=AsyncMock(return_value="")
        wf=Workflow(e.delivery)
        wf.spec=dict(kind="refund",rules=["policy.pdf"])
        wf.kind="refund"
        wf.data=dict(records={"REQ-8":dict(order="Hàng P-11")},policy="Hoàn do Hàng lỗi.")
        wf.active=True
        async def start(web):
            e.delivery.workflow=wf
            e.env.tools.append(wf.tool)
            return []
        e.delivery.start=start
        async def save(plan):
            e.env.acted=True
            wf.done=True
            return "Đã lưu JSON"
        e.delivery.write_json=AsyncMock(side_effect=save)
        wf.run=AsyncMock(return_value={"verified":["REQ-8"]})
        e.gate.read_report=AsyncMock(return_value=json.dumps(dict(refund_vnd=45000,status="DONE",reason_code=None)))
        e.env.check_outputs=AsyncMock(return_value="OUTPUT_OK")
        self.create.side_effect=[
            resp("settle_requests",json.dumps(dict(plan_json=json.dumps(plan),explanation="SOLVER_NOTE")),"b"),
            resp("derive_decision",json.dumps(proof),"c")]
        with patch("braindead.engine.request_slot",new_callable=AsyncMock):
            await e.run()
        self.assertEqual(e.trace["extra"]["status"],"finished")
        self.assertEqual(e.trace["extra"]["audit"]["approved"],1)
        self.assertEqual(e.trace["final_metrics"]["total_prompt_tokens"],10)
        self.assertEqual(self.create.await_count,2)
        self.assertTrue(e.trace["extra"]["planning"]["local_plan"])
        self.assertTrue(e.trace["extra"]["local_completion"])
        e.env.check_outputs.assert_awaited_once()
        independent=self.create.await_args_list[1].kwargs
        self.assertEqual(len(independent["messages"]),2)
        self.assertEqual([t["function"]["name"] for t in independent["tools"]],["derive_decision"])
        self.assertNotIn("NOTE",str(independent))
        self.assertNotIn("45000",str(independent))
        wf.run.assert_awaited_once_with(plan)

    async def test_malformed_review_never_triggers_write(self):
        from unittest.mock import patch
        e=self.engine(instruction="Kiểm tra trang .session",max_steps=3)
        e.env.prepare=AsyncMock(return_value="")
        e.delivery.start=AsyncMock(return_value=[])
        e.env.shell=AsyncMock(return_value="sent")
        self.create.side_effect=[
            resp("python",'{"code":"submit()"}'),
            resp("audit_decision",'{"verdict":"match"}'),
            resp("finish",'{"summary":"done"}')]
        with patch("braindead.engine.request_slot",new_callable=AsyncMock),patch(
                "braindead.engine.prepare_web",new=AsyncMock(return_value="Page")):
            await e.run()
        self.assertEqual(e.trace["extra"]["audit"]["conflict"],1)
        self.assertEqual(e.trace["extra"]["status"],"step_budget")
        e.env.shell.assert_not_awaited()
