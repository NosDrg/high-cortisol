"""Local forms and anonymous values only. Never connect to a service."""
import io,sys,json,unittest
from unittest.mock import patch,AsyncMock
from types import SimpleNamespace as NS
from contextlib import redirect_stdout
from braindead import approved_prices as prices,web_session
from braindead.delivery import Delivery
from braindead.actions import Container
from braindead.generalist import Planner
from braindead.safety import Gate

TASK="""Trưởng ngành hàng đã chốt giá nhập mới và giá bán mới (đồng).
| Mã hàng | Tên hàng | Giá nhập mới | Giá bán mới |
|---|---|---|---|
| A-7 | Trà | 23.700 | 31.000 |
Áp dụng /app/files/terms.pdf rồi ghi /app/output/answer.json
{"da_doi_gia_ban":[],"giu_gia_ban":[]}"""
POLICY="Không tính lại. Cập nhật đủ cả hai giá cho mọi mặt hàng trong bảng. Không sửa mặt hàng khác."


class Explicit(unittest.IsolatedAsyncioTestCase):
    def test_only_explicit_approved_prices(self):
        self.assertEqual(prices.table(TASK),{'A-7':['Trà',23700,31000]})
        for t in [TASK.replace('chốt','gợi ý'),TASK.replace('23.700','23.70'),TASK.replace('Trà',''),
                  TASK+'\n| A-7 | Trà | 12 | 34 |',TASK.replace('Mã hàng','Mã NCC')]:
            self.assertFalse(prices.table(t))

    def setUp(self):
        self.state=[15000,18500]
        self.received=[]
        self.frozen=False
        home="http://example.local/a"
        m={}
        with patch('pathlib.Path.is_symlink',return_value=False),patch('pathlib.Path.read_text',return_value='session=offline'):
            exec("HOME="+repr(home)+"\n"+web_session._HELPER,m)
        page=m['_Page']
        def read(url=home):
            if url==home:html='<a href="/goods">Hàng hóa</a>'
            elif url.endswith('/goods'):
                html='<table><tr><td><a href="/goods/7">A-7</a></td><td>Trà</td></tr></table>'
            elif url.endswith('/goods/7'):
                a,b=self.state
                html=('<main>A-7 Trà Giá nhập Giá bán<form method="post">'
                      '<input type="hidden" name="id" value="A-7">'
                      f'<input name="GN[A-7]" value="{a}"><input name="GB[A-7]" value="{b}"></form></main>')
            else:raise AssertionError()
            return page(url,html.encode(),'text/html')
        def submit(p,i,fields):
            self.received.append(fields)
            if not self.frozen:self.state=list(map(int,fields.values()))
        def collect(url):return read(url).rows
        self.enterContext(patch.dict(sys.modules,bdweb=NS(read=read,collect=collect,submit=submit)))

    def forms(self,expected=None):
        output=io.StringIO()
        with redirect_stdout(output):
            exec(prices._FORMS,{'plan':prices.table(TASK),'expected':expected})
        return output.getvalue()

    def test_read_then_edit_only_target_and_reopen(self):
        b=json.loads(self.forms())
        self.assertEqual(self.received,[])
        self.assertEqual(b,{'A-7':[15000,18500]})
        self.assertIn('READBACK_OK',self.forms(b))
        self.assertEqual(self.received,[{'GN[A-7]':'23700','GB[A-7]':'31000'}])
        self.assertRaises(ValueError,self.forms,b)
        self.assertEqual(len(self.received),1)

    def test_server_acknowledgement_not_a_readback(self):
        self.frozen=True
        self.assertRaises(ValueError,self.forms,{'A-7':self.state.copy()})

    async def prepared(self):
        d=Delivery(Container(NS(),TASK),24)
        d.env.shell=AsyncMock(return_value=POLICY)
        d.env._exec=AsyncMock(return_value=self.forms())
        d.write_json=AsyncMock(return_value="Đã lưu JSON")
        evidence=await d.price.prepare("bdweb")
        self.assertTrue(evidence)
        p=Planner(d)
        p.start(evidence)
        g=Gate(d)
        g.begin(evidence)
        d.env._exec.reset_mock()
        return d,p,g

    async def test_real_gate_enforces_independent_approval(self):
        d,p,g=await self.prepared()
        await g.dispatch(p,'apply_notice',{'confirm':True},8,150)
        self.assertIn('18500',str(g.isolated('v-test')))
        self.assertIn('31000',str(g.isolated('v-test')))
        d.env._exec.assert_not_awaited()
        d.env._exec.return_value="VERIFIED A-7\nREADBACK_OK\n"
        await g.resolve(p,dict(verdict='match',evidence="Đã kiểm tra đơn giá theo bảng được phê duyệt"))
        self.assertEqual(d.ledger.checked,{'A-7'})
        d.write_json.assert_awaited_once()

    async def test_partial_does_not_issue_second_post(self):
        d,p,g=await self.prepared()
        d.env._exec.return_value='Exit 1'
        await prices.execute(d.price)
        self.assertTrue(d.ledger.interrupted)
        await prices.execute(d.price)
        d.env._exec.assert_awaited_once()
        d.write_json.assert_not_awaited()
