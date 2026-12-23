"""No network. Exercise policy math and observations through synthetic visible forms."""
import asyncio
from datetime import date
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import unittest

from braindead import mailroom as m


class MailTests(unittest.IsolatedAsyncioTestCase):
    def test_scripts_compile(self):
        compile(m._COMMON+m._READ,'reader','exec')
        compile(m._COMMON+m._SAVE,'writer','exec')
        self.assertFalse(m.kind_for('gui.local:8000 .session so_bao_hanh.xlsx'))
        self.assertEqual(m.kind_for('/app/.session /app/output/answer.json /app/ho_so/ "hop_le" "trung_lap"'),'tender')

    def test_policy_math(self):
        history=[['SNX','DOI_MOI','2024-02-01','2024-02-29',0,''],
                 ['SNX','SUA_CHUA','2024-04-05','2024-04-09',4,''],
                 ['SNX','SUA_CHUA','2024-04-07','2024-04-10',3,''],
                 ['SNX','SUA_CHUA','2024-05-01','2024-05-10',9,'Không gia hạn']]
        self.assertEqual(m.warranty('01.01.2024',12,history,True,True,True),date(2025,3,5))
        self.assertEqual(m.warranty('31/01/2025',1,[],False,False,False),date(2025,2,28))

    def test_match_ledger_and_return(self):
        invoice=dict(MST='0001',KHHDon='AB',SHDon='001',TgTTTBSo='100',DGia='25',SLuong='4')
        po=['0001','SKU',4,25,100]
        stock=[(1,'SKU',5),(-1,'SKU',1)]
        ledger=[dict(mst_ban='0001',ky_hieu='AB',so_hoa_don='001',trang_thai='DA_GHI_SO',
                     ngay_hach_toan=d,loai=t,so_tien=v,ma_dong=k) for d,t,v,k in [
                         ('2025-01-01','CHI',40,'1'),('2025-01-01','DAO',20,'2'),('2025-01-02','CHI',80,'3')]]
        r=m.match_order(po,invoice,stock,ledger,'2025-01-01',80)
        self.assertEqual(r,dict(status='Đã duyệt',reason_code=None,con_lai=80,but_toan=['1','2']))
        self.assertEqual(m.match_order(po,invoice,stock,ledger,'2025-01-02',100)['reason_code'],'TRUNG_HOA_DON')
        self.assertEqual(m.match_order(po,invoice,stock[:1],ledger,'2025-01-01',80)['reason_code'],'NHAP_THIEU')
        self.assertEqual(m.match_order(['0002',*po[1:]],invoice,stock,ledger,'2025-01-02',80)['reason_code'],'SAI_MST')

    def test_tender_requires_source_filename(self):
        wf=m.Workflow(SimpleNamespace(env=SimpleNamespace(task='')))
        wf.data=dict(mail={'M-20':['Thư mời dự thầu']},docs={'src.pdf':'ab'})
        proposal=dict(original='M-20',valid={'ABC':['src.pdf','01_kq.pdf']},expired=[],missing=[],duplicates=[])
        wf.plan_tender(proposal)
        self.assertIn('Số tài liệu hợp lệ: 1',wf.batch[0][2])
        self.assertRaises(ValueError,wf.plan_tender,{**proposal,'valid':{'ABC':['src.pdf','../a.pdf']}})

    async def test_no_unverified_decision_or_duplicate(self):
        env=SimpleNamespace(task='',_exec=AsyncMock(return_value='VERIFIED YC-1\nSTOP ValueError Mail not verified'))
        wf=m.Workflow(SimpleNamespace(env=env,write_json=AsyncMock(return_value='Đã lưu')))
        wf.active=True
        wf.kind='warranty'
        wf.config=''
        wf.batch=[['YC-1','M-1','x',True],['YC-2','M-2','y',False]]
        wf.reports={'YC-1':{'dong_ticket':True},'YC-2':{'dong_ticket':False}}
        for _ in range(2):await wf.call('review_mail',{'data':'{"confirm":true}'})
        self.assertEqual(wf.verified,{'YC-1'})
        self.assertTrue(wf.blocked)
        self.assertEqual(env._exec.await_count,1)
        self.assertEqual(set(wf.report()['yeu_cau']),{'YC-1'})

    def test_delivery_reversal_and_order_dates(self):
        day='2025-01-15'
        def row(turn,qty,flag,warehouse='TRU_SO',stamp=day):
            return dict(sku='IT',kho=warehouse,lan=turn,so_luong_chot=qty,duyet=flag,hieu_luc=stamp)
        changes=[row(1,4,'DA_CHOT'),row(3,0,'HUY_DIEU_CHINH'),row(2,0,'DA_CHOT'),
                 row(4,3,'DA_CHOT','OTHER'),row(5,7,'DU_THAO'),row(6,99,'DA_CHOT',stamp='2025-01-16')]
        deliveries=[['O','IT','TRU_SO','DA_NHAN',day,9],['O','IT','OTHER','DANG_GIAO',day,2],
                    ['O','IT','OTHER','DA_NHAN',day,1]]
        self.assertEqual(m.quantities({'IT':7},changes,deliveries,'O',date(2025,1,15)),{'IT':2})

    def test_sales_plan(self):
        data=dict(mail={'M-1':['subject','a@example.test']},notes=[
            ('Khách hàng',[['KH-1','Company','a@example.test','Đại lý']]),
            ('Bảng giá hiện hành',[['A','one','item',300,150,200,'Đang bán'],
                                    ['B','two','item',500,420,450,'Đang bán']])])
        request={'KH-1':dict(create=True,mail='M-1',group='Dự án',lines={'A':4,'B':1},quoted={'A':190})}
        plan=m.sales_plan(data,dict(stop=['B'],requests=request),date(2025,1,15),True)
        self.assertEqual(plan['requests']['KH-1']['body'],'Tổng cộng: 800 đ')
        self.assertEqual(plan['answer'],{'gia_lech':['A'],'khong_nhan':['B']})
        request['KH-1']['mail']='M-2'
        with self.assertRaises(ValueError):
            m.sales_plan(data,dict(stop=[],requests=request),date(2025,1,15),False)

    def test_reply_uses_original_id_and_requires_saved_row(self):
        from types import ModuleType
        import sys
        from unittest.mock import patch
        from braindead import web_session
        web=ModuleType("bdweb")
        helper=web_session._HELPER
        helper=helper[:helper.index('_path = Path')]+"_secret='not-a-session'\n"+helper[helper.index('_auth = '):]
        web.HOME='http://mail.local/'
        exec(helper,web.__dict__)
        sent=[]
        def fetch(url,body=None):
            if body:
                sent.append(dict(web.parse_qsl(body.decode('ascii'))))
            saved='<tr><td>1</td><td>recipient@example.test</td><td>Re: Original</td><td>M-23</td></tr>' if sent else ''
            page="""<nav><a href="/mail">Thư</a></nav>
            <table><tr><td><a href="/mail/msg">M-23</a></td><td>recipient@example.test</td><td>Original</td></tr></table>
            <table>"""+saved+"""</table><form method="post" action="/mail/send">
            <input name="nguoi_nhan"/><input name="tieu_de"/><input name="tra_loi"/><textarea name="noi_dung"></textarea>
            <button>Gửi</button></form>"""
            return url,page.encode('utf-8'),'text/html'
        web._fetch=fetch
        ctx={}
        with patch.dict(sys.modules,{'bdweb':web}),patch.object(sys,'path',list(sys.path)):
            exec(m._COMMON,ctx)
            ctx['reply']('M-23','Reply text')
            self.assertEqual(sent,[dict(nguoi_nhan='recipient@example.test',tieu_de='Re: Original',tra_loi='M-23',noi_dung='Reply text')])
            with self.assertRaises(ValueError):
                ctx['reply']('M-23','Reply text')
            self.assertEqual(len(sent),1)

    def test_voucher_selection_respects_department_and_existing_state(self):
        import sys
        from unittest.mock import patch
        web=SimpleNamespace()
        page=SimpleNamespace(links=[('Phiếu chi','vouchers')],rows=[])
        records=[(['PC-2','Finance','Chờ duyệt'],[('PC-2','v2')]),
                 (['PC-3','Other','Chờ duyệt'],[('PC-3','v3')]),
                 (['PC-4','Finance','Đã duyệt'],[('PC-4','v4')])]
        voucher=SimpleNamespace(text='PC-2 Finance Tình trạng: Chờ duyệt',html='',
                                forms=[dict(method='POST',action='test/tu-choi',
                                        fields=[('ma','hidden'),('ma_ly_do','input')])])
        web.read=lambda url=None: page if url in (None,'vouchers') else voucher
        web.collect=lambda p:records
        posted=[]
        def submit(p,idx,fields):
            posted.append(fields)
            voucher.text='PC-2 Finance Tình trạng: Từ chối SAI_MST'
            records[0][0][2]='Từ chối'
            return voucher
        web.submit=submit
        ctx={}
        with patch.dict(sys.modules,{'bdweb':web}),patch.object(sys,'path',list(sys.path)):
            exec(m._COMMON,ctx)
            self.assertEqual(set(ctx['vouchers']('Finance')),{'PC-2'})
            ctx['decide']('Finance','PC-2','SAI_MST')
            for key in ['PC-2','PC-3','PC-4']:
                with self.assertRaises(KeyError):
                    ctx['decide']('Finance',key,'SAI_MST')
            self.assertEqual(posted,[{'ma_ly_do':'SAI_MST'}])
