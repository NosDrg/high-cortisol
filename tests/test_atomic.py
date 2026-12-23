"""Exercise the trajectory writer independently from live Harbor jobs."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace as N
import tempfile
import unittest
from unittest.mock import patch

from braindead.engine import Engine
from tools.metrics import trial_row


class AtomicTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.agent = self.root/"agent"
        self.engine = Engine(client=N(), models=["vnptai-hackathon-2026/v-swift"],
            environment=N(), logs=self.agent, context=N(), instruction="test",secret="fake-value")
        self.trace = self.agent/"trajectory.json"

    async def test_contention_then_success(self):
        await self.engine.save()
        replace = Path.replace
        calls = []
        def simulate(src,dest):
            calls.append(src)
            if len(calls)<4:
                error=PermissionError("locked")
                error.winerror=5
                raise error
            return replace(src,dest)
        with patch.object(Path,"replace",simulate):
            await self.engine.save("finished")
        self.assertEqual(len(calls),4)
        self.assertEqual(json.loads(self.trace.read_bytes())["extra"]["status"],"finished")
        self.assertFalse((self.agent/"trajectory.tmp").exists())

    async def test_real_denied_replace_windows(self):
        if os.name!="nt":
            self.skipTest("Windows sharing modes only")
        await self.engine.save()
        with self.trace.open("rb") as reader:
            save=asyncio.create_task(self.engine.save("step_budget"))
            await asyncio.sleep(.11)
            self.assertEqual(json.loads(reader.read())["extra"]["status"],"running")
        await save
        self.assertEqual(json.loads(self.trace.read_bytes())["extra"]["status"],"step_budget")

    async def test_other_denial_keeps_original(self):
        await self.engine.save()
        original=self.trace.read_bytes()
        with patch.object(Path,"replace",side_effect=PermissionError("unrelated")) as f:
            with self.assertRaises(PermissionError):
                await self.engine.save("finished")
        self.assertEqual(f.call_count,1)
        self.assertEqual(self.trace.read_bytes(),original)

    async def test_reader_skips_unfinished(self):
        await self.engine.save()
        with patch("tools.metrics.read",return_value={"finished_at":None}) as read:
            row=trial_row(self.root,{})
        self.assertEqual(row.trajectory,"pending")
        read.assert_called_once_with(self.root/"result.json")

