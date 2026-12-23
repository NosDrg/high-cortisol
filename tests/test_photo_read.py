"""Offline tests for bounded, source-only photo observations."""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from braindead import photo_read


TASK = "Có ảnh trong \x60/app/files/source/\x60. Đọc đúng tổng trên ảnh."
SOURCE = "/app/files/source/Hóa đơn.png"
TEMP = "/tmp/t2-photo-check.png"
IMAGE = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,eA=="}}]


class PhotoTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = SimpleNamespace(task=TASK, acted=False, finished=False, view_image=AsyncMock(return_value=IMAGE),
                                   shell=AsyncMock(return_value="PHOTO " + TEMP + " 1024 2100 1600 1641"))

    def test_schema_scoped_to_source_photo_tasks(self):
        for text in ["Không có ảnh ở đây", "Ảnh trong /app/output/", "Ảnh từ /app/files/x.pdf",
                     TASK + " DISPLAY=:99", TASK + " .session", "Tệp /app/files/in/"]:
            self.assertIsNone(photo_read.schema(text))
        for text in [TASK, "Đọc /app/files/mau.JPG.", "Ảnh từ /app/files/"]:
            spec = photo_read.schema(text)["function"]
            self.assertEqual(spec["name"], "photo_read")
            self.assertEqual(spec["parameters"]["required"], ["path"])
            self.assertFalse(spec["parameters"]["additionalProperties"])

    async def test_rejects_unauthorized_inputs(self):
        for path in [None, 1, [], "a.png", "/app/files/else/a.jpg", "/app/files/source/../a.png",
                     "/app/files/source/sub/.secret.png", "/app/files/source2/a.png",
                     "/app/files/source//img.png", "/app/files/source/a.txt", "/tmp/test.png",
                     "/app/files/source/target\nbad.png", "/app/files/source/bad\\file.png"]:
            self.assertIsInstance(await photo_read.call({"path": path}, self.env), str)
        self.env.task = "Đọc ảnh /app/files/ok.jpg"
        self.assertIsInstance(await photo_read.call({"path": "/app/files/other.png"}, self.env), str)
        self.env.shell.assert_not_called()

    async def test_rejects_invalid_boxes_and_parameters(self):
        for params in [{"box": [0, 0, 100, 111]}, {"box": [0, 40, 40, 40]}, {"box": "top"},
                       {"box": [0, -1, 40, 50]}, {"box": [2, 0, 1, 4]}, {"box": [True, 0, 9, 20]},
                       {"box": [0, 1, 2]}, {"region": "unknown"}, {"region": []}, {"code": "pass"},
                       {"previous_note": "x" * 361}]:
            self.assertIsInstance(await photo_read.call({"path": SOURCE, **params}, self.env), str)
        self.env.shell.assert_not_called()

    async def test_returns_labeled_crop_and_cleans_only_temp_file(self):
        args = {"path": SOURCE, "previous_note": "prior_file, model notes only"}
        result = await photo_read.call(args, self.env)
        self.assertTrue(self.env.acted)
        self.assertEqual(result[-1], IMAGE[0])
        self.assertIn("Hóa đơn.png", result[0]["text"])
        self.assertIn("[0, 50, 100, 100]", result[0]["text"])
        self.env.view_image.assert_awaited_once_with(TEMP)
        crop, cleanup = [c.args[0] for c in self.env.shell.await_args_list]
        self.assertNotIn("prior_file", crop)
        self.assertIn(SOURCE, crop)
        self.assertIn(TEMP, cleanup)
        self.assertNotIn(SOURCE, cleanup)

    async def test_box_takes_precedence(self):
        await photo_read.call({"path": SOURCE, "region": "full", "box": [10, 16, 54, 36]}, self.env)
        first = self.env.shell.await_args_list[0].args[0]
        self.assertIn("box=[10, 16, 54, 36]", first)
        compile(first.split("\n", 1)[1].rsplit("\n", 1)[0], "crop", "exec")

    async def test_rejects_malformed_output_without_touching_arbitrary_path(self):
        self.env.shell.return_value = "PHOTO /app/files/source/img.png 322 280 1288 1120"
        result = await photo_read.call({"path": SOURCE}, self.env)
        self.assertIsInstance(result, str)
        self.env.shell.assert_awaited_once()
        self.env.view_image.assert_not_called()
        self.assertFalse(self.env.acted)

    async def test_decode_error_sanitized_and_cleaned(self):
        self.env.view_image.side_effect = RuntimeError("private path")
        result = await photo_read.call({"path": SOURCE}, self.env)
        self.assertIsInstance(result, str)
        self.assertNotIn("private path", result)
        self.assertFalse(self.env.acted)
        self.assertEqual(self.env.shell.await_count, 2)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires the task's Pillow package")
    async def test_real_source_crop_and_orientation(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            pic = root / "fixture.png"
            original = Image.new("RGBA", (200, 100), (210, 0, 0, 255))
            original.paste((0, 60, 220, 255), (100, 0, 200, 100))
            original.paste((0, 0, 0, 0), (160, 30, 190, 70))
            exif = Image.Exif()
            exif[274] = 6  # Rotate clockwise. Right half becomes the bottom.
            original.save(pic, exif=exif)
            before = pic.read_bytes()
            await photo_read.call({"path": SOURCE}, self.env)
            command = self.env.shell.await_args_list[0].args[0]
            source = command.split("\n", 1)[1].rsplit("\n", 1)[0]
            source = source.replace(repr(SOURCE), repr(str(pic))).replace(
                'p.parts[:3] != ("/", "app", "files")', 'p.parent != root').replace('dir="/tmp"', 'dir=root')
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                exec(compile(source, "test_crop", "exec"), {"root": root})
            self.assertTrue(log.getvalue().strip().endswith(" 100 200 400 400"))
            output = next(root.glob("t2-photo-*.png"))
            with Image.open(output) as crop:
                self.assertEqual(crop.size, (400, 400))
                self.assertEqual(crop.getpixel((100, 90)), (0, 60, 220))
                self.assertEqual(crop.getpixel((200, 300)), (255, 255, 255))
            self.assertEqual(pic.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
