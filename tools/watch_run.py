"""Run only failed gateway examples, then one public batch using the official CLI.

Windows may sleep again automatically once this process exits. No power setting
is modified. The live report is outside the jobs directory and holds counts only.
"""
from pathlib import Path
from datetime import datetime
import argparse
import ctypes
import os
import shutil
import threading
import time
import re

from metrics import inspect_job, load_index, export_csv, read
from runner import BASE, JOBS, KIT, AGENT, check_kernel, cli, configuration, pack

INDEX=load_index(KIT)


def states(name):
    try:
        return inspect_job(JOBS/name,INDEX)
    except (OSError, ValueError):
        return []


def good(row):
    return (row.status=="recorded" and row.checksum=="match" and
            row.trajectory=="present" and (row.split=="public" or row.reward is not None))


def execute(samples,batch,keys,n):
    reports=BASE/"reports"
    reports.mkdir(exist_ok=True)
    progress=reports/(batch+"-status.txt")
    retry=batch+"_examples"
    if (JOBS/batch).exists() or (JOBS/retry).exists() or progress.exists():
        raise SystemExit("Choose a new ID before the first run. To continue a public batch use runner.py resume.")
    original=states(samples) if samples else []
    expected={task for task,(split,_) in INDEX.items() if split=="examples"}
    if samples and (len(original)!=6 or {r.task for r in original}!=expected):
        raise SystemExit("Missing sample records.")
    failures=[r for r in original if not good(r)]
    if any(r.status!="gateway" or r.checksum!="match" for r in failures):
        raise SystemExit("Non-gateway issue. Inspect examples first.")
    updated={r.task:r for r in original}
    stop=threading.Event()
    phase="Kiểm tra Docker"
    result="Đang chạy"
    def report():
        samples_now=dict(updated)
        recent = states(retry)
        recent_names = {r.task for r in recent}
        samples_now.update((r.task,r) for r in recent)
        public=states(batch)
        free=[round(shutil.disk_usage(d).free/2**30,2) for d in ("C:/","D:/")] if os.name=="nt" else []
        text=[f"VNPT AI Hackathon 2026 | Track 2 | {batch}",
              f"{datetime.now():%d/%m/%Y %H:%M:%S} | {result} | {phase}",
              f"Ổ C, D còn trống (GiB) {free}",
              "",f"Bài mẫu có điểm {sum(good(r) for r in samples_now.values())}/6"]
        if not samples:
            text[-1]="Chỉ chạy public. Kết quả mẫu có trong báo cáo riêng."
        for k,r in sorted(samples_now.items()):
            state = r.reward if good(r) else "đang xử lý" if r.status == "invalid_result" else r.status
            text.append(f"{k}  {state}  ({retry if k in recent_names else samples})")
        counts=sum(good(r) for r in public)
        text.extend(["",f"Public có bản ghi hợp lệ sơ bộ {counts}/100",
                     f"Đang hoặc đã khởi tạo {len(public)} lượt",
                     f"Token trong các bản ghi public hiện có {sum((r.prompt_tokens or 0)+(r.completion_tokens or 0) for r in public):,}",
                     "Các bài public chỉ có điểm sau khi BTC chấm. Chưa gửi bài."])
        for r in public:
            if not good(r):
                text.append(f"{r.task}  {r.status if r.status!='invalid_result' else 'đang xử lý'}")
        temp=progress.with_suffix(".tmp")
        temp.write_text("\n".join(text)+"\n",encoding="utf-8-sig")
        temp.replace(progress)
    def safe_report():
        try: report()
        except (OSError,ValueError,RuntimeError): pass
    def monitor():
        while not stop.wait(20):
            safe_report()
    retry_names=set()
    safe_report()
    observer=threading.Thread(target=monitor,daemon=True)
    observer.start()
    set_state=ctypes.windll.kernel32.SetThreadExecutionState if os.name=="nt" else None
    if set_state: set_state(ctypes.c_uint(0x80000001))
    try:
        check_kernel()
        with configuration(keys):
            phase="Kiểm tra API"
            if cli("doctor"): raise RuntimeError("Doctor failed")
            flags=["--agent-import-path",AGENT,"-n",str(n)]
            if failures:
                phase="Chạy lại bài mẫu gặp lỗi API"
                filters=[]
                for r in failures:
                    filters+=["-i","*"+r.task]
                safe_report()
                rc=cli("run","-p","tasks/examples","--job-name",retry,*flags,*filters)
                recovered=states(retry)
                retry_names={r.task for r in recovered}
                if rc or retry_names!={r.task for r in failures} or not all(good(r) for r in recovered):
                    raise RuntimeError("Check retried examples")
                updated.update((r.task,r) for r in recovered)
            if samples and (not all(good(r) for r in updated.values()) or not any(r.reward>0 for r in updated.values())):
                raise RuntimeError("Sample scores missing")
            if samples: export_csv(reports/(batch+"-examples.csv"),JOBS/retry,list(updated.values()))
            phase="Chạy 100 bài public"
            safe_report()
            rc=cli("batch","run","--batch-id",batch,*flags)
            rows=states(batch)
            # Only the kit may resume a public job. It decides which trials are eligible.
            if (JOBS/batch/"config.json").exists() and (rc or len(rows)<100 or any(r.status in ("gateway","error","invalid_result","unfinished") for r in rows)):
                phase="Tiếp tục cùng batch bằng CLI của BTC"
                safe_report()
                time.sleep(45)
                rc=cli("batch","resume",batch)
                rows=states(batch)
            if rows:
                export_csv(reports/(batch+"-public.csv"),JOBS/batch,rows)
            if rc or len(rows)!=100 or not all(good(r) for r in rows):
                raise RuntimeError("Check public batch before packing")
            phase="Kiểm tra và đóng gói"
            safe_report()
            pack(batch)
            phase="Đã đóng gói tại máy"
            result="Hoàn thành"
    except BaseException as exc:
        result="Cần kiểm tra "+type(exc).__name__
        raise
    finally:
        stop.set()
        observer.join()
        safe_report()
        if set_state: set_state(ctypes.c_uint(0x80000000))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--samples")
    parser.add_argument("--id",required=True)
    parser.add_argument("--keys",type=Path,default=Path.home()/"Downloads"/"api-keys.json")
    parser.add_argument("-n",type=int,default=2)
    args=parser.parse_args()
    if not all(re.fullmatch("[A-Za-z0-9_-]{1,30}",v) for v in [args.samples or "public",args.id]) or not 1<=args.n<=3:
        parser.error("Invalid batch or concurrency")
    execute(args.samples,args.id,args.keys,args.n)
