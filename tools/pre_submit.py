"""Offline only. Screen one public job, optionally verify independent reviews tied to its ZIP.

    python tools/pre_submit.py kit/jobs/bdNN --archive kit/batch_bdNN.zip --reviews reviews.json

Review JSON: {"sha256":"<zip digest>","verified":{"<task id>":"<independent evidence reference>"}}
Keep the reviews outside the job. Missing evidence counts as unverified.
No upload or automatic submission. Exit 0 means the local threshold only.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, BadZipFile
if __package__:
    from . import metrics, workflow_check
else:
    import metrics, workflow_check


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_json(pairs):
    require(len(pairs) == len(dict(pairs)), "Khóa trùng trong JSON")
    return dict(pairs)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def bind(job, archive, tasks):
    with ZipFile(archive) as z:
        names = [x.filename for x in z.infolist() if not x.is_dir()]
        manifest = json.loads(z.read("manifest.json"), object_pairs_hook=checked_json)
        require(manifest["batch_id"] == job.name and manifest["release"] == "public-100",
                "Gói khác batch hoặc bộ đề")
        listed = manifest["files"]
        require(len(set(names)) == len(names) and set(names) == set(listed) | {"manifest.json"},
                "Danh mục ZIP không khớp")
        base = job.resolve()
        for name, expected in listed.items():
            require(name.startswith("job/"), "Đường dẫn trong ZIP không hợp lệ")
            p = (base / name[4:]).resolve()
            require(p.is_relative_to(base) and p.is_file() and digest(p) == expected
                    and hashlib.sha256(z.read(name)).hexdigest() == expected, "Tệp gói khác job gốc")
        for trial in tasks:
            for f in [trial/"result.json", trial/"agent/trajectory.json", *list((trial/"artifacts").rglob("*"))]:
                if f.is_file():
                    require("job/"+f.relative_to(job).as_posix() in listed, "Tệp kiểm tra thiếu trong gói")
    return digest(archive)


def passes(eligible, verified):
    return len(eligible & verified) >= 86


def check(job, archive=None, reviews=None):
    kit = Path(__file__).resolve().parents[1]/"kit"
    index = metrics.load_index(kit)
    expected = {k for k,(split,_) in index.items() if split=="public"}
    rows = metrics.inspect_job(job,index)
    require(len(rows)==len(expected)==100 and {r.task for r in rows}==expected,
            "Cần đúng 100 mã public riêng biệt của cùng một job")
    require((metrics.read(job/"result.json") or {}).get("finished_at"),"Job chưa kết thúc")
    require(all(r.checksum=="match" and r.trajectory=="present" for r in rows),
            "Thiếu trajectory hoặc checksum không khớp")
    reports = list(workflow_check.summarize(job))
    require(len(reports)==100 and {r["task"] for r in reports}==expected,"Thiếu báo cáo")
    eligible = {r["task"] for r in reports if not r["review"] and r["stop"]=="finished"}
    eligible &= {r.task for r in rows if r.status=="recorded"}
    tokens = sum(r["tokens"] for r in reports)
    print(f"ATIF {tokens:,} token. Qua sàng lọc {len(eligible)}/100. Cần ít nhất 86 bài có bằng chứng.")
    print("5 bài tốn nhiều token nhất")
    for r in sorted(reports,key=lambda r:-r["tokens"])[:5]:
        print(r["task"],r["tokens"],r["review"] or "ok")
    if not archive:
        return False
    key = bind(job, archive, [p.parent for p in job.glob("*/result.json")])
    print("SHA256",key)
    if not reviews:
        return False
    doc = json.loads(reviews.read_text("utf-8-sig"), object_pairs_hook=checked_json)
    require(doc["sha256"] == key and isinstance(doc["verified"],dict)
            and set(doc["verified"]) <= expected, "Xác minh khác gói hoặc sai mã")
    verified = {k for k,v in doc["verified"].items() if isinstance(v,str) and v.strip()}
    print("Đủ cả kiểm tra và xác minh độc lập đã khai báo",len(eligible & verified))
    return passes(eligible,verified)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("job",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--reviews",type=Path)
    args=p.parse_args()
    try:
        ok=check(args.job,args.archive,args.reviews)
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, AttributeError) as exc:
        print("Chưa qua kiểm tra",exc)
        ok=False
    print("ĐẠT NGƯỠNG NỘI BỘ" if ok else "CHƯA ĐỦ ĐIỀU KIỆN NỘP")
    print("Chưa có điểm BTC. Không gửi bài.")
    raise SystemExit(0 if ok else 1)
