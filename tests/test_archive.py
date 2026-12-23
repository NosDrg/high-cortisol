import unittest, json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from braindead import archive, photo_read

class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def test_cutoff_and_latest(self):
        data={str(i):["DA-2","ke_hoach",d+"/03/2025",s] for i,(d,s) in enumerate(
            [('01','approved'),('04','approved'),('06','approved'),('05','draft'),('07','hold')])}
        self.assertEqual(archive.select(data,{"DA-2":"2025-03-05"}),({'1':'DA-2/ke_hoach'},['4']))
        self.assertEqual(archive.select(data,{"DA-2":""}),({'2':'DA-2/ke_hoach'},['4']))
        with self.assertRaises(ValueError):
            archive.select(data,{"DA-3":""})
        for code in (archive._INVENTORY,archive._EXPORT):
            compile(code,"in_container","exec")

    async def test_group_must_match(self):
        env=SimpleNamespace(_exec=AsyncMock())
        review=archive.Review(SimpleNamespace(env=env))
        review.active=True
        review.current=[0,1]
        self.assertIn("Đọc lại",await review.call({"rows_json":'[[0,"DA-2","thiet_ke","02/02/2025","approved"]]'}))
        env._exec.assert_not_called()

    async def test_photos_only_from_declared_directory(self):
        task="ảnh /app/files/input/ ten_cua_hang thoi_gian tong_tien"
        env=SimpleNamespace(task=task,_exec=AsyncMock(return_value='["/tmp/other.png"]'),
            view_image=AsyncMock(return_value=[{"type":"image_url"}]))
        self.assertFalse(await photo_read.receipt_set(env))
        env.view_image.assert_not_called()
        env._exec.return_value='["/app/files/input/sale.png"]'
        self.assertEqual(len(await photo_read.receipt_set(env)),2)

    def test_export_checks_bytes_and_excludes_hold(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            src=root/'in'
            dest=root/'out'
            src.mkdir()
            saved={'a.txt':b'valid','b.txt':b'valid','c.png':b'protected'}
            for k,v in saved.items():
                (src/k).write_bytes(v)
            data={k:['DA-2','thiet_ke','04/02/2026','hold' if k=='c.png' else 'approved'] for k in saved}
            copies,held=archive.select(data,{'DA-2':''})
            code=archive._EXPORT.replace("Path('/app/chia_se')",'src').replace("Path('/app/output')",'dest')
            exec(code,dict(src=src,dest=dest,names=list(data),records=data,held=held,copies=copies))
            result=json.loads((dest/'answer.json').read_bytes())
            self.assertEqual(result,dict(trung_lap=[['a.txt','b.txt']],giu_lai=['c.png']))
            outputs=[p for p in (dest/'da_sap_xep').rglob('*') if p.is_file()]
            self.assertEqual(outputs,[dest/'da_sap_xep'/'DA-2'/'thiet_ke.txt'])
            self.assertEqual(outputs[0].read_bytes(),saved['a.txt'])
            self.assertEqual(saved,{p.name:p.read_bytes() for p in src.iterdir()})
