"""Audit completed Track 2 public trial exports, without opening trajectories.

    python tools/coverage_report.py --job kit/jobs/NAME --out reports/NAME

The CSV has one row per public task in CHECKSUMS.json. Its units are output
paths for file tasks and requested form fields for GUI tasks. No answer values,
untrusted exception messages, log entries or free-form trial IDs are exported.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import zipfile
import zlib
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

KIT = Path(__file__).resolve().parents[1] / "kit"
sys.path.insert(0, str(KIT))
from braindead.actions import targets
from braindead.report_shape import json_shape

READ_ERRORS = (OSError, ValueError, KeyError, RuntimeError, csv.Error, ET.ParseError,
               zipfile.BadZipFile, zlib.error, EOFError, OverflowError)


@dataclass
class Row:
    task: str
    kind: str
    required: int
    trial: str = "absent"
    present: int = 0
    checked: int = 0
    status: str = "unverified"
    detail: str = ""


def require(condition):
    if not condition:
        raise ValueError("invalid structure")


def safe_path(root, *parts):
    """Reject redirected reads, including Windows junctions inside exports."""
    for name in parts:
        require(name not in ("", ".", "..") and not re.search(r"[:/\\]", name))
        root = root / name
        require(not root.is_symlink() and not root.is_junction())
    return root


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def finite_number(token):
    number = float(token)
    require(math.isfinite(number))
    return number


def parse_json(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_float=finite_number,
                      parse_constant=finite_number)


def populated(value):
    if isinstance(value, dict):
        return any(map(populated, value.values()))
    if isinstance(value, list):
        return any(map(populated, value))
    if isinstance(value, str):
        return bool(value.strip())
    return value is not None  # Numeric zero and False are legitimate values.


def check_json(path, instruction):
    obj = parse_json(read_text(path))
    require(isinstance(obj, dict) and obj)
    for key, kind in json_shape(instruction).items():
        if key not in obj or (kind and not isinstance(obj[key], kind)):
            return "schema"
    if populated(obj):
        return "ok"
    # The kit explicitly permits empty collections for some answers. Never
    # infer nonempty data from an object made up of empty lists alone.
    return "empty_collections" if all(isinstance(v, (list, dict)) and not v
                                      for v in obj.values()) else "empty_values"


def check_csv(path, instruction):
    table = re.search(r"^\|([^\n]+)\|\s*\n\|[-| ]+\|", instruction, re.M)
    code = re.search(r"```\s*\n(.+,.+)\n```", instruction)
    width = 3 if "Không cần dòng tiêu đề" in instruction else None
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = (row for row in csv.reader(f, strict=True) if any(c.strip() for c in row))
        if width is None:
            header = next(rows, [])
            require(header and all(c.strip() for c in header))
            if table:
                require(header == [c.strip() for c in table[1].split("|")])
            elif code:
                require(header == code[1].split(","))
            width = len(header)
        count = 0
        for row in rows:
            require(len(row) == width and all("\x00" not in c for c in row))
            count += 1
    require(count and ("đúng một dòng dữ liệu" not in instruction or count == 1))


def check_txt(path, instruction):
    text = read_text(path)
    require(text.strip() and "\x00" not in text)
    keys = set(re.findall(r"`(\w+)=`", instruction))
    if keys:
        pairs = [line.partition("=") for line in text.splitlines() if line.strip()]
        require(len(pairs) == len(keys) and {k.strip() for k, _, _ in pairs} == keys)
        require(all(value.strip() for _, _, value in pairs))


def check_xlsx(path):
    """Validate actual workbook-linked sheets, including formula/inline cells."""
    with zipfile.ZipFile(path) as archive:
        require(sum(m.file_size for m in archive.infolist()) <= 128 * 1024 * 1024)

        def xml(name):
            return ET.fromstring(archive.read(name))

        def string_content(node):
            return "".join(t.text or "" for t in node.findall(".//{*}t")).strip()

        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [string_content(s) for s in xml("xl/sharedStrings.xml").findall("{*}si")]

        def cell_value(cell):
            value = cell.findtext("{*}v") or ""
            if cell.get("t") == "s":
                require(value.isdecimal() and int(value) < len(shared))
                return shared[int(value)]
            return value.strip() or (cell.findtext("{*}f") or "").strip() or string_content(cell)

        workbook = xml("xl/workbook.xml")
        require(workbook.tag.split("}")[-1] == "workbook")
        rels = {r.get("Id"): r.get("Target", "") for r in xml("xl/_rels/workbook.xml.rels")
                if r.get("Type", "").endswith("/worksheet") and r.get("TargetMode") != "External"}
        has_data = False
        for sheet in workbook.findall("{*}sheets/{*}sheet"):
            rid = next((v for k, v in sheet.items() if k.endswith("}id")), None)
            require(rid and rid in rels)
            target = rels[rid]
            worksheet = xml(target[1:] if target.startswith("/") else "xl/" + target)
            require(worksheet.tag.split("}")[-1] == "worksheet")
            rows = worksheet.findall("{*}sheetData/{*}row")
            has_data |= sum(any(cell_value(c) for c in row.findall("{*}c")) for row in rows) >= 2
        require(has_data)


def count_files(folder):
    pending = [folder]
    count = 0
    while pending:
        for item in pending.pop().iterdir():
            require(not item.is_symlink() and not item.is_junction())
            if item.is_dir():
                pending.append(item)
            elif item.is_file() and item.stat().st_size and not item.name.startswith((".", "~$")):
                count += 1
    return count


def inspect_target(trial, name, instruction):
    present = False
    try:
        require(name.startswith("/app/output/"))
        path = safe_path(trial, "artifacts", *name.strip("/").split("/"))
        if name.endswith("/"):
            if not path.is_dir():
                return False, "missing"
            count = count_files(path)
            return (True, f"files={count}") if count else (False, "empty_directory")
        if not path.is_file():
            return False, "missing"
        if not path.stat().st_size:
            return False, "empty"
        present = True
        ext = path.suffix.lower()
        if ext == ".json":
            return True, check_json(path, instruction)
        if ext == ".csv":
            check_csv(path, instruction)
        elif ext == ".txt":
            check_txt(path, instruction)
        elif ext == ".xlsx":
            check_xlsx(path)
        else:
            return True, "unsupported"
        return True, "ok"
    except READ_ERRORS:
        return present, "invalid_or_unreadable"

def gui_fields(instruction):
    return set(re.findall(r"^- trường '([^']+)'|^\| `(\w+)` \|", instruction, re.M))


def inspect_gui(row, trial, requested):
    paths = [safe_path(trial, "artifacts", "out", name)
             for name in ("db_diff.jsonl", "gui_diff.jsonl")]
    sources = [p for p in paths if p.is_file()]
    require(requested and len(sources) == 1)
    source = sources[0]
    entries = [parse_json(line) for line in read_text(source).splitlines() if line.strip()]
    require(entries and all(isinstance(e, dict) for e in entries))
    end = entries.pop()
    require(end.get("_end") is True and type(end.get("n")) is int and end["n"] == len(entries))
    final = {}
    for event in entries:
        require("_end" not in event)
        if event.get("table") != "form_dap_an":
            continue
        op = event.get("op")
        require(op in ("insert", "update", "delete"))
        data = event.get("row")
        if not data and op == "delete":
            data = event.get("old")
        require(isinstance(data, dict))
        for label, key in requested:
            if (label and label == data.get("nhan")) or (key and key == data.get("truong")):
                value = data.get("gia_tri")
                final[label or key] = op != "delete" and isinstance(value, str) and bool(value.strip())
    row.present = row.checked = sum(final.values())
    row.status = "complete" if row.checked == row.required else "partial" if row.checked else "none"
    row.detail = source.name


def audit(job, kit=KIT, only=None):
    index = parse_json(read_text(kit / "CHECKSUMS.json"))["public"]
    require(isinstance(index, dict) and index and job.is_dir())
    selected = set(index) if only is None else only
    if not selected or not selected <= index.keys():
        raise ValueError("Danh sách bài trống hoặc có mã ngoài bộ public.")
    trials = defaultdict(list)
    for trial in job.iterdir():
        if trial.is_dir() and not trial.is_symlink() and not trial.is_junction():
            key = trial.name.partition("__")[0]
            # Harbor truncates task names to 32 characters in directory names.
            # Two public tasks share the same prefix. Use the actual ID only
            # if it matches the truncated prefix, then verify its checksum.
            if len(key) == 32 and key not in index:
                try:
                    meta = parse_json(read_text(safe_path(trial, "result.json")))
                    if isinstance(meta, dict):
                        full = str(meta.get("task_name")).split("/")[-1]
                        if full.startswith(key):
                            key = full
                except READ_ERRORS:
                    continue
            trials[key].append(trial)
    rows = []
    for task in sorted(selected):
        require(re.fullmatch(r"d\d+\.[a-z0-9-]+\.s\d+", task))
        text = read_text(kit / "tasks" / "public" / task / "instruction.md")
        names = targets(text)
        requested = gui_fields(text) if not names else set()
        row = Row(task, "file" if names else "gui", len(names or requested))
        rows.append(row)
        if not trials[task]:
            continue
        if len(trials[task]) != 1:
            row.trial = "duplicate"
            continue
        trial = trials[task][0]
        row.trial = "unfinished"
        try:
            result = safe_path(trial, "result.json")
            if not result.is_file():
                continue
            row.trial = "invalid"
            meta = parse_json(read_text(result))
            require(isinstance(meta, dict))
            if not meta.get("finished_at"):
                row.trial = "unfinished"
                continue
            if (str(meta.get("task_name")).split("/")[-1] != task
                    or meta.get("task_checksum") != index[task]):
                row.trial = "mismatch"
                continue
            row.trial = "error" if meta.get("exception_info") else "finished"
            if not names:
                inspect_gui(row, trial, requested)
                continue
            details = []
            for name in names:
                present, reason = inspect_target(trial, name, text)
                row.present += int(present)
                row.checked += int(reason == "ok" or reason.startswith("files="))
                details.append(f"{name} {reason}")
            row.detail = " | ".join(details)
            if row.checked == row.required:
                row.status = "complete"
            elif row.present == row.required:
                row.status = "review"
            else:
                row.status = "partial" if row.present else "none"
        except READ_ERRORS:
            row.detail = "invalid_or_missing_evidence"
    return rows


def summary(rows):
    files = [r for r in rows if r.kind == "file"]
    gui = [r for r in rows if r.kind == "gui"]
    complete = sum(r.status == "complete" for r in rows)
    lines = [
        "# Kiểm tra đầu ra Track 2",
        "",
        f"**{complete}/{len(rows)} bài** có đủ bằng chứng theo kiểm tra sơ bộ.",
        f"Có {sum(r.present == r.required for r in files)}/{len(files)} bài có dữ liệu ở đủ đường dẫn.",
        f"Có {sum(r.checked for r in gui)}/{sum(r.required for r in gui)} trường ứng dụng đã lưu giá trị.",
        "",
        "| Nhóm | Số bài | Đủ | Cần xem lại | Một phần | Không thấy dữ liệu | Chưa xác minh |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, group in (("Tệp", files), ("Ứng dụng", gui), ("Tổng", rows)):
        counts = [sum(r.status == s for r in group)
                  for s in ("complete", "review", "partial", "none", "unverified")]
        lines.append("| " + " | ".join(map(str, [label, len(group), *counts])) + " |")
    lines.extend([
        "",
        "Xem [coverage.csv](coverage.csv) để biết từng bài và từng đường dẫn.",
        "Cột `required` đếm đường dẫn hoặc trường cần có, `present` đếm mục có dữ liệu, "
        "`checked` đếm mục qua kiểm tra sơ bộ. Bài thiếu lượt chạy, trùng lượt, chưa kết thúc, "
        "sai mã hoặc sai checksum được tách riêng. Lượt báo lỗi có thể còn đầu ra.",
        "",
        "Kiểm tra tệp gồm khóa JSON cấp đầu trong mẫu, dòng CSV, trường TXT, "
        "ít nhất hai dòng có dữ liệu trong một sheet XLSX và tệp con khác rỗng trong thư mục. "
        "Các danh sách hoặc thư mục rỗng có thể hợp lệ theo đề, cần đối chiếu thủ công.",
        "",
        "Với bài chỉ dùng ứng dụng, chỉ đếm giá trị cuối khác trống của trường yêu cầu "
        "trong form_dap_an có bản xuất JSONL hoàn chỉnh. Không xác nhận tính đúng của nội dung, "
        "thao tác nghiệp vụ hay điểm chấm của ban tổ chức.",
    ])
    return "\n".join(lines) + "\n"


def write_report(job, out, rows):
    out = out.resolve()
    if out.is_relative_to(job.resolve()):
        raise ValueError("Thư mục báo cáo phải nằm ngoài job.")
    out.mkdir(parents=True, exist_ok=True)
    for name in ("coverage.csv", "coverage.md"):
        # Replace the entry, so even an existing hard link cannot alter a job.
        with NamedTemporaryFile("w", dir=out, encoding="utf-8-sig" if name.endswith("csv") else "utf-8",
                                newline="", delete=False) as f:
            if name.endswith("csv"):
                writer = csv.DictWriter(f, [field.name for field in fields(Row)])
                writer.writeheader()
                writer.writerows(map(asdict, rows))
            else:
                f.write(summary(rows))
        Path(f.name).replace(out / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", type=Path, help="UTF-8 file with one public task ID per line")
    args = parser.parse_args()
    try:
        only = ({s.strip() for s in read_text(args.only).splitlines() if s.strip()}
                if args.only else None)
        rows = audit(args.job, only=only)
        write_report(args.job, args.out, rows)
    except READ_ERRORS:
        parser.error("Check job, kit, --only and destination outside the job.")
    print(f"complete={sum(r.status == 'complete' for r in rows)}/{len(rows)} "
          "coverage.csv coverage.md")


if __name__ == "__main__":
    main()

