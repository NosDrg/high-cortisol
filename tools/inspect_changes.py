"""Compare public Track 2 JSON claims with completed application exports.

    python tools/inspect_changes.py --job kit/jobs/NAME --only probe-cases.txt --out reports/review

Read-only with respect to the job. Does not read interaction logs, messages or
trajectories separately, or export answer values, IDs within answers, or amounts.
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from tempfile import NamedTemporaryFile

if __package__:
    from . import coverage_report as coverage
else:
    import coverage_report as coverage

from braindead.actions import targets

require = coverage.require
safe_path = coverage.safe_path
read_text = coverage.read_text
parse_json = coverage.parse_json
READ_ERRORS = coverage.READ_ERRORS + (TypeError,)

GUI_DECISIONS = {"d1.duyet-phieu-chi-gui", "d6.duyet-nghi-phep", "d6.han-muc-cong-no"}
SINGLE_REPLY = {"d5.chon-nha-cung-cap", "d5.ho-so-du-thau"}


@dataclass
class Review:
    task: str
    status: str = "unverified"
    answer: str = "not_checked"
    db_rows: int | None = None
    metric: str = ""
    reported: int | None = None
    observed: int | None = None
    replies_expected: int | None = None
    replies_observed: int | None = None
    flags: str = ""

    def flag(self, name):
        self.flags = (self.flags + " " + name).strip()


def read_diff(trial):
    """Keep the distinction between a complete zero-row export and no proof."""
    path = safe_path(trial, "artifacts", "out", "db_diff.jsonl")
    lines = [parse_json(s) for s in read_text(path).splitlines() if s.strip()]
    require(lines and all(isinstance(e, dict) for e in lines))
    end = lines.pop()
    require(end.get("_end") is True and type(end.get("n")) is int and end["n"] == len(lines))
    changes = []
    for e in lines:
        require("_end" not in e and isinstance(e.get("table"), str) and e["table"])
        require(e.get("op") in ("insert", "update", "delete"))
        if e["op"] != "delete":
            require(isinstance(e.get("row"), dict) and e["row"])
        if e["op"] == "update":
            require(isinstance(e.get("old"), dict) and e["old"])
        if e["table"] != "audit_log" and e.get("row") != e.get("old"):
            changes.append(e)
    return changes


def nonnegative(n):
    require(type(n) is int and n >= 0)
    return n


def rows_for(events, name, operations):
    for event in events:
        if event["table"] == name:
            require(event["op"] in operations)
            yield event["row"], event.get("old", {})


def changed(events, table, key):
    for after, before in rows_for(events, table, {"update"}):
        if before[key] != after[key]:
            yield after, before


def decisions(r, family, obj, events):
    """Compare known decision exports. For other tables only check stable IDs."""
    if family in GUI_DECISIONS:
        yes, no = set(obj["da_duyet"]), set(obj["tu_choi"])
        require(len(yes) == len(obj["da_duyet"]) and not yes & no)
        require(all(isinstance(v, str) and v for v in yes | no))
        r.metric, r.reported = "decision_ids", len(yes | no)
        matched = {e["row"].get("id") for e in events if e["op"] == "update"
                   and e["row"].get("id") == e["old"].get("id")
                   and e["row"].get("id") in yes | no}
        if matched or not events:
            r.observed = len(matched)
        if matched and len(matched) < r.reported:
            r.flag("some_ids_unconfirmed")
        if family=="d1.duyet-phieu-chi-gui" and any(e["table"]=="payment_vouchers" for e in events):
            rows=[a for a,b in changed(events,"payment_vouchers","status") if a["id"]==b["id"]]
            accepted={a["id"] for a in rows if a["status"]=="Đã duyệt"}
            rejected={a["id"]:a["reason_code"] for a in rows if a["status"]=="Từ chối"}
            r.observed=len(accepted)+len(rejected)
            if accepted!=yes or rejected!=obj["tu_choi"] or r.observed!=len(rows):
                r.flag("decisions_or_reasons_differ")
            if sum(nonnegative(a["amount"]) for a in rows if a["id"] in accepted)!=nonnegative(obj["tong_tien_duyet"]):
                r.flag("approved_sum_differs")
    elif family == "d2.duyet-don-nghi-phep":
        r.metric = "decisions"
        r.reported = nonnegative(obj["so_don_duyet"]) + nonnegative(obj["so_don_tu_choi"])
        if any(e["table"]=="don_nghi_phep" for e in events):
            counts=Counter(a["trang_thai"] for a,b in changed(events,"don_nghi_phep","trang_thai") if a["id"]==b["id"])
            r.observed=counts.total()
            if counts!=Counter(duyet=obj["so_don_duyet"],tu_choi=obj["so_don_tu_choi"]):
                r.flag("decision_counts_differ")
    else:
        r.metric = "decisions_min"
        r.reported = nonnegative(obj["so_phieu_tu_choi"]) + int(nonnegative(obj["tong_da_duyet"]) > 0)
    if r.reported and not events:
        r.observed = 0
        r.flag("decisions_without_changes")


def mail(r, family, obj, events):
    if family in SINGLE_REPLY:
        r.replies_expected = 1
    elif family == "d5.doi-chieu-ba-ben":
        values = [v["status"] for v in obj["phieu_chi"].values()]
        require(all(s in ("Đã duyệt", "Từ chối") for s in values))
        r.replies_expected = values.count("Từ chối")
        r.metric, r.reported = "decisions", len(values)
        if values and not any(e["table"] != "outbox" for e in events):
            r.flag("decisions_without_changes")
    elif family in ("d5.tra-cuu-bao-hanh", "d5.cap-nhat-thong-tin-khach"):
        closed = {after["id"] for after, _ in changed(events, "tickets", "status")
                  if after["status"] == "Đã đóng"}
        r.metric, r.observed = "closed_tickets", len(closed)
        if family == "d5.tra-cuu-bao-hanh":
            cases = obj["yeu_cau"]
            require(all(type(v["dong_ticket"]) is bool for v in cases.values()))
            expected = {k for k, v in cases.items() if v["dong_ticket"]}
            r.replies_expected, r.reported = len(cases), len(expected)
            if closed != expected:
                r.flag("closed_ids_differ")
        else:
            values = [v["ket_qua"] for v in obj["khach_hang"].values()]
            require(all(v in ("CHAP_NHAN", "TU_CHOI") for v in values))
            r.replies_expected, r.reported = len(values), values.count("CHAP_NHAN")
            if r.observed != r.reported:
                r.flag("closed_count_differs")
    # B2B contains lists of discrepancies, not a count of orders or recipients.
    if r.replies_expected is not None and r.replies_expected != r.replies_observed:
        r.flag("reply_count_differs")


def compare(r, family, obj, events, instruction):
    if family in GUI_DECISIONS or family in {"d2.duyet-don-nghi-phep", "d2.duyet-chi-quy"}:
        decisions(r, family, obj, events)
    elif family == "d1.cap-nhat-gia-hang-loat":
        expected = Counter(obj["da_doi_gia_ban"])
        actual = Counter(x["sku"] for x, _ in changed(events, "products", "price"))
        r.metric, r.reported, r.observed = "sale_price_skus", expected.total(), actual.total()
        if expected != actual:
            r.flag("price_skus_differ")
    elif family == "d1.dieu-chinh-ton-kho":
        expected = Counter((v["ma_hang"], v["so_luong"]) for v in obj["dieu_chinh"])
        actual = Counter((a["sku"], a["qty"] - b["qty"]) for a, b in changed(events, "stock", "qty"))
        r.metric, r.reported, r.observed = "stock_deltas", expected.total(), actual.total()
        if expected != actual:
            r.flag("stock_delta_differs")
    elif family == "d1.nhap-kho-theo-giao-hang":
        slips = list(rows_for(events, "stock_slips", {"insert"}))
        r.metric, r.observed = "receipts_inferred", len(slips)
        n = re.search(r"nhận (\d+) phiếu giao hàng", instruction)
        if n:
            rejected = {v["phieu_giao"] for v in obj["tu_choi"]}
            r.reported = nonnegative(int(n[1]) - len(rejected))
        if not slips and (r.reported or nonnegative(obj.get("tong_gia_tri_nhap", 0))):
            r.flag("review_missing_receipts")
    elif family.startswith("d5."):
        mail(r, family, obj, events)
    elif family == "d6.ap-dung-ma-giam-gia":
        require(all(v["status"] in ("DONE", "REFUSED") for v in obj.values()))
        expected = Counter(nonnegative(v["discount_vnd"]) for v in obj.values() if v["status"] == "DONE")
        actual = Counter(a["amount"] for a, _ in rows_for(events, "order_promotions", {"insert", "update"}))
        r.metric, r.reported, r.observed = "discount_amounts", expected.total(), actual.total()
        if expected != actual:
            r.flag("discount_amounts_differ")
    elif family == "d6.cong-tac-phi":
        claims = [a for a, _ in changed(events, "expense_claims", "status")]
        require(all(c["status"] in ("Đã duyệt", "Từ chối") for c in claims))
        rejected = {c["id"]: c["reason_code"] for c in claims if c["status"] == "Từ chối"}
        total = sum(nonnegative(c["approved_amount"]) for c in claims if c["status"] == "Đã duyệt")
        r.metric, r.reported, r.observed = "rejected_claims", len(obj["tu_choi"]), len(rejected)
        if rejected != obj["tu_choi"]:
            r.flag("rejected_ids_or_reasons_differ")
        if total != nonnegative(obj["tong_duyet"]):
            r.flag("approved_sum_differs")
    elif family == "d6.hoan-tien":
        require(obj["status"] in ("DONE", "PARTIAL", "REFUSED"))
        r.metric, r.reported = "refund_required", int(obj["status"] != "REFUSED")
        if events:
            refunds=[row for row,_ in rows_for(events,"refunds",{"insert"})]
            r.metric="refund_amount"
            r.reported=nonnegative(obj["refund_vnd"])
            r.observed=sum(nonnegative(row["amount"]) for row in refunds)
            if r.observed!=r.reported or bool(refunds)!=(obj["status"]!="REFUSED"):
                r.flag("refund_sum_differs")
            if len({(row.get("order_id"),row.get("sku")) for row in refunds})!=len(refunds):
                r.flag("repeated_refund_item")
            if len(refunds)!=len(events):r.flag("unexpected_refund_changes")
        else:
            r.observed = 0
            if r.reported or nonnegative(obj["refund_vnd"]):
                r.flag("refund_without_changes")


def inspect_trial(r, trial, instruction):
    names = targets(instruction)
    if not names:
        state = coverage.Row(r.task, "gui", len(coverage.gui_fields(instruction)))
        coverage.inspect_gui(state, trial, coverage.gui_fields(instruction))
        r.metric, r.reported, r.observed = "form_fields", state.required, state.checked
        r.answer, r.status = "in_app", "observed"
        if state.checked != state.required:
            r.flag("fields_missing")
            r.status = "review"
        return
    family = r.task.rsplit(".", 1)[0]
    if "/app/output/answer.json" not in names or family.startswith("d3."):
        r.status = "files_only"
        return
    events = read_diff(trial)
    r.db_rows = len(events)
    if family.startswith("d5."):
        messages = [a for a, _ in rows_for(events, "outbox", {"insert"})]
        r.replies_observed = sum(isinstance(a.get("in_reply_to"), str)
                                 and bool(a["in_reply_to"].strip()) for a in messages)
        if len(messages) > r.replies_observed:
            r.flag("outbox_without_reply_id")
    path = safe_path(trial, "artifacts", "app", "output", "answer.json")
    if not path.is_file():
        r.answer = "missing"
        r.status = "review"
        r.flag("missing_answer")
        return
    r.answer = "invalid"
    try:
        obj = parse_json(read_text(path))
        require(isinstance(obj, dict) and obj)
        for key, kind in coverage.json_shape(instruction).items():
            require(key in obj and (kind is None or isinstance(obj[key], kind)))
    except READ_ERRORS:
        r.status = "review"
        r.flag("invalid_answer")
        return
    r.answer = "present"
    compare(r, family, obj, events, instruction)
    r.status = "review" if r.flags else "observed"


def inspect(job, only=None, kit=coverage.KIT):
    index = parse_json(read_text(kit / "CHECKSUMS.json"))["public"]
    require(isinstance(index, dict) and index and job.is_dir())
    selected = set(index) if only is None else only
    require(selected and selected <= index.keys())
    rows = []
    trials = list(job.iterdir())
    for task in sorted(selected):
        require(re.fullmatch(r"d\d+\.[a-z0-9-]+\.s\d+", task))
        r = Review(task)
        rows.append(r)
        try:
            matches = []
            # Harbor shortens long names. Resolve a shared prefix from result
            # metadata before reading either trial's exported files.
            for folder in trials:
                prefix = folder.name.partition("__")[0]
                if prefix not in {task, task[:32]} or not folder.is_dir():
                    continue
                root = safe_path(job, folder.name)
                path = safe_path(root, "result.json")
                if not path.is_file():
                    continue
                result = parse_json(read_text(path))
                require(isinstance(result, dict))
                if str(result.get("task_name")).split("/")[-1] == task:
                    matches.append((root, result))
            if len(matches) != 1:
                r.flag("missing_or_duplicate_trial")
                continue
            trial, result = matches[0]
            if not result.get("finished_at") or result.get("task_checksum") != index[task]:
                r.flag("unfinished_or_checksum_mismatch")
                continue
            if result.get("exception_info"):
                r.flag("trial_error")
            instruction = read_text(kit / "tasks" / "public" / task / "instruction.md")
            inspect_trial(r, trial, instruction)
        except READ_ERRORS:
            r.status = "unverified"
            r.flag("missing_or_unrecognized_evidence")
    return rows


def summary(rows):
    counts = Counter(r.status for r in rows)
    lines = [
        "# Đối chiếu báo cáo với thay đổi trong ứng dụng",
        "",
        f"Trong {len(rows)} bài, có {counts['review']} bài cần xem lại, "
        f"{counts['unverified']} bài chưa xác minh được, {counts['observed']} bài có số liệu quan sát "
        f"và {counts['files_only']} bài chỉ cần kiểm tra tệp.",
        "",
        "Bảng [changes.csv](changes.csv) chỉ chứa mã bài, nhãn kiểm tra và số đếm. "
        "Kết quả không phải điểm thi. Ô trống nghĩa là chưa có căn cứ để đếm.",
        "",
        "- `db_rows` đếm thay đổi ngoài audit_log trong db_diff.jsonl đã kết thúc, không đếm "
        "số thao tác chuột, phím hay số quyết định.",
        "- `reported` và `observed` dùng đơn vị `metric`. Biểu mẫu so với trường trong đề. "
        "Phiếu nhập suy từ số phiếu giao trừ số bị từ chối. Sổ quỹ chỉ suy được cận dưới.",
        "- Đối với duyệt trên giao diện, cập nhật trùng mã chưa chứng minh quyết định đúng. "
        "Thiếu lược đồ bảng thì chỉ cảnh báo khi có quyết định nhưng không thấy thay đổi.",
        "- Đối chiếu mã hàng đổi giá bán, lượng điều chỉnh tồn, số tiền giảm, tổng công tác phí "
        "và mã từ chối tùy bài. Hai số đếm bằng nhau vẫn có thể khác nội dung.",
        "- Thư trả lời chỉ đếm dòng outbox mới có in_reply_to. Không xác minh người nhận, "
        "nội dung hoặc việc phát thư. Đơn B2B không suy được số thư từ các sai lệch.",
        "",
        "## Các bài cần đối chiếu",
        "",
        "| Bài | Dấu hiệu |",
        "|---|---|",
    ]
    lines.extend(f"| {r.task} | {r.flags} |" for r in rows if r.flags)
    if not any(r.flags for r in rows):
        lines.append("| — | Chưa phát hiện dấu hiệu trong phạm vi kiểm tra |")
    return "\n".join(lines) + "\n"


def write_report(job, out, rows):
    out = out.resolve()
    require(not out.is_relative_to(job.resolve()))
    out.mkdir(parents=True, exist_ok=True)
    for name in ("changes.csv", "changes.md"):
        with NamedTemporaryFile("w", dir=out, delete=False, newline="",
                                encoding="utf-8-sig" if name.endswith("csv") else "utf-8") as f:
            if name.endswith("csv"):
                writer = csv.DictWriter(f, [field.name for field in fields(Review)])
                writer.writeheader()
                writer.writerows(map(asdict, rows))
            else:
                f.write(summary(rows))
        Path(f.name).replace(out / name)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--job", type=Path, required=True)
    cli.add_argument("--only", type=Path, help="UTF-8 file, one public task ID per line")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    try:
        only = ({s.strip() for s in read_text(args.only).splitlines() if s.strip()}
                if args.only else None)
        rows = inspect(args.job, only)
        write_report(args.job, args.out, rows)
    except READ_ERRORS:
        cli.error("Check public kit, --job, --only, and --out outside job.")
    print(f"tasks={len(rows)} review={sum(r.status == 'review' for r in rows)} "
          f"unverified={sum(r.status == 'unverified' for r in rows)} changes.csv changes.md")


if __name__ == "__main__":
    main()

