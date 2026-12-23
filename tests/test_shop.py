import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from braindead import shop


REFUND='http://shop.local/ /app/.session /app/output/answer.json /app/files/policy.pdf YC-33 hoàn tiền "refund_vnd"'
DATA={'policy':'Hàng lỗi. Chưa giao thì CHUA_GIAO.', 'records':{'YC-33':dict(order='Đơn DH-4. Sản phẩm TTL-11 và BA-2')}}


class ShopTests(unittest.IsolatedAsyncioTestCase):
    def test_scope(self):
        self.assertEqual(shop.recognize(REFUND)['ids'],['YC-33'])
        for text in [REFUND.replace('/app/.session',''),REFUND+' gui.local:8000',REFUND.replace('YC-33',''),REFUND.replace('/app/files/','/app/other/')]:
            self.assertIsNone(shop.recognize(text))
        compile(shop._PROGRAM,'shop','exec')

    def test_exact_sku_and_reason(self):
        plan={'YC-33':dict(items=[['TTL-11',50000,'Hàng lỗi']],reason=None)}
        self.assertEqual(shop.report('refund',shop.validate('refund',plan,DATA)),
                         dict(status='DONE',refund_vnd=50000,reason_code=None))
        for bad in [dict(items=[['TTL-1',50000,'Hàng lỗi']],reason=None),
                    dict(items=[['TTL-11',-10,'Hàng lỗi']],reason=None),
                    dict(items=plan['YC-33']['items']*2,reason=None),
                    dict(items=[],reason='BO_QUA')]:
            self.assertRaises(ValueError,shop.validate,'refund',{'YC-33':bad},DATA)

    def test_claim_totals(self):
        evidence={'policy':'Từ chối theo mã QUA_HAN', 'records':{'DN-9':{},'DN-21':{}}}
        plan={'DN-9':dict(amount=14500,reason=None),'DN-21':dict(amount=0,reason='QUA_HAN')}
        self.assertEqual(shop.report('claims',shop.validate('claims',plan,evidence)),dict(tong_duyet=14500,tu_choi={'DN-21':'QUA_HAN'}))
        plan['DN-21']['amount']=16999
        self.assertRaises(ValueError,shop.validate,'claims',plan,evidence)

    def test_unknown_promo(self):
        data=dict(policy='MA_KHONG_TON_TAI',records={'YC-88':dict(request='Xin áp AABB1234')},promos={})
        row=dict(code='AABB1234',reason=None,amount=30000)
        self.assertRaises(ValueError,shop.validate,'promo',{'YC-88':row},data)
        row.update(reason='MA_KHONG_TON_TAI',amount=0)
        self.assertEqual(shop.report('promo',shop.validate('promo',{'YC-88':row},data))['YC-88']['status'],'REFUSED')
        row['code']='AABB'
        self.assertRaises(ValueError,shop.validate,'promo',{'YC-88':row},data)

    async def test_zero_refund_does_not_post(self):
        env=SimpleNamespace(task=REFUND,tools=[],acted=False)
        delivery=SimpleNamespace(env=env,write_json=AsyncMock(return_value='Đã lưu'))
        flow=shop.Workflow(delivery)
        flow.run=AsyncMock(return_value=DATA)
        await flow.prepare('bdbrowser')
        await flow.call('settle_requests',dict(plan_json=json.dumps({'YC-33':dict(items=[],reason='CHUA_GIAO')})))
        self.assertTrue(flow.done)
        flow.run.assert_awaited_once_with(None)
        delivery.write_json.assert_awaited_once()
        self.assertEqual(json.loads(delivery.write_json.await_args.args[0]['json_text'])['status'],'REFUSED')

    async def test_unconfirmed_post_not_repeated(self):
        env=SimpleNamespace(task=REFUND,tools=[],acted=False)
        delivery=SimpleNamespace(env=env,write_json=AsyncMock())
        flow=shop.Workflow(delivery)
        flow.run=AsyncMock(side_effect=[DATA,dict(problem={'attempt':True})])
        await flow.prepare('bdweb')
        args=dict(plan_json=json.dumps({'YC-33':dict(items=[['TTL-11',50000,'Hàng lỗi']],reason=None)}))
        await flow.call('settle_requests',args)
        await flow.call('settle_requests',args)
        self.assertTrue(flow.blocked)
        self.assertEqual(flow.run.await_count,2)
        delivery.write_json.assert_not_awaited()

    def test_matching_target_and_readback(self):
        import sys, types
        from unittest.mock import patch
        from braindead.web_session import _HELPER
        fake=types.ModuleType('bdweb')
        parser=_HELPER[:_HELPER.index('_path =')]+'''_secret="dummy_not_data"
'''+_HELPER[_HELPER.index('_auth ='):]
        fake.HOME="http://test.local/admin"
        exec(parser,vars(fake))
        def page(html):
            return fake._Page(fake.HOME,html.encode(),"text/html")
        p=page('<h1>Đề nghị DN-2</h1>Phòng A, Chờ duyệt<form method=post>'
               '<input name="so_tien_duyet"></form><form method=post><input name="ma_ly_do"></form>')
        after=page('<h1>Đề nghị DN-2</h1>Phòng A, Đã duyệt 45.000 đ')
        from unittest.mock import Mock
        fake.submit=Mock(return_value=after)
        fake.read=Mock(return_value=after)
        prefix=shop._PROGRAM.split("fail={}")[0]
        env=dict(handles={'DN-2':p},dept='Phòng A',fail={})
        with patch.dict(sys.modules,bdweb=fake),patch.object(sys,'path',sys.path.copy()):
            exec(prefix,env)
            env['commit_claim']('DN-2',{'reason':None,'amount':45000})
            fake.submit.assert_called_once_with(p,0,{'so_tien_duyet':'45000'})
            env['dept']='Phòng B'
            with self.assertRaises(ValueError):
                env['commit_claim']('DN-2',{'reason':None,'amount':45000})
            self.assertEqual(fake.submit.call_count,1)

    def test_travel_math_uses_actual_title_and_read_policy(self):
        policy=("Vùng A gồm: Huế, Khu A. Các địa phương khác là vùng B. "
                "vùng A 200.000 đồng/ngày, vùng B 150.000 đồng/ngày. "
                "Trưởng phòng, Phó trưởng phòng 900.000 700.000\n"
                "Chuyên viên, Nhân viên 600.000 450.000\n"
                "Điều 5. chậm nhất 3 ngày làm việc sau ngày kết thúc trừ ngày 10/04/2026. QUA_HAN_NOP")
        doc={"details":"Chức danh: Nhân viên · Bộ phận: Phòng A Nơi công tác: Huế · 08/04/2026 đến 09/04/2026 · Ngày nộp: 14/04/2026",
             "bill":"2 Tiền thuê phòng 1 đêm × 720.000 720.000 Hóa đơn GTGT\n"
                    "3 Vé đi lại 500.000 Vé điện tử\n4 Taxi 70.000 Không có hóa đơn"}
        calc=shop.claim_check(policy,doc)
        self.assertEqual(calc['amount'],1500000)
        self.assertEqual(calc['ngay_tinh_han'],2)
        doc['details']=doc['details'].replace('14/04','16/04')
        self.assertEqual(shop.claim_check(policy,doc)['reason'],'QUA_HAN_NOP')
        self.assertIsNone(shop.claim_check(policy,{}))
