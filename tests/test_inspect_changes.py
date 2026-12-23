"""Synthetic exported state only. No interaction with a live application."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import inspect_changes as changes


def update(table, old, row):
    return {"table": table, "op": "update", "old": old, "row": row}


def insert(table, **row):
    return {"table": table, "op": "insert", "row": row}


def compare(family, obj, events, text=""):
    row = changes.Review(family + ".s0100")
    changes.compare(row, family, obj, events, text)
    return row


class CompareTests(unittest.TestCase):
    def test_gui_unknown_table_has_no_guessed_decision_count(self):
        obj = {"da_duyet": ["A"], "tu_choi": {"B": "reason"}}
        row = compare("d6.duyet-nghi-phep", obj, [insert("unknown", something=1)])
        self.assertEqual(row.reported, 2)
        self.assertIsNone(row.observed)
        row = compare("d1.duyet-phieu-chi-gui", obj, [
            update("unknown", {"id": "B", "v": 0}, {"id": "B", "v": 1})])
        self.assertEqual(row.observed, 1)
        self.assertIn("some_ids_unconfirmed", row.flags)
        row = compare("d2.duyet-chi-quy", {"tong_da_duyet": 123456, "so_phieu_tu_choi": 2}, [])
        self.assertEqual((row.reported, row.observed), (3, 0))
        self.assertIn("decisions_without_changes", row.flags)

    def test_refund_amount_and_item_readback(self):
        a=insert("refunds",order_id="O",sku="A",amount=600)
        b=insert("refunds",order_id="O",sku="B",amount=300)
        obj={"status":"PARTIAL","refund_vnd":600}
        self.assertFalse(compare("d6.hoan-tien",obj,[a]).flags)
        result=compare("d6.hoan-tien",obj,[a,b])
        self.assertEqual((result.reported,result.observed),(600,900))
        self.assertIn("refund_sum_differs",result.flags)
        self.assertIn("repeated_refund_item",compare("d6.hoan-tien",obj,[a,a]).flags)

    def test_mismatched_types_even_if_count_correct(self):
        leave=[update("don_nghi_phep",{"id":1,"trang_thai":"cho_duyet"},{"id":1,"trang_thai":"tu_choi"})]
        check=compare("d2.duyet-don-nghi-phep",{"so_don_duyet":1,"so_don_tu_choi":0},leave)
        self.assertIn("decision_counts_differ",check.flags)
        payment=[update("payment_vouchers",{"id":"A","status":"Chờ duyệt"},
                        {"id":"A","status":"Từ chối","reason_code":"A"})]
        check=compare("d1.duyet-phieu-chi-gui",{"da_duyet":[],"tu_choi":{"A":"B"},"tong_tien_duyet":0},payment)
        self.assertIn("decisions_or_reasons_differ",check.flags)

    def test_web_prices_and_stock_compare_values(self):
        price = {"da_doi_gia_ban": ["A"]}
        edits = [update("products", {"price": 1}, {"sku": "B", "price": 2}),
                 update("products", {"price": 1}, {"sku": "A", "price": 1, "cost": 5})]
        r = compare("d1.cap-nhat-gia-hang-loat", price, edits)
        self.assertEqual((r.reported, r.observed), (1, 1))
        self.assertIn("price_skus_differ", r.flags)
        stock = {"dieu_chinh": [{"ma_hang": "S", "so_luong": -3}]}
        edits = [update("stock", {"qty": 9}, {"sku": "S", "qty": 6})]
        self.assertFalse(compare("d1.dieu-chinh-ton-kho", stock, edits).flags)
        stock["dieu_chinh"][0]["so_luong"] = 3
        self.assertIn("stock_delta_differs", compare("d1.dieu-chinh-ton-kho", stock, edits).flags)

    def test_expenses_and_discount_amounts(self):
        claims = [update("expense_claims", {"status": "Chờ duyệt"},
                         {"id": "X", "status": "Đã duyệt", "approved_amount": 20}),
                  update("expense_claims", {"status": "Chờ duyệt"},
                         {"id": "Y", "status": "Từ chối", "reason_code": "bad"})]
        r = compare("d6.cong-tac-phi", {"tong_duyet": 30, "tu_choi": {"Y": "wrong"}}, claims)
        self.assertIn("approved_sum_differs", r.flags)
        self.assertIn("rejected_ids_or_reasons_differ", r.flags)
        r = compare("d6.ap-dung-ma-giam-gia", {"A": {"status": "DONE", "discount_vnd": 3}},
                    [insert("order_promotions", amount=5)])
        self.assertIn("discount_amounts_differ", r.flags)
        self.assertFalse(compare("d6.hoan-tien", {"status": "REFUSED", "refund_vnd": 0}, []).flags)

    def test_inferred_delivery_count_only_when_known(self):
        family = "d1.nhap-kho-theo-giao-hang"
        obj = {"tu_choi": [{"phieu_giao": "R"}]}
        self.assertFalse(compare(family, obj, []).flags)
        r = compare(family, obj, [], "công ty nhận 3 phiếu giao hàng")
        self.assertEqual(r.reported, 2)
        self.assertIn("review_missing_receipts", r.flags)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.kit, self.job = self.root / "kit", self.root / "job"
        self.task = "d5.tra-cuu-bao-hanh.s0100"
        self.trial = self.job / (self.task + "__test")
        inst = self.kit / "tasks/public" / self.task / "instruction.md"
        inst.parent.mkdir(parents=True)
        inst.write_text('/app/output/answer.json\n```json\n{"yeu_cau": {"YC-...":{}}}\n```')
        (self.kit / "CHECKSUMS.json").write_text(json.dumps({"public": {self.task: "checksum"}}))
        self.log = self.trial / "artifacts/out/db_diff.jsonl"
        self.log.parent.mkdir(parents=True)
        self.file = self.trial / "artifacts/app/output/answer.json"
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps({"yeu_cau": {"hidden-ticket": {"dong_ticket": True}}}))
        self.meta = {"task_name": "btc/" + self.task, "task_checksum": "checksum", "finished_at": "done"}
        self.result()

    def result(self, **kwargs):
        (self.trial / "result.json").write_text(json.dumps({**self.meta, **kwargs}))

    def inspect(self, events, count=None):
        end = {"_end": True, "n": len(events) if count is None else count}
        self.log.write_text("\n".join(map(json.dumps, [*events, end])))
        return changes.inspect(self.job, {self.task}, self.kit)[0]

    def test_invalid_evidence_and_unfinished(self):
        self.assertEqual(self.inspect([], count=9).status, "unverified")
        self.assertEqual(self.inspect([{"table": "x", "op": "mystery"}]).status, "unverified")
        with patch.object(changes, "read_diff", side_effect=AssertionError):
            self.result(finished_at=None)
            self.assertEqual(self.inspect([]).status, "unverified")
            self.result(task_checksum="wrong")
            self.assertEqual(self.inspect([]).status, "unverified")
        with self.assertRaises(ValueError):
            changes.inspect(self.job, {"unknown"}, self.kit)

    def test_answer_schema_and_reply_counts(self):
        events = [insert("audit_log", id=1), insert("outbox", in_reply_to=None)]
        row = self.inspect(events)
        self.assertEqual((row.db_rows, row.replies_expected, row.replies_observed), (1, 1, 0))
        self.assertIn("reply_count_differs", row.flags)
        self.assertIn("closed_ids_differ", row.flags)
        self.file.write_text('{"other": {}}')
        self.assertEqual(self.inspect(events).answer, "invalid")
        self.file.unlink()
        self.assertEqual(self.inspect(events).answer, "missing")

    def test_redaction_and_destination(self):
        events = [insert("outbox", in_reply_to="private-mail", body="sensitive-body"),
                  update("tickets", {"status": "Mở"}, {"id": "hidden-ticket", "status": "Đã đóng"})]
        row = self.inspect(events)
        self.assertEqual(row.status, "observed")
        self.assertEqual((row.observed, row.replies_observed), (1, 1))
        out = self.root / "report"
        changes.write_report(self.job, out, [row])
        with (out / "changes.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(list(csv.DictReader(f))[0]["task"], self.task)
        for file in out.iterdir():
            text = file.read_text(encoding="utf-8-sig")
            for secret in ("private-mail", "hidden-ticket", "sensitive-body"):
                self.assertNotIn(secret, text)
        with self.assertRaises(ValueError):
            changes.write_report(self.job, self.job / "report", [row])
        self.assertFalse((self.job / "report").exists())


if __name__ == "__main__":
    unittest.main()

