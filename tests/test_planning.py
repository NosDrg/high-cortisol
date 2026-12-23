"""Capability routing, safety and UI variations without Docker or a paid model."""
import json
from types import SimpleNamespace as NS
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock
from braindead import generalist,queue_ui,web_session,shop
from braindead.actions import Container
from braindead.delivery import Delivery


def names(tools):
    return [generalist.name(t) for t in tools]


class PlanningTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_reroutes_before_changes(self):
        task='http://gui.local:8000/ Xử lý đơn nghỉ trên phần mềm nhân sự chờ duyệt. Ghi /app/output/result.json'
        env=Container(NS(),task)
        env._exec=AsyncMock(return_value=json.dumps([1,"OK",["eA=="]]))
        d=Delivery(env,24)
        planner=generalist.Planner(d)
        planner.start(await d.start(''))
        tools,hint=await d.prepare_turn(0,575)
        self.assertEqual(names(planner.offer(tools,hint,0,575)[0]),["work_plan"])
        self.assertTrue(d.guided)
        await planner.call("work_plan",dict(steps=["Đọc dữ liệu"],facts="Kiểm tra chính sách",mode="assisted"))
        offered=planner.offer(*await d.prepare_turn(1,500),1,500)[0]
        self.assertIn("work_plan",names(offered))
        planner.observe("work_queue","Chưa có ảnh")
        planner.observe("work_queue","Chưa có ảnh")
        self.assertIn("general", planner.offer(*await d.prepare_turn(2,489),2,489)[1])
        await planner.call("work_plan",dict(steps=["Đổi hướng","Mở lại trạng thái"],facts="Thiếu bảng",mode="general"))
        tools,_=await d.prepare_turn(3,470)
        self.assertFalse(d.guided)
        self.assertTrue({"gui","work_queue","apply_rules","verify_work","write_json"}<=set(names(tools)))
        self.assertEqual(names(tools).count("work_queue"),1)
        self.assertFalse(env.acted)
        self.assertEqual(env._exec.await_count,1)
        self.assertEqual(planner.audit['plans'],2)

    async def test_shifted_form_and_changed_field_order(self):
        env=Container(NS(),"DISPLAY=:99 Xem chứng từ. Lưu đáp án")
        d=Delivery(env,24)
        env._exec=AsyncMock(return_value=json.dumps([1,"OK",["eA=="]]))
        await d.start("")
        for x,y,values in [(940,585,["A","7"]),(241,320,["7","A"])]:
            await d.call("enter_answers",dict(first_x=x,first_y=y,values=values))
            program=env._exec.await_args.args[0]
            self.assertIn(f"'x': {x}, 'y': {y}",program)
            self.assertLess(program.index("'text': "+repr(values[0])),program.index("'text': "+repr(values[1])))
        self.assertRaises(ValueError,queue_ui.validate,[["click",124,23]],True)

    async def test_holdout_includes_no_automatic_preparation(self):
        for text in ('/app/.session Xử lý YC-51 hoàn tiền. Tạo phiếu hoàn tiền theo /app/files/a.pdf.',
                     'http://gui.local:8000/ Chờ duyệt công nợ',
                     '/app/backup/muc_luc.csv và các gói sao lưu'):
            env=Container(NS(),text+' Ghi /app/output/result.json')
            env._exec=AsyncMock()
            d=Delivery(env,24,general_only=True)
            plan=generalist.Planner(d)
            plan.start(await d.start('test'))
            self.assertFalse(plan.route)
            self.assertTrue(plan.audit["forced_general"])
            env._exec.assert_not_called()
            self.assertFalse(set(names((await d.prepare_turn(0,500))[0])) & {"review_mail","apply_stock","settle_requests","restore_files"})

    def test_repeated_post_fails_closed_across_invocations(self):
        helper=web_session._BROWSER
        src=helper[helper.index('def _claim_post('):helper.index('def _route(')]
        with tempfile.TemporaryDirectory() as folder:
            def attempt(url,body):
                ns={}
                exec(src,ns)
                return ns['_claim_post'](url,body,folder)
            self.assertTrue(attempt('http://sample.local/submit',b'{"id":"sample","qty":1}'))
            self.assertFalse(attempt('http://sample.local/submit',b'{ "qty":1, "id":"sample" }'))
            self.assertTrue(attempt('http://sample.local/submit',b'{"id":"other","qty":1}'))
            self.assertTrue(attempt('http://sample.local/review',b'{"id":"sample","qty":1}'))
            markers=list(Path(folder).iterdir())
            self.assertEqual(len(markers),3)
            self.assertTrue(all(not f.stat().st_size and 'sample' not in f.name for f in markers))

    def test_mismatched_report_never_authorizes_template_write(self):
        task='Xử lý REQ-17 tại http://shop.local/ /app/.session /app/files/q.pdf tạo phiếu hoàn tiền /app/output/kq.json'+chr(96)*3+'json\n{"danh_sach":[]}\n'+chr(96)*3
        spec=shop.recognize(task)
        self.assertTrue(spec['read_only'])
        self.assertEqual(spec['ids'],['REQ-17'])
        self.assertIsNone(shop.recognize(task.replace('.session','.session.extra')))
        self.assertTrue(shop.policy_label("Hàng bị thất lạc","Hàng bị thất lạc được hoàn 60%."))
        self.assertFalse(shop.policy_label("Hàng bị thất lạc","Không hoàn tiền vì Hàng bị thất lạc."))

    def test_pending_scope(self):
        from braindead.report_shape import pending_department
        for words in ("đang chờ duyệt của","đang đợi phê duyệt thuộc"):
            self.assertEqual(pending_department('Các phiếu '+words+' **Phòng Mua hàng**.'),'Phòng Mua hàng')
        for words in ('đã duyệt của **Phòng A**','đang chờ duyệt của **Phòng A và Phòng B**',
                      'chờ duyệt thuộc **Phòng A** hoặc **Phòng B**'):
            self.assertIsNone(pending_department(words))

    def test_repeated_keys_only_if_idempotent(self):
        prior={"ABC":"saved"}
        current=["DEF"]
        self.assertEqual(generalist.next_group({"ABC":"saved","DEF":"new"},current,prior),{"DEF":"new"})
        for invalid in ({"ABC":"edited","DEF":"new"},{"GHI":"other","DEF":"new"},{"ABC":"saved"}):
            self.assertRaises(ValueError,generalist.next_group,invalid,current,prior)
        self.assertEqual(prior,{"ABC":"saved"})

    async def test_no_comparing_output_with_itself(self):
        env=Container(NS(),"Ghi /app/output/kq.json")
        d=Delivery(env,24,general_only=True)
        planner=generalist.Planner(d)
        planner.start([])
        err=await planner.call("verify_work",{"checks_json":'[[["amount"],["amount"]]]'})
        self.assertIn("apply_rules",err)
        tools,_=planner.offer(*await d.prepare_turn(4,100),4,100)
        self.assertNotIn("verify_work",names(tools))
        self.assertIn("python",names(tools))
