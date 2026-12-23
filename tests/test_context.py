"""Multi-image observations must not expand indefinitely or repeat an operation."""
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
from braindead.engine import Engine,compact,context_error

class LongInput(Exception):
    status_code=500

def group(n):
    return [{"type":"text","text":"item-"+str(n)}]+[
        {"type":"image_url","image_url":{"url":f"img-{n}-{j}"}} for j in range(4)]

def images(messages):
    return [part["image_url"]["url"] for m in messages if isinstance(m["content"],list)
            for part in m["content"] if part.get("type")=="image_url"]

class ContextTests(unittest.IsolatedAsyncioTestCase):
    def test_batches_count_images_not_lists(self):
        history=[[dict(role="assistant",content="call"),dict(role="tool",content=group(i))] for i in range(5)]
        kept=compact(history,60000,8)
        self.assertEqual(images(kept),images(history[-2]+history[-1]))
        self.assertIn("item-0",str(kept))
        self.assertEqual(len(images(compact(history,18000,2))),4)
        self.assertFalse(images(compact(history,18000,0)))
        self.assertEqual(len(images(sum(history,[]))),20)

    async def test_context_500_trims_without_replaying_operations(self):
        overflow=LongInput("Input length (67578) exceeds model's maximum context length (65536).")
        self.assertTrue(context_error(overflow))
        self.assertFalse(context_error(LongInput("upstream unavailable")))
        frames=[]
        def response(fn,args):
            call=NS(id=fn,function=NS(name=fn,arguments=json.dumps(args)))
            return NS(id=fn,choices=[NS(finish_reason="tool_calls",message=NS(content="",tool_calls=[call]))],
                      usage=NS(prompt_tokens=32,completion_tokens=4))
        async def reply(**args):
            frames.append(args["messages"])
            if len(frames)<6:return response("python",{"code":"print("+str(len(frames))+")"})
            if len(frames)==6:raise overflow
            return response("finish",{"summary":"done"})
        client=NS(chat=NS(completions=NS(create=reply)))
        with tempfile.TemporaryDirectory() as tmp:
            e=Engine(client=client,models=["vnptai-hackathon-2026/v-pro"],environment=NS(),context=NS(),
                     logs=Path(tmp),instruction="Kiểm tra")
            e.env.acted=True
            e.env.shell=AsyncMock(return_value="a"*5500)
            with patch("braindead.engine.request_slot",new_callable=AsyncMock):
                await e.run()
            self.assertEqual(e.env.shell.await_count,5)
            self.assertLess(len(str(frames[6])),len(str(frames[5])))
            self.assertTrue(e.trace["extra"]["context_compacted"])
            self.assertEqual(e.trace["extra"]["status"],"finished")
