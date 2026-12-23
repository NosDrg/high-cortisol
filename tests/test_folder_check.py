"""Run only the isolated folder probe against disposable offline fixtures."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from braindead import folder_check


TASK = ('/app/chia_se/ /app/files/quy_che_don_dep.pdf /app/output/answer.json '
        '/app/output/da_sap_xep/ {"giu_lai": [], "trung_lap": []}')


class FolderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "chia_se"
        self.src.mkdir()
        self.out = self.root / "output"
        self.dst = self.out / "da_sap_xep/DA-201"
        self.dst.mkdir(parents=True)
        self.answer = self.out / "answer.json"
        self.report([], [])
        self.worker = SimpleNamespace(task=TASK, _exec=AsyncMock(side_effect=self.execute))

    def report(self, held, groups):
        self.answer.write_text(json.dumps({"giu_lai": held, "trung_lap": groups}), encoding="utf-8")

    def execute(self, command, seconds):
        self.assertTrue(command.startswith("python3 -I -B -S - <<"))
        src = command.split("\n", 1)[1].rsplit("\n", 1)[0]
        self.assertIn('app = Path("/app")', src)
        src = src.replace('app = Path("/app")', "app = Path(" + repr(str(self.root)) + ")")
        output = io.StringIO()
        with redirect_stdout(output):
            exec(src, {})
        return output.getvalue().strip()

    def add(self, rel, data):
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    async def run_check(self):
        return await folder_check.reconcile(self.worker)

    async def test_only_shared_cleanup(self):
        self.worker.task = TASK.replace("da_sap_xep", "other")
        self.assertEqual(await self.run_check(), "OK")
        self.worker._exec.assert_not_called()
        public = Path(__file__).resolve().parents[1] / "kit/tasks/public"
        if public.is_dir():
            found = {p.parent.name for p in public.glob("*/instruction.md")
                     if folder_check.applies(p.read_text(encoding="utf-8-sig"))}
            self.assertEqual(found, {p.name for p in public.glob("d3.don-thu-muc-chung.*")})

    async def test_copied_files_do_not_imply_held(self):
        for i, kind in enumerate(("ke_hoach", "bao_cao", "bien_ban")):
            data = f"file {i}".encode()
            self.add(f"old/file{i}.txt", data)
            (self.dst / (kind + ".txt")).write_bytes(data)
        before = self.answer.read_bytes()
        self.assertEqual(await self.run_check(), "OK")
        self.assertEqual(before, self.answer.read_bytes())

    async def test_three_way_duplicates_and_distinct_hold_preserved(self):
        paths = ["a/file.txt", "b/file.txt", "c/old.txt"]
        for path in paths:
            self.add(path, b"same")
        self.add("other/file.txt", b"diff")
        self.add("hold.txt", b"sealed")
        self.report(["hold.txt"], [["other/file.txt"]])
        (self.dst / "bao_cao.txt").write_bytes(b"same")
        self.assertEqual(await self.run_check(), "OK")
        self.assertEqual(json.loads(self.answer.read_text(encoding="utf-8")),
                         {"giu_lai": ["hold.txt"], "trung_lap": [paths]})
        self.assertEqual({x.name for x in self.out.iterdir()}, {"da_sap_xep", "answer.json"})
        self.assertEqual((self.src / paths[0]).read_bytes(), b"same")
        self.assertEqual(await self.run_check(), "OK")

    async def test_held_originals_and_exact_bytes(self):
        marker = "Tình trạng: GIU_LAI".encode()
        self.add("held.txt", marker)
        self.add("copy.txt", marker)
        self.assertIn("GIU_LAI", await self.run_check())
        self.report(["held.txt", "copy.txt"], [])
        (self.dst / "ke_hoach.txt").write_bytes(marker)
        self.assertIn("niêm phong", await self.run_check())
        self.report(["../held.txt"], [])
        self.assertIn("đường dẫn", await self.run_check())

    async def test_no_guess_by_name_no_extra_files(self):
        self.add("bao_cao.txt", b"abc")
        self.add("else/bao_cao.txt", b"abc")
        saved = self.answer.read_bytes()
        for name, data, expected in [("bao_cao.txt", b"xyz", "byte"),
                                     ("bao_cao_bao_cao.txt", b"abc", "Điều 3"),
                                     ("bao_cao.pdf", b"abc", "Điều 3")]:
            path = self.dst / name
            path.write_bytes(data)
            self.assertIn(expected, await self.run_check())
            self.assertEqual(self.answer.read_bytes(), saved)
            path.unlink()
        for name in ("ke_hoach.txt", "bao_cao.txt"):
            (self.dst / name).write_bytes(b"abc")
        self.assertIn("giống", await self.run_check())

    async def test_ambiguous_outputs_and_failed_replace(self):
        self.add("a.txt", b"abc")
        self.add("b.txt", b"abc")
        self.add("c.pdf", b"def")
        (self.dst / "ke_hoach.txt").write_bytes(b"abc")
        pdf = self.dst / "ke_hoach.pdf"
        pdf.write_bytes(b"def")
        self.assertIn("một bản", await self.run_check())
        pdf.unlink()
        before = self.answer.read_bytes()
        with patch.object(os, "replace", side_effect=OSError):
            self.assertNotEqual(await self.run_check(), "OK")
        self.assertEqual(before, self.answer.read_bytes())
        self.assertEqual({x.name for x in self.out.iterdir()}, {"da_sap_xep", "answer.json"})

    async def test_explicit_status_in_docx_and_draft_txt(self):
        docx = io.BytesIO()
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("word/document.xml",
                       '<document><p><r><t>Tình trạng lưu hành: </t></r><r><t>GIU_LAI</t></r></p></document>')
        self.add("file.docx", docx.getvalue())
        self.assertIn("GIU_LAI", await self.run_check())
        self.report(["file.docx"], [])
        draft = "Trạng thái kiểm soát: Dự thảo chờ phê duyệt (chưa ban hành)".encode()
        self.add("file.txt", draft)
        self.assertEqual(await self.run_check(), "OK")
        (self.dst / "bao_cao.txt").write_bytes(draft)
        self.assertIn("dự thảo", await self.run_check())

    async def test_mismatched_project_and_document_kind(self):
        src = self.add("old.txt", "HỒ SƠ (Mã: DA-202)\nChủng loại văn bản: Tài liệu thiết kế".encode())
        dest = self.dst / "ke_hoach.txt"
        dest.write_bytes(src.read_bytes())
        self.assertIn("Mã dự án", await self.run_check())
        src.write_bytes("Dự án (DA-201) - Tài liệu thuộc nhóm Tài liệu thiết kế.".encode())
        dest.write_bytes(src.read_bytes())
        self.assertIn("loại văn bản", await self.run_check())
        dest.rename(self.dst / "thiet_ke.txt")
        self.assertEqual(await self.run_check(), "OK")

    async def test_unknown_response_never_means_success(self):
        self.worker._exec = AsyncMock(return_value="unexpected response")
        self.assertNotEqual(await self.run_check(), "OK")
        self.worker._exec = AsyncMock(side_effect=TimeoutError)
        self.assertNotEqual(await self.run_check(), "OK")


if __name__ == "__main__":
    unittest.main()
