"""Exercise the embedded runners with captured-format synthetic UI and no network."""
import io,json,re,sys,unittest
from types import SimpleNamespace as N
from contextlib import redirect_stdout
from unittest.mock import Mock,AsyncMock,patch
from braindead import mailroom,mail_spa,web_session as web,stock
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate

def driver():
    fake=N(browser=Mock(),text=Mock(),table=Mock(),_rows=Mock())
    ctx=dict(one=lambda it:single(set(it)),re=re,attempted={},page=N())
    with patch.dict(sys.modules,{'bdbrowser':fake}):exec(mail_spa.DRIVER,ctx)
    return ctx

def single(items):
    val,=items
    return val

def setup():
    env=Container(N(),'Duyệt và trả lời thư qua /app/.session tại http://unit.local:8080/ ghi /app/output/x.json')
    env.web_helper=True
    env.call=AsyncMock()
    env._exec=AsyncMock()
    d=Delivery(env,24)
    return d,Planner(d),Gate(d)

class JavaScriptPages(unittest.TestCase):
    def test_program_compiles_and_read_only_setup(self):
        for program in [mailroom._COMMON+mail_spa.DRIVER+mailroom._READ,mailroom._COMMON+mail_spa.wrap_write(mailroom._SAVE),
                        web._STATIC_ACTIONS,web._PAGE_ACTIONS]:
            compile(program,'in-memory','exec')
        self.assertIn('with browser(read_only=True) as page',mailroom._READ)
        self.assertNotIn('requests.',mail_spa.DRIVER)

    def test_header_lookup_and_wrong_codes(self):
        context=driver()
        fields={'nội dung':'Thanh toán PO-77 theo hóa đơn 15','số tiền':'29.510.000 ₫'}
        self.assertEqual(context['payment_values'](fields),['PO-77',29510000])
        self.assertRaises(ValueError,context['payment_values'],{**fields,'nội dung':'PO-77 và PO-78'})
        self.assertRaises(ValueError,context['payment_values'],{**fields,'số tiền':'13.03 đ'})
        pair={'số phiếu':'PC-78'}
        self.assertRaises(ValueError,context['indexed'],[pair,pair],r'PC-\d+','số phiếu')
        self.assertFalse(context['exact_id']('PO-77','PO-770'))

    def test_visible_voucher_decision_rereads_same_department_price_po(self):
        for mode in ('ok','amount','po','dept','status','pending'):
            with self.subTest(mode=mode):
                before={'bộ phận':'Phòng K','số tiền':'8.000 ₫','nội dung':'Đơn PO-8','trạng thái':'○ Chờ duyệt'}
                after={**before,'trạng thái':'Đã duyệt'}
                if mode=='amount':after['số tiền']='8.500 ₫'
                if mode=='po':after['nội dung']='Đơn PO-80'
                if mode=='dept':after['bộ phận']='Phòng Q'
                if mode=='status':after['trạng thái']='Từ chối'
                if mode=='pending':before['trạng thái']='Đã duyệt'
                c=driver()
                c.update(original_vouchers={'PC-9':['PO-8',8000]},button=Mock(),
                         opened=Mock(return_value='Phòng K Chờ duyệt PC-9'),
                         cash_rows=Mock(side_effect=[{'PC-9':before},{'PC-9':after}]))
                if mode=='ok':c['decide']('Phòng K','PC-9',None)
                else:self.assertRaises(ValueError,c['decide'],'Phòng K','PC-9',None)
                self.assertEqual(c['button'].call_count,int(mode!='pending'))

    def test_warranty_batch_associates_mail_order_sku_and_excludes_closed(self):
        c=driver()
        ticket={'nội dung':'Yêu cầu kiểm tra bảo hành','tình trạng':'Mở'}
        rows={'REQ-1':ticket,'REQ-2':dict(ticket,**{'tình trạng':'Đã đóng'}),
              'REQ-3':dict(ticket,**{'nội dung':'không phải yêu cầu kiểm tra bảo hành'})}
        c.update(out={'requests':{}},ticket_rows=Mock(return_value=rows),
                 opened=Mock(side_effect=['DH-5 M-90','Trạng thái\nĐã giao\nNgày giao: 23-04-2027']),
                 _rows=Mock(return_value=[{'mã hàng':'MOD-X2'}]))
        c['collect_warranty']()
        self.assertEqual(c['out']['requests'],{'REQ-1':['M-90','Đã giao','23-04-2027','MOD-X2']})
        self.assertEqual(c['opened'].call_count,2)

    def test_reopen_after_reply_checks_ticket_and_message(self):
        for msg,flag in [('M-7','Đã đóng'),('M-70','Đã đóng'),('M-7','Mở')]:
            c=driver()
            c.update(ticket_rows=Mock(return_value={'REQ-7':{'trạng thái':flag}}),
                     opened=Mock(return_value='M-7'),button=Mock())
            self.assertEqual(c['check_effect']('close',('REQ-7',msg)),flag=='Đã đóng' and msg=='M-7')

    def test_dynamic_outbox_exact_and_unique(self):
        sent={'trả lời thư':'M-7','người nhận':'a@example.test'}
        tab=Mock()
        tab.count.return_value=1
        page=Mock()
        page.locator.return_value.get_by_text.return_value=tab
        c=driver()
        c.update(inbox_rows=Mock(),page=page)
        for values,ok in [([sent],True),([],False),([{**sent,'trả lời thư':'M-70'}],False)]:
            c['_rows'].return_value=values
            self.assertEqual(c['outbox']('M-7','a@example.test'),ok)
        for wrong in [[sent,sent],[{**sent,'người nhận':'ba@example.test'}]]:
            c['_rows'].return_value=wrong
            self.assertRaises(ValueError,c['outbox'],'M-7','a@example.test')

    def test_mail_form_links_and_verifies_outbox(self):
        c=driver()
        box=Mock()
        box.count.return_value=1
        box.input_value.return_value='Nội dung'
        modal=Mock()
        modal.count.return_value=1
        def lookup(selector):
            if 'textarea' in selector:return box
            value='a@example.test' if '"to"' in selector else 'M-15' if 'inReplyTo' in selector else 'Re: Hỏi'
            obj=Mock()
            obj.count.return_value=1
            obj.input_value.return_value=value
            return obj
        modal.locator.side_effect=lookup
        page=Mock()
        page.locator.return_value=modal
        c.update(page=page,inbox_rows=lambda:{'M-15':{'từ':'a@example.test'}},button=Mock(),
                 original_addresses={'M-15':'a@example.test'},outbox=Mock(side_effect=[False,True]),
                 opened=lambda key:'Từ a@example.test')
        c['reply']('M-15','Nội dung')
        self.assertEqual(c['outbox'].call_count,2)
        self.assertEqual(c['button'].call_count,2)
        self.assertEqual(c['attempted'],{'reply':('M-15','a@example.test')})
        c.update(outbox=Mock(return_value=True))
        self.assertRaises(ValueError,c['reply'],'M-15','Nội dung')
        self.assertEqual(c['button'].call_count,2)

class LocalFlows(unittest.IsolatedAsyncioTestCase):
    async def test_js_read_routing_and_missing_source(self):
        for kind in ['match','warranty','tender']:
            d,p,g=setup()
            w=mailroom.Workflow(d)
            w.kind=kind
            w.contract=mailroom.WarrantyContract('book','REQ-','requests','status','end','closed',None) if kind=='warranty' else None
            data=dict(mail={'M-5':['Thư mời','Số serial: ABC-1']},addresses={'M-5':'a@example.test'},notes=[],images=[],
                docs={'m.pdf':'hash'},requests={'REQ-4':['M-5','Đã giao','01/01/2027','XYZ']},ChinhSach=[['XYZ','',1]],
                LichSuSua=[],vouchers={'PC-7':['PO-4',10]},invoices={'PO-4':{'message':'M-5'}},stock={'PO-4':[[1,'X',1]]},paid=[])
            d.env._exec.return_value=json.dumps(data)
            with patch('braindead.mailroom.pending_department',return_value='Phòng K'):
                self.assertTrue(await w.prepare('bdbrowser'))
                self.assertTrue(w.active and w.dynamic)
                self.assertIn('read_sources()',d.env._exec.await_args.args[0])
                compile(w.writer([]),'writer','exec')
                self.assertIn('browser(read_only=False)',w.writer([]))
                self.assertFalse(w.done)
                data['addresses']={}
                d.env._exec.return_value=json.dumps(data)
                self.assertEqual(await w.prepare('bdbrowser'),[])

    async def test_valid_plan_direct_review_no_effect(self):
        d,p,g=setup()
        d.price.enabled=True
        d.price.items=[]
        d.price.proposed={'A-1':[60,80,None]}
        await g.after_plan(p,'plan_notice','Đề xuất [nhập, bán]',8,160)
        self.assertEqual(g.pending[:2],('action','apply_notice'))
        self.assertEqual(g.stats['direct_reviews'],1)
        self.assertFalse(d.ledger.sent)
        d.env._exec.assert_not_awaited()
        d.env.call.assert_not_awaited()

    async def test_inline_review_not_queued_after_error_or_low_budget(self):
        d,p,g=setup()
        d.price.enabled=True
        d.price.items=[]
        d.price.proposed={'A-1':[60,80,None]}
        await g.after_plan(p,'plan_notice','Chưa thể tính giá',8,180)
        await g.after_plan(p,'plan_notice','Đề xuất [nhập, bán]',1,8)
        self.assertIsNone(g.pending)
        d.env._exec.assert_not_awaited()

    async def test_readback_embedded_in_commit_cannot_write(self):
        d,p,g=setup()
        d.browser_available=True
        valid={'mode':'commit','steps_json':'[["menu","Hộp thư"],["submit","Gửi"]]'}
        self.assertRaises(ValueError,web.browser_steps,dict(valid,readback_json='[["submit","Gửi"]]'))
        self.assertRaises(ValueError,web.browser_steps,dict(valid,readback_json='[["fill","body","text"]]'))
        args=dict(valid,readback_json='[["menu","Hộp thư"],["click","Thư đã gửi"]]')
        d.env.call.side_effect=['Đã nhận yêu cầu','Thư đã gửi M-7 a@example.test\nĐiều khiển []']
        with patch('braindead.web_session.write_state',new=AsyncMock(return_value={'attempted':1,'blocked':0,'uncertain':0})):
            await g.dispatch(p,'browser_step',args,7,120)
            d.env.call.assert_not_awaited()
            await g.resolve(p,dict(verdict='match',decision_json='{}',evidence='Khớp thư gốc và địa chỉ người nhận.'))
        self.assertEqual(d.env.call.await_count,2)
        self.assertIn('commit=True',d.env.call.await_args_list[0].args[1]['code'])
        self.assertIn('commit=False',d.env.call.await_args_list[1].args[1]['code'])
        self.assertTrue(g.web_needs_read)
        self.assertEqual(len(d.ledger.evidence),1)
        self.assertIn('M-7',g.web_read)
        self.assertFalse(d.env.finished)

    def test_static_fallback_only_uses_visible_named_link_and_exact_button(self):
        site=N(HOME='http://unit.local/')
        helper=web._HELPER
        helper=helper[:helper.index('_path = Path')]+"_secret='not-a-session'\n"+helper[helper.index('_auth = '):]
        exec(helper,site.__dict__)
        calls=[]
        def fetch(url,body=None):
            if body:calls.append(body)
            html='<a href="/bill">Phiếu chi</a><form method="POST" action="/save"><input name="reason"><button>Từ chối</button></form>'
            return url,html.encode('utf8'),'text/html'
        site._fetch=fetch
        with patch.dict(sys.modules,{'bdweb':site}),patch.object(sys,'path',list(sys.path)),redirect_stdout(io.StringIO()):
            for label in ['Duyệt','Từ chối']:
                ctx=dict(steps=[['menu','Phiếu chi'],['fill','reason','NO'],['submit',label]],commit=True)
                if label=='Duyệt':self.assertRaises(ValueError,exec,web._STATIC_ACTIONS,ctx)
                else:exec(web._STATIC_ACTIONS,ctx)
            self.assertEqual(calls,[b'reason=NO'])
