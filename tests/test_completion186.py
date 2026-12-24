"""End-to-end guard and recovery checks with fake transactions, never HTTP."""
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,Mock
from pathlib import Path
import io,json,unittest
from contextlib import redirect_stdout
from braindead import mailroom, sales, packet, stock
from braindead.actions import Container
from braindead.delivery import Delivery
from braindead.generalist import Planner
from braindead.safety import Gate

TASK='Duyệt phiếu chi và trả lời thư trên http://unit.local:8080/ với /app/.session. Ghi /app/output/x.json'
def setup(task=TASK):
    e=Container(N(),task)
    e.web_helper=True
    e.shell=AsyncMock(return_value='SAVED_JSON')
    e._exec=AsyncMock(return_value='')
    d=Delivery(e,24)
    d.probe=AsyncMock(return_value='valid_structure')
    return d,Planner(d),Gate(d)
def report():
    return dict(phieu_chi={key:dict(status='Đã duyệt',reason_code=None,con_lai=90,but_toan=[])
                           for key in ['PC-137','PC-180']},hoa_don_lech=[])
def approve(obj):
    return dict(verdict='match',decision_json=json.dumps(obj),evidence='Đã so từng mã và trạng thái trên danh sách vừa mở.')
def wire(d):
    w=d.workflow=mailroom.Workflow(d)
    w.config=''
    w.kind='match'
    w.dept='Phòng K'
    w.active=True
    w.reports=report()['phieu_chi']
    w.bills={}
    w.data={'vouchers':{k:['PO-1',90] for k in w.reports},'addresses':{'M-1':'a@example.test'}}
    w.batch=[[k,'M-'+str(i),'',None] for i,k in enumerate(w.reports,1)]
    d.ledger.retain(w)
    d.ledger.plan({k:msg for k,msg,*_ in w.batch})
    return w

class BeforeSaving(unittest.IsolatedAsyncioTestCase):
    async def test_all_report_paths_require_proof(self):
        d,p,g=setup()
        args={'json_text':json.dumps(report())}
        self.assertTrue(d.ledger.protected)
        await d.write_json(args)
        for name,a in [('write_json',args),('python',{'code':'print(1)'}),('shell',{'command':'echo test'})]:
            await g.dispatch(p,name,a,8,200)
            await d.call(name,a)
        await g.dispatch(p,'finish',{},5,80)
        self.assertFalse(g.pending or d.env.finished)
        d.env.shell.assert_not_awaited()
        d.env._exec.assert_not_awaited()

    async def test_unrelated_file_task_still_writes(self):
        d,p,g=setup('Đọc chứng từ, ghi /app/output/x.json')
        self.assertFalse(d.ledger.protected)
        self.assertIn('Đã lưu',await d.write_json({'json_text':'{"total":25}'}))

    async def test_only_strict_independent_receipt_can_save(self):
        for mode in ['zero','few','missing','other','stale','scope','good']:
            with self.subTest(mode=mode):
                d,p,g=setup()
                d.use_general()
                obj=report()
                g.web_count={'zero':0,'few':1}.get(mode,2)
                d.ledger.remember('PC-137 Đã duyệt\n'+('PC-1800' if mode=='missing' else 'PC-180')+' Đã duyệt')
                g.read_report=AsyncMock(return_value=json.dumps(obj))
                await g.dispatch(p,'write_json',{'json_text':json.dumps(obj)},5,100)
                if mode in ('zero','few','missing'):
                    self.assertIsNone(g.pending)
                else:
                    self.assertEqual(g.pending[0],'report')
                    self.assertNotIn('con_lai',g.pending[3])
                    if mode=='stale':d.ledger.invalidate()
                    if mode=='scope':d.ledger.seen_pending.add('PC-181')
                    if mode=='other':obj['phieu_chi']['PC-137']['con_lai']=89
                    await g.resolve(p,approve(obj))
                self.assertEqual(d.env.shell.await_count,int(mode=='good'))
                self.assertEqual(d.env.finished,mode=='good')

    async def test_handover_keeps_scope_and_does_not_resend(self):
        d,p,g=setup()
        w=wire(d)
        self.assertTrue(d.use_general())
        self.assertIs(d.ledger.owner,w)
        self.assertEqual(d.ledger.required_ids['phieu_chi'],{'PC-137','PC-180'})
        d.ledger.remember('PC-137 Đã duyệt\nPC-180 Đã duyệt')
        g.web_count=2
        part=report()
        del part['phieu_chi']['PC-137']
        await g.dispatch(p,'write_json',{'json_text':json.dumps(part)},5,130)
        self.assertFalse(g.pending or d.ledger.checked)
        obj=report()
        g.read_report=AsyncMock(return_value=json.dumps(obj))
        await g.dispatch(p,'write_json',{'json_text':json.dumps(obj)},5,130)
        await g.resolve(p,approve(obj))
        self.assertEqual(d.ledger.checked,set(obj['phieu_chi']))
        self.assertTrue(d.env.finished)
        self.assertEqual(d.env.shell.await_count,1)

    def test_initial_pending_rows_survive_pagination_and_writes(self):
        from braindead.completion import note_pending,evidence_problem
        d,_,_=setup(TASK+' phieu_chi đang chờ duyệt của **Phòng K**')
        book=d.ledger
        note_pending(book,'Dòng phiếu\tPC-137\tPhòng K\t○ Chờ duyệt\nDòng phiếu\tPC-111\tPhòng KH\tChờ duyệt')
        book.invalidate()
        note_pending(book,'Dòng phiếu\tPC-180\tPhòng K\tChờ duyệt\nDòng phiếu\tPC-111\tPhòng K\tĐã duyệt')
        self.assertEqual(book.seen_pending,{'PC-137','PC-180'})
        both=report()
        proof=['PC-137 Đã duyệt\nPC-180 Đã duyệt']
        self.assertFalse(evidence_problem(book,both,proof,2))
        self.assertTrue(evidence_problem(book,both,proof+['PC-137 Chờ duyệt'],2))
        del both['phieu_chi']['PC-180']
        self.assertTrue(evidence_problem(book,both,proof,2))

    async def test_automatic_review_preserves_independent_gate(self):
        d,p,g=setup()
        wire(d)
        await g.after_plan(p,'review_mail','Đề xuất chưa gửi.',5,180)
        self.assertEqual(g.pending[0],'action')
        self.assertEqual(g.stats['direct_reviews'],1)
        self.assertFalse(d.ledger.sent or d.ledger.checked)
        d.env._exec.assert_not_awaited()
        d.env.shell.assert_not_awaited()

    async def test_switch_while_inflight_cannot_drop_owner(self):
        d,p,g=setup()
        w=wire(d)
        d.ledger.dispatch_group(['PC-137'])
        self.assertFalse(d.use_general())
        self.assertIs(d.workflow,w)
        await g.dispatch(p,'write_json',{'json_text':json.dumps(report())},4,100)
        d.env.shell.assert_not_awaited()

    async def test_packet_stays_in_memory_before_outbox(self):
        task=('Trả lời thư mời thầu qua /app/.session. Lấy mã loại và tên tệp nộp bắt buộc của các tài liệu '
              'trong /app/cases/ từ Hộp thư. Lưu /app/output/docs/ và /app/output/report.json\n'
              '~~~json\n{"kept":["<mã>", ...],"missing":["<mã>", ...]}\n~~~')
        d,p,g=setup(task)
        d.packet.catalog={'LIC':'a.pdf','TAX':'b.pdf'}
        d.packet.proof['/app/cases']={1:[{'type':'image_url','image_url':{'url':'data:image/png;base64,abc'}}]}
        d.packet.cache['/app/cases']=([[1,'a.pdf','/app/cases/a.pdf',None]],[],[])
        draft='{"kept":["LIC"],"missing":["TAX"]}'
        d.env._exec.side_effect=['COPIED 1',json.dumps([['a.pdf'],draft])]
        result=await packet.assemble(d,dict(files_json='{"LIC":1}',json_text=draft))
        self.assertIn('bản nháp',result)
        self.assertEqual(d.ledger.draft,draft)
        self.assertTrue(d.ledger.required_mail)
        await g.dispatch(p,'finish',{},5,100)
        self.assertFalse(g.pending or d.env.finished)
        d.env.shell.assert_not_awaited()
        d.packet.locked=True
        g.last_submission='M-7'
        g.web_count=1
        d.ledger.remember('Đã gửi\nTrả lời thư M-7 a@example.test')
        d.env._exec.side_effect=[json.dumps([['a.pdf'],draft])]
        g.read_report=AsyncMock(return_value=draft)
        await g.dispatch(p,'finish',{},5,100)
        self.assertEqual(g.pending[0],'report')
        support=g.isolated('fake')['messages'][1]['content']
        self.assertTrue(any(x['type']=='image_url' for x in support))
        self.assertNotIn(draft,str(support))
        await g.resolve(p,approve(json.loads(draft)))
        self.assertTrue(d.env.finished)
        self.assertIsNone(d.ledger.draft)
        d.env.shell.assert_awaited_once()

    async def test_late_turn_keeps_readback_until_verified(self):
        from braindead.web_session import browser_tool
        d,p,g=setup()
        d.use_general()
        d.env.tools.append(browser_tool())
        d.env.acted=True
        d.probe=Delivery.probe.__get__(d)
        d.env.check_outputs=AsyncMock(return_value='Kiểm tra lại: /app/output/x.json thiếu')
        for index in (15,21,22,23):
            tools,hint=await d.prepare_turn(index,50)
            tools,_=p.offer(tools,hint,index,50)
            names=[t['function']['name'] for t in tools]
            self.assertIn('browser_step',names)
            self.assertIn('write_json',names)
            self.assertNotIn('Dùng Python',hint)

    async def test_lost_file_ack_only_recovers_exact_artifact(self):
        from braindead.delivery import _COMMIT
        import tempfile
        d,p,g=setup()
        w=wire(d)
        d.env._exec.side_effect=['VERIFIED PC-137\nVERIFIED PC-180']
        d.env.shell.side_effect=[TimeoutError(),'SAVED_JSON']
        await w.apply()
        self.assertTrue(w.done)
        d.env._exec.assert_awaited_once()
        self.assertEqual(d.env.shell.await_count,2)
        self.assertIn('recover_file=True',d.env.shell.await_args.args[0])
        with tempfile.TemporaryDirectory() as root:
            root=Path(root).resolve()
            dest=root/'report.json'
            script=_COMMIT.replace('Path("/app/output")','Path('+repr(str(root))+')')
            for old,ok in [(None,True),('{"x":1}',True),('{"x":2}',False)]:
                if old is not None:dest.write_text(old,encoding='utf8')
                with redirect_stdout(io.StringIO()) as log:
                    try:exec(script,dict(recover_file=True,payload='{"x":1}',path=str(dest)))
                    except SystemExit as exc:self.assertEqual(exc.code,0)
                self.assertEqual('SAVED_JSON' in log.getvalue(),ok)
                self.assertEqual(dest.read_text('utf8'),old or '{"x":1}')

class Recovery(unittest.IsolatedAsyncioTestCase):
    def test_tender_after_lost_reply_rechecks_exact_files_no_writes(self):
        import hashlib,tempfile
        with tempfile.TemporaryDirectory() as root:
            root=Path(root).resolve()
            src,dst=root/'ho_so',root/'output'/'ho_so_du_thau'
            src.mkdir()
            dst.mkdir(parents=True)
            (src/'a.pdf').write_bytes(b'first')
            case=dict(mode='tender',copies={'b.pdf':('a.pdf',hashlib.sha256(b'first').hexdigest())},
                      Path=lambda s:root/s.removeprefix('/app/'),hashlib=hashlib,shutil=Mock(),
                      batch=[('M-8','M-8','body',None)],resume_stage='reply',
                      prior_proof=('M-8','a@example.test'),check_effect=Mock(return_value=True),reply=Mock())
            (dst/'b.pdf').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'Copy mismatch'):exec(mailroom._SAVE,case)
            (dst/'b.pdf').write_bytes(b'first')
            with redirect_stdout(io.StringIO()) as log:exec(mailroom._SAVE,case)
            self.assertIn('VERIFIED M-8',log.getvalue())
            case['reply'].assert_not_called()
            case['shutil'].copyfile.assert_not_called()

    def test_order_reply_timeout_reopens_only_outbox(self):
        req={'KH-3':dict(create=False,body='reply',mail='M-3',address='a@example.test')}
        for marked,proof in [(False,True),(True,False),(True,True)]:
            ctx=dict(requests=req,spa=False,attempted={},check_effect=Mock(return_value=proof))
            def send(key,body,addr):
                if marked:ctx['attempted']['reply']=(key,addr)
                raise TimeoutError()
            ctx['reply']=Mock(side_effect=send)
            with redirect_stdout(io.StringIO()) as log:exec(sales._WRITE,ctx)
            self.assertEqual('ALL_CHECKED' in log.getvalue(),marked and proof)
            ctx['reply'].assert_called_once()
            self.assertEqual(ctx['check_effect'].call_count,int(marked))
            ctx['click']=Mock(side_effect=type('TimeoutError',(Exception,),{})())
            ctx['click_once'](None,'test')
            ctx['click'].assert_called_once()

    async def test_stock_reread_before_untouched_tail(self):
        for spa in (False,True):
            for success in (False,True):
                with self.subTest(spa=spa,proof=success):
                    d,_,_=setup()
                    w=stock.Workflow(d)
                    w.spa,w.incoming,w.before=spa,True,{}
                    w.lines={k:dict(po=k) for k in ['DMH-1','DMH-2','DMH-3']}
                    d.ledger.plan(w.lines)
                    d.ledger.dispatch_group(w.lines)
                    d.env._exec.side_effect=[json.dumps(x) for x in (
                        dict(ok=False,verified=['DMH-1'],stopped='DMH-2',info='timeout'),
                        dict(ok=True,value='DMH-2' if success else None),
                        dict(ok=True,value=['DMH-3']))]
                    payload=dict(plan=list(w.lines.values()),before=w.before)
                    if success:
                        self.assertEqual(await w.query(payload,'receive',True),list(w.lines))
                        self.assertEqual(d.ledger.recovered,{'DMH-2'})
                        tail=d.env._exec.await_args_list[2].args[0]
                        self.assertIn('DMH-3',tail)
                        self.assertNotIn('DMH-1',tail)
                        self.assertNotIn('DMH-2',tail)
                    else:
                        with self.assertRaisesRegex(RuntimeError,'timeout'):
                            await w.query(payload,'receive',True)
                        self.assertEqual(d.env._exec.await_count,2)
                        self.assertEqual(d.ledger.checked,{'DMH-1'})
                        self.assertEqual(d.ledger.sent,{'DMH-1','DMH-2'})
                        self.assertTrue(d.ledger.interrupted)
                    probe=d.env._exec.await_args_list[1].args[0]
                    self.assertIn("operation='inspect_receive'",probe)
                    self.assertNotIn('DMH-3',probe)
                    if spa:self.assertIn('browser(read_only=True)',probe)
                    for call in d.env._exec.await_args_list:
                        compile(call.args[0].split('\n',1)[1].rsplit('\n',1)[0],'stock','exec')

    def test_stock_proof_must_match_whole_order(self):
        import re
        ns={'re':re}
        exec(stock._VERIFY,ns)
        verify=ns['verify_saved']
        edit=dict(po='DMH-2',no='PN-33',qty={'SKU-A':3})
        old=dict(status='open',warehouse='WH-1',supplier='AC',tax='11',
                 lines={'SKU-A':dict(received=1,price=99)})
        new={**old,'lines':{'SKU-A':dict(received=4,price=99)}}
        for num,price,expected in [('PN-330',99,None),('PN-33',98,None),('PN-33',99,'DMH-2')]:
            new['lines']['SKU-A']['price']=price
            self.assertEqual(verify(edit,{'DMH-2':old},lambda k:(new,num),None),expected)
        adj=dict(key='SP-1',warehouse='WH-1',record='KK-2',old=5,qty=-2)
        for qty,body,expected in [(3,'SP-1 WH-1 KK-20',None),(2,'SP-1 WH-1 KK-2',None),
                                   (3,'SP-1 WH-1 KK-2','SP-1')]:
            self.assertEqual(verify(adj,{},None,lambda wh,k:(qty,body)),expected)

    async def test_confirm_ambiguous_then_only_unstarted_rows(self):
        d,p,g=setup()
        w=wire(d)
        d.env._exec.side_effect=['STOP PC-137 decision TimeoutError','VERIFIED PC-137','VERIFIED PC-180']
        await w.apply()
        self.assertEqual(d.ledger.checked,{'PC-137'})
        self.assertEqual(d.ledger.sent,{'PC-137'})
        self.assertEqual(d.ledger.recovered,{'PC-137'})
        self.assertEqual(d.ledger.refresh(),['PC-180'])
        self.assertFalse(w.blocked or w.done)
        self.assertIn("resume_stage='decision'",d.env._exec.await_args.args[0])
        d.env.shell.assert_not_awaited()
        await w.apply()
        self.assertIn("batch=[['PC-180'",d.env._exec.await_args.args[0])
        self.assertTrue(w.done)
        d.env.shell.assert_awaited_once()
        self.assertEqual(json.loads(d.ledger.expected),report())

    async def test_unknown_result_blocks_other_effects(self):
        d,p,g=setup()
        w=wire(d)
        d.env._exec.side_effect=['STOP PC-137 decision TimeoutError','STOP PC-137 unknown ValueError']
        await w.apply()
        await w.apply()
        self.assertTrue(w.blocked and d.ledger.interrupted)
        self.assertFalse(d.ledger.checked)
        self.assertEqual(d.env._exec.await_count,2)
        d.env.shell.assert_not_awaited()

    def test_resume_rechecks_decision_then_sends_only_missing_reply(self):
        for saved in [True,False]:
            ctx=dict(mode='match',dept='Phòng K',batch=[('PC-900','M-23','Từ chối','SAI_MST')],
                     resume_stage='decision',prior_proof=('Phòng K','PC-900','SAI_MST'),check_effect=Mock(return_value=saved),
                     reply=Mock(),decide=Mock())
            with redirect_stdout(io.StringIO()) as log:exec(mailroom._SAVE,ctx)
            self.assertEqual('VERIFIED' in log.getvalue(),saved)
            ctx['decide'].assert_not_called()
            self.assertEqual(ctx['reply'].call_count,int(saved))

    def test_reply_confirmed_close_only(self):
        ctx=dict(mode='warranty',batch=[('REQ-6','M-25','Có hiệu lực',True)],resume_stage='reply',
                 prior_proof=('M-25','a@example.test'),check_effect=Mock(return_value=True),
                 reply=Mock(),open_ticket=Mock(),close_ticket=Mock())
        with redirect_stdout(io.StringIO()) as log:exec(mailroom._SAVE,ctx)
        self.assertIn('VERIFIED REQ-6',log.getvalue())
        ctx['reply'].assert_not_called()
        ctx['close_ticket'].assert_called_once_with('REQ-6','M-25')

    async def test_price_stop_only_rereads_current_sku(self):
        d,p,g=setup()
        v=d.price
        v.enabled=True
        v.proposed={k:[120,150,None] for k in ('A','B','C')}
        d.ledger.plan(v.proposed)
        d.env._exec.side_effect=['Đã đối chiếu A 120 150\nSTOP at=B TimeoutError',
            'Đã đối chiếu B 120 150','Đã đối chiếu C 120 150']
        await v.call('apply_notice',dict(confirm=True))
        self.assertEqual(set(v.uncertain),{'B'})
        await g.dispatch(p,'apply_notice',{'confirm':True},6,120)
        query=d.env._exec.await_args.args[0]
        self.assertIn("changes={'B': [120, 150]}",query)
        self.assertIn("read_only=True",query)
        self.assertEqual(d.ledger.refresh(),['C'])
        d.env.shell.assert_not_awaited()
        await v.call('apply_notice',dict(confirm=True))
        self.assertIn("changes={'C': [120, 150]}",d.env._exec.await_args.args[0])
        self.assertEqual(d.ledger.checked,{'A','B','C'})
        d.env.shell.assert_awaited_once()

    def test_lost_order_and_line_ack_does_not_duplicate(self):
        import re
        rows=[]
        page=N(forms=[dict(method='POST',fields=[('customer_id','text')])])
        order=N(text='DH-78 KH-23',rows=[],forms=[dict(method='POST',fields=[(k,'text') for k in ['sku','qty','price']])])
        def save(p,i,values):
            if p==page:rows.append((['DH-78','KH-23'],[('DH-78','visible')]))
            else:order.rows.append(([values['sku'],'Sample',values['price'],values['qty']],[]))
            raise TimeoutError()
        web=N(submit=Mock(side_effect=save),collect=lambda p:rows,read=lambda u:order)
        req={'KH-23':dict(customer='Example',create=True,mail='M-5',body='',lines=[['A',2,80],['B',1,90]])}
        with redirect_stdout(io.StringIO()) as log:
            exec(sales._WRITE,dict(one=lambda v:next(iter(v)),requests=req,w=web,menu=lambda *a:page,spa=False,re=re))
        self.assertIn('ALL_CHECKED',log.getvalue())
        self.assertEqual(web.submit.call_count,3)
