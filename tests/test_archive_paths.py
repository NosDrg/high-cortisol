"""Offline archive export and readback, including a renamed report."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock
from braindead import archive, folder_check


TASK=('/app/chia_se/ /app/files/quy_che_don_dep.pdf /app/output/da_sap_xep/ '
      '/app/output/result.json {"trung_lap":[], "giu_lai":[]}')


class ArchivePaths(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_or_unsafe_targets_skip_export_and_reconciliation(self):
        for task in [TASK+' /app/output/other.json',TASK+' /app/output/other.txt',
                     TASK.replace('result.json','sub/result.json'),TASK.replace('result.json','../result.json'),
                     TASK.replace('result.json','.shadow.json'),TASK.replace('result.json',''),
                     TASK.replace('result.json','result.csv'),TASK.replace('da_sap_xep','changed')]:
            with self.subTest(task=task):
                self.assertFalse(folder_check.applies(task))
                env=NS(task=task,_exec=AsyncMock())
                self.assertEqual(await archive.Review(NS(env=env)).prepare(),[])
                self.assertEqual(await folder_check.reconcile(env),'OK')
                env._exec.assert_not_awaited()

    async def test_renamed_export_probe_and_duplicate_repair(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            src=root/'chia_se'
            out=root/'output'
            src.mkdir()
            out.mkdir()
            original=out/'answer.json'
            original.write_bytes(b'unchanged')
            target=out/'result.json'
            for name in ('a.txt','b.txt'):(src/name).write_bytes(b'first')
            (src/'c.txt').write_bytes(b'held')
            def execute(command,seconds):
                if seconds==68:
                    return json.dumps(dict(projects={'DA-4':''},rules='Rule',
                        files=[dict(name=s,text=s) for s in ('a.txt','b.txt','c.txt')]))
                self.assertTrue(command.startswith('python3 -I -B -S - <<'))
                code=command.split('\n',1)[1].rsplit('\n',1)[0]
                code=code.replace("Path('/app/chia_se')","SRC").replace("Path('/app/output')","OUT")
                code=code.replace('Path("/app")','ROOT')
                buf=io.StringIO()
                with redirect_stdout(buf):
                    exec(code,dict(SRC=src,OUT=out,ROOT=root))
                return buf.getvalue().strip()
            env=NS(task=TASK,tools=[],_exec=AsyncMock(side_effect=execute))
            async def probe():
                self.assertEqual(await folder_check.reconcile(env),'OK')
                return 'valid_structure'
            worker=archive.Review(NS(env=env,probe=probe))
            self.assertTrue(await worker.prepare())
            rows=[[i,'DA-4','bao_cao','12/04/2026','hold' if i==2 else 'approved'] for i in range(3)]
            self.assertIn('EXPORTED',await worker.call({'rows_json':json.dumps(rows)}))
            self.assertTrue(worker.done)
            expected={'trung_lap':[['a.txt','b.txt']],'giu_lai':['c.txt']}
            self.assertEqual(json.loads(target.read_bytes()),expected)
            copied=out/'da_sap_xep/DA-4/bao_cao.txt'
            self.assertEqual(copied.read_bytes(),b'first')
            target.write_text(json.dumps({**expected,'trung_lap':[]}),encoding='utf8')
            self.assertEqual(await folder_check.reconcile(env),'OK')
            self.assertEqual(json.loads(target.read_bytes()),expected)
            copied.write_bytes(b'corrupt')
            self.assertIn('Kiểm tra lại',await folder_check.reconcile(env))
            self.assertEqual(original.read_bytes(),b'unchanged')
