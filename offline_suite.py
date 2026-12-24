"""Run synthetic unit tests only. No runtime tools, browser or remote requests."""
from pathlib import Path
import os, sys, unittest, subprocess
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
ref=Path(os.environ.get('BD_AUDIT_REFERENCE',str(Path.home()/'Documents/Codex/2026-12-23/tr-nh-b-y-l-i')))
runtime=ROOT if (ROOT/'kit/braindead').exists() else ref/'work/v185'
sys.path[:0]=[str(ROOT),str(runtime),str(runtime/'kit')]
sys.dont_write_bytecode=True
os.environ.update(HARBOR_TELEMETRY="0", LITELLM_LOCAL_MODEL_COST_MAP="True")
blocked=[]
def offline(event,args):
    # Windows asyncio uses a loopback socketpair for its private wakeup pipe.
    if event=="socket.connect" and isinstance(args[1],tuple) and args[1][0] in {"127.0.0.1","::1"} and sys._getframe(1).f_code.co_name in {"_fallback_socketpair","socketpair"}:
        return
    if event in {"socket.getaddrinfo","socket.connect","socket.sendto","urllib.Request","http.client.connect","os.system"}:
        blocked.append(event)
        raise RuntimeError("Offline test blocked "+event)
    if event == "subprocess.Popen":
        # One installed unit test checks its own interpreter's image renderer.
        cmd=args[1]
        allowed=[sys.executable,"-I","-B","-c",'from PIL import Image,ImageFont;print(Image.new("RGB",(5,2)).width)']
        if args[0] not in (None,sys.executable) or cmd not in (allowed,subprocess.list2cmdline(allowed)):
            blocked.append(event)
            raise RuntimeError("Offline test blocked spawning a process")
sys.addaudithook(offline)
if __name__=="__main__":
    folder=sys.argv[1] if len(sys.argv)>1 else 'tests'
    if folder not in {'offline','tests'}:raise SystemExit('Use offline or tests')
    suite=unittest.defaultTestLoader.discover(str((ROOT if folder=='offline' else runtime)/folder),pattern="test_*.py")
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    print("Offline test audit",len(blocked),"blocked network or process attempts.")
    raise SystemExit(0 if result.wasSuccessful() and not blocked else 1)
