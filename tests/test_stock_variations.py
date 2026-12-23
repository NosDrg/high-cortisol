"""Offline source-binding and pre-commit checks with invented receipt data."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as N
import unittest
from unittest.mock import AsyncMock

from braindead import stock


TASK="""Hãy kiểm tra 10 chứng từ giao hàng trong \x60/app/files/kho 2/đợt_mới/\x60
và nhập kho theo quy định ở \x60/app/files/tài liệu/hướng dẫn.PDF\x60.
Đã đăng nhập bằng /app/.session. Xuất \x60/app/output/result.json\x60.
\x60\x60\x60json
{"chenh_lech":[{"phieu_giao":"...", "ma_hang":"...", "loai":"...", "so_luong":3}],
 "tu_choi":[{"phieu_giao":"...","ma_ly_do":"..."}], "tong_gia_tri_nhap":<số tiền>}
\x60\x60\x60"""
ROOT="/app/files/kho 2/đợt_mới/"
PATHS=[ROOT+f"tờ {i:02d}.png" for i in range(10)]
POLICY="Quy định giao nhận. "*12+"DON_MUA_KHONG_HOP_LE GIAO_THIEU GIAO_THUA HONG"


def create(task=TASK,paths=PATHS,policy=POLICY):
    env=N(task=task,tools=[],_exec=AsyncMock(side_effect=[json.dumps(paths),policy]),
          view_image=AsyncMock(return_value=[stock.evidence("ảnh")]))
    return stock.Workflow(N(env=env,write_json=AsyncMock(return_value="Đã lưu")))


class Variations(unittest.IsolatedAsyncioTestCase):
    async def test_ten_alternate_paths_and_exact_totals(self):
        w=create()
        self.assertTrue(await w.prepare("web"))
        self.assertEqual(w.n,10)
        self.assertIn("'/app/files/tài liệu/hướng dẫn.PDF'",w.env._exec.await_args.args[0])
        self.assertEqual([c.args[0] for c in w.env.view_image.await_args_list],PATHS)
        lines=[]
        orders={}
        for i in range(10):
            po=f"DMH-{i+100}"
            lines.append(dict(no=f"R-{i}",last=False,orders=[dict(po=po,lines=[["A",i+1,0]])]))
            orders[po]=dict(status="open",lines={"A":dict(ordered=i+1,received=0,price=200)})
        w.query=AsyncMock(side_effect=[orders,10])
        await w.call("plan_stock",dict(rows_json=json.dumps(lines)))
        self.assertEqual(len(w.plan),10)
        self.assertEqual(w.result["tong_gia_tri_nhap"],11000)
        w.d.write_json.assert_not_awaited()
        await w.call("confirm_stock",dict(confirm=True))
        await w.call("confirm_stock",dict(confirm=True))
        self.assertTrue(w.done)
        self.assertEqual(w.query.await_count,2)
        w.d.write_json.assert_awaited_once()

    async def test_all_and_count_paraphrases(self):
        for phrase in ("toàn bộ các phiếu giao hàng","mọi biên bản giao nhận",
                       "10 bản chụp phiếu giao","10 phiếu bàn giao hàng"):
            task=TASK.replace("10 chứng từ giao hàng",phrase)
            w=create(task=task)
            self.assertTrue(await w.prepare("web"),phrase)
            self.assertEqual(w.n,10)

    async def test_bad_scope_or_schema_never_opens_a_document(self):
        for task in (TASK.replace(ROOT,"/app/files/../secret/"),TASK+" /app/files/extra.pdf",
                     TASK.replace("10 chứng từ","các chứng từ"),TASK+" 5 phiếu giao",
                     TASK.replace("so_luong","so_da_nhan"),TASK.replace("tu_choi","excluded"),
                     TASK.replace("10 chứng từ","0 chứng từ"),TASK+" /app/output/diff.csv",
                     TASK+" Chỉ xử lý 2 phiếu giao.",TASK.replace("/app/.session","/tmp/session")):
            w=create(task=task)
            self.assertFalse(await w.prepare("web"),task)
            w.env._exec.assert_not_awaited()

    async def test_source_discrepancies_or_unsupported_policy_fall_back(self):
        for paths,policy in ((PATHS[:-1],POLICY), (PATHS+[ROOT+"extra.png"],POLICY),
                              (PATHS[:-1]+[PATHS[0]],POLICY), (PATHS, POLICY.replace("GIAO_THIEU","OTHER")),
                              (PATHS[:-1]+[ROOT+"sub/9.png"],POLICY), (PATHS[:-1]+["/tmp/9.png"],POLICY)):
            w=create(paths=paths,policy=policy)
            self.assertFalse(await w.prepare("web"))
            self.assertFalse(w.active or w.env.tools)
            w.env.view_image.assert_not_awaited()

    def test_manifest_cannot_silently_skip_subfolders(self):
        with TemporaryDirectory() as t:
            root=Path(t).resolve()
            script=stock._MANIFEST.replace("'/app/files'",repr(str(root)))
            policy=root/"rules.pdf"
            policy.write_bytes(b"abc")
            folder=root/"in"
            folder.mkdir()
            (folder/"one.png").write_bytes(b"xyz")
            spec=dict(source=str(folder),policy=str(policy),incoming=True)
            output=StringIO()
            with redirect_stdout(output):
                exec(script,dict(spec=spec,limit=20))
            self.assertEqual(json.loads(output.getvalue()),[str(folder/"one.png")])
            (folder/"nested").mkdir()
            with self.assertRaises(ValueError):
                exec(script,dict(spec=spec,limit=20))
