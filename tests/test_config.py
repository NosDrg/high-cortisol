"""Regression tests for the runner's temporary team file. Fake credentials only."""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from connect import write_config
sys.path.pop(0)


class ConfigFileTests(unittest.TestCase):
    def test_private_new_and_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / ".env.team"
            write_config("placeholder_key", p)
            original = p.read_bytes()
            self.assertIn(b"VNPTAI_API_KEY=placeholder_key", original)
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(p.stat().st_mode) & 0o077, 0)
            write_config("placeholder_key", p)
            with self.assertRaises(SystemExit):
                write_config("a_different_placeholder", p)
            self.assertEqual(original, p.read_bytes())
