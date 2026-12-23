import unittest
import json
from types import SimpleNamespace as N
from unittest.mock import AsyncMock
from braindead import leave_ui, desk, pricing
from braindead.actions import Container
from braindead.delivery import Delivery

class ApplicationTests(unittest.IsolatedAsyncioTestCase):
    def test_scope(self):
        rows=[[280,332,"PC-21"],[399,335,"Phòng Tài vụ"],[1052,332,"Chờ duyệt"],
              [280,370,"PC-22"],[399,370,"Phòng Hành chính"],[1050,370,"Chờ duyệt"],
              [280,412,"PC-23"],[403,412,"Phòng Tài vụ"],[1050,412,"Đã duyệt"]]
        self.assertEqual(desk.row_targets(rows,"Phòng Tài vụ"),{"PC-21":(280,332)})
        ui=desk.Desk(Delivery(Container(N(),"http://gui.local:8000/"),24))
        ui.env.screen_rows=rows
        self.assertFalse(ui.saved("PC-21","APPROVE"))
        self.assertTrue(ui.saved("PC-23","APPROVE"))
        self.assertFalse(ui.saved("PC-23","THIEU_CHU_KY"))

    def test_price_exceptions_round(self):
        items=[{"mã hàng của ncc":str(i),"mã hàng":"SP"+str(i),"giá nhập":"10.000 ₫",
                "giá bán":"12.000 ₫","nhóm hàng":"B","trạng thái":"Ngừng kinh doanh" if i==0 else "Đang bán"} for i in range(5)]
        lines=[{"code":str(i),"value":v,"promo":i==1} for i,v in enumerate([20444,12900,"-10%","+10%",20000])]
        result=pricing.plan(lines,items,{"b":20})
        self.assertEqual(result["SP0"],[10000,12000,"NGUNG_KINH_DOANH"])
        self.assertEqual(result["SP1"],[12900,12000,"DANG_KHUYEN_MAI"])
        self.assertEqual(result["SP2"],[9000,12000,"KHONG_GIAM_GIA_BAN"])
        self.assertEqual(result["SP3"],[11000,14000,None])
        self.assertEqual(result["SP4"],[20000,24000,None])
        self.assertRaises(ValueError,pricing.plan,lines+lines,items,{"b":20})
        self.assertRaises(ValueError,pricing.plan,lines,items[:2],{"b":20})

    async def test_read_back_price_only(self):
        d=Delivery(Container(N(),"test /app/output/answer.json"),24)
        d.env._exec=AsyncMock(return_value="Đã đối chiếu SP4 20000 24000\nSTOP ValueError")
        d.write_json=AsyncMock()
        p=d.price
        p.proposed={"SP4":[20000,24000,None],"SP5":[23000,25000,None]}
        await p.call("apply_notice",{"confirm":True})
        d.write_json.assert_not_awaited()
        self.assertEqual(d.ledger.refresh(),["SP5"])
        self.assertEqual(d.ledger.checked,{"SP4"})
        d.env._exec.return_value="Đã đối chiếu SP5 23000 25000"
        await p.call("apply_notice",{"confirm":True})
        self.assertEqual(json.loads(d.write_json.call_args.args[0]["json_text"])["da_doi_gia_ban"],["SP4","SP5"])
        self.assertFalse(d.ledger.refresh())
        self.assertEqual(set(p.confirmed),{"SP4","SP5"})

    async def test_leave_scope_replay(self):
        task="DISPLAY=:99 của phòng Kế toán** trong tuần. "+chr(96)+"KHONG_DU"+chr(96)
        args={"decisions":[{"row":2,"decision":"reject","reason":"KHONG_DU"}]}
        self.assertEqual(leave_ui._plan(args,task)[0],"Kế toán")
        self.assertRaises(ValueError,leave_ui._plan,{"decisions":args["decisions"]*2},task)
        self.assertRaises(ValueError,leave_ui._plan,{"decisions":[{"row":1,"decision":"reject","reason":"OTHER"}]},task)
        d=desk.Desk(Delivery(Container(N(),task),24))
        d.ready=True
        d.action=AsyncMock(return_value=[])
        d.env._exec=AsyncMock(return_value=json.dumps(dict(verified={"2":"reject"},attempted=[2],result="verified",trace=[])))
        await leave_ui.call(args,d)
        self.assertEqual(d.report,{"so_don_duyet":0,"so_don_tu_choi":1})
        await leave_ui.call(args,d)
        self.assertEqual(d.env._exec.await_count,1)
        compile(leave_ui._UI,"leave","exec")
        compile(pricing._GET,"_GET","exec")
        compile(pricing._APPLY,"_APPLY","exec")

    def test_confirmation_requires_matching_screen(self):
        ui=desk.Desk(Delivery(Container(N(),"http://gui.local:8000/"),24))
        ui.env.screen_rows=[(350,143,"Xác nhận thao tác"),(480,204,"Bạn sắp không duyệt phiếu chi."),
                            (720,323,"PC-21"),(749,359,"QUA HAN_MUC")]
        self.assertTrue(ui.confirm_page("PC-21","QUA_HAN_MUC"))
        self.assertFalse(ui.confirm_page("PC-22","QUA_HAN_MUC"))
        self.assertFalse(ui.confirm_page("PC-21","APPROVE"))
        self.assertFalse(ui.confirm_page("PC-21","THIEU_CHU_KY"))
        ui.env.screen_rows[1]=(455,204,"Bạn sắp duyệt phiếu chi.")
        self.assertTrue(ui.confirm_page("PC-21","APPROVE"))

    def test_confirm_payment_ocr_requires_independent_approval_evidence(self):
        ui=desk.Desk(Delivery(Container(N(),"http://gui.local:8000/"),24))
        rows=[(345,143,"Xác nhận thao tác"),(502,204,"Bạn Bp duyệt phiếu chi. Kiểm tra lại bảng dưới"),
              (858,323,"PC-411"),(330,65,"test.local/phieu-chi/duyet")]
        ui.env.screen_rows=rows
        self.assertTrue(ui.confirm_page("PC-411","APPROVE"))
        self.assertFalse(ui.confirm_page("PC-412","APPROVE"))
        self.assertFalse(ui.confirm_page("PC-411","TU_CHOI"))
        rows.pop()
        self.assertFalse(ui.confirm_page("PC-411","APPROVE"))
        rows.append((330,65,"test.local/phieu-chi/khong-duyet"))
        self.assertFalse(ui.confirm_page("PC-411","APPROVE"))
