"""Offline tests. The generated task program sees only simulated HTTP and files."""
import contextlib
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from braindead import web_session as web


HOME = "http://example.local:8080/erp"
TASK = "Dùng " + HOME + ", cookie ở " + chr(96) + "/app/.session" + chr(96) + "."
SECRET = "test-only-dummy"
CODE = "HOME = " + repr(HOME) + "\n" + web._HELPER


def response(html="", status=200, location=None, mime="text/html"):
    headers = {"Content-Type": mime, "Location": location}
    return SimpleNamespace(status=status, read=lambda n: html.encode()[:n], getheader=headers.get)


class WebTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # The helper and installer import these inside the simulated task.
        self.http = self.enterContext(patch("http.client.HTTPConnection"))
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.enterContext(patch.object(Path, "is_symlink", return_value=False))
        self.cookie = self.enterContext(patch.object(Path, "read_text", return_value="session="+SECRET+"\n"))
        self.conn = self.http.return_value
        ns = {}
        exec(CODE, ns)
        self.w = SimpleNamespace(**ns)
        self.api = SimpleNamespace(sync_playwright=MagicMock(), TimeoutError=TimeoutError)
        self.enterContext(patch.dict("sys.modules", {
            "bdweb": self.w, "playwright.sync_api": self.api, "playwright": SimpleNamespace(sync_api=self.api)
        }))
        pw = self.api.sync_playwright.return_value.__enter__.return_value
        self.engine = pw.chromium.launch.return_value
        self.ctx = self.engine.new_context.return_value
        self.page = self.ctx.new_page.return_value
        self.page.locator.return_value.inner_text.return_value = "Đơn hàng\nBáo cáo\nTìm kiếm"
        scope = {}
        exec(web._BROWSER, scope)
        self.ui = scope
        self.browser = scope["browser"]
        self.text = scope["text"]

    def serve(self, *responses):
        self.conn.getresponse.side_effect = responses

    async def install(self, task=TASK):
        async def simulated(command, seconds):
            start, body = command.split("\n", 1)
            script, tag = body.rsplit("\n", 1)
            dynamic = start == "python3 - <<'" + tag + "'"
            if not dynamic:
                self.assertEqual(start, "python3 -I -B -S - <<'" + tag + "'")
            module = "bdbrowser" if dynamic else "bdweb"
            out = io.StringIO()
            with patch("sys.path", []), contextlib.redirect_stdout(out), patch("tempfile.NamedTemporaryFile") as temp, \
                 patch("os.replace") as replace, contextlib.suppress(SystemExit):
                exec(compile(script, "installer", "exec"), {})
                writer = temp.return_value.__enter__.return_value
                source = writer.write.call_args_list[0].args[0]
                compile(source, module, "exec")
                self.assertNotIn(SECRET, source)
                replace.assert_any_call(writer.name, "/tmp/" + module + ".py")
            return out.getvalue().strip()

        return await web.prepare_web(SimpleNamespace(task=task, _exec=simulated))

    async def test_gate(self):
        for task in [HOME, HOME + " /app/.session.txt", "No URL /app/.session", TASK + " http://other.local:8080/", TASK + " .gui_token",
                     TASK.replace("example.local", "outside.org"), TASK.replace("example", "user@example"),
                     TASK.replace("8080", "70000"), TASK.replace("/erp", "/erp?session=secret")]:
            runner = AsyncMock()
            self.assertEqual(await web.prepare_web(SimpleNamespace(task=task, _exec=runner)), "")
            runner.assert_not_awaited()
        self.assertIn("bdweb", await self.install(TASK.replace("/erp", "/orders/save")))
        self.http.assert_not_called()

    async def test_landing_get_only_and_no_hidden_output(self):
        self.serve(response('<h2>Đơn hàng</h2><form method="POST"><input type="hidden" value="hidden-x"></form>'
                            '<script>hidden-y</script><p hidden>hidden-z</p><a href="/items">Xem</a>'))
        hint = await self.install()
        self.assertIn("bdweb", hint)
        self.assertIn("Đơn hàng", hint)
        self.assertNotIn("hidden-", hint)
        self.assertNotIn(SECRET, hint)
        self.http.assert_called_once_with("example.local", 8080, timeout=5)
        self.conn.request.assert_called_once_with("GET", "/erp", None, {"Cookie":"session="+SECRET})

    async def test_fail_closed_preview(self):
        self.serve(response("cookie session=" + SECRET), response("Bearer fake-token"), response(SECRET),
                   response(status=302, location="https://other.local/"))
        for _ in range(4):
            hint = await self.install()
            self.assertIn("bdweb", hint)
            self.assertNotIn(SECRET, hint)
            self.assertNotIn("fake-token", hint)
        self.https.assert_not_called()
        self.cookie.return_value = "not-cookie"
        self.assertEqual(await self.install(), "")
        for runner in [AsyncMock(side_effect=TimeoutError(SECRET)), AsyncMock(return_value="Exit 1\n"+SECRET)]:
            self.assertEqual(await web.prepare_web(SimpleNamespace(task=TASK, _exec=runner)), "")

    def routed(self, url=HOME, method="GET", *responses):
        route = MagicMock()
        route.request.url = url
        route.request.method = method
        route.fetch.side_effect = responses or [MagicMock(status=200)]
        self.ctx.route.call_args.args[1](route)
        return route

    async def test_dynamic_preview_is_read_only_and_bounded(self):
        self.serve(response("<p>Đang tải ứng dụng...</p>"))
        self.page.locator.return_value.inner_text.return_value = "Quản trị" + "x"*500 + "tail"
        calls = []
        self.page.goto.side_effect = lambda *a, **kw: calls.append(self.routed(HOME, "POST"))
        self.page.locator.return_value.inner_text.side_effect = (
            lambda **kw: (calls.append(self.routed(HOME, "PUT")), "Quản trị" + "x"*500 + "tail")[1])
        hint = await self.install()
        self.assertIn("from bdbrowser import browser", hint)
        self.assertIn("Quản trị", hint)
        self.assertNotIn("tail", hint)
        self.assertNotIn(SECRET, hint)
        self.assertNotIn("Đang tải", hint)
        self.engine.new_context.assert_called_once_with(service_workers="block", locale="vi-VN")
        self.page.goto.assert_called_once_with(HOME, wait_until="domcontentloaded", timeout=7500)
        self.ctx.route_web_socket.assert_called_once()
        websocket = MagicMock()
        self.ctx.route_web_socket.call_args.args[1](websocket)
        websocket.close.assert_called_once()
        cookies = self.ctx.add_cookies.call_args.args[0]
        self.assertEqual(len(cookies), 1)
        self.assertTrue(cookies[0]["httpOnly"])
        self.assertEqual(cookies[0]["url"], "http://example.local:8080/")
        self.assertEqual(cookies[0]["value"], SECRET)
        self.assertEqual(len(calls), 2)
        for call in calls:
            call.fetch.assert_not_called()
            call.abort.assert_called_once()
        self.engine.close.assert_called_once()

    async def test_dynamic_script_fallback_and_no_secrets(self):
        self.serve(response('<div id="root"></div><script src="/app.js"></script>'),
                   response("Loading app..."), response("Đang tải ứng dụng..."))
        self.page.locator.return_value.inner_text.return_value = "session=" + SECRET
        result = await self.install()
        self.assertIn("bdbrowser", result)
        self.assertNotIn(SECRET, result)
        self.page.goto.side_effect = RuntimeError(SECRET)
        for _ in range(2):
            hint = await self.install()
            self.assertIn("bdweb", hint)
            self.assertNotIn("bdbrowser", hint)
            self.assertIn("BDFAIL launch RuntimeError", hint)
            self.assertNotIn(SECRET, hint)
        self.assertEqual(self.page.goto.call_count, 3)
        self.assertEqual(self.engine.close.call_count, 3)

    async def test_dynamic_no_playwright(self):
        self.serve(response("Đang tải ứng dụng..."))
        with patch.dict("sys.modules", {"playwright.sync_api":None}):
            result = await self.install()
        self.assertIn("bdweb", result)
        self.assertNotIn("bdbrowser", result)
        self.api.sync_playwright.assert_not_called()

    def test_browser_origin_and_redirects(self):
        with self.browser() as page:
            self.assertIs(page, self.page)
            self.assertIn("Báo cáo", self.text(page))
            for url in ("file:///tmp/file", "http://example.local:8081/",
                        "http://example.local:8080@other.local/", "https://example.local:8080/",
                        "http://outside.local:8080/", "http://example.local:8080/?token=oops"):
                other = self.routed(url)
                other.fetch.assert_not_called()
                other.abort.assert_called_once()
            hop = MagicMock(status=302, headers={"location":"/welcome"})
            final = MagicMock(status=200)
            route = self.routed(HOME, "GET", hop, final)
            self.assertEqual([c.kwargs["url"] for c in route.fetch.call_args_list],
                             [HOME, "http://example.local:8080/welcome"])
            for call in route.fetch.call_args_list:
                self.assertEqual(call.kwargs["max_redirects"], 0)
                self.assertEqual(call.kwargs["max_retries"], 0)
            route.fulfill.assert_called_once_with(response=final)
            offsite = self.routed(HOME, "GET", MagicMock(status=302, headers={"location":"//untrusted.local/x"}))
            offsite.fetch.assert_called_once()
            offsite.abort.assert_called_once()
            offsite.fulfill.assert_not_called()
        self.engine.close.assert_called_once()

    def test_browser_user_write_only_no_replay(self):
        with self.browser():
            write = self.routed(HOME, "POST")
            write.fetch.assert_called_once()
            write.fulfill.assert_called_once()
            for failure in (RuntimeError(SECRET), MagicMock(status=307, headers={"location":"/again"})):
                route = self.routed(HOME, "POST", failure)
                route.fetch.assert_called_once()
                route.abort.assert_called_once()
        closed = self.routed(HOME, "POST")
        closed.fetch.assert_not_called()

    def tables(self, names, rows):
        panel = self.page.locator.return_value
        panel.count.return_value = 1
        panel.get_by_role.return_value.count.return_value = 1
        panel.locator.return_value.all_inner_texts.side_effect = names
        panel.locator.return_value.evaluate_all.side_effect = rows
        self.page.get_by_label.return_value.count.return_value = 1
        self.page.get_by_role.return_value.count.return_value = 0
        return panel

    async def test_read_only_supplier_snapshot(self):
        self.serve(response("<p>Đang tải ứng dụng</p>"))
        names = [["MÃ", "TÊN NHÀ CUNG CẤP"], ["Mã hàng", "Nhà cung cấp"], ["Mã", "Hiệu lực"]]
        rows = [[["N-7", "Công ty thử"]], [["ABC", "Công ty thử (N-7)"]], [["P", "01-01-2026 → 10-01-2026"]]]
        panel = self.tables(names, rows)
        panel.inner_text.side_effect = ["Hàng hóa\nKhuyến mãi", *(["Đang hiện 1 / 1"] * 3)]
        hint = await self.install(TASK + "\nNhà cung cấp Công ty thử vừa gửi thông báo.\n"
                                  "Hãy cập nhật giá nhập và giá bán theo Quy chế định giá bán.")
        self.assertIn("snapshot(", hint)
        self.assertIn("prices(", hint)
        self.assertIn("1 hàng, khuyến mãi 1", hint)
        self.assertEqual([c.kwargs["name"] for c in panel.get_by_role.call_args_list],
                         ["Nhà cung cấp", "Hàng hóa", "Khuyến mãi"])
        self.assertEqual([c.args[0] for c in self.page.get_by_label.return_value.fill.call_args_list],
                         ["ty thử", "N-7"])
        self.page.get_by_role.return_value.click.assert_not_called()

    def test_table_load_more_and_missing_rows(self):
        panel = self.tables([["Mã"], ["Mã"]], [[["A"],["B"]], [["A"]]])
        panel.inner_text.side_effect = ["Đang hiện 2 / 2", "Đang hiện 1 / 2"]
        more = self.page.get_by_role.return_value
        more.count.side_effect = [1, 1, 0, 0]
        self.assertEqual(self.ui["table"](self.page,"Danh sách"), [{"mã":"A"}, {"mã":"B"}])
        more.click.assert_called_once()
        self.page.wait_for_function.assert_called_once()
        with self.assertRaisesRegex(ValueError, "Chưa đủ"):
            self.ui["table"](self.page,"Danh sách")

    def test_ambiguous_supplier_no_product_navigation(self):
        with patch.dict(self.ui, table=MagicMock(return_value=[
                {"mã":"A", "tên nhà cung cấp":"Nhà thử"}, {"mã":"B", "tên nhà cung cấp":"Nhà thử"}])):
            with self.assertRaisesRegex(ValueError, "duy nhất"):
                self.ui["catalog"](self.page, "Nhà thử")
            self.ui["table"].assert_called_once()

    def test_snapshot_dates_preserve_unknown_and_status(self):
        data = {"items":[{"mã hàng":"ABC"}], "promos":[
            {"hiệu lực":"01-01-2026 → 05-01-2026", "trạng thái":"Dừng"},
            {"hiệu lực":"06-01-2026 → 08-01-2026"}, {"hiệu lực":"Chưa rõ"}]}
        self.cookie.return_value = self.ui["json"].dumps(data)
        items, promos = self.ui["snapshot"]("05/01/2026")
        self.assertEqual(items, data["items"])
        self.assertEqual(promos, [data["promos"][0], data["promos"][2]])

    def test_prices_verify_and_skip_correct_or_stale(self):
        self.page.locator.return_value.inner_text.return_value = "Chi tiết M-3"
        cost, sale = MagicMock(), MagicMock()
        for field in (cost,sale):
            field.count.return_value = 1
        cost.input_value.side_effect = ["20.000 ₫", "25000"]
        sale.input_value.side_effect = ["30 000", "30000"]
        self.page.get_by_label.side_effect = [cost, sale]
        args = dict(edit="Sửa", save="Lưu")
        changes = {"M-3":(20000,30000,25000,30000)}
        current = MagicMock(side_effect=[(20000,30000), (25000,30000), (25000,30000), (19000,30000)])
        with patch.dict(self.ui, _current=current, _open=MagicMock(), _button=MagicMock()), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.ui["prices"](self.page, changes, **args), {"M-3":(25000,30000)})
            self.ui["prices"](self.page, changes, **args)
            with self.assertRaisesRegex(ValueError, "Giá cũ"):
                self.ui["prices"](self.page, changes, **args)
            self.ui["_button"].assert_called_once_with(self.page, "Lưu")
            self.ui["_open"].assert_called_once_with(self.page, "M-3", "Sửa")
        self.page.reload.assert_called_once()
        cost.fill.assert_called_once_with("25000")
        sale.fill.assert_not_called()

    def test_readback_failure_stops_batch_without_second_submission(self):
        self.page.locator.return_value.inner_text.return_value = "Mặt hàng M-3"
        fields = [MagicMock(),MagicMock()]
        fields[0].input_value.side_effect = ["20","25"]
        fields[1].input_value.side_effect = ["30","35"]
        with patch.dict(self.ui, _current=MagicMock(return_value=(20,30)),
                        _field=MagicMock(side_effect=fields), _open=MagicMock(), _save_price=MagicMock()):
            with self.assertRaisesRegex(ValueError, "sau lưu"):
                self.ui["prices"](self.page, {"M-3":[20,30,25,35],"M-5":[20,30,25,35]},
                                  edit="Đổi giá", save=None)
            self.ui["_save_price"].assert_called_once()
            self.ui["_open"].assert_called_once()
            self.page.reload.assert_called_once()

    def test_prices_wrong_item_never_fills(self):
        self.page.locator.return_value.inner_text.return_value = "Chi tiết M-30"
        with patch.dict(self.ui, _current=MagicMock(return_value=(20,30)), _open=MagicMock(), _button=MagicMock()):
            with self.assertRaisesRegex(ValueError, "mã"):
                self.ui["prices"](self.page, {"M-3":[20,30,25,30]}, edit="Sửa", save="Lưu")
            self.ui["_button"].assert_not_called()
        self.page.get_by_label.assert_not_called()

    def test_update_prices_rejects_out_of_supplier_before_any_edit(self):
        items = [{"mã hàng":"M-1","giá nhập":"2.000 ₫","giá bán":"3.000 ₫"}]
        with patch.dict(self.ui, snapshot=MagicMock(return_value=(items, [])), prices=MagicMock()):
            with self.assertRaises(ValueError):
                self.ui["update_prices"](self.page, {"M-1":[2200,3200],"other":[200,300]})
            self.ui["prices"].assert_not_called()
            self.ui["update_prices"](self.page, {"M-1":[2200,3000]})
            self.ui["prices"].assert_called_once_with(self.page, {"M-1":(2000,3000,2200,3000)},
                                                    edit="Đổi giá",save=None,labels=("Giá nhập","Giá bán"))

    def test_price_form_requires_unique_visible_controls(self):
        self.page.get_by_label.return_value.count.return_value = 0
        inputs = self.page.locator.return_value
        inputs.evaluate_all.return_value = [[None,"Giá bán mới (đ)"], ["Giá nhập mới"]]
        self.ui["_field"](self.page, "Giá nhập")
        inputs.nth.assert_called_once_with(1)
        inputs.evaluate_all.return_value = [["Giá bán"], ["Giá bán mới"]]
        with self.assertRaisesRegex(ValueError, "nhãn"):
            self.ui["_field"](self.page, "Giá bán")
        inputs.count.return_value = 1
        save = inputs.get_by_role.return_value
        save.count.return_value = 2
        with self.assertRaisesRegex(ValueError, "nút"):
            self.ui["_save_price"](self.page)
        save.click.assert_not_called()

    def test_missing_snapshot_rebuilds_from_ui_before_filtering_day(self):
        self.cookie.side_effect = FileNotFoundError
        result = ([{"mã hàng":"A"}], [{"hiệu lực":"05-05-2026 → 10-05-2026"}])
        with patch.dict(self.ui, _supplier="Công ty thật", _check_promos=True, capture=MagicMock(return_value=result)):
            self.assertEqual(self.ui["snapshot"]("07/05/2026"), result)
            self.ui["capture"].assert_called_once_with(self.page, "Công ty thật", True)

    def test_named_blank_price_fields_keep_unchanged_sale_and_verify(self):
        fields = {"cost":MagicMock(), "price":MagicMock()}
        for name, label in [("cost","Giá nhập"),("price","Giá bán")]:
            fields[name].count.return_value = 1
            fields[name].evaluate.return_value = label + " mới\nĐồng, số nguyên; để trống giữ giá đang có"
        fields["cost"].input_value.side_effect = ["", "40000"]
        fields["price"].input_value.side_effect = ["", ""]
        main = MagicMock()
        main.inner_text.return_value = "Mặt hàng K-7"
        self.page.locator.side_effect = lambda locator: next((f for k,f in fields.items()
             if f'name="{k}"' in locator), main)
        self.page.get_by_role.return_value.count.return_value = 1
        current = MagicMock(side_effect=[(35000,50000), (40000,50000)])
        with patch.dict(self.ui, _current=current, _open=MagicMock()), contextlib.redirect_stdout(io.StringIO()):
            self.ui["prices"](self.page, {"K-7":(35000,50000,40000,50000)}, edit="Đổi giá", save=None)
        fields["cost"].fill.assert_called_once_with("40000")
        fields["price"].fill.assert_not_called()
        self.page.get_by_role.assert_called_once_with("button", name="Lưu giá", exact=True)
        self.page.reload.assert_called_once()

    def test_visible_links_and_download(self):
        self.serve(response('''<a href="/download?q=1&amp;k=2">Tải tệp</a>
                 <a href="//wrong.local:8080/x">x</a><a href="https://example.local:8080/x">x</a>
                 <a href="http://example.local:80/">x</a><a href="javascript:alert(1)">x</a>
                 <a hidden href="/x">x</a><aside style="display:none"><a href="/x">x</a></aside>
                 <a href="/x?token=oops">x</a><form action="//wrong.local:8080/"></form>'''),
                   response("pdf", mime="application/pdf"))
        p = self.w.read()
        self.assertEqual(p.forms, [])
        self.assertEqual(p.links, [("Tải tệp", "http://example.local:8080/download?q=1&k=2")])
        self.assertEqual(self.w.download(p.links[0][1]), b"pdf")
        for url in ("http://other.local/", "http://example.local:8080/unknown", "/x"):
            with self.assertRaises(ValueError):
                self.w.read(url)
        self.assertEqual(self.conn.request.call_count, 2)

    def test_redirects(self):
        self.serve(response(status=302, location="/portal/"), response('<a href="list">Xem</a>'),
                   response(status=301, location="//other.local:8080/"))
        p = self.w.read()
        self.assertEqual(p.links[0][1], "http://example.local:8080/portal/list")
        with self.assertRaisesRegex(ValueError, "Blocked"):
            self.w.read(p.links[0][1])
        self.assertEqual([c.args[1] for c in self.conn.request.call_args_list], ["/erp", "/portal/", "/portal/list"])

    def test_collect_rows_and_avoid_cycle(self):
        self.serve(response('<table><tr><th>Mã</th></tr><tr><td>01</td><td><a href="/a">A</a></td></tr></table>'
                            '<a href="?page=2">2</a>'),
                   response('<tr><td>02</td></tr><a href="?page=3">Tiếp theo »</a>'),
                   response('<tr><td>03</td></tr><a rel="next" href="?page=2">2</a>'))
        rows = self.w.collect(self.w.read())
        self.assertEqual([r[0] for r in rows], [["01","A"], ["02"], ["03"]])
        self.assertEqual(rows[0][1], [("A", "http://example.local:8080/a")])
        self.assertEqual(self.conn.request.call_count, 3)

    def test_ignore_unrelated_arrow_and_hidden_links(self):
        self.serve(response('<a href="/item">→</a><a class="d-none" href="/hidden">Ẩn</a>'
                            '<a href="/blank"></a><a href="/x?access_token=foo">X</a>'))
        p = self.w.read()
        self.assertEqual(p.links, [("→", "http://example.local:8080/item")])
        self.assertEqual(self.w.collect(p), [])
        self.conn.request.assert_called_once()

    def test_offsite_base_and_form_rejected(self):
        self.serve(response('<base href="https://outside.example/">'
                            '<form action="save" method="post"></form><a href="list">Xem</a>'))
        p = self.w.read()
        self.assertEqual((p.forms, p.links), ([], []))
        self.conn.request.assert_called_once()

    def test_collect_limit_and_forms(self):
        self.serve(response('<a rel="next" href="?page=2">2</a>'),
                   response('<form action="/save" method="post"><input type="hidden" name="csrf" value="fake">'
                            '<input name="amount"></form>'), response(status=303, location="/done"), response("Đã lưu"))
        with self.assertRaisesRegex(ValueError, "limit"):
            self.w.collect(limit=1)
        p = self.w.read()
        self.assertNotIn("fake", str(p.forms))
        with self.assertRaises(ValueError):
            self.w.submit(p, 0, {"invalid":1})
        result = self.w.submit(p, 0, {"amount":52})
        self.assertEqual(result.text, "Đã lưu")
        calls = self.conn.request.call_args_list
        self.assertEqual([c.args[0] for c in calls], ["GET", "GET", "POST", "GET"])
        self.assertEqual(calls[2].args[2], b"csrf=fake&amount=52")

    def test_no_automatic_post_replay(self):
        self.serve(response('<form method="post"></form>'), response(status=307, location="/retry"))
        with self.assertRaisesRegex(ValueError, "Blocked"):
            self.w.submit(self.w.read(), 0, {})
        self.assertEqual(self.conn.request.call_count, 2)

    async def test_spa_cold_start_launch_timeout_retries_once(self):
        calls = []
        async def fake_exec(cmd, seconds=9):
            calls.append(seconds)
            if len(calls) == 1:
                return 'BDSPA "Đang tải ứng dụng..."'
            if len(calls) == 2:
                return "BDFAIL launch TimeoutError"
            return 'BDBROWSER "Đơn đặt hàng và Nhập kho"'
        box = SimpleNamespace(task=TASK, _exec=fake_exec)
        hint = await web.prepare_web(box)
        self.assertIn("from bdbrowser import browser", hint)
        self.assertEqual(box.spa_probe, "ready")
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1], 30)
        self.assertIn("timeout=14000", web._BROWSER)


if __name__ == "__main__":
    unittest.main()

