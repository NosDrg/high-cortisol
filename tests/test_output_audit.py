"""Output contracts checked both before writing and on bytes read from disk."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from braindead.actions import Container, _CHECK
from braindead.report_shape import json_shape, matches_report, strict_json


def example(body):
    return "\n```json\n" + body + "\n```\n"


class LocalFiles:
    def __init__(self, folder):
        self.folder = folder.resolve()

    async def exec(self, command, timeout_sec):
        # Only project-generated probes with fixed, local fixture input.
        self.assert_probe(command)
        code = command.split("\n",1)[1].rsplit("\n",1)[0]
        code = code.replace('p = Path(name)', 'p = tmp / Path(name).name')
        code = code.replace('p.parts[:3] == ("/", "app", "output") and len(p.parts) > 3',
                            'p.parent == tmp')
        output = io.StringIO()
        with redirect_stdout(output):
            exec(code, {'tmp':self.folder})
        return SimpleNamespace(stdout=output.getvalue(),stderr="",return_code=0)

    @staticmethod
    def assert_probe(command):
        assert command.startswith("python3 -I -B -S - <<")
        assert command.rsplit("\n",1)[0].endswith(_CHECK)


class OutputAudit(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.local = LocalFiles(Path(tmp.name))

    async def check_both(self, task, value, good):
        task = "Ghi /app/output/result.json\n" + task
        shape = json_shape(task)
        self.assertEqual(matches_report(value,shape), good)
        path = self.local.folder / "result.json"
        path.write_text(json.dumps(value),encoding="utf-8")
        result = await Container(self.local, task).check_outputs()
        if good:
            self.assertEqual(result, "OUTPUT_OK")
        else:
            self.assertTrue(result.startswith("Kiểm tra lại:"), result)

    async def test_input_and_output_order(self):
        source = "**Dữ liệu đầu vào**" + example('{"data":[]}')
        out = "**Kết quả yêu cầu**" + example('{"total":0}')
        for task in (source+out, out+source):
            self.assertEqual(json_shape(task), {"total":int})
            await self.check_both(task, {"total":3}, True)
            await self.check_both(task, {"data":[1]}, False)
        self.assertEqual(json_shape(source), {})

    async def test_money_integer_and_numeric_types(self):
        for sample in ("<số nguyên đồng>", "0", "<int>", "..."):
            task = example('{"tong_tien":'+sample+'}')
            for bad in (True,"abc", None, [20], {}):
                await self.check_both(task, {"tong_tien":bad}, False)
            await self.check_both(task, {"tong_tien":0}, True)
        await self.check_both(example('{"n":<integer>}'),{"n":1.1},False)
        await self.check_both(example('{"n":<number>}'),{"n":1.1},True)

    async def test_collections_and_required_rows(self):
        template = example('{"eligible":[],"excluded":{}}')
        empty = {"eligible":[],"excluded":{}}
        await self.check_both(template, empty, False)
        await self.check_both(template, {**empty, "memo":"done"}, False)
        await self.check_both(template, {**empty, "eligible":[{},None]}, False)
        await self.check_both(template, {**empty, "excluded":{"id":"late"}}, True)
        await self.check_both(template+"Danh sách rỗng ghi [].", empty, True)
        await self.check_both(example('{"items":[],"total":0}')+"Phải có ít nhất một dòng.",
                              {"items":[],"total":0}, False)
        await self.check_both("Cho phép [] nếu không có dữ liệu." + example("[]"), [], True)
        await self.check_both(example("[]"), {}, False)

    async def test_malformed_numeric_values_and_duplicate_keys(self):
        task = "Ghi /app/output/result.json" + example('{"total":0}')
        for bad in ('{"total":1,"total":0}', '{"total":1e900}', '{"total":NaN}'):
            self.assertRaises(ValueError,strict_json,bad)
            (self.local.folder / "result.json").write_text(bad,encoding='utf8')
            message = await Container(self.local, task).check_outputs()
            self.assertIn('Kiểm tra lại:',message)

    async def test_csv_header_and_blank_lines(self):
        task = 'Ghi /app/output/report.csv'
        for data, extra, ok in [
            ("name,amount\n", "", False),
            ("name,amount\n , \n", "", False),
            ("name,amount\nAnon,0\n", "", True),
            ("name,amount\nAnon\n", "", False),
            ("Anon,0\n", "Không cần dòng tiêu đề.", True),
            ("name,amount\n", "Nếu thiếu hồ sơ chỉ ghi dòng tiêu đề.", True),
        ]:
            (self.local.folder / "report.csv").write_text(data,encoding='utf8')
            status = await Container(self.local, task+" "+extra).check_outputs()
            self.assertEqual(status=="OUTPUT_OK", ok, status)


    async def test_gui_cannot_finish_without_proof(self):
        env = Container(self.local, "DISPLAY=:99 Điền và lưu biểu mẫu.")
        env.acted = True
        await env.call("finish", {"summary":"Đã nhập"})
        self.assertFalse(env.finished)
        env.ui_verified = True
        await env.call("finish", {"summary":"Đã lưu và kiểm tra"})
        self.assertTrue(env.finished)

    async def test_without_example_only_flag_clear_anomalies(self):
        await self.check_both("Báo cáo tổng tiền.", {"tong_tien":"abc"}, False)
        await self.check_both("Báo cáo tổng tiền.", {"tong_tien":"500.000 đ"}, True)
        await self.check_both("Ghi bằng chữ.", {"tong_tien":"Một trăm"}, True)
        await self.check_both("Mỗi hồ sơ một mục.", {"items":[]}, False)
        await self.check_both("Không có hồ sơ thì ghi [].", {"items":[]}, True)
