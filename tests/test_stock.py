"""Tests with made-up quantities, no network or real warehouse."""
import json
import unittest
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead import stock

POLICY="Quy chế hao hụt\n Gạo   1,5%\n Bột   2%\nTRONG_DINH_MUC CHO_XU_LY"
RECEIVE="DON_MUA_KHONG_HOP_LE SAI_NCC GIAO_THIEU GIAO_THUA HONG Đóng đơn mua"


def order():
    return dict(status="open",supplier="Đơn vị bán",tax="0123456789",warehouse="Kho",
                lines={"A":dict(ordered=79,received=9,price=1300),"B":dict(ordered=42,received=0,price=99)})


def sheet():
    return dict(no="GH-777",supplier="Đơn vị bán",tax="0123456789",last=True,
                orders=[dict(po="DMH-77",lines=[["A",92,3],["B",42,2]])])


class StockTests(unittest.IsolatedAsyncioTestCase):
    def test_scripts(self):
        for op in ("stock","orders","adjust","receive"):
            src=stock._WEB+stock._INVENTORY+"\nparams={}\n"+stock._EXECUTE.replace("READ_MODE","True").replace("ACTION",repr(op))
            compile(src,"in-container","exec")

    def test_cutoff_postings_loss_floor_and_exclusions(self):
        book={s:dict(qty=q,unit=u,category="Gạo") for s,q,u in (("A",230,"kg"),("B",200,"kg"),("C",200,"túi"),("Z",10,"kg"))}
        movements=[dict(id=1,type="in",date="10/12/2025",lines=[["A",35],["N",1]]),
                   dict(id=2,type="out",date="11/12/2025",lines=[["A",5]]),
                   dict(id=3,type="out",date="09/12/2025",lines=[["A",10]])]
        out=stock.reconcile({"A":197,"B":196,"C":198,"Z":10},book,movements,"09/12/2025",POLICY)
        self.assertEqual([(r["so_luong"],r["phan_loai"]) for r in out],
            [(-3,"TRONG_DINH_MUC"),(-4,"CHO_XU_LY"),(-2,"CHO_XU_LY")])
        with self.assertRaises(ValueError):
            stock.reconcile({"A":1},book,movements*2,"09/12/2025",POLICY)

    def test_damage_cap_and_close(self):
        data=sheet()
        plan,result=stock.receiving([data],{"DMH-77":order()},RECEIVE,True)
        self.assertEqual(plan,[dict(po="DMH-77",no="GH-777",qty={"A":70,"B":40},close=True)])
        self.assertEqual(result["tong_gia_tri_nhap"],70*1300+40*99)
        self.assertEqual([(x["loai"],x["so_luong"]) for x in result["chenh_lech"]],
           [("HONG",3),("GIAO_THUA",19),("HONG",2),("GIAO_THIEU",2)])
        data["last"]=False
        plan,result=stock.receiving([data],{"DMH-77":order()},RECEIVE,False)
        self.assertFalse(plan[0]["close"])
        self.assertNotIn("tong_gia_tri_nhap",result)

    def test_reject_entire_slip_on_invalid_po(self):
        data=sheet()
        data["tax"]="0000000000"
        orders={"DMH-77":order()}
        self.assertEqual(stock.receiving([data],orders,RECEIVE,False)[1]["tu_choi"][0]["ma_ly_do"],"SAI_NCC")
        data["orders"].append(dict(po="DMH-80",lines=[]))
        orders["DMH-80"]=dict(status="cancelled")
        plan,result=stock.receiving([data],orders,RECEIVE,True)
        self.assertFalse(plan or result["chenh_lech"])
        self.assertEqual(result["tu_choi"][0]["ma_ly_do"],"DON_MUA_KHONG_HOP_LE")

    async def test_unverified_save_no_replay(self):
        d=N(env=N(task="tong_gia_tri_nhap"),write_json=AsyncMock(return_value="Đã lưu"))
        wf=stock.Workflow(d)
        wf.active=wf.incoming=True
        wf.n=1
        wf.policy=RECEIVE
        wf.query=AsyncMock(side_effect=[{"DMH-77":order()},RuntimeError("timeout")])
        await wf.call("plan_stock",{"rows_json":json.dumps([sheet()])})
        self.assertTrue(wf.plan)
        await wf.call("confirm_stock",{"confirm":True})
        await wf.call("confirm_stock",{"confirm":True})
        self.assertEqual(wf.query.await_count,2)
        d.write_json.assert_not_called()

    def test_static_purchase_order_export(self):
        import contextlib
        import io
        import sys
        from unittest.mock import patch
        home=N(links=[("Đơn mua","list")])
        summary=N(forms=[],rows=[(["DMH-77","NCC-18 - Đơn vị bán","Kho","NP"],[("DMH-77","detail")])])
        detail=N(text="DMH-77 Mã số thuế 0123456789 Kho nhận KHO-A - Kho",
                 rows=[(["A","Name","kg","79","9","70","1,300"],[])])
        site=N(read=lambda address="home":{"home":home,"list":summary,"detail":detail}[address],
               collect=lambda page,limit:page.rows)
        buf=io.StringIO()
        with patch.dict(sys.modules,{"bdweb":site}),patch.object(sys,"path",list(sys.path)),contextlib.redirect_stdout(buf):
            exec(stock._STATIC,dict(params=["DMH-77"],operation="orders"))
        result=json.loads(buf.getvalue())
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['value']["DMH-77"]["lines"]["A"],dict(ordered=79,received=9,price=1300))
        self.assertEqual(result['value']["DMH-77"]["supplier"],"Đơn vị bán")
        self.assertEqual(result['value']["DMH-77"]["warehouse"],"KHO-A")

    def test_static_inventory_filters_and_exact_warehouse(self):
        import contextlib
        import io
        import sys
        from unittest.mock import patch
        home=N(links=[("Tồn kho","inventory"),("Chứng từ kho","slips")])
        inventory=N(forms=[],rows=[(["KHO-A","Name","X","Item","kg","Bột","135","1,900"],[]),
                                    (["KHO-AB","Name","X","Item","kg","Bột","139","1,900"],[])])
        slips=N(forms=[],rows=[(["PX-8","Xuất kho","KHO-A","08.10.2026"],[("PX-8","link")]),
                               (["PN-8","Nhập kho","KHO-A","10.10.2026"],[("PN-8","detail")])])
        detail=N(text="PN-8 Kho KHO-A",rows=[(["X","Name","kg","17"],[])])
        site=N(read=lambda address="home":{"home":home,"inventory":inventory,"slips":slips,"detail":detail}[address],
               collect=lambda page,limit:page.rows)
        buf=io.StringIO()
        params=dict(warehouse="KHO-A",cutoff="08/10/2026",keys=["X"])
        with patch.dict(sys.modules,{"bdweb":site}),patch.object(sys,"path",list(sys.path)),contextlib.redirect_stdout(buf):
            exec(stock._STATIC,dict(params=params,operation="stock"))
        result=json.loads(buf.getvalue())
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['value']["book"]["X"]["qty"],135)
        self.assertEqual(result['value']["transfers"],[dict(id="PN-8",type="in",date="10/10/2026",lines=[["X",17]])])
