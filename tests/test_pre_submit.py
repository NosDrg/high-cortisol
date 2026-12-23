import sys
import unittest
from pathlib import Path

tools=Path(__file__).resolve().parents[1]/"tools"
sys.path.insert(0,str(tools))
try:
    import pre_submit as gate
finally:
    sys.path.pop(0)


class GateTests(unittest.TestCase):
    def test_strict_threshold(self):
        self.assertFalse(gate.passes(set(range(100)),set(range(85))))
        self.assertTrue(gate.passes(set(range(100)),set(range(86))))
        self.assertFalse(gate.passes(set(range(86)),set(range(1,87))))
        self.assertFalse(gate.passes(set(range(100)),set()))

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            gate.checked_json([("a","1"),("a","2")])
