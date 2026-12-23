"""Local fixture in a disposable Docker container with network disabled."""
import asyncio, uuid
from smoke import Synthetic, BASE
from braindead.actions import Container
from braindead.web_session import prepare_web


class LocalFixture(Synthetic):
    def __enter__(self):
        self.name="t2-web-"+uuid.uuid4().hex[:10]
        r=self.docker("run","--rm","-d","--network","none","--memory","600m","--cpus","1",
                      "--add-host","shop.local:127.0.0.1","--add-host","other.local:127.0.0.1",
                      "--name",self.name,BASE,"sleep","180")
        assert r.returncode==0
        return self


SERVER = r"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host")!="shop.local:8080":
            Path("/tmp/unwanted").touch()
        if self.headers.get("Cookie")!="session=local-fixture-only":
            return self.send_error(403)
        page = '''<html><body>Đang tải ứng dụng...<script>
fetch('/load').then(r=>r.text()).then(s=>document.body.innerHTML=s)
fetch("http://other.local:8080/blocked")
</script></body></html>''' if self.path=="/" else '<button onclick="this.innerText=42">Rendered</button>'
        self.send_response(200)
        self.send_header("Content-Type","text/html;charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode())
    def log_message(self,*args):pass
    def do_POST(self):
        Path("/tmp/unwanted").touch()
        self.send_error(400)
ThreadingHTTPServer(("127.0.0.1",8080),Handler).serve_forever()
"""


async def main():
    with LocalFixture() as sandbox:
        setup=await sandbox.exec("mkdir -p /app; echo session=local-fixture-only > /app/.session; cat >/tmp/demo.py <<'PY'\n"+SERVER+"\nPY\npython3 /tmp/demo.py >/tmp/server.log 2>&1 </dev/null & sleep 0.5",8)
        assert not setup.return_code
        env=Container(sandbox,"http://shop.local:8080/ cookie /app/.session")
        prompt=await prepare_web(env)
        assert "local-fixture-only" not in prompt
        assert "bdbrowser" in prompt and "Rendered" in prompt, "Rendered landing text missing"
        opened=await env.call("python",{"code":"""import sys
sys.path.insert(0, "/tmp")
from bdbrowser import browser,text
with browser() as p:
    p.get_by_text("Rendered",exact=True).click()
    print(text(p))
"""})
        assert opened=="42", "Cannot read visible text after click"
        assert (await sandbox.exec("test ! -e /tmp/unwanted",5)).return_code==0
        print("OK rendered dynamic page, same-origin cookie, click and blocked external resource")


if __name__=="__main__":
    asyncio.run(main())
