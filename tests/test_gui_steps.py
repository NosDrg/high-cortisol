"""Offline tests of generated field entry commands. No display, credentials or network."""
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from braindead import gui_steps


X11 = "Màn hình ảo DISPLAY=:99"
REMOTE = "Desktop tại http://gui.local:8000"
IMAGE = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,eA=="}}]
CAPTURE = 'MEDIA_RESULT ["Màn hình", "/tmp/t2-view-abc.png"]'


def container(task=X11):
    return SimpleNamespace(task=task, gui_seen=True, finished=False,
                           shell=AsyncMock(side_effect=["GUI_TYPED", CAPTURE]),
                           view_image=AsyncMock(return_value=IMAGE))


def run_script(env, *, responses=(), x11_effect=None):
    """Run only the generated field entry Python, with all external I/O mocked."""
    script = env.shell.await_args_list[0].args[0]
    wrapper, source = script.split("\n", 1)
    source, end = source.rsplit("\n", 1)
    assert wrapper == "python3 -I -B -S - <<'" + end + "'"
    log = io.StringIO()
    with patch.dict(os.environ), patch("time.sleep"), patch("subprocess.run") as run, \
            patch("http.client.HTTPConnection") as connect, \
            patch.object(Path, "read_text", return_value="dummy-secret") as read, \
            contextlib.redirect_stdout(log):
        run.side_effect = x11_effect
        connect.return_value.getresponse.side_effect = responses
        exec(compile(source, "gui_steps_test", "exec"), {})
    return log.getvalue().strip(), run, connect, read


def response(body=b'{"ok":true}', status=200, length=None):
    return SimpleNamespace(status=status, length=length, read=MagicMock(return_value=body))


class GuiStepsTests(unittest.IsolatedAsyncioTestCase):
    def test_schema_is_scoped_to_instructed_desktop(self):
        for text in ("x.xlsx", "http://gui.local:80009", "http://web.local:8000"):
            self.assertIsNone(gui_steps.schema(text))
        for text in (X11, REMOTE):
            spec = gui_steps.schema(text)
            self.assertEqual(spec["function"]["name"], "gui_steps")
            args = spec["function"]["parameters"]
            self.assertEqual(list(args["properties"]), ["fields"])
            self.assertEqual(args["required"], ["fields"])
            self.assertFalse(args["additionalProperties"])
            self.assertEqual(args["properties"]["fields"]["maxItems"], 4)
            json.dumps(spec)

    async def test_rejects_invalid_values_before_any_action(self):
        env = container()
        cases = [None, {}, {"fields": ["abc"], "key": "Return"}, {"x": 10},
                 {"fields": ["a"], "submit": True}, {"fields": ["b"], "endpoint": "/approve"}]
        cases += [{"fields": f} for f in ["test", [], [1], [" "], ["x"] * 5,
                  ["x" * 241], ["x" * 200] * 3, ["ok", "a\nb"], ["\tb"], ["a\r"],
                  ["a\x1b"], ["a\0b"], ["\ud800"], ["a\u2028b"], [{"text": "foo"}]]]
        for args in cases:
            self.assertIsInstance(await gui_steps.call(args, env), str)
        env.shell.assert_not_called()
        self.assertTrue(env.gui_seen)

    async def test_needs_observation_and_active_gui(self):
        for task, seen, done in [(X11, False, False), ("file", True, False), (REMOTE, True, True)]:
            env = container(task)
            env.gui_seen, env.finished = seen, done
            self.assertIsInstance(await gui_steps.call({"fields": ["hello"]}, env), str)
            env.shell.assert_not_called()

    async def test_x11_literal_values_tab_only_and_one_final_observation(self):
        env = container()
        fields = ["Đà Nẵng", "--help", "' $(echo x) \\ $HOME", "7,5"]
        result = await gui_steps.call({"fields": fields}, env)
        self.assertEqual(result[-1], IMAGE[0])
        self.assertIn("chưa lưu", result[0]["text"])
        self.assertEqual(env.shell.await_count, 2)
        self.assertIn('"screenshot"', env.shell.await_args_list[1].args[0])
        env.view_image.assert_awaited_once_with("/tmp/t2-view-abc.png")
        outcome, run, connect, read = run_script(env)
        self.assertEqual(outcome, "GUI_TYPED")
        read.assert_not_called()
        connect.assert_not_called()
        commands = [c.args[0] for c in run.call_args_list]
        self.assertEqual(len(commands), 7)
        self.assertEqual(commands[1::2], [["xdotool", "key", "--clearmodifiers", "Tab"]] * 3)
        for value, cmd in zip(fields, commands[::2], strict=True):
            self.assertEqual(cmd, ["xdotool", "type", "--clearmodifiers", "--delay", "20", "--", value])
        self.assertFalse(env.gui_seen)
        self.assertIsInstance(await gui_steps.call({"fields": fields}, env), str)
        self.assertEqual(env.shell.await_count, 2)

    async def test_x11_stops_on_first_failure(self):
        env = container()
        await gui_steps.call({"fields": ["one", "two"]}, env)
        outcome, run, _, _ = run_script(env, x11_effect=[None, TimeoutError("private")])
        self.assertEqual(outcome, "GUI_UNCERTAIN")
        self.assertEqual(run.call_count, 2)

    async def test_remote_posts_only_type_and_tab(self):
        env = container(REMOTE)
        await gui_steps.call({"fields": ["Hà Nội", "32"]}, env)
        outcome, run, connect, read = run_script(env, responses=[
            response(), response(status=204), response(b'{"success":true}')])
        self.assertEqual(outcome, "GUI_TYPED")
        run.assert_not_called()
        read.assert_called_once()
        self.assertEqual([c.args for c in connect.call_args_list], [("gui.local", 8000)] * 3)
        posts = connect.return_value.request.call_args_list
        self.assertEqual([c.args[:2] for c in posts], [("POST", "/v1/action")] * 3)
        self.assertEqual([json.loads(c.args[2]) for c in posts],
                         [{"type": "type", "text": "Hà Nội"}, {"type": "key", "keys": ["Tab"]},
                          {"type": "type", "text": "32"}])
        self.assertEqual(connect.return_value.close.call_count, 3)

    async def test_remote_stops_without_replay_or_echo_on_uncertain_response(self):
        env = container(REMOTE)
        await gui_steps.call({"fields": ["one", "two"]}, env)
        for resp in (response(status=302), response(status=403), response(b'{"ok":false}'),
                     response(b'{"error":"dummy-secret"}'), response(b'{"broken'),
                     response(b"{}"), response(b'{"status":"error"}'),
                     response(length=12), TimeoutError("dummy-secret")):
            outcome, _, connect, _ = run_script(env, responses=[resp])
            self.assertEqual(outcome, "GUI_UNCERTAIN")
            connect.return_value.request.assert_called_once()
            connect.return_value.close.assert_called_once()

    async def test_failure_observes_once_and_never_retries_input(self):
        for failure in ("GUI_UNCERTAIN", TimeoutError("private")):
            env = container()
            env.shell.side_effect = [failure, CAPTURE]
            res = await gui_steps.call({"fields": ["abc"]}, env)
            self.assertEqual(res[-1], IMAGE[0])
            self.assertIn("Không lặp lại", res[0]["text"])
            self.assertNotIn("private", str(res))
            await gui_steps.call({"fields": ["abc"]}, env)
            self.assertEqual(env.shell.await_count, 2)
            self.assertFalse(env.gui_seen)

    async def test_failed_image_is_not_a_verification(self):
        env = container()
        env.view_image.side_effect = RuntimeError("private")
        result = await gui_steps.call({"fields": ["a"]}, env)
        self.assertIn("Thiếu ảnh", result)
        self.assertNotIn("private", result)
        self.assertFalse(env.gui_seen)
        self.assertEqual(env.shell.await_count, 2)


if __name__ == "__main__":
    unittest.main()
