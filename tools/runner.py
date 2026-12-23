"""Run the official CLI without ever submitting a file to the portal."""
import argparse
from pathlib import Path
import re, os, sys, shutil, subprocess, json, tempfile, time
import contextlib
from connect import get_key, write_config
from metrics import inspect_job, summary, load_index

BASE=Path(__file__).resolve().parents[1]
KIT=BASE/"kit"
JOBS=KIT/"jobs"
AGENT="braindead.agent:BrainDead"
os.environ.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8",HARBOR_TELEMETRY="0",LITELLM_LOCAL_MODEL_COST_MAP="True")
os.environ['PATH']=str(Path(sys.executable).parent)+os.pathsep+os.environ.get("PATH","")


def cli(*args):
    # Credentials are only ever handed to the official CLI via a file.
    return subprocess.run([sys.executable,"-m","track2",*map(str,args)],cwd=KIT).returncode


def check_kernel():
    from harbor.environments.docker.docker import DockerEnvironment
    if not DockerEnvironment._egress_control_kernel_support():
        raise SystemExit("Docker không hỗ trợ lọc mạng của Harbor hoặc image kiểm tra chưa sẵn sàng.")
    print("Harbor kernel probe OK",flush=True)


def rows(job):
    index=load_index(KIT)
    values=inspect_job(job,index)
    print(summary(values,index),flush=True)
    return values


def pack(batch):
    values=rows(JOBS/batch)
    if len(values)!=100 or len({r.task for r in values})!=100 or any(
        r.split!="public" or r.status!="recorded" or r.checksum!="match" for r in values):
        raise SystemExit("Batch cần kiểm tra. Chưa đóng gói tự động.")
    from harbor.models.trajectories.trajectory import Trajectory
    logs=list((JOBS/batch).glob("*/agent/trajectory.json"))
    if len(logs)!=100:
        raise SystemExit("Thiếu trajectory.")
    for trace in logs:
        doc=Trajectory.model_validate_json(trace.read_bytes())
        calls=[s for s in doc.steps if s.source=="agent"]
        if not calls or not all(s.extra and s.extra.get("response_id") for s in calls):
            raise SystemExit("Thiếu mã phản hồi.")
    sys.path.insert(0, str(KIT))
    from braindead import __version__
    if cli("submit","pack",batch,"--harness-version",__version__):
        raise SystemExit("Kit từ chối đóng gói.")
    print("Gói cục bộ đã tạo. Chưa gửi bài.",flush=True)


@contextlib.contextmanager
def configuration(source):
    path=KIT/".env.team"
    created=False
    try:
        if source:
            value=get_key(source)
            was_present=path.exists()
            write_config(value,path)
            created=not was_present
        if not path.is_file():
            raise SystemExit("Thiếu --keys hoặc kit/.env.team")
        yield
    finally:
        if created and path.is_file():
            path.unlink()


def main():
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=("check","oracle","examples","public","resume","pack","all"))
    p.add_argument("--keys",type=Path)
    p.add_argument("--id",default="bd01")
    p.add_argument("-n",type=int,default=1)
    args=p.parse_args()
    if not 1<=args.n<=8 or not re.fullmatch("[A-Za-z0-9_-]{1,32}",args.id):
        p.error("Kiểm tra số luồng và mã batch.")
    stage=args.stage
    if stage!="pack":
        check_kernel()
    tag=args.id
    if stage in ("oracle","all"):
        if cli("run","-p","tasks/examples/d2.tra-nhieu-ma.s0004","-a","oracle","--job-name",tag+"_oracle"):
            raise SystemExit("Không chạy được oracle.")
        records=rows(JOBS/(tag+"_oracle"))
        if len(records)!=1 or records[0].reward!=1:
            raise SystemExit("Oracle không đạt 1.0, cần kiểm tra môi trường.")
        if stage=="oracle":return
    with configuration(args.keys):
        if stage in ("check","all","public","examples"):
            if cli("doctor"): raise SystemExit("Chưa qua doctor.")
            if stage=="check":return
        flags=["--agent-import-path",AGENT,"-n",str(args.n)]
        if stage in ("examples","all"):
            if cli("run","-p","tasks/examples","--job-name",tag+"_examples",*flags):
                raise SystemExit("Lỗi chạy bài mẫu.")
            values=rows(JOBS/(tag+"_examples"))
            if len(values)!=6 or any(r.reward is None or r.status!="recorded" for r in values):
                raise SystemExit("Chưa có điểm của đủ sáu bài mẫu.")
            if stage=="examples":return
            if not any(r.reward>0 for r in values):
                raise SystemExit("Chưa có bài mẫu đạt điểm, kiểm tra agent trước khi chạy 100 bài.")
        if stage in ("public","all"):
            if cli("batch","run","--batch-id",tag,*flags):raise SystemExit("Batch gặp lỗi. Kiểm tra trước khi resume.")
        if stage=="resume" and cli("batch","resume",tag):
            raise SystemExit("Không thể tiếp tục batch.")
        pack(tag)


if __name__=="__main__":
    main()
