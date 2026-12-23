"""Synthetic office tasks. Scripted model, real tool loop and local readback."""
import ast
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from braindead.actions import _CHECK
from braindead.delivery import _COMMIT
from braindead.engine import Engine
from braindead.generalist import _COMPARE


class LocalReport:
    """Run only known I/O templates on a temporary folder. Never run a shell."""

    def __init__(self, root, filename):
        self.output = (root / "output").resolve()
        self.file = self.output / filename
        self.expected = "/app/output/" + filename
        self.readbacks = []
        self.writes = []

    async def exec(self, command, timeout_sec):
        # Extract literal data. Do not execute commands or generated code.
        src = command.split("\n", 1)[1].rsplit("\n", 1)[0]
        for template, fields in ((_COMMIT, ("path", "payload")),
                                 (_COMPARE, ("path", "checks")),
                                 (_CHECK, ("targets", "report_keys"))):
            if src.endswith(template):
                break
        else:
            raise AssertionError("Unexpected program requested")
        header = src[:-len(template)].strip().splitlines()
        assert len(header) == len(fields)
        args = {"test_root":self.output}
        for name, line in zip(fields, header):
            key, literal = line.split("=", 1)
            assert key == name
            args[name] = ast.literal_eval(literal)
        if template == _CHECK:
            assert args["targets"] == [self.expected]
            args["targets"] = [str(self.file)]
            code = _CHECK.replace('p.parts[:3] == ("/", "app", "output") and len(p.parts) > 3',
                                  "p.parent == test_root")
        else:
            assert args["path"] == self.expected
            args["path"] = str(self.file)
            if template == _COMPARE:
                self.readbacks.append(json.loads(self.file.read_bytes()))
                code = _COMPARE
            else:
                self.writes.append(json.loads(args["payload"]))
                code = _COMMIT.replace('Path("/app/output")', 'test_root')
        output = io.StringIO()
        with redirect_stdout(output):
            exec(code, args)
        return NS(stdout=output.getvalue(), stderr="", return_code=0)


class UnseenTests(unittest.IsolatedAsyncioTestCase):
    async def run_task(self, filename, instruction, spec, format_report, checks, expected, retry=False):
        """Use the engine's actual calculation to construct the output document."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = LocalReport(root, filename)
        plan = dict(mode="general", steps=["Tính theo quy chế", "Lưu và kiểm tra"],
                    facts="Đối chiếu từng mã nguồn trước khi ghi")
        actions = ["work_plan", "apply_rules", "write_json", "verify_work"]
        if retry:
            actions += ["work_plan", "write_json", "verify_work"]
        actions += ["finish"]
        called = []
        calculated = {}

        async def respond(**params):
            i = len(called)
            tool = actions[i]
            offered = {t["function"]["name"] for t in params["tools"]}
            self.assertIn(tool, offered)
            self.assertFalse(offered & {"review_mail", "apply_stock", "settle_requests"})
            if i == 0:
                self.assertEqual(offered, {"work_plan"})
            else:
                self.assertNotIn(plan["facts"],str(params["messages"][:2]))
                self.assertIn(plan["facts"],str(params["messages"][-1]["content"]))
            last=next((m["content"] for m in reversed(params["messages"]) if m["role"]=="tool"),"")
            if tool == "work_plan":
                if i:
                    self.assertIn("[0]", last)
                    plan["steps"] = ["Sửa giá trị báo cáo", "Đọc lại từ đĩa"]
                args = plan
            elif tool == "apply_rules":
                args = dict(spec_json=json.dumps(spec, ensure_ascii=False))
            elif tool == "write_json":
                if not calculated:
                    calculated.update(json.loads(last))
                report = format_report(calculated)
                if retry and not env.writes:
                    report["tong_ho_tro"] += 1
                args = dict(json_text=json.dumps(report, ensure_ascii=False))
            elif tool == "verify_work":
                args = dict(checks_json=json.dumps(checks))
            else:
                self.assertIn("khớp", last)
                args = dict(summary="Đã đọc lại báo cáo")
            called.append(tool)
            call = NS(id=f"tool-{i}", function=NS(name=tool, arguments=json.dumps(args)))
            return NS(id=f"script-{i}", choices=[NS(finish_reason="tool_calls",
                      message=NS(content=None, tool_calls=[call]))],
                      usage=NS(prompt_tokens=10, completion_tokens=5))

        client = NS(chat=NS(completions=NS(create=respond)))
        agent = Engine(client=client, models=["vnptai-hackathon-2026/v-pro"], environment=env,
                       instruction=instruction, context=NS(), logs=root, general_only=True)
        with patch("braindead.engine.request_slot", new_callable=AsyncMock):
            await agent.run()
        self.assertEqual(called, actions)
        self.assertEqual(json.loads(env.file.read_bytes()), expected)
        self.assertEqual(env.writes, env.readbacks)
        self.assertEqual(env.readbacks[-1], expected)
        self.assertEqual(len(env.writes), 2 if retry else 1)
        trajectory = json.loads((root / "trajectory.json").read_bytes())
        self.assertEqual(trajectory["schema_version"], "ATIF-v1.8")
        self.assertEqual(trajectory["extra"]["status"], "finished")
        audit = trajectory["extra"]["planning"]
        self.assertEqual(audit["route"], "general")
        self.assertFalse(audit["specialist_available"])
        self.assertEqual(audit["plans"], len(env.writes))
        self.assertEqual(audit["calculations"], 1)
        self.assertEqual(audit["checked_fields"], len(checks) * len(env.writes))
        self.assertEqual(audit["failed_checks"], int(retry))
        steps = [s for s in trajectory["steps"] if s["source"] == "agent"]
        self.assertEqual([s["tool_calls"][0]["function_name"] for s in steps], actions)
        self.assertEqual([s["extra"]["response_id"] for s in steps],
                         [f"script-{i}" for i in range(len(actions))])
        for step in steps:
            self.assertEqual(step["tool_calls"][0]["tool_call_id"],
                             step["observation"]["results"][0]["source_call_id"])

    async def test_scholarships_join_filter_and_rank(self):
        quote = "Chỉ xét hồ sơ có từ 20 tín chỉ, chọn 2 hồ sơ có điểm cao nhất."
        instruction = f"""Bạn phụ trách học bổng. {quote}
Điểm theo mã hồ sơ là A 96, B 95, C 98 và D 80.
Bảng tín chỉ cung cấp theo thứ tự khác, C 19, D 24, B 22, A 20.
Ghép bằng mã. Ghi danh sách mã đã xếp theo điểm vào /app/output/selection.json.
```json
{{"nguoi_nhan": ["..."]}}
```"""
        spec = dict(quote=quote, rows=[dict(id=k, score=n) for k,n in zip("ABCD", [96,95,98,80])],
                    join=[dict(id=k, credits=n) for k,n in zip("CDBA", [19,24,22,20])],
                    conditions=[["credits", ">=", 20]], rank="score", limit=2)
        await self.run_task("selection.json", instruction, spec, lambda result: {"nguoi_nhan":result["ranked"]},
                            [[["nguoi_nhan"],["ranked"]]], {"nguoi_nhan":["A","B"]})

    async def test_changed_grant_and_detect_bad_total(self):
        for rate, total in ((80, 80000), (60, 60000)):
            with self.subTest(rate=rate):
                quote = f"Hỗ trợ {rate}% tiền vé cho học sinh đi ít nhất 7 km."
                instruction = f"""Bạn lập báo cáo hỗ trợ xe buýt cho học sinh. {quote}
Hồ sơ G1 đi 7 km với tiền vé 100000 đồng, G2 đi 6 km với tiền vé 90000 đồng.
Ghi số tiền từng hồ sơ và tổng được nhận theo quy chế vào /app/output/subsidy.json.
```json
{{"muc": {{"G1":0, "G2":0}}, "tong_ho_tro":0}}
```"""
                spec = dict(quote=quote, rows=[dict(id="G1", km=7, fare=100000),
                                               dict(id="G2", km=6, fare=90000)],
                            conditions=[["km", ">=", 7]], base="fare", percent=rate)
                checks = [[["tong_ho_tro"],["total"]]] + [
                    [["muc",k],["rows",k,"amount"]] for k in ("G1","G2")]
                def report(data):
                    return {"tong_ho_tro":data["total"],"muc":{k:x["amount"] for k,x in data["rows"].items()}}
                await self.run_task("subsidy.json",instruction,spec,report,checks,
                                    {"muc":{"G1":total,"G2":0},"tong_ho_tro":total},retry=True)

