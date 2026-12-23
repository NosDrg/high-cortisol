"""Independent integration test on synthetic input, never a public/test submission.
No host binds, no Docker socket in sandbox, no network inside the throwaway container.
"""
import asyncio, json, subprocess, sys, tempfile, uuid, os
from types import SimpleNamespace
from pathlib import Path

from connect import get_key, URL, MODELS
from openai import AsyncOpenAI
import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"kit"))
from braindead.engine import Engine

BASE="vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"

class Synthetic:
    def __init__(self):
        self.name="t2-smoke-"+uuid.uuid4().hex[:10]
    def docker(self,*args,timeout=50):
        return subprocess.run(["docker",*args],capture_output=True,timeout=timeout,encoding="utf8",errors="replace")
    async def exec(self,command,timeout_sec):
        r=await asyncio.to_thread(self.docker,"exec",self.name,"sh","-c",command,timeout=timeout_sec)
        return SimpleNamespace(stdout=r.stdout,stderr=r.stderr,return_code=r.returncode)
    def __enter__(self):
        r=self.docker("run","--rm","-d","--network","none","--read-only","--cap-drop=ALL",
            "--security-opt=no-new-privileges","--user","65534:65534","--pids-limit=80","--cpus=1","--memory=512m",
            "--tmpfs","/tmp:rw,nosuid,size=96m","--tmpfs","/app:rw,nosuid,size=32m,mode=1777",
            "--name",self.name,BASE,"sleep","330")
        if r.returncode:raise RuntimeError(r.stderr[:300])
        return self
    def __exit__(self,*args):
        self.docker("stop","--time","1",self.name)

async def main():
    key=get_key(sys.argv[1])
    with Synthetic() as env,tempfile.TemporaryDirectory() as temp:
        setup=await env.exec("""mkdir -p /app/files /app/output
printf 'ma,sl,gia\nK1,3,1000\nK2,2,5000\nK3,1,990\n' >/app/files/bang.csv
convert -size 620x140 xc:white -fill black -font DejaVu-Sans -pointsize 48 -gravity center -annotate 0 'Ma can bo qua: K2' /app/files/note.png""",20)
        if setup.return_code:raise RuntimeError(setup.stderr[:350])
        instruction=("Đọc bảng /app/files/bang.csv, dùng view_image để xem mã cần bỏ qua trong ảnh /app/files/note.png. "
                     "Cộng tổng sl nhân gia các dòng còn lại. Ghi /app/output/answer.json chỉ có khóa tong là số nguyên đồng.")
        async with AsyncOpenAI(api_key=key,base_url=URL,max_retries=0,http_client=httpx.AsyncClient(follow_redirects=False)) as client:
            ctx=SimpleNamespace()
            en=Engine(client=client,models=MODELS,environment=env,instruction=instruction,logs=Path(temp),
                context=ctx,secret=key,budget=240,max_steps=10)
            try:
                await en.run()
            except Exception as e:
                print(type(e).__name__,getattr(e,"status_code",None))
                raise SystemExit(1)
            p=Path(temp)/"trajectory.json"
            assert key not in p.read_text(encoding="utf8")
            from harbor.models.trajectories.trajectory import Trajectory
            Trajectory.model_validate_json(p.read_bytes())
            print("Trace ATIF valid.",en.trace["extra"]["status"],ctx.n_input_tokens,ctx.n_output_tokens)
            steps=en.trace["steps"][2:]
            names=[a["function_name"] for s in steps for a in s.get("tool_calls",[])]
            print("Tools:",names)
            r=await env.exec("cat /app/output/answer.json",10)
            try:
                ok=json.loads(r.stdout)=={"tong":3990} and "view_image" in names and en.env.finished
            except ValueError:ok=False
            print("Synthetic test:", "PASS" if ok else "FAIL")
            if not ok:
                for s in steps:
                    print(s["extra"]["finish_reason"],str(s.get("observation",{}))[:240].replace(key,"[hidden]"))
                raise SystemExit(1)

if __name__=="__main__":
    asyncio.run(main())
