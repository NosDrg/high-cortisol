"""Offline output checks. No shell, API, container or real task files needed for the probe."""
import io
import re
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from braindead.actions import Container, targets


def result(stdout, return_code=0, stderr=""):
    return SimpleNamespace(stdout=stdout, return_code=return_code, stderr=stderr)


class TargetTests(unittest.TestCase):
    def test_kit_paths_unchanged(self):
        root = Path(__file__).resolve().parents[1] / "kit" / "tasks"
        if not root.exists():
            self.skipTest("Optional starter kit absent")
        paths = list(root.glob("*/*/instruction.md"))
        self.assertEqual(len(paths), 106)
        old = re.compile(r"/app/output/[\w.-]+(?:/|(?=[\s)\x60,:;]|$))")
        for path in paths:
            with self.subTest(task=path.parent.name):
                text = path.read_text(encoding="utf-8-sig")
                self.assertEqual(targets(text), sorted(set(old.findall(text))))

    def test_nested_quotes_and_punctuation(self):
        text = ('Ghi "/app/output/tổng hợp/tháng 1.csv", “/app/output/so.xlsx”, '
                "'/app/output/abc.json' và (/app/output/a/b.txt). "
                'Ghi lại /app/output/abc.json. [Xem /app/output/abc.json]')
        self.assertEqual(targets(text), [
            "/app/output/a/b.txt", "/app/output/abc.json",
            "/app/output/so.xlsx", "/app/output/tổng hợp/tháng 1.csv",
        ])

    def test_directory_template_and_no_targets(self):
        text = "Ghi \x60/app/output/sub/dir/<đường dẫn tương đối>\x60 và /app/output/sub/dir/."
        self.assertEqual(targets(text), ["/app/output/sub/dir/"])
        self.assertEqual(targets("Không ghi tệp vào /app/output/."), [])

    def test_reject_unsafe(self):
        for suffix in ("../x", "sub/../../x", "x/..", "./x", "a//b", "x\\..\\file",
                       "a/<path>/../x", "<name>", "a/\x00"):
            with self.subTest(suffix=suffix):
                self.assertEqual(targets(f"\x60/app/output/{suffix}\x60"), [])
        self.assertFalse(targets("/other/app/output/abc.txt /app/outputx/b.txt"))


def workbook(xml=None):
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as z:
        z.writestr("xl/workbook.xml", xml or "<workbook><sheets><sheet/></sheets></workbook>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    return content.getvalue()


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.files = {}
        self.dirs = set()
        self.links = set()
        self.listed = []
        # Emulate POSIX paths even on Windows. The actual probe can only read
        # these in-memory fixtures, and never gets an API for writing.
        fixture = self

        class MemoryPath(PurePosixPath):
            def is_file(self):
                return str(self) in fixture.files

            def is_dir(self):
                return str(self) in fixture.dirs

            def is_symlink(self):
                return str(self) in fixture.links

            def stat(self):
                return SimpleNamespace(st_size=len(fixture.files[str(self)]))

            def read_text(self, encoding):
                return fixture.files[str(self)].decode(encoding)

            def open(self, mode="r", encoding=None, newline=None):
                fixture.assertIn(mode, ("r", "rb"))
                if mode == "rb":
                    return io.BytesIO(fixture.files[str(self)])
                return io.StringIO(self.read_text(encoding), newline=newline)

            def iterdir(self):
                fixture.listed.append(str(self))
                for name in fixture.dirs | fixture.links | set(fixture.files):
                    p = MemoryPath(name)
                    if p.parent == self:
                        yield p

        def run_probe(command, timeout_sec):
            self.assertTrue(command.startswith("python3 -I -B -S - <<"))
            code = command.split("\n", 1)[1].rsplit("\n", 1)[0]
            stdout = io.StringIO()
            with patch("pathlib.Path", MemoryPath), redirect_stdout(stdout):
                exec(code, {})
            return result(stdout.getvalue())

        self.env = SimpleNamespace(exec=AsyncMock(side_effect=run_probe))

    async def test_valid_files_and_empty_directory(self):
        self.files.update({
            "/app/output/answer.json": b'{"n": 0}',
            "/app/output/sub/list.json": b"[]",
            "/app/output/a.csv": b'\xef\xbb\xbfname,price\n"x,y",2\n',
            "/app/output/b.txt": b"0",
            "/app/output/c.XLSX": workbook(),
        })
        self.dirs.add("/app/output/empty")
        c = Container(self.env, " ".join(self.files) + " /app/output/empty/")
        self.assertEqual(await c.check_outputs(), "OUTPUT_OK")
        self.assertEqual(self.listed, ["/app/output/empty"])
        self.assertFalse(c.acted)
        self.assertFalse(c.finished)

    async def test_invalid_files(self):
        cases = [
            ("json", b"null"), ("json", b"{"), ("json", b'{"x":NaN}'),
            ("csv", b" \t,\n"), ("csv", b'a,b\n"unterminated\n'),
            ("txt", b"\xef\xbb\xbf  \n"), ("txt", b"\xff"),
            ("xlsx", b"not zip"), ("xlsx", workbook("<workbook>")),
            ("xlsx", workbook("<workbook/>")), ("unknown", b""),
        ]
        for suffix, data in cases:
            with self.subTest(suffix=suffix, sample=data[:12]):
                path = "/app/output/sub/a." + suffix
                self.files[path] = data
                c = Container(self.env, path)
                self.assertTrue((await c.check_outputs()).startswith("Kiểm tra lại: " + path))

    async def test_missing_file_and_directory(self):
        c = Container(self.env, "/app/output/a.csv /app/output/sub/")
        message = await c.check_outputs()
        self.assertIn("Kiểm tra lại: /app/output/a.csv missing file", message)
        self.assertIn("/app/output/sub/ missing directory", message)

    async def test_symlinks_on_path_and_in_tree(self):
        path = "/app/output/sub/a.json"
        self.files[path] = b"{}"
        self.dirs.update(("/app/output/sub", "/app/output/sub/deep"))
        for link in ("/app/output", "/app/output/sub", path):
            with self.subTest(link=link):
                self.links = {link}
                self.assertIn("symlink", await Container(self.env, path).check_outputs())
        self.links = {"/app/output/sub/deep/link"}
        self.assertIn("symlink", await Container(self.env, "/app/output/sub/").check_outputs())

    async def test_unexpected_result_is_unknown(self):
        for reply in (TimeoutError(), RuntimeError("private"), result("private"),
                      result("OUTPUT_OK", 1), result("OUTPUT_OK", stderr="private")):
            with self.subTest(reply=reply):
                self.env.exec.side_effect = [reply]
                c = Container(self.env, "/app/output/a.json")
                message = await c.check_outputs()
                self.assertTrue(message.startswith("Chưa xác minh:"))
                self.assertNotIn("private", message)

    async def test_finish_guard_and_no_target(self):
        c = Container(self.env, "Lưu trong ứng dụng, không ghi vào /app/output/.")
        self.assertEqual(await c.check_outputs(), "NO_TARGETS")
        await c.call("finish", {"summary": "done"})
        self.assertFalse(c.finished)
        c.acted = True
        await c.call("finish", {"summary": "done"})
        self.assertTrue(c.finished)
        self.env.exec.assert_not_awaited()

    async def test_finish_rechecks_current_files(self):
        c = Container(self.env, "/app/output/answer.json")
        c.acted = True
        self.assertIn("Kiểm tra lại:", await c.call("finish", {"summary": "done"}))
        self.assertFalse(c.finished)
        self.files["/app/output/answer.json"] = b"{}"
        await c.call("finish", {"summary": "done"})
        self.assertTrue(c.finished)
        self.assertEqual(self.env.exec.await_count, 2)
