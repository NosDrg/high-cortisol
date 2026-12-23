"""Exercise the generated UI guards on temporary storage and fake transports."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from concurrent.futures import ThreadPoolExecutor

from braindead import web_session as w


HOME="http://sandbox.local:8000/"
SAVE=HOME+"save"


class Transactions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder=self.enterContext(tempfile.TemporaryDirectory())
        self.ns=dict(HOME=HOME)
        # No real session, browser, HTTP or task resources.
        source=w._HELPER[:w._HELPER.index('_path = Path')]+('_secret="fixture-only"\n_cookie="fixture-only"\n'
                +w._HELPER[w._HELPER.index('_auth = '):])
        exec(source,self.ns)
        self.ns['_TX_ROOT']=self.folder
        self.browser=dict(_TX_ROOT=self.folder,_HOME=HOME,_local=self.ns['_local'])
        exec(w._BROWSER[w._BROWSER.index("def _claim_post"):w._BROWSER.index('def text(')],self.browser)

    def attempt(self,url,body,**kwargs):
        return self.browser['_claim_post'](url,body,self.folder,**kwargs)

    async def state(self):
        async def run(command,seconds):
            self.assertIn('python3 -I -B -S',command)
            source=command.split('\n',1)[1].rsplit('\n',1)[0]
            buf=io.StringIO()
            with contextlib.redirect_stdout(buf):
                exec(source.replace('os.scandir("/tmp")','os.scandir('+repr(self.folder)+')'),{})
            return buf.getvalue().strip()
        return await w.write_state(NS(_exec=run))

    def test_empty_body_and_csrf_only(self):
        self.assertTrue(self.attempt(SAVE,None))
        for body in (None,b'',b'_csrf=new',b'{"csrfToken":"changed"}',b'{}'):
            self.assertFalse(self.attempt(SAVE,body))
        self.assertTrue(self.attempt(SAVE,None,method='PATCH'))
        self.assertTrue(self.attempt(HOME+'different',b''))

    def test_field_order_encoding_query_and_csrf_rotation(self):
        self.assertTrue(self.attempt(SAVE+'?b=1&a=2',b'csrf=first&line=A+B&x=4&x=2&blank='))
        self.assertFalse(self.attempt(SAVE+'?a=2&b=1',b'blank=&x=2&x=4&line=A%20B&csrf=second'))
        self.assertTrue(self.attempt(SAVE+'?a=2&b=1',b'blank=&x=2&line=A%20B&csrf=second'))
        self.assertTrue(self.attempt(SAVE,b'{"sku":"A","details":{"cost":3,"qty":2},"csrf_token":"x"}'))
        self.assertFalse(self.attempt(SAVE,b'{"details":{"qty":2,"cost":3},"sku":"A","csrf_token":"y"}'))
        self.assertTrue(all(p.stat().st_size==0 and p.name.startswith('.bd-post-') for p in Path(self.folder).iterdir()))

    def test_operation_record_and_line_scope(self):
        self.assertTrue(self.attempt(SAVE,b'{"ticket_id":"Q1","amount":400,"sku":"A"}'))
        self.assertFalse(self.attempt(SAVE,b'{"ticket_id":"Q1","amount":500,"sku":"A"}'))
        self.assertTrue(self.attempt(SAVE,b'{"ticket_id":"Q2","amount":400,"sku":"A"}'))
        self.assertTrue(self.attempt(SAVE,b'{"ticket_id":"Q1","amount":400,"sku":"B"}'))

    def test_multipart_ignores_random_boundary(self):
        for token,parts,expected in [('ONE',[('id','A'),('csrf','first')],True),
                                     ('TWO',[('csrf','other'),('id','A')],False)]:
            body=''.join(f'--{token}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                         for k,v in parts)+f'--{token}--\r\n'
            self.assertIs(self.attempt(SAVE,body.encode(),content_type='multipart/form-data; boundary='+token),expected)

    def test_atomic_race(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(sum(pool.map(lambda _:self.attempt(SAVE,b'id=1'),range(15))),1)

    def route(self,method,body,url=SAVE,writable=True,reply=None):
        route=MagicMock()
        route.request=NS(url=url,method=method,post_data_buffer=body,headers={})
        route.fetch.return_value=reply or MagicMock(status=201)
        self.browser['_route'](route,writable)
        return route

    async def test_classic_timeout_cannot_replay_from_spa(self):
        self.assertEqual(await self.state(),dict(attempted=0,acknowledged=0,uncertain=0,blocked=0))
        client=MagicMock()
        client.return_value.getresponse.side_effect=TimeoutError()
        self.ns['HTTPConnection']=client
        html=b'<form action="/save" method="post"><input name="id"><input type="hidden" name="csrf" value="dummy"></form>'
        page=self.ns['_Page'](HOME,html,'text/html')
        with self.assertRaises(TimeoutError):self.ns['submit'](page,0,{'id':'47'})
        with self.assertRaisesRegex(ValueError,'Blocked'):self.ns['submit'](page,0,{'id':'47'})
        client.return_value.request.assert_called_once()
        blocked=self.route("POST",b'id=47&csrf=rotated')
        blocked.fetch.assert_not_called()
        blocked.abort.assert_called_once()
        self.assertEqual(await self.state(),dict(attempted=1,acknowledged=0,uncertain=1,blocked=1))

    async def test_spa_guard_get_read_only_and_distinct_methods(self):
        self.route('POST',None,url='http://other.local/').fetch.assert_not_called()
        self.route('POST',b'',writable=False).fetch.assert_not_called()
        for _ in range(2):self.route('GET',None,writable=False).fetch.assert_called_once()
        for method in ['POST','PATCH','PUT','DELETE']:
            self.route(method,b'').fetch.assert_called_once()
            self.route(method,None).fetch.assert_not_called()
        self.route('POST',b'a=3',reply=MagicMock(status=500)).fetch.assert_called_once()
        self.route('POST',b'a=3').fetch.assert_not_called()
        self.assertEqual(await self.state(),dict(attempted=5,acknowledged=4,uncertain=1,blocked=5))

    async def test_spa_timeout_receipt_survives_context(self):
        route=MagicMock()
        route.request=NS(url=SAVE,method='POST',post_data_buffer=b'id=A',headers={})
        route.fetch.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            self.browser['_route'](route,True)
        self.route('POST',b'id=A').fetch.assert_not_called()
        self.assertEqual((await self.state())['uncertain'],1)

    async def test_state_unknown_on_error(self):
        for value in ['malformed', '{}', json.dumps(dict(attempted=1,acknowledged=1,uncertain=1,blocked=0))]:
            self.assertIsNone(await w.write_state(NS(_exec=AsyncMock(return_value=value))))
        self.assertIsNone(await w.write_state(NS(_exec=AsyncMock(side_effect=TimeoutError()))))
