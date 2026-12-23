"""Network-isolated synthetic tests. No team key, jobs, API or scored tasks."""
import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, patch

from smoke import Synthetic
from braindead.engine import Engine
from braindead.actions import Container
from harbor.models.trajectories.trajectory import Trajectory

DESKTOP="vnptaihackathon/track2-gui-desktop@sha256:555266862c2a2291fb9d9e7d0d26290309a4fa482238f463eaa139b390af3fcc"


class BlankDesktop(Synthetic):
    def __enter__(self):
        self.name="bd-desktop-"+uuid.uuid4().hex[:10]
        r=self.docker("run","--rm","-d","--network","none","--memory","700m","--cpus","1",
            "--add-host","gui.local:127.0.0.1","--env","ENV_TOKEN=test-only-local",
            "--name",self.name,DESKTOP)
        if r.returncode: raise RuntimeError("Blank desktop launch failed")
        return self


async def desktop():
    with BlankDesktop() as sandbox:
        status=await sandbox.exec("""mkdir -p /app && printf test-only-local >/app/.gui_token &&
python3 - <<'PY'
import time,urllib.request
for _ in range(25):
    try:
        with urllib.request.urlopen("http://gui.local:8000/healthz",timeout=1) as r:
            assert r.status==200
            break
    except OSError:
        time.sleep(1)
else:
    raise RuntimeError("Test desktop not ready")
PY""",35)
        assert status.return_code==0, "Cannot talk to blank desktop"
        env=Container(sandbox, "Desktop at http://gui.local:8000")
        operations=[
            ("screenshot",{}), ("click",dict(x=650,y=500)), ("double_click",dict(x=640,y=510)),
            ("scroll",dict(x=640,y=510,amount=2)), ("key",dict(key="Tab")),
            ("key",dict(key="ctrl+a")), ("drag",dict(x=640,y=510,x2=640,y2=506)),
            ("type",dict(text="demo")), ("wait",{})]
        for op,args in operations:
            result=await env.call("gui",dict(operation=op,**args))
            assert isinstance(result,list) and result[-1]["image_url"]["url"].startswith("data:image/"), (op,str(result)[:120])
            assert "test-only-local" not in str(result)
            print("OK",op)
    print("Desktop passed",len(operations))


def response(name,args,i):
    tool=N(id=f"c{i}",function=N(name=name,arguments=json.dumps(args)))
    message=N(content="",tool_calls=[tool])
    return N(id=f"fake-{i}",choices=[N(finish_reason="tool_calls",message=message)],
            usage=N(prompt_tokens=12,completion_tokens=2))


async def recovery():
    with Synthetic() as sandbox, tempfile.TemporaryDirectory() as tmp:
        expected={"tong":3990}
        instruction="Ghi tổng số tiền theo dữ liệu trong đề vào /app/output/answer.json"
        client=N(chat=N(completions=N(create=AsyncMock())))
        model=client.chat.completions.create
        model.side_effect=[response("python",{"code":f"print({i})"},i) for i in range(22)] + [
            response("write_json",{"json_text":""},22),
            response("write_json",{"json_text":json.dumps(expected)},23)]
        engine=Engine(client=client,models=["vnptai-hackathon-2026/v-swift"],logs=Path(tmp),
            environment=sandbox,context=N(),instruction=instruction)
        with patch("braindead.engine.request_slot",new_callable=AsyncMock):
            await engine.run()
        assert model.await_count==24
        assert all({t["function"]["name"] for t in c.kwargs["tools"]}=={"python","write_json"}
                   for c in model.await_args_list[-4:-2])
        assert all([t["function"]["name"] for t in c.kwargs["tools"]]==["write_json"]
                   for c in model.await_args_list[-2:])
        check=await sandbox.exec("cat /app/output/answer.json",8)
        assert check.return_code==0 and json.loads(check.stdout)==expected
        t=Trajectory.model_validate_json((Path(tmp)/"trajectory.json").read_bytes())
        assert t.extra["output_check"]=="valid_structure" and t.extra["status"]=="step_budget"
        print("Passed 24-step synthetic recovery, real Docker file and ATIF checked")


async def main():
    await desktop()
    await recovery()


if __name__=="__main__":
    asyncio.run(main())

