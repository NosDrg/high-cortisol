"""Run a small explicit allowlist of distinct public examples. No batch, pack or upload."""
from pathlib import Path
import argparse, asyncio, json, os, re
from runner import AGENT, BASE, KIT, JOBS, cli, configuration, check_kernel


def selection(path):
    data = [s.strip() for s in path.read_text("utf-8-sig").splitlines() if s.strip()]
    known = json.loads((KIT/"CHECKSUMS.json").read_text("utf-8"))["public"]
    if not 1 <= len(data) <= 30 or any(
        not re.fullmatch(r"d[0-9]+\.[a-z0-9-]+\.s[0-9]+", x) or x not in known
        for x in data
    ) or len(set(data)) != len(data):
        raise ValueError("Cần 1–30 mã public chính xác, không lặp mã.")
    return data


def verify_filter(ids):
    from harbor.models.job.config import DatasetConfig
    dataset = DatasetConfig(path=KIT/"tasks"/"public", task_names=ids)
    cases = asyncio.run(dataset.get_task_configs(disable_verification=True))
    if sorted(x.path.name for x in cases) != sorted(ids):
        raise RuntimeError("Harbor không chọn chính xác danh sách thử.")
    print(f"Verified filter: {len(ids)} tasks, {len({k.rsplit('.',1)[0] for k in ids})} families.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", type=Path, required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--keys", type=Path)
    parser.add_argument("--parallel", type=int, choices=(1,2,3), default=2, help="Concurrent trials in this isolated probe.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--general-only", action="store_true", help="Use only generic tools for every selected case.")
    args = parser.parse_args()
    agent="braindead.agent:GeneralBrainDead" if args.general_only else AGENT
    if not re.fullmatch(r"probe_[a-zA-Z0-9_]{1,22}", args.id) or (JOBS/args.id).exists():
        parser.error("Dùng mã thử nghiệm mới, bắt đầu bằng probe_.")
    ids = selection(args.only)
    verify_filter(ids)
    if args.dry_run:
        return
    if not args.keys or not args.keys.is_file() or (KIT/".env.team").exists():
        parser.error("Cần --keys và thư mục thử chưa có cấu hình phiên.")
    check_kernel()
    filters = [item for x in ids for item in ("-i", x)]
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        with configuration(args.keys):
            if cli("doctor"):
                raise SystemExit("Kiểm tra môi trường chưa đạt.")
            rc = cli("run", "-p", "tasks/public", "--job-name", args.id,
                     "--agent-import-path", agent, "-n", str(min(args.parallel,len(ids))), *filters)
    finally:
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    job = JOBS/args.id
    if job.is_dir():
        from coverage_report import audit, write_report
        rows = audit(job, only=set(ids))
        write_report(job, BASE/"reports"/args.id, rows)
        print("Checked:", len(rows), "Complete:", sum(r.status=="complete" for r in rows))
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
