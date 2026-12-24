"""Offline regression of field binding, independent readback, and guardrails."""
import contextlib,io,sys,unittest
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from braindead import stock,web_session,sales,completion
from braindead.lifecycle import Ledger

class Inventory(unittest.TestCase):
    def setUp(self):
        self.w=NS(submit=Mock(return_value=NS(text='Đã lưu')))
        ctx={}
        with patch.dict(sys.modules,bdweb=self.w),patch.object(sys,'path',sys.path[:]):
            exec(stock._STATIC.split('verified=[]')[0],ctx)
        self.confirm=ctx['confirm_view']
        self.send=ctx['send_form']
        self.expected={'Kho':'K-3','Mã hàng':'X','Số lượng':'-6','Số biên bản kiểm kê':'BB-38'}
        self.action='điều chỉnh kiểm kê'
        self.preview=NS(text='Xác nhận thao tác · điều chỉnh kiểm kê',
                        rows=[([k,v],[]) for k,v in self.expected.items()],
                        forms=[{'method':'POST','fields':[('flow','hidden')]}],buttons=[[('Xác nhận','','')]])

    def go(self):self.confirm(self.preview,self.action,self.expected)
    def test_exact_preview_only_one_confirmation(self):
        self.preview.rows.reverse()
        self.go()
        self.w.submit.assert_called_once_with(self.preview,0,{})
    def test_unrelated_form_not_confirmed(self):
        self.preview.text='Đã lưu'
        self.go()
        self.w.submit.assert_not_called()
    def test_edited_confirmation_never_posts(self):
        for row,_ in self.preview.rows:
            with self.subTest(field=row[0]):
                old=row[1]
                row[1]+='0'
                self.assertRaises(ValueError,self.go)
                row[1]=old
        self.w.submit.assert_not_called()
    def test_missing_or_duplicate_quantity(self):
        entry=self.preview.rows.pop()
        self.assertRaises(ValueError,self.go)
        self.preview.rows.extend([entry,entry])
        self.assertRaises(ValueError,self.go)
        self.w.submit.assert_not_called()
    def test_different_action_same_numbers(self):
        self.preview.text='Xác nhận thao tác · hủy phiếu nhập'
        self.assertRaises(ValueError,self.go)
        self.w.submit.assert_not_called()
    def test_unknown_button_rejected(self):
        self.preview.buttons=[[('Hủy phiếu','','')]]
        self.assertRaises(ValueError,self.go)
        self.w.submit.assert_not_called()
    def test_extra_editable_controls_rejected(self):
        self.preview.forms[0]['fields'].append(('adjust','input'))
        self.assertRaises(ValueError,self.go)
        self.w.submit.assert_not_called()
    def test_repeated_confirmation_not_retried(self):
        self.w.submit.return_value=self.preview
        self.assertRaises(ValueError,self.go)
        self.w.submit.assert_called_once()
    def test_connection_loss_does_not_repeat(self):
        self.w.submit.side_effect=TimeoutError()
        self.assertRaisesRegex(ValueError,'Mất phản hồi',self.send,self.preview,{},self.action,self.expected)
        self.w.submit.assert_called_once()
    def test_receipt_exact_rows_changing_sku_fails(self):
        self.preview.text='Xác nhận thao tác · lập phiếu nhập kho theo đơn mua'
        wanted={'Số chứng từ':'DMH-78','Số phiếu giao hàng':'RG/57','Kho nhập':'KHO-S','Số lượng nhập AB-12':'2'}
        self.preview.rows=[([k,v],[]) for k,v in wanted.items()]
        self.preview.rows[-1][0][0]='Số lượng nhập AB-120'
        self.assertRaises(ValueError,self.confirm,self.preview,'lập phiếu nhập kho theo đơn mua',wanted)
        self.w.submit.assert_not_called()

class Navigation(unittest.TestCase):
    def steps(self,steps):
        def read(url='home'):
            links=[('Đơn mua','p1')] if url=='home' else []
            rows=[]
            nxt=None
            if url.startswith('p'):
                index=int(url[1:])
                nxt='p'+str(index+1) if index<50 else None
                rows=[(['PO-'+str(index)],[])]
                links=[('PO-'+str(index),'item'+str(index))]
            return NS(url=url,links=links,rows=rows,next=nxt,text='Trang '+url,forms=[],buttons=[])
        out=io.StringIO()
        self.read=Mock(side_effect=read)
        with patch.dict(sys.modules,bdweb=NS(read=self.read)),patch.object(sys,'path',sys.path[:]),contextlib.redirect_stdout(out):
            exec(web_session._STATIC_ACTIONS,dict(steps=steps,commit=False))
        return out.getvalue()

    def test_inspect_is_bounded_and_marked(self):
        text=self.steps([['menu','Đơn mua'],['inspect']])
        self.assertIn('BẢNG CHƯA ĐỦ',text)
        self.assertLessEqual(self.read.call_count,5)
    def test_exact_link_later_page(self):
        text=self.steps([['menu','Đơn mua'],['click','PO-14']])
        self.assertIn('Trang item14',text)
        self.assertNotIn('BẢNG CHƯA ĐỦ',text)
    def test_unknown_link_is_bounded(self):
        self.assertRaises(ValueError,self.steps,[['menu','Đơn mua'],['click','PO-99']])
        self.assertLessEqual(self.read.call_count,32)

class DirectOrders(unittest.TestCase):
    def setUp(self):
        self.day=date(2027,7,9)
        self.data=dict(mail={'M-51':['Đặt hàng','Từ: test@x.vn Nhận lúc: 2027-07-09 15:00 Đặt các mặt hàng sau, đơn giá theo bảng giá: - 11 cái Bút AB - 7 hộp Bìa 12']},
                       addresses={'M-51':'test@x.vn'},notes=[
                        ('Khách hàng',[['KH-92','X','test@x.vn','Lẻ']]),
                        ('Bảng giá hiện hành',[['BA','Bút AB','cái',900,825,870,'Đang bán'],
                                              ['BC','Bìa 12','hộp',100,95,99,'Đang bán']])])
    def parse(self):return sales.inline_request(self.data,self.day)
    def test_item_names_map_to_skus(self):
        self.assertEqual(self.parse()['requests']['KH-92']['lines'],{'BA':11,'BC':7})
    def test_wrong_day_ignored(self):
        self.day=date(2027,7,10)
        self.assertIsNone(self.parse())
    def test_sender_must_be_documented(self):
        self.data['addresses']['M-51']='e@x.vn'
        self.assertIsNone(self.parse())
    def test_unmatched_line_prevents_partial_order(self):
        self.data['mail']['M-51'][1]+=' - 3 cái Bút AC'
        self.assertIsNone(self.parse())
    def test_duplicate_product_ambiguous(self):
        self.data['notes'][1][1].append(['OTHER','Bút AB','cái',345,340,342,'Đang bán'])
        self.assertIsNone(self.parse())
    def test_attachments_retain_regular_review(self):
        self.data['attachments']=True
        self.assertIsNone(self.parse())
    def test_price_update_cannot_use_plain_order(self):
        self.data['mail']['M-103']=['Thông báo','Nhận lúc: 2027-07-09 11:00 Đổi nhóm giá KH-92']
        self.assertIsNone(self.parse())
    def test_second_order_requires_full_mail_review(self):
        self.data['mail']['M-50']=self.data['mail']['M-51']
        self.data['addresses']['M-50']='test@x.vn'
        self.assertIsNone(self.parse())
    def test_general_report_cannot_prove_missing_lines(self):
        book=Ledger('Đặt hàng')
        for obs in ['Đơn hàng DH-3 KH-92','Đơn hàng DH-3 KH-92 BA BC']:
            why=completion.evidence_problem(book,{'gia_lech':[],'khong_nhan':[]},[obs],1)
            self.assertIn('đơn giá',why)
