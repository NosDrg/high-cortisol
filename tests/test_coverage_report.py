"""Offline fixtures for exported job files. No agent traces or external APIs."""
import csv
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import coverage_report as report


class CoverageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.kit = self.root / "kit"
        self.job = self.root / "job"
        self.task = "d1.demo.s0100"
        self.trial = self.job / (self.task + "__id")
        self.output = self.trial / "artifacts" / "app" / "output"
        self.output.mkdir(parents=True)
        self.instruction = self.kit / "tasks/public" / self.task / "instruction.md"
        self.instruction.parent.mkdir(parents=True)
        self.index = self.kit / "CHECKSUMS.json"
        self.index.write_text(json.dumps({"public": {self.task: "abc"}}), encoding="utf-8")
        self.instruction.write_text("/app/output/a.json", encoding="utf-8")
        self.meta = {"task_name": "btc/" + self.task, "task_checksum": "abc", "finished_at": "done"}
        self.result()

    def result(self, **kwargs):
        (self.trial / "result.json").write_text(json.dumps({**self.meta, **kwargs}), encoding="utf-8")

    def row(self):
        return report.audit(self.job, self.kit)[0]

    def test_finished_only_and_unique(self):
        with patch.object(report, "inspect_target", side_effect=AssertionError):
            self.result(finished_at=None)
            self.assertEqual(self.row().trial, "unfinished")
            self.result(task_checksum="different")
            self.assertEqual(self.row().trial, "mismatch")
            (self.job / (self.task + "__second")).mkdir()
            self.assertEqual(self.row().trial, "duplicate")

    def test_long_trial_id_and_only(self):
        prefix = "d5.cap-nhat-thong-tin-khach.s010"
        task = prefix + "0"
        self.index.write_text(json.dumps({"public": {task: "abc", prefix + "2": "xyz"}}))
        instruction = self.instruction.parent.parent / task / "instruction.md"
        instruction.parent.mkdir()
        instruction.write_text("/app/output/answer.json")
        self.result(task_name="btc/" + task)
        self.trial.rename(self.job / (prefix + "__id"))
        self.assertEqual(report.audit(self.job, self.kit, {task})[0].trial, "finished")
        with self.assertRaises(ValueError):
            report.audit(self.job, self.kit, {"unknown"})

    def test_json_and_directory(self):
        self.instruction.write_text('/app/output/a.json /app/output/dir/\n```json\n'
                                    '{"ok":[{"nested": <integer>}, ...]}\n```')
        obj = self.output / "a.json"
        folder = self.output / "dir"
        folder.mkdir()
        obj.write_text('{"ok":[0]}')
        self.assertEqual(self.row().status, "partial")
        (folder / "child").write_bytes(b"x")
        self.assertEqual(self.row().status, "complete")
        for bad in ('{"ok":[]}', '{"ok":[null]}', '{"ok":[NaN]}', '{"ok": 4}',
                    '{"other":1}', '{"ok":[1],"ok":[1]}', "{}", "invalid"):
            obj.write_text(bad)
            self.assertEqual(self.row().status, "review", bad)
        self.assertEqual(report.inspect_target(self.trial, "/app/output/../result.json", "")[0], False)

    def test_csv_and_txt(self):
        for suffix, text, good, bad in [
            ("csv", "| a | b |\n|---|---|\n", 'a,b\n"x,y",2\n', ["a,b", "a,b\n1", "b,a\n1,2"]),
            ("csv", "Không cần dòng tiêu đề", 'x,"a,b",2\n', ["", "x,y"]),
            ("txt", "- `field=`", "field=0", ["field=", "other=1", "  "]),
        ]:
            self.instruction.write_text(f"/app/output/data.{suffix}\n{text}", encoding="utf-8")
            path = self.output / ("data." + suffix)
            path.write_text(good)
            self.assertEqual(self.row().status, "complete")
            for b in bad:
                path.write_text(b)
                self.assertNotEqual(self.row().status, "complete")

    def test_workbook_rows(self):
        self.instruction.write_text("/app/output/data.xlsx")
        path = self.output / "data.xlsx"
        path.write_bytes(b"invalid")
        self.assertEqual(self.row().status, "review")
        for n in (0, 1, 2):
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="test"><sheets>'
                           '<sheet r:id="s"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship '
                           'Id="s" Type="test/worksheet" Target="worksheets/s.xml"/></Relationships>')
                z.writestr("xl/worksheets/s.xml", "<worksheet><sheetData>" +
                           "<row><c><v>0</v></c></row>" * n + "</sheetData></worksheet>")
            self.assertEqual(self.row().checked, int(n == 2))

    def test_gui_final_fields_and_redaction(self):
        self.instruction.write_text("- trường 'Name'\n| `id` | ID |", encoding="utf-8")
        diff = self.trial / "artifacts/out/db_diff.jsonl"
        diff.parent.mkdir()
        self.assertEqual(self.row().status, "unverified")
        events = []

        def save(key, value):
            events.append({"table": "form_dap_an", "op": "update",
                           "row": {"nhan": key, "truong": key, "gia_tri": value}})

        def snapshot(complete=True):
            end = [{"_end": True, "n": len(events)}] if complete else []
            diff.write_text("\n".join(map(json.dumps, events + end)))
            return self.row()

        self.assertEqual(snapshot().status, "none")
        save("Name", "sensitive")
        save("Name", "sensitive")
        save("unknown", "x")
        self.assertEqual(snapshot().checked, 1)
        save("id", "0")
        self.assertEqual(snapshot().status, "complete")
        save("id", " ")
        self.assertEqual(snapshot().status, "partial")
        self.assertEqual(snapshot(False).status, "unverified")
        rows = [snapshot()]
        out = self.root / "report"
        report.write_report(self.job, out, rows)
        with (out / "coverage.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(list(csv.DictReader(f))[0]["checked"], "1")
        for p in out.iterdir():
            self.assertNotIn("sensitive", p.read_text(encoding="utf-8-sig"))
        with self.assertRaises(ValueError):
            report.write_report(self.job, self.job / "bad", rows)
        self.assertFalse((self.job / "bad").exists())


if __name__ == "__main__":
    unittest.main()

