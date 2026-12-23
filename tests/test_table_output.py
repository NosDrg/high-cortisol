"""Offline single-table writer tests. Only generated Python runs in a temporary directory."""
import contextlib
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from braindead.table_output import call, schema


CSV = """Đọc ảnh trong thư mục /app/files/photos/. Ghi /app/output/result.csv đúng một dòng dữ liệu.
| mã | địa chỉ | ngày lập | tiền |
|---|---|---|---|
| giữ số 0 ở đầu | như trên ảnh | dạng dd/mm/yyyy hh:mm | số nguyên đồng |
Nếu mờ thì ghi đúng cụm \x60không đọc được\x60.
"""
HEADER = ["mã", "địa chỉ", "ngày lập", "tiền"]
DATA = ["00025", 'Lô A, "Hòa Bình"', "02/04/2026 07:05", 800]
XLSX = """Thư mục chứa 9 ảnh của 3 quầy khác nhau. Ghi /app/output/tien.xlsx gồm một sheet tên \x60Thu chi\x60.
Dòng 1 là dòng tiêu đề với hai cột: \x60Quầy\x60 và \x60Số tiền\x60.
Mỗi quầy đúng một dòng, tiền ghi số nguyên đồng. Nếu quá mờ ghi đúng cụm \x60không rõ\x60."""
GROUPS = [["Quầy", "Số tiền"], ["A", 400], ["B", "320"], ["C", "không rõ"]]


def args(rows, **params):
    return dict(rows_json=json.dumps(rows, ensure_ascii=False), **params)


class TableOutputTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = SimpleNamespace(task=CSV, acted=False, finished=False,
                                   shell=AsyncMock(return_value="TABLE_SAVED"))

    def test_only_photo_table_targets(self):
        for text in ["/app/output/result.csv", "Ảnh /app/output/x.json",
                     "Ảnh /app/output/../x.csv", "Ảnh /app/output/sub/a.csv",
                     CSV + " và /app/output/extra.txt", CSV + " DISPLAY=:99", CSV + " .session"]:
            self.assertIsNone(schema(text), text)
        for text in (CSV, XLSX):
            fn = schema(text)["function"]
            self.assertEqual(fn["name"], "write_table")
            self.assertEqual(fn["parameters"]["required"], ["rows_json"])
            self.assertFalse(fn["parameters"]["additionalProperties"])
            self.assertEqual("sheet_name" in fn["parameters"]["properties"], text == XLSX)

    async def test_rejects_malformed_and_placeholder_inputs(self):
        for bad in [None, {}, {"rows_json": []}, {"rows_json": "["},
                    args([HEADER, DATA], path="/tmp/other.csv"), args([HEADER, DATA], sheet_name="other"),
                    args([HEADER]), args([HEADER, DATA, DATA]), args([HEADER[::-1], DATA]),
                    args([HEADER, DATA[:-1]]), args([HEADER, HEADER]), args([HEADER, [25, *DATA[1:]]]),
                    args(["abc", DATA])]:
            self.assertIn("Chưa thể", await call(bad, self.env))
        for value in ["", " test ", "test2", "...", "<địa chỉ>", None, True, {}, [],
                      float("nan"), float("inf"), "  =1+1", "@sum(A:A)", "a\nb"]:
            row = DATA.copy()
            row[1] = value
            self.assertIn("Chưa thể", await call(args([HEADER, row]), self.env))
        self.env.shell.assert_not_called()

    async def test_validates_date_and_money(self):
        for value in ["31/02/2026 15:30", "3/4/2026", "02/04/2026 25:00"]:
            self.assertIn("Chưa thể", await call(args([HEADER, [*DATA[:2], value, 10]]), self.env))
        for value in [0.3, "7.000 đồng", "không rõ", "9e99"]:
            self.assertIn("Chưa thể", await call(args([HEADER, [*DATA[:-1], value]]), self.env))
        self.env.shell.assert_not_called()
        result = await call(args([HEADER, [*DATA[:-1], "không đọc được"]]), self.env)
        self.assertIn("Đã lưu", result)

    async def test_infers_headers_sheet_number_of_groups_and_amounts(self):
        self.env.task = XLSX
        for wrong in [args(GROUPS, sheet_name="bad"), args(GROUPS, sheet_name=["bad"]),
                      args(GROUPS[:-1]), args([["khác", "tiền"], *GROUPS[1:]]),
                      args([*GROUPS[:-1], ["A", 1]]), args([*GROUPS[:-1], ["C", "n/a"]])]:
            self.assertIn("Chưa thể", await call(wrong, self.env))
        self.env.shell.assert_not_called()
        result = await call(args(GROUPS), self.env)
        self.assertIn("Đã lưu", result)
        script = self.env.shell.await_args.args[0]
        self.assertIn("sheet='Thu chi'", script)
        self.assertIn("['B', 320]", script)

    async def test_duplicates_when_one_row_per_receipt(self):
        self.env.task = CSV.replace("đúng một dòng dữ liệu", "mỗi phiếu đúng một dòng") + " Chỉ nhập một lần."
        self.assertIn("Trùng", await call(args([HEADER, DATA, DATA]), self.env))
        self.env.shell.assert_not_called()

    async def test_no_unconfirmed_write_retried(self):
        self.env.shell.side_effect = TimeoutError("private")
        result = await call(args([HEADER, DATA]), self.env)
        self.assertIn("Chưa thể", result)
        self.assertNotIn("private", result)
        self.assertFalse(self.env.acted)
        self.env.shell.assert_awaited_once()

    def local_writer(self, temp):
        root = Path(temp).resolve()
        def run(script):
            src = script.split("\n", 1)[1].rsplit("\n", 1)[0]
            source = src.replace("/app/output", root.as_posix())
            if source == src:
                raise AssertionError("writer must use the fixed output root")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                exec(compile(source, "test_writer", "exec"), {})
            return buf.getvalue().strip()
        self.env.shell.side_effect = run
        return root

    async def test_csv_roundtrip_preserves_quotes_diacritics_and_leading_zeros(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.local_writer(temp)
            result = await call(args([HEADER, DATA]), self.env)
            self.assertIn("Đã lưu", result)
            self.assertTrue(self.env.acted)
            with (root / "result.csv").open(encoding="utf8", newline="") as f:
                self.assertEqual(list(csv.reader(f)), [HEADER, list(map(str, DATA))])

    async def test_failed_verification_keeps_original_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.local_writer(temp)
            dest = root / "result.csv"
            dest.write_text("original", encoding="utf8")
            with patch("csv.reader", return_value=[]):
                self.assertIn("Chưa thể", await call(args([HEADER, DATA]), self.env))
            self.assertEqual(dest.read_text(encoding="utf8"), "original")
            self.assertEqual(list(root.iterdir()), [dest])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is only required inside the task")
    async def test_excel_roundtrip_preserves_literals_and_numeric_cells(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as temp:
            root = self.local_writer(temp)
            self.env.task = XLSX
            rows = [GROUPS[0], ["=3+1", 400], *GROUPS[2:]]
            result = await call(args(rows, sheet_name="Thu chi"), self.env)
            self.assertIn("Đã lưu", result)
            book = openpyxl.load_workbook(root / "tien.xlsx", data_only=False)
            try:
                self.assertEqual(book.sheetnames, ["Thu chi"])
                self.assertEqual(book.active["A2"].data_type, "s")
                self.assertEqual(book.active["A2"].value, "=3+1")
                self.assertEqual(book.active["B3"].value, 320)
                self.assertEqual(book.active["B4"].value, "không rõ")
            finally:
                book.close()


if __name__ == "__main__":
    unittest.main()
