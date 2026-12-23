"""Offline contract checks for mail workflows. No application access."""
import ast
import json
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from braindead import mailroom
from braindead.actions import Container
from braindead.delivery import Delivery


TASK="""Phiên /app/.session. Xử lý toàn bộ các yêu cầu bảo hành đang mở.
Tra cứu /app/files/lich_su_bao_hanh.xlsx. Cộng tháng bảo hành theo lịch.
Đơn đã giao đóng yêu cầu, nếu chưa giao thì không đóng.
Ngày hết hạn >= 01/03/2027 là CON_HAN. Gửi một thư trả lời cho từng yêu cầu.
Trạng thái bảo hành: CON_HAN | HET_HAN | KHONG_DU_DIEU_KIEN
Hạn bảo hành: YYYY-MM-DD
Ghi /app/output/result.json
```json
{"danh_sach_yeu_cau":{"REQ-...":{
    "da_dong": true | false, "ngay_het_han": "YYYY-MM-DD" | null, "ket_qua":"..."}}}
```"""


class MailVariants(unittest.IsolatedAsyncioTestCase):
    def test_ambiguous_or_incompatible_contract_falls_back(self):
        self.assertEqual(mailroom.kind_for(TASK),'warranty')
        for variant in (
                TASK+' /app/output/other.json', TASK+' /app/files/extra.xlsx',
                TASK.replace('toàn bộ','chỉ một'), TASK.replace('>=','>'),
                TASK.replace('ngay_het_han','ket_qua'),TASK.replace('REQ-...','REQ-01'),
                TASK.replace('YYYY-MM-DD','DD/MM/YYYY'),TASK.replace('Gửi','Không được gửi'),
                TASK.replace('/app/.session','/app/.session_duplicate'),
                TASK.replace('/app/files/','/app/files/../'),TASK.replace('result.json','../bad.json'),
                TASK.replace('true | false','1'),TASK.replace('true | false','false, "x":1')):
            with self.subTest(variant=variant):
                self.assertFalse(mailroom.kind_for(variant))

    def test_ticket_scope(self):
        web=NS(read=lambda *a:NS(links=[('Hỗ trợ','page')]))
        web.collect=lambda p:[([key,desc],[(key,'link')]) for key,desc in (
            ('REQ-12','Yêu cầu kiểm tra bảo hành'),('YC-13','Yêu cầu kiểm tra bảo hành'),
            ('REQ-17','không phải yêu cầu kiểm tra bảo hành'),('REQ-18','Đơn vận chuyển'))]
        ctx={'ticket_prefix':mailroom.warranty_contract(TASK).prefix}
        with patch.dict(sys.modules,{'bdweb':web}),patch.object(sys,'path',list(sys.path)):
            exec(mailroom._COMMON,ctx)
            self.assertEqual(list(ctx['tickets']()),['REQ-12'])

    async def test_request_to_verified_renamed_report(self):
        env=Container(NS(),TASK)
        data={'requests':{'REQ-01':['M-1','Đã giao','01.03.2026','A'],
                          'REQ-02':['M-2','Đang giao',None,'B']},
              'mail':{'M-1':['Serial ABCD'],'M-2':['Chưa giao']},
              'notes':[], 'images':[], 'ChinhSach':[['A','Sản phẩm A',12]], 'LichSuSua':[]}
        env._exec=AsyncMock(side_effect=[json.dumps(data),'VERIFIED REQ-01\nVERIFIED REQ-02'])
        env.shell=AsyncMock(return_value='SAVED_JSON')
        d=Delivery(env,24)
        wf=mailroom.Workflow(d)
        self.assertTrue(await wf.prepare('bdweb'))
        emitted=env._exec.await_args.args[0]
        self.assertIn("workbook='/app/files/lich_su_bao_hanh.xlsx'",emitted)
        self.assertIn("ticket_prefix='REQ-'",emitted)
        self.assertIn("str(p)!=workbook",emitted)
        await wf.call('review_mail',{'data':json.dumps(dict(serials={'REQ-01':'ABCD','REQ-02':None},
                     replace=False,merge=False,ignore_user=False))})
        env.shell.assert_not_awaited()
        self.assertEqual([x[3] for x in wf.batch],[True,False])
        await wf.call('review_mail',{'data':'{"confirm":true}'})
        self.assertTrue(wf.done)
        committed=env.shell.await_args.args[0].splitlines()
        self.assertIn("path='/app/output/result.json'",committed)
        report=json.loads(ast.literal_eval(next(s[8:] for s in committed if s.startswith('payload='))))
        self.assertEqual(report,{'danh_sach_yeu_cau':{
            'REQ-01':{'da_dong':True,'ngay_het_han':'2027-03-01','ket_qua':'CON_HAN'},
            'REQ-02':{'da_dong':False,'ngay_het_han':None,'ket_qua':'KHONG_DU_DIEU_KIEN'}}})

    async def test_unknown_workbook_or_mismatched_id_never_writes(self):
        for key,rows in [('REQ-8',[]),('YC-8',[['A','A',12]]),('REQ-8',[['A','A',12],['A','A',3]])]:
            env=Container(NS(),TASK)
            env._exec=AsyncMock(return_value=json.dumps(dict(requests={key:['M-1','DG','01.02.2026','A']},
                images=[],notes=[],ChinhSach=rows,LichSuSua=[])))
            wf=mailroom.Workflow(Delivery(env,24))
            self.assertEqual(await wf.prepare('bdweb'),[])
            self.assertFalse(wf.active)
            env._exec.assert_awaited_once()
