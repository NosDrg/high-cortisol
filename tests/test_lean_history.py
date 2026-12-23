import copy
import json
import unittest
from braindead.prompt import lean_history, plan_visible


def turn(i, body, raw="{}"):
    return [{"role": "assistant", "content": "", "tool_calls": [
            {"id": i, "function": {"name": "python", "arguments": raw}}]},
            {"role": "tool", "tool_call_id": i, "content": body}]


class HistoryTests(unittest.TestCase):
    def test_reinsert_plan_after_pruning_or_mode_change(self):
        plan = {"mode":"general","steps":["đọc"],"facts":""}
        h = turn("a","OK",json.dumps(plan))
        self.assertFalse(plan_visible(h,plan))
        h[0]["tool_calls"][0]["function"]["name"]="work_plan"
        self.assertTrue(plan_visible(h,plan))
        self.assertFalse(plan_visible(h[1:],plan))
        self.assertFalse(plan_visible(h,{**plan,"mode":"assisted"}))
        self.assertFalse(plan_visible(h+turn("b","OK"),{**plan,"facts":"new"}))

    def test_repeated_text_keeps_ids_latest_result_and_input(self):
        source = "abc " * 150
        h = turn("a", source) + turn("b", source+"1") + turn("c", source)
        before = copy.deepcopy(h)
        result = lean_history(h)
        self.assertEqual(h, before)
        self.assertLess(len(result[1]["content"]), len(source))
        self.assertEqual(result[2:], h[2:])
        self.assertEqual(result[1]["tool_call_id"], "a")
        self.assertEqual(lean_history(h[:2]), h[:2])
        self.assertEqual(lean_history(result), result)

    def test_untrusted_data_and_clips(self):
        t = "abc " * 150 + "[rút gọn]"
        h = [{"role": "user", "content": t}] + turn("a", t) + turn("b", t)
        self.assertEqual(lean_history(h), h)

    def test_images_and_labels_are_atomic(self):
        def page(text, url):
            return [{"type":"text","text":text},{"type":"image_url","image_url":{"url":url}}]
        h = turn("1",page("a","X")) + turn("2",page("b","X")) + turn("3",page("a","Y"))
        self.assertEqual(lean_history(h), h)
        out = lean_history(h+turn("4",page("a","X")))
        self.assertIsInstance(out[1]["content"], str)
        self.assertEqual(out[-1]["content"],page("a","X"))
        self.assertEqual(out[2:6], h[2:])

    def test_call_round_trip(self):
        code = "print('tổng  tiền: 0123')\n" * 12
        raw = json.dumps({"code":code},indent=4)
        h = turn("a","ok",raw)
        new = lean_history(h)[0]["tool_calls"][0]["function"]["arguments"]
        self.assertLess(len(new), len(raw))
        self.assertEqual(json.loads(new), {"code":code})
        for invalid in ("x"*300, '{"a":1,"a":2}'+" "*200):
            original = turn("a","ok",invalid)
            self.assertEqual(lean_history(original),original)
