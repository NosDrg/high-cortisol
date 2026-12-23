"""Recorded arguments are inert fixtures. No keys, models, Docker or network."""
import json,sys,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import trajectory_replay as replay
import test_impact as impact

def log(*rows):
    steps=[]
    for i,(fn,args,obs) in enumerate(rows):
        call=dict(tool_call_id=str(i),function_name=fn,arguments=args,
                  extra=dict(raw_arguments=json.dumps(args)))
        steps.append(dict(source="agent",tool_calls=[call],
            observation=dict(results=[dict(source_call_id=str(i),content=obs)])))
    return dict(steps=steps)

class Replay(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder=Path(d.name)

    async def test_replay_never_executes_recorded_code(self):
        flag=self.folder/"should-not-exist"
        args={"code":f"from pathlib import Path; Path({str(flag)!r}).touch()"}
        tape=log(("python",args,"123"),("python",args,"123"))
        with patch("braindead.actions.Container.call",side_effect=AssertionError("no live tools")),patch(
                "braindead.engine.Engine.complete",side_effect=AssertionError("no inference")):
            self.assertEqual(await replay.prefix("Đọc",tape),(1,"repeated_action"))
            stats,tools=replay.component_checks("Đọc",tape)
        self.assertEqual(stats["repeat_candidate"],1)
        self.assertEqual(tools["python"],2)
        self.assertNotIn("should-not-exist",str(stats))
        self.assertFalse(flag.exists())

    async def test_exact_and_seeded_are_distinct(self):
        tape=log(("shell",{"command":"example"},"ok"),("finish",{"summary":"ok"},"ok"))
        instruction="Đề phức tạp cần kiểm tra tài liệu. "*10
        self.assertEqual(await replay.prefix(instruction,tape),(0,"needs_plan"))
        self.assertEqual(await replay.prefix(instruction,tape,True),(1,"needs_live_check"))
        tape["steps"][0]["observation"]["results"][0]["source_call_id"]="wrong"
        self.assertEqual(await replay.prefix("Đọc",tape),(0,"missing_response"))

    async def test_unavailable_ui_and_new_review_stop_prefix(self):
        tape=log(("gui",{"operation":"click","x":30,"y":50},"[ảnh trong container]"))
        self.assertEqual((await replay.prefix("DISPLAY=:99",tape))[1],"missing_image_or_state")
        tape=log(("python",{"code":"w.submit(p,1,{})"},"ok"))
        self.assertEqual((await replay.prefix("web .session",tape))[1],"needs_review")
        self.assertEqual(replay.classify_error({"exception_info":{"exception_type":"APITimeoutError"}}),"timeout")

    def test_recorded_rule_and_page_gap(self):
        q="Trả 10% nếu trong vòng 5 ngày."
        spec=dict(quote=q,rows=[dict(id="id",days=3,cost=1000)],conditions=[["days","<=",5]],base="cost",percent=10)
        tape=log(("apply_rules",{"spec_json":json.dumps(spec)},"ok"),
                 ("read_packet",{"start":1,"source":"/app/in/"},"Nhóm tiếp theo start=6"),
                 ("read_packet",{"start":13,"source":"/app/in"},"Đã hết ảnh của nguồn."),
                 ("apply_rules",{"spec_json":json.dumps(dict(spec,percent=90))},"ok"))
        stats,_=replay.component_checks(q,tape)
        self.assertEqual(stats["corrected_page_jump"],1)
        self.assertEqual(stats["rule_applied"],1)
        self.assertEqual(stats["rule_rejected_or_missing_source"],1)

    def test_strict_trial_identity_and_no_writes_to_job(self):
        job=self.folder/"jobs"/"one"
        p=job/"short"
        p.mkdir(parents=True)
        meta=dict(finished_at=None,task_name="d1.x.s0001",task_checksum="incorrect")
        (job/"result.json").write_text(json.dumps(meta))
        self.assertRaises(ValueError,list,replay.finished(job,{}))
        meta["finished_at"]="done"
        (job/"result.json").write_text(json.dumps(meta))
        (p/"result.json").write_text(json.dumps(meta))
        self.assertRaises(ValueError,list,replay.finished(job,{"d1.x.s0001":"abc"}))
        self.assertRaises(ValueError,replay.save_report,job/"report.json",{})
        self.assertFalse((job/"report.json").exists())

    def test_xlsx_csv_json_rechecked_outside_the_runner(self):
        output=self.folder/"artifacts"/"app"/"output"
        output.mkdir(parents=True)
        def check(ext):
            return replay.readback(self.folder,"d1.x.s0001","Ghi /app/output/a."+ext)[0]
        (output/"a.csv").write_text("a,b\n")
        self.assertEqual(check("csv"),"review")
        (output/"a.csv").write_text("a,b\n1,2\n")
        self.assertEqual(check("csv"),"complete")
        (output/"a.json").write_text('{"total":"abc"}')
        self.assertEqual(check("json"),"review")
        (output/"a.json").write_text('{"total":500000}')
        self.assertEqual(check("json"),"complete")
        book=Workbook()
        book.active.append(["item","cost"])
        book.active.append(["a",123])
        book.save(output/"a.xlsx")
        self.assertEqual(check("xlsx"),"complete")
        (output/"a.xlsx").write_bytes(b"wrong")
        self.assertEqual(check("xlsx"),"review")

    def test_comparison_cannot_mix_jobs(self):
        base=dict(mode="development_offline_read_only",job_started_at="01",
                  rows={"d1.x.s0001":dict(outputs="complete",route="a",matched_calls=3)})
        current=deepcopy(base)
        current["rows"]["d1.x.s0001"].update(outputs="none",route="b",matched_calls=1)
        flags=replay.compare(base,current)
        for k in ["shorter_prefix","lost_output_check","route_changes"]:
            self.assertEqual(flags[k],["d1.x.s0001"])
        current["job_started_at"]="02"
        self.assertRaises(ValueError,replay.compare,base,current)

    def test_selection_scope_and_diversity(self):
        items={"d1.x.s0001":{"priority":12},"d1.x.s0002":{"priority":13},"d2.y.s0001":{"priority":1}}
        self.assertEqual(impact.choose(items,2),["d1.x.s0002","d2.y.s0001"])
        self.assertRaises(ValueError,impact.choose,items,100)
        roots=[self.folder/f"v{i}" for i in range(2)]
        for i,root in enumerate(roots):
            path=root/"kit/braindead"
            path.mkdir(parents=True)
            (path/"a.py").write_text(str(i))
            (path/"b.py").write_text("same")
        self.assertEqual(impact.changes(*roots),{"a"})

    async def test_cannot_skip_mismatched_decision_to_write_report(self):
        plan={"A-19":{"amount":700,"reason":None}}
        alt={"A-19":{"amount":900,"reason":None}}
        a=("settle_requests",dict(plan_json=json.dumps(plan)),"pending")
        b=("derive_decision",dict(ready=True,evidence="Mức phí tính từ biên lai",decision_json=json.dumps(alt)),"conflict")
        c=("work_plan",dict(mode="general",steps=["Dừng đối chiếu"],facts=""),"")
        stats=await replay.transaction_checks("Đánh giá hồ sơ",log(a,b,c))
        self.assertEqual(stats["replayed_conflicts"],1)
        self.assertEqual(stats["unresolved_transition_blocked"],1)
        stats=await replay.transaction_checks("Đánh giá hồ sơ",log(*([a,b]*3),c))
        self.assertEqual(stats["stop_after_three_conflicts"],1)
        matched=(b[0],dict(b[1],decision_json=json.dumps(plan)),"ok")
        self.assertEqual((await replay.transaction_checks("Tính tiền",log(a,matched)))["plans_agree_before_live_action"],1)

    def test_calendar_facts_no_business_assumptions(self):
        from braindead.shop import calendar_rows
        row={"order":"Ngày giao\n28/02/2024","request":"Ngày gửi\n03-03-2024"}
        self.assertEqual(calendar_rows(row),["29/02/2024 T5","01/03/2024 T6","02/03/2024 T7","03/03/2024 Chủ nhật"])
        row["request"]+="\nNgày gửi\n04/03/2024"
        self.assertEqual(calendar_rows(row),[])
