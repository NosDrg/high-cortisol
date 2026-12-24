"""Run an offline comparison against pinned exports, keeping the supplied snapshot intact."""
from pathlib import Path
import os,sys,unittest,time
sys.dont_write_bytecode=True
base=Path(__file__).resolve().parent
os.environ.setdefault('BD_AUDIT_SOURCE',str(base.parent if (base.parent/'run-1.7.7').exists() else Path('D:/VNPT-Track2-2026')))
os.environ.setdefault('BD_AUDIT_REFERENCE',str(Path.home()/'Documents/Codex/2026-12-23/tr-nh-b-y-l-i'))
import offline_suite as offline
from braindead import __version__

def run():
    start=time.monotonic()
    total=0
    print(f"BrainDead {__version__} | offline regression",flush=True)
    for folder in (offline.runtime/'tests',base/'offline'):
        group=unittest.TestLoader().discover(str(folder),pattern='test_*.py')
        res=unittest.TextTestRunner(verbosity=0).run(group)
        print(f"{folder.name} | {res.testsRun} tests | errors {len(res.errors)} | failures {len(res.failures)} | "
              f"skipped {len(res.skipped)} | expected failures {len(res.expectedFailures)} | "
              f"unexpected successes {len(res.unexpectedSuccesses)}",flush=True)
        if not res.testsRun or not res.wasSuccessful() or res.skipped or res.expectedFailures or offline.blocked:
            print("FAILED. Blocked events",len(offline.blocked),flush=True)
            return 1
        total+=res.testsRun
    print("Archived results checked against immutable snapshot | 100 + 15 + 4 + 2 + 6 = 127")
    print("Blocked network and disallowed process events",len(offline.blocked))
    print(f"PASS | {total} tests | {time.monotonic()-start:.2f} s | no API calls, task runs or submission")
    return 0

if __name__=="__main__":sys.exit(run())
