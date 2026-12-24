"""Synthetic Harbor fixtures only. No calls to the gateway or to any verifier."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

from tools import metrics


PUBLIC = "d1.web.s0100"
EXAMPLE = "d2.example.s0001"
SENSITIVE = "do-not-export-sensitive-text"


class MetricTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.job = self.base / "job"
        self.job.mkdir()
        self.index = {PUBLIC: ("public", "abc"), "d1.other.s0100": ("public", "xyz"),
                      EXAMPLE: ("examples", "def")}

    def trial(self, task, i=0, trace=None, **kwargs):
        folder = self.job / f"{task}__{i}"
        (folder / "agent").mkdir(parents=True)
        data = {"task_name": "btc/" + task, "task_checksum": self.index.get(task, (0, ""))[1],
                "started_at": "2026-12-22T19:00:00+07:00", "finished_at": "2026-12-22T12:00:12.5Z",
                "verifier_result": {"rewards": {"reward": 1.0}}, **kwargs}
        (folder / "result.json").write_text(json.dumps(data), encoding="utf8")
        if trace is not None:
            (folder / "agent" / "trajectory.json").write_text(json.dumps(trace), encoding="utf8")
        return folder

    def rows(self):
        return metrics.inspect_job(self.job, self.index)

    def test_group_and_token_counts_public_never_scored(self):
        step = {"source": "agent", "message": SENSITIVE,
                "metrics": {"prompt_tokens": 18, "completion_tokens": 2}}
        trace = {"steps": [{"source": "user"}, step, step],
                 "final_metrics": {"total_prompt_tokens": 36, "total_completion_tokens": 4}}
        self.trial(PUBLIC, trace=trace)
        row, = self.rows()
        self.assertEqual((row.status, row.trajectory, row.reward), ("recorded", "present", None))
        self.assertEqual((row.prompt_tokens, row.completion_tokens, row.elapsed_s), (36, 4, 12.5))
        out = metrics.summary([row], self.index)
        for line in ["1/2 bài", "d1 1/2", "d1.other.s0100", "40 (vào 36, ra 4)"]:
            self.assertIn(line, out)
        self.assertNotIn(SENSITIVE, out)
        self.assertNotIn("Trung bình", out)

    def test_examples_unreported_not_imputed_as_zero(self):
        self.trial(EXAMPLE)
        self.trial(EXAMPLE, 1, verifier_result={"rewards": {"reward": 0}})
        self.trial(EXAMPLE, 2, verifier_result=None)
        self.trial(EXAMPLE, 3, task_checksum="not-expected")
        self.trial(EXAMPLE, 4, verifier_result={"rewards": {"reward": True}})
        rows = self.rows()
        self.assertEqual([r.reward for r in rows], [1, 0, None, None, None])
        report = metrics.summary(rows, self.index)
        self.assertIn("0.500", report)
        self.assertIn("2/5 lượt", report)
        self.assertIn("mismatch=1", report)
        self.assertIn("missing=5", report)
        self.assertIn("Nhiều lượt", report)

    def test_malformed_results_and_empty_trajectory(self):
        (self.trial(PUBLIC, trace={"steps": []}) / "result.json").write_text("{broken")
        self.trial(PUBLIC, 1, finished_at=None, trace={"steps": [{"source": "user"}]})
        self.trial(PUBLIC, 2, trace={"steps": "invalid"},
                   exception_info={"exception_type": "AgentTimeoutError", "exception_message": SENSITIVE})
        self.trial(PUBLIC, 3, exception_info={"exception_type": "RateLimitError"})
        self.trial(PUBLIC, 4, exception_info={"exception_type": SENSITIVE})
        self.trial(SENSITIVE)
        rows = self.rows()
        report = metrics.summary(rows, self.index)
        for word in ["invalid_result=1", "timeout=1", "error=1", "unfinished=1", "gateway=1", "invalid=1", "pending=2",
                     "0/2 bài", "Chưa có dữ liệu token"]:
            self.assertIn(word, report)
        self.assertNotIn(SENSITIVE, report)
        self.assertTrue(all(r.reward is None for r in rows))
        self.assertTrue(all(r.prompt_tokens is None for r in rows))

    def test_csv_safe_location_and_non_disclosure(self):
        self.trial(SENSITIVE, trace={"steps": [{"source": "agent", "message": SENSITIVE}]})
        self.trial(EXAMPLE, exception_info={"exception_type": SENSITIVE})
        rows = self.rows()
        path = self.base / "reports" / "demo.csv"
        metrics.export_csv(path, self.job, rows)
        with path.open(encoding="utf-8-sig") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 2)
        self.assertNotIn(SENSITIVE, path.read_text(encoding="utf8"))
        with self.assertRaises(FileExistsError):
            metrics.export_csv(path, self.job, rows)
        for invalid in [self.job / "scores.csv", self.base / "scores.json"]:
            with self.assertRaises(ValueError):
                metrics.export_csv(invalid, self.job, rows)
            self.assertFalse(invalid.exists())

    def test_token_fallbacks(self):
        result = {"agent_result": {"n_input_tokens": 4, "n_output_tokens": 8}}
        trace = {"final_metrics": {"total_prompt_tokens": 15, "total_completion_tokens": 0}}
        self.assertEqual(metrics.count_tokens(trace, result), (15, 0))
        self.assertEqual(metrics.count_tokens({}, result), (4, 8))
        self.assertEqual(metrics.count_tokens({"steps": [{"metrics": {"prompt_tokens": False}}]}, {}),
                         (None, None))

    def test_partial_metrics_and_step_error(self):
        trace = {"steps": [
            {"source": "agent", "metrics": {"prompt_tokens": 1, "completion_tokens": 2}},
            {"source": "agent", "metrics": None},
        ]}
        self.trial(EXAMPLE, trace=trace,
                   step_results=[{"exception_info": {"exception_type": "AgentTimeoutError"}}],
                   agent_result={"n_input_tokens": 50, "n_output_tokens": 10})
        row, = self.rows()
        self.assertEqual(row.status, "timeout")
        self.assertEqual((row.prompt_tokens, row.completion_tokens), (50, 10))
        self.assertIsNone(row.reward)

    def test_empty_and_manifest(self):
        with self.assertRaises(ValueError):
            self.rows()
        with self.assertRaises(ValueError):
            metrics.load_index(self.base)
        manifest = {"public": {PUBLIC: "abc", "d1.other.s0100": "xyz"},
                    "examples": {EXAMPLE: "def"}}
        (self.base / "CHECKSUMS.json").write_text(json.dumps(manifest), encoding="utf8")
        self.assertEqual(metrics.load_index(self.base), self.index)

    def test_official_manifest_counts(self):
        kit = Path(__file__).resolve().parents[1] / "kit"
        if not (kit / "CHECKSUMS.json").exists() and not (kit / "tasks").exists():
            self.skipTest("Requires the public Track 2 kit")
        index = metrics.load_index(kit)
        self.assertEqual(sum(s == "public" for s, _ in index.values()), 100)
        self.assertEqual(sum(s == "examples" for s, _ in index.values()), 6)


if __name__ == "__main__":
    unittest.main()
