"""Read-only diagnostics for Track 2. Run from the project root.

    python tools/metrics.py kit/jobs/NAME --csv reports/NAME.csv

Never exports response text, tool arguments, raw exceptions or untrusted job names.
A local count of tasks with result files is not a score or a submission check.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

SPLITS = ("public", "examples")
TASK_ID = re.compile(r"d\d+\.[a-z0-9-]+\.s\d+")
INFRA = {"ServiceUnavailableError", "InternalServerError", "APIConnectionError", "RateLimitError"}


@dataclass
class Row:
    split: str
    task: str
    status: str
    trajectory: str
    checksum: str
    reward: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    elapsed_s: float | None = None


def read(path):
    try:
        if path.is_file() and not path.is_symlink():
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            return obj if isinstance(obj, dict) else None
    except (OSError, ValueError, RecursionError):
        pass
    return None


def dictionary(obj):
    return obj if isinstance(obj, dict) else {}


def load_index(kit):
    data = read(kit / "CHECKSUMS.json") or {}
    if not all(isinstance(data.get(s), dict) and data[s] for s in SPLITS):
        raise ValueError("Thiếu danh mục bài trong CHECKSUMS.json của kit.")
    return {name: (s, checksum) for s in SPLITS for name, checksum in data[s].items()
            if TASK_ID.fullmatch(name) and isinstance(checksum, str)}


def count_tokens(trace, result):
    """Prefer complete step counts. Never count a trajectory total twice."""
    steps = trace.get("steps")
    metrics = [dictionary(step.get("metrics")) for step in steps if isinstance(step, dict)
               and step.get("source") == "agent" and step.get("llm_call_count") != 0
               and not step.get("is_copied_context")] if isinstance(steps, list) else []
    totals = dictionary(trace.get("final_metrics"))
    agent = dictionary(result.get("agent_result"))
    for source in [metrics, [{"prompt_tokens": totals.get("total_prompt_tokens"),
                              "completion_tokens": totals.get("total_completion_tokens")}],
                   [{"prompt_tokens": agent.get("n_input_tokens"),
                     "completion_tokens": agent.get("n_output_tokens")}]]:
        pairs = [(m.get("prompt_tokens"), m.get("completion_tokens")) for m in source]
        if pairs and all(type(v) is int and v >= 0 for pair in pairs for v in pair):
            return tuple(map(sum, zip(*pairs)))
    return None, None


def reward_of(result):
    verifier = dictionary(result.get("verifier_result"))
    value = dictionary(verifier.get("rewards")).get("reward", verifier.get("reward"))
    if type(value) in (int, float) and 0 <= value <= 1 and math.isfinite(value):
        return float(value)
    return None


def duration(result):
    try:
        start = datetime.fromisoformat(result["started_at"])
        end = datetime.fromisoformat(result["finished_at"])
        if end >= start:
            return round((end - start).total_seconds(), 2)
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def trial_row(trial, index):
    result = read(trial / "result.json") or {}
    raw = result.get("task_name")
    task = raw.rsplit("/", 1)[-1] if isinstance(raw, str) and raw else ""
    inferred = trial.name.rpartition("__")[0] or trial.name
    name = task or inferred
    split, expected = index.get(name, ("unknown", None))
    if expected is None:
        name = "unknown"
    state = "unchecked"
    if expected and result.get("task_checksum"):
        state = "match" if expected == result["task_checksum"] else "mismatch"
    status = "recorded"
    if not task:
        status = "invalid_result"
    elif error := first_exception(result):
        reason = str(dictionary(error).get("exception_type", "")).split(".")[-1]
        status = "timeout" if "timeout" in reason.lower() else "gateway" if reason in INFRA else "error"
    elif not result.get("finished_at"):
        status = "unfinished"
    agent = trial / "agent"
    path = agent / "trajectory.json"
    # Do not open a trajectory while the writer may still be replacing it.
    trace = {} if agent.is_symlink() or not result.get("finished_at") else read(path) or {}
    valid = isinstance(trace.get("steps"), list) and any(
        isinstance(s, dict) and s.get("source") == "agent" for s in trace["steps"])
    trajectory = "present" if valid else "invalid" if not agent.is_symlink() and path.is_file() else "missing"
    if not result.get("finished_at") and path.is_file() and not agent.is_symlink():
        trajectory = "pending"
    score = reward_of(result) if split == "examples" and status == "recorded" and state != "mismatch" else None
    return Row(split, name, status, trajectory, state, score, *count_tokens(trace, result), duration(result))


def first_exception(result):
    """Harbor records some multi-step errors only on individual steps."""
    if result.get("exception_info"):
        return result["exception_info"]
    steps = result.get("step_results")
    if isinstance(steps, list):
        return next((s["exception_info"] for s in steps if dictionary(s).get("exception_info")), None)
    return None


def inspect_job(job, index):
    if not job.is_dir():
        raise ValueError("Không tìm thấy thư mục job.")
    rows = [trial_row(p, index) for p in sorted(job.iterdir()) if not p.is_symlink()
            and p.is_dir() and not p.name.startswith(".")]
    if not rows:
        raise ValueError("Chưa có lượt chạy trong thư mục job.")
    return rows


def summary(rows, index, split=None):
    """Only expose allowlisted task IDs from the kit, never arbitrary string values."""
    lines = [f"Tổng số thư mục lượt chạy: {len(rows)}"]
    for s in SPLITS:
        group = [r for r in rows if r.split == s]
        if not group and split != s:
            continue
        expected = {k for k, (kind, _) in index.items() if kind == s}
        seen = Counter(r.task for r in group)
        recorded = {r.task for r in group if r.status == "recorded"}
        lines.append(f"{s} | {len(group)} lượt | có kết quả không báo lỗi: {len(recorded)}/{len(expected)} bài")
        lines.append("  " + "   ".join(
            f"{d} {sum(t.startswith(d + '.') for t in recorded)}/{sum(t.startswith(d + '.') for t in expected)}"
            for d in sorted({n.split('.')[0] for n in expected})))
        repeated = sorted(t for t, n in seen.items() if n > 1)
        if repeated:
            lines.append(f"  Nhiều lượt cùng mã ({len(repeated)}): " + ", ".join(repeated))
        if s == "public":
            lines.append("  Public không có điểm tại máy. Kiểm tra gói bằng track2 submit pack.")
            missing = sorted(expected - seen.keys())
            if missing:
                lines.append(f"  Thiếu lượt cho {len(missing)} bài: " + ", ".join(missing))
        else:
            scores = [r.reward for r in group if r.reward is not None]
            lines.append(f"  Có điểm từ bộ chấm: {len(scores)}/{len(group)} lượt"
                         + (f" | Trung bình các lượt có điểm: {sum(scores) / len(scores):.3f}" if scores else ""))
    for label, field in [("Trạng thái", "status"), ("Trajectory", "trajectory"), ("Checksum", "checksum")]:
        counts = Counter(getattr(r, field) for r in rows)
        lines.append(f"{label}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    unknown = sum(r.split == "unknown" for r in rows)
    if unknown:
        lines.append(f"Không nhận diện được mã bài: {unknown} lượt")
    metered = [r for r in rows if r.prompt_tokens is not None]
    if metered:
        p = sum(r.prompt_tokens for r in metered)
        c = sum(r.completion_tokens for r in metered)
        lines.append(f"Token đã ghi ({len(metered)}/{len(rows)} lượt): {p + c:,} (vào {p:,}, ra {c:,})")
    else:
        lines.append("Chưa có dữ liệu token.")
    return "\n".join(lines)


def export_csv(path, job, rows):
    target = path.resolve()
    if target.suffix.lower() != ".csv" or target.is_relative_to(job.resolve()):
        raise ValueError("Chọn tệp CSV mới ngoài thư mục job.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=Row.__dataclass_fields__)
        writer.writeheader()
        writer.writerows(asdict(r) for r in rows)


def main():
    parser = argparse.ArgumentParser(description="Tóm tắt lượt chạy Track 2 mà không sửa job.")
    parser.add_argument("job", type=Path)
    parser.add_argument("--csv", type=Path, help="Tệp báo cáo mới, nằm ngoài thư mục job")
    parser.add_argument("--split", choices=SPLITS, help="Hiện độ bao phủ kể cả khi thiếu cả nhóm này")
    args = parser.parse_args()
    try:
        kit = Path(__file__).resolve().parents[1] / "kit"
        index = load_index(kit)
        rows = inspect_job(args.job, index)
        print(summary(rows, index, args.split))
        if args.csv:
            export_csv(args.csv, args.job, rows)
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("Không thể đọc job hoặc tạo tệp CSV mới. Kiểm tra quyền và tên tệp.")


if __name__ == "__main__":
    main()
