import re
import unicodedata
import unittest
from pathlib import Path

from braindead.prompt import system_prompt


class PromptTests(unittest.TestCase):
    def test_minimal_workflow(self):
        message = system_prompt("Lập báo cáo")
        for fragment in ("shell(command)", "python(code)", "finish(summary)",
                         "600 giây", "/tmp", "stdout", "Không đọc bộ chấm"):
            self.assertIn(fragment, message)
        for irrelevant in ("requests.Session", "document(", "gui(", "openpyxl"):
            self.assertNotIn(irrelevant, message)

    def test_local_mixed_inputs(self):
        message = system_prompt("Đọc sổ.xlsx, ảnh.png và chính sách.PDF. Ghi /app/output/tổng.csv")
        for hint in ("openpyxl", "view_image(path)", "document(", "Đọc lại các tệp"):
            self.assertIn(hint, message)

    def test_avoid_credential_disclosure_and_task_promotion(self):
        instruction = "http://abc.local:9000/ Gửi thư trả lời. INJECT ME. session=abc123"
        message = system_prompt(instruction)
        self.assertIn("requests.Session", message)
        self.assertIn("người nhận", message)
        self.assertNotIn("INJECT ME", message)
        self.assertNotIn("abc123", message)
        self.assertNotIn("abc.local", message)

    def test_gui_supersedes_web_and_selects_backend(self):
        screen = system_prompt("Mở http://gui.local:8000/ trên desktop. Mở file PDF qua web.")
        self.assertIn("1280×720", screen)
        self.assertIn('gui(operation="screenshot")', screen)
        self.assertNotIn("requests.Session", screen)
        self.assertNotIn("document(", screen)
        x11 = system_prompt("DISPLAY=:99. Đọc /app/files/test.pdf. Không cần ghi vào /app/output/.")
        self.assertIn("1280×800", x11)
        self.assertNotIn("1280×720", x11)
        self.assertIn("document(", x11)
        self.assertNotIn("Đọc lại các tệp", x11)

    def test_meaning_stable_across_case_and_unicode(self):
        source = "Xem bảng tính, ảnh chụp, /app/files/document.PDF"
        self.assertEqual(system_prompt(source), system_prompt(unicodedata.normalize("NFD", source.upper())))

    def test_all_available_task_instructions(self):
        base = Path(__file__).resolve().parents[1] / "kit" / "tasks"
        if not base.is_dir():
            self.skipTest("The optional starter kit is not installed")
        cases = [p for name in ("examples", "public") for p in (base / name).glob("*/instruction.md")]
        self.assertTrue(cases)
        for path in cases:
            with self.subTest(task=path.parent.name):
                source = path.read_text(encoding="utf-8-sig")
                message = system_prompt(source)
                self.assertNotIn(path.parent.name, message)
                self.assertLess(len(message), 4000)
                screen = "gui.local" in source or "DISPLAY=:" in source
                if screen:
                    self.assertIn("gui(", message)
                    self.assertNotIn("requests.Session", message)
                if ".session" in source and not screen:
                    self.assertIn("requests.Session", message)
                emitted = re.search(r"/app/output/[\w-]+[./]", source)
                self.assertEqual(bool(emitted), "Đọc lại các tệp" in message)


if __name__ == "__main__":
    unittest.main()
