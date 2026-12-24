"""Offline sensitivity and business-rule probes. Does not modify tasks or submit."""
import asyncio
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "kit"), str(ROOT / "tests")]
import offline_suite as guard  # install the same offline policy as the unit tests
from braindead import (
    actions, approved_prices, delivery, desk, evidence_files, mailroom,
    queue_ui, records, report_shape, rules, shop, stock, table_output,
    visible_flow, voucher_rules,
)
from test_execution187 import DirectOrders


def session(text):
    return delivery.Delivery(actions.Container(None, text), 24)


def reader(text):
    return getattr(evidence_files.select(session(text)), "__name__", "-")


def viewer(text):
    state = session(text)
    state.workflow = queue_ui.Workflow(state)
    state.workflow.active = True
    return state.workflow.kind, getattr(visible_flow.select(state), "__name__", "-")


def shop_mode(text):
    info = shop.recognize(text) or {}
    return info.get("kind"), info.get("read_only")


def sensitivity(tasks):
    results = []

    def check(family, detect, old, new, include=None):
        selected = [(name, text) for name, text in tasks.items()
                    if name.split(".")[1] == family and old in text
                    and (include is None or include(text))]
        if not selected:
            raise ValueError(f"Không có đề phù hợp cho {family} và {old!r}")
        for name, text in selected:
            initial = detect(text)
            changed = detect(text.replace(old, new))
            control = detect(text + "\n\n")
            results.append(dict(task=name, old=old, new=new, before=initial,
                                after=changed, different=initial != changed,
                                same_control=initial == control))

    check("cap-nhat-gia-hang-loat", lambda t: len(approved_prices.table(t)),
          "đã chốt ", "đã chốt  ", approved_prices.table)
    check("duyet-phieu-chi-gui", desk.desktop_task, "tong_tien_duyet", "tong_da_duyet")
    check("duyet-don-nghi-phep", desk.desktop_task, "so_don_duyet", "so_don_da_duyet")
    check("duyet-chi-quy", queue_ui.detect, "Sổ quỹ", "Sổ quản lý quỹ")
    check("phan-tich-nhat-ky", reader, "UTC+7", "UTC+07:00")
    check("khoi-phuc-sao-luu", reader, "/app/output/khoi_phuc/", "/app/output/da_phuc_hoi/")
    check("sua-cau-hinh", lambda t: records.Workflow(session(t)).config,
          "chinh_sach_thay_doi.pdf", "quy_dinh_thay_doi.pdf")
    check("doi-chieu-nhap-kho", viewer, "làm tròn xuống đồng", "làm tròn xuống đến đơn vị đồng")
    check("tong-theo-cua-hang", reader, "tổng tiền thanh toán", "tổng số tiền thanh toán")
    check("doi-chieu-ba-ben", report_shape.pending_department, "**", "")
    check("don-hang-b2b", mailroom.kind_for, "bang_gia.xlsx", "don_gia.xlsx")
    check("ho-so-du-thau", mailroom.kind_for, "/app/ho_so/", "/app/tai_lieu/")
    check("tra-cuu-bao-hanh", mailroom.kind_for, "đang mở", "chưa đóng")
    check("hoan-tien", shop_mode, "refund_vnd", "so_tien_hoan")
    check("cong-tac-phi", shop_mode, "**", "")
    check("cong-tac-phi", shop_mode, "tong_duyet", "tong_duoc_duyet")
    check("ap-dung-ma-giam-gia", shop_mode, "discount_vnd", "so_tien_giam")
    check("han-muc-cong-no", queue_ui.detect, "duyệt công nợ", "duyệt hạn mức công nợ")

    protected = [t for t in tasks.values() if session(t).ledger.protected]
    csv_tasks = [re.sub(r"(/app/output/[\w.-]+)\.json\b", r"\1.csv", t) for t in protected]
    return dict(count=len(results), unique=len({row["task"] for row in results}),
                changed=sum(x["different"] for x in results),
                controls_unchanged=sum(x["same_control"] for x in results),
                protected_before=len(protected),
                protected_after=sum(bool(session(t).ledger.protected) for t in csv_tasks),
                cases=results)


async def log_day(text, extra_date):
    day = re.search(r"\d{4}-\d\d-\d\d", text)[0]
    data = "\n".join([f"{day}T11:20:00+07:00 ERROR shop [ERR-1]",
                      f"{day}T11:21:00+07:00 ERROR shop [ERR-2]",
                      "2026-01-02T11:22:00+07:00 INFO shop ready"])
    model = dict(aliases={}, maintenance={}, switches=[])
    state = SimpleNamespace(env=SimpleNamespace(task=extra_date + text),
                            script=AsyncMock(return_value={"fake.log": data}),
                            pair=AsyncMock(return_value=model),
                            watch=lambda *_: None, save=AsyncMock())
    with patch.object(evidence_files, "docs", AsyncMock(return_value=[])):
        await evidence_files.timeline(state, [])
    result = state.save.await_args.args[0]
    return [result["ngay_bao_cao"], result["tong_loi"]]


def bad_date_accepted(text):
    spec = table_output._layout(text)
    row = ["0004", "31/02/2026", "Người Nộp", 150000, "Thu phí"]
    try:
        table_output._validate(spec, dict(rows_json=json.dumps([spec.header, row])), text)
    except ValueError:
        return False
    return True


def creates_order(new_body):
    sample = DirectOrders()
    sample.setUp()
    mail = sample.data["mail"]["M-51"]
    if "Đặt các mặt hàng" not in mail[1]:
        raise ValueError("Mẫu thư đã thay đổi")
    mail[0] = "Hỏi giá"
    mail[1] = mail[1].replace("Đặt các mặt hàng", new_body)
    proposal = mailroom.sales_plan(sample.data, sample.parse(), sample.day, False)
    return proposal["requests"]["KH-92"]["create"]


async def business_cases(tasks):
    orders = {"DMH-101": dict(status="open",
                              lines={"A": dict(ordered=10, received=0, price=10000)})}
    sheets = [dict(no="PG-1", last=True, orders=[dict(po="DMH-101", lines=[["A", 8, 0]])])]
    policy = ("DON_MUA_KHONG_HOP_LE GIAO_THIEU GIAO_THUA. "
              "Không được bấm “Đóng đơn mua” khi giao lần cuối còn thiếu.")
    proposal, _ = stock.receiving(sheets, orders, policy, True)
    logs, invoices = {}, {}
    for name, text in tasks.items():
        family = name.split(".")[1]
        if family == "phan-tich-nhat-ky":
            logs[name] = [await log_day(text, ""), await log_day(text, "Ngày ban hành quy chế: 2026-01-02.\n")]
        if family == "hoa-don-viet-tay":
            invoices[name] = [bad_date_accepted(text),
                              bad_date_accepted(text.replace("dd/mm/yyyy", "ngày/tháng/năm"))]
    refund = {"HT-1": {"items": [["SP-1", 1000000, "Lỗi sản phẩm"]], "reason": None}}
    data = {"policy": "Lỗi sản phẩm không đủ điều kiện hoàn tiền.",
            "records": {"HT-1": {"order": "SP-1 giá đã thanh toán 100.000 đồng, còn được hoàn 100.000 đồng."}}}
    try:
        shop.validate("refund", refund, data)
    except ValueError:
        passed = False
    else:
        passed = True
    prices = [{"id": "A", "chi_phi": 1500000}, {"id": "B", "chi_phi": 1000000}]
    picks = {}
    for adjective in ("thấp nhất", "thấp hơn cả"):
        q = f"Chọn 1 nhà cung cấp có tổng chi phí {adjective}."
        picks[adjective] = rules.apply(dict(quote=q, rank="chi_phi", limit=1, rows=prices), [q])["ranked"]
    q = "Thưởng 10% trên doanh thu thuần."
    staff = [{"id": "NV01", "doanh_thu_thuan": 1000000, "doanh_thu_gop": 1500000}]
    amounts = {b: rules.apply(dict(quote=q, rows=staff, base=b, percent=10), [q])["total"]
               for b in ("doanh_thu_thuan", "doanh_thu_gop")}
    return dict(D1_proposed_close=proposal[0]["close"],
                D2_parsed_negative=voucher_rules.amount("-1.200.000"),
                D3_day_and_count=logs, D4_bad_date_accepted=invoices,
                D5_proposed_order=creates_order("Xin báo giá, không đặt các mặt hàng"),
                D6_refund_accepted=passed, ranking=picks, bonus=amounts)


def main():
    public = ROOT / "kit/tasks/public"
    tasks = {p.parent.name: p.read_text(encoding="utf8")
             for p in sorted(public.glob("d*/instruction.md"))}
    if len(tasks) != 100:
        raise SystemExit("Cần kit public-100. Chạy tools/restore_kit.py trước.")
    variants = sensitivity(tasks)
    business = asyncio.run(business_cases(tasks))
    if guard.blocked:
        raise SystemExit("Phép thử đã bị chặn bởi chính sách ngoại tuyến.")
    report = ROOT / "reports" / "variants.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps(dict(sensitivity=variants, business=business),
                                 ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print({k: v for k, v in variants.items() if k != "cases"})
    print(business)
    print("Đã ghi reports/variants.json. Các phép thử chỉ chạy ở cấp thành phần.")


if __name__ == "__main__":
    main()
