"""Development-only ATIF replay. Read finished local jobs, never execute recorded code.

Two views are intentionally separate. Component checks use every recorded event
as an independent fixture. The planner prefix consumes recorded responses until
a new decision, unavailable observation or action is required. Neither is a score.
"""
from __future__ import annotations
import argparse,asyncio,json,sys,re
from pathlib import Path
from collections import Counter
from types import SimpleNamespace as NS
from datetime import datetime
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"kit"))
from braindead import __version__,rules,packet
from braindead.engine import unpack,repeated_call
from braindead.actions import Container,targets
from braindead.delivery import Delivery
from braindead.safety import Gate,risk
from braindead.generalist import Planner,name
from braindead.report_shape import json_shape,strict_json,matches_report
from coverage_report import safe_path,inspect_target,inspect_gui,gui_fields,Row
from route_audit import Version
from inspect_changes import Review,inspect_trial,READ_ERRORS

ID=re.compile(r"d[0-9]+\.[a-z0-9-]+\.s[0-9]+")
KNOWN={"assemble_files","record_catalog","shell","python","browser_step","gui","document","finish","view_image","work_plan","verify_work",
       "apply_rules","write_table","write_json","work_queue","gui_steps","read_packet",
       "enter_answers","review_mail","settle_requests","apply_notice","confirm_stock",
       "process_leave","process_payment","audit_decision","derive_decision","photo_read",
       "plan_stock","read_records","restore_files","plan_notice","apply_stock"}

def read(p,limit=8_000_000):
    if not p.is_file() or p.is_symlink() or p.stat().st_size>limit:
        raise ValueError("Missing or oversized input")
    return strict_json(p.read_text("utf-8-sig"))

def data_index(root=ROOT):
    kit=root/"kit"
    index=read(kit/"CHECKSUMS.json")["public"]
    if not index or not all(ID.fullmatch(k) for k in index):raise ValueError("Bad public index")
    return index

def finished(job,index,only=None):
    """Do not even open a trajectory until the job and its trial have closed."""
    if not read(safe_path(job,"result.json")).get("finished_at"):
        raise ValueError("Job not finished")
    seen=set()
    for trial in sorted(job.iterdir()):
        if not trial.is_dir() or trial.is_symlink() or trial.is_junction():continue
        file=safe_path(trial,"result.json")
        if not file.is_file():continue
        m=read(file)
        task=str(m.get("task_name","")).split("/")[-1]
        if only and task not in only:continue
        if not m.get("finished_at"):raise ValueError("Unfinished trial")
        if task not in index or m.get("task_checksum")!=index[task] or task in seen:
            raise ValueError("Invalid trial identity or duplicate trial")
        seen.add(task)
        log=safe_path(trial,"agent","trajectory.json")
        yield task,trial,m,read(log) if log.is_file() else None
    if not seen:raise ValueError("No matching completed public trials")

def events(trace):
    for step in trace.get("steps",[]):
        if step.get("source")!="agent":continue
        calls=step.get("tool_calls") or []
        obs=(step.get("observation") or {}).get("results") or []
        if not calls:yield "",None,None,None
        for call in calls:
            cid=call.get("tool_call_id")
            match=[o for o in obs if cid and o.get("source_call_id")==cid]
            fn=call.get("function_name")
            raw=(call.get("extra") or {}).get("raw_arguments")
            if raw is None:raw=json.dumps(call.get("arguments"),ensure_ascii=False)
            args=unpack(raw) if isinstance(raw,str) else None
            result=match[0].get("content") if len(match)==1 else None
            yield fn if fn in KNOWN else "other",raw,args,result if isinstance(result,str) else None

def valid_json(raw,shape):
    try:
        obj=strict_json(raw)
        return (isinstance(obj,(dict,list)) and (bool(obj) or obj==[] and shape.allow_empty)
                and matches_report(obj,shape) and not (isinstance(obj,dict) and set(obj)=={"test"} and "test" not in shape))
    except (ValueError,TypeError,RecursionError):return False

def readback(trial,task,instruction):
    files=targets(instruction)
    if not files:
        row=Row(task,"gui",len(gui_fields(instruction)))
        inspect_gui(row,trial,gui_fields(instruction))
        return row.status,{"gui."+row.status:1}
    checked=Counter()
    present=0
    ok=0
    for path in files:
        exists,status=inspect_target(trial,path,instruction)
        if exists and path.endswith(".json"):
            p=safe_path(trial,"artifacts",*path.strip("/").split("/"))
            if p.stat().st_size<=8_000_000:
                status="ok" if valid_json(p.read_text("utf-8-sig",errors="replace"),json_shape(instruction)) else "schema"
            else:status="oversized"
        if status.startswith("files="):status="nonempty"
        checked[("directory" if path.endswith("/") else Path(path).suffix[1:])+"."+status]+=1
        present+=int(exists)
        ok+=int(status in ("ok","nonempty"))
    return ("complete" if ok==len(files) else "none" if not present else "partial" if present<len(files) else "review"),dict(checked)

def component_checks(instruction,trace):
    """Never use log strings as commands, paths, imports, prompts or network requests."""
    env=Container(None,instruction)
    env.web_helper=".session" in instruction
    d=Delivery(env,24)
    p=Planner(d)
    gate=Gate(d)
    counters=Counter()
    tools=Counter()
    marker=None
    cursors={}
    for fn,raw,args,out in events(trace):
        if not fn:
            counters["no_tool"]+=1
            continue
        tools[fn]+=1
        if not isinstance(args,dict):
            counters["malformed_arguments"]+=1
            continue
        counters["parsed"]+=1
        if repeated_call(marker,fn,raw):counters["repeat_candidate"]+=1
        marker=(fn,raw)
        if fn in ("shell","python") and env.web_helper and ".session" in str(args.get("code",args.get("command",""))):
            counters["preflight_session_rejected"]+=1
        elif risk(fn,args,d):counters["review_candidate"]+=1
        if fn=="write_json":
            counters["json_accepted" if valid_json(args.get("json_text"),env.report_keys) else "json_rejected"]+=1
        if fn=="apply_rules":
            try:
                rules.apply(strict_json(args.get("spec_json")),p.sources)
                counters["rule_applied"]+=1
            except (TypeError,ValueError,KeyError,ArithmeticError,RecursionError):
                counters["rule_rejected_or_missing_source"]+=1
        if fn=="read_packet":
            source=args.get("source")
            start=args.get("start")
            if isinstance(source,str) and type(start)==int:
                key=source.rstrip("/")
                if packet.next_sheet(start,cursors.get(key))!=start:
                    counters["corrected_page_jump"]+=1
                match=re.search(r"Nhóm tiếp theo start=([0-9]+)",out or "")
                if match:cursors[key]=int(match[1])
                else:cursors.pop(key,None)
        if out is None:
            counters["missing_observation"]+=1
            continue
        if re.search(r"(?i)timeout|timed out|hết giờ|hết thời gian",out):counters["timeout_observation"]+=1
        if fn=="work_plan":
            try:
                p.revise(args)
                counters["plan_parsed"]+=1
            except (KeyError,ValueError,TypeError):
                counters["plan_rejected"]+=1
        p.observe(fn,gate.clean(out))
    counters["quarantined"]=gate.stats["quarantined"]
    return dict(counters),dict(tools)

class Missing(Exception):
    pass

async def no_io(*args,**kwargs):
    raise Missing("unavailable_observation")

async def transaction_checks(instruction,trace):
    """Replay paired decisions up to, never through, a write boundary."""
    stats=Counter()
    env=Container(None,instruction)
    env._exec=env.call=env.check_outputs=no_io
    planner=Planner(Delivery(env,24))
    planner.call=no_io
    g=Gate(planner.d)
    for fn,raw,args,obs in events(trace):
        if not args:continue
        if fn=="settle_requests" and "plan_json" in args:
            g.enqueue("recompute",fn,args,"")
        elif fn=="derive_decision" and g.pending:
            try:await g.resolve(planner,args)
            except Missing:
                stats["plans_agree_before_live_action"]+=1
                break
            stats["replayed_conflicts"]+=1
            if g.recompute_failures>=3:
                stats["stop_after_three_conflicts"]+=1
                break
        elif g.recompute_failures and fn in ("work_plan","finish","python","write_json"):
            try:await g.dispatch(planner,fn,args,8,180)
            except Missing:
                stats["unresolved_transition_allowed"]+=1
            else:stats["unresolved_transition_blocked"]+=1
            break
        elif fn!="derive_decision":
            g.pending=None
    return stats

async def prefix(instruction,trace,seed_general=False):
    """Replay the general planner against the exact ATIF calls and text observations.

    There is no bootstrapped browser, output filesystem or specialist state.
    Stop at the first dependency that the log cannot satisfy.
    """
    env=Container(None,instruction)
    env._exec=env.call=env.check_outputs=no_io
    env.web_helper=".session" in instruction
    d=Delivery(env,24,general_only=True)
    p=Planner(d)
    g=Gate(d)
    p.start([])
    if seed_general:
        p.revise(dict(mode="general",steps=["Đọc nguồn theo đề"],facts=""))
    previous=None
    consumed=0
    for i,(fn,raw,args,obs) in enumerate(events(trace)):
        if i>=24:return consumed,"budget"
        if not fn or args is None:return consumed,"new_response"
        try:
            tools,hint=await d.prepare_turn(i,575)
            tools,_=p.offer(tools,hint,i,575)
        except Missing:return consumed,"needs_live_check"
        allowed={name(t) for t in tools}
        if fn not in allowed:return consumed,"needs_plan" if allowed=={"work_plan"} else "different_tools"
        if repeated_call(previous,fn,raw) and not (obs or "").startswith("Đã bỏ qua"):
            return consumed,"repeated_action"
        if fn in ("python","shell") and env.web_helper and ".session" in str(args.get("code",args.get("command",""))):
            return consumed,"session_preflight"
        if risk(fn,args,d):return consumed,"needs_review"
        if obs is None:return consumed,"missing_response"
        if fn in ("finish","verify_work","write_table"):return consumed,"needs_live_check"
        if fn in ("gui","view_image","work_queue","gui_steps","enter_answers","read_packet") or "[ảnh trong container]" in obs:
            return consumed,"missing_image_or_state"
        if "[rút gọn]" in obs:return consumed,"truncated_response"
        if fn in ("work_plan","apply_rules"):
            result=await p.call(fn,args)
            if result!=obs:return consumed,"changed_plan_or_rule"
        elif fn=="write_json":
            if not valid_json(args.get("json_text"),env.report_keys):return consumed,"invalid_json"
            return consumed,"needs_live_check"
        elif fn not in ("shell","python","document"):
            return consumed,"needs_tool_state"
        # The response acts as inert text. Never call the underlying tool.
        cleaned=g.clean(obs)
        if cleaned!=obs:return consumed,"filtered_response"
        g.observe(fn,cleaned)
        p.observe(fn,cleaned)
        if fn in ("python","shell"):
            env.acted|=not obs.startswith("Exit ")
            if "/app/output" in str(args):d.needs_probe=True
        previous=(fn,raw)
        consumed+=1
    return consumed,"end_of_recording"

def classify_error(meta):
    info=meta.get("exception_info") or {}
    kind=str(info.get("exception_type","")).casefold()
    if "timeout" in kind:return "timeout"
    if "ratelimit" in kind:return "rate_limit"
    return "other_error" if info else "none"

async def report(job,root=ROOT,only=None):
    start=perf_counter()
    version=Version(root,"_current_replay")
    index=data_index(root)
    totals,files,counts,stops=Counter(),Counter(),Counter(),Counter()
    rows={}
    seeded_stops=Counter()
    job_meta=read(safe_path(job,"result.json"))
    for task,trial,meta,tr in finished(job,index,only):
        prompt=(root/"kit/tasks/public"/task/"instruction.md").read_text("utf-8-sig")
        try:status,checks=readback(trial,task,prompt)
        except (OSError,TypeError,ValueError,RecursionError):
            status,checks="unverified",{"unverified":1}
        files.update(checks)
        counts[status]+=1
        error=classify_error(meta)
        check=Review(task)
        try:inspect_trial(check,trial,prompt)
        except READ_ERRORS:check.status="unverified"
        record=rows[task]=dict(route=version.route(prompt) or "general",outputs=status,exception=error,
                               app_check=check.status,flags=check.flags.split())
        if error=="timeout":totals["trial_timeout"]+=1
        if not tr:
            stops["no_trace"]+=1
            continue
        calls=sum(1 for s in tr["steps"] if s.get("source")=="agent")
        tokens=sum((s.get("metrics") or {}).get(k,0) or 0 for s in tr["steps"] for k in ("prompt_tokens","completion_tokens"))
        counters,tools=component_checks(prompt,tr)
        if tools.get("derive_decision"):counters.update(await transaction_checks(prompt,tr))
        totals["step_budget_status"]+=int(tr.get("extra",{}).get("status")=="step_budget")
        totals["application_warnings"]+=int(bool(check.flags))
        n,stop=await prefix(prompt,tr)
        record.update(calls=calls,tokens=tokens,checks=counters,tools=tools,matched_calls=n,stop=stop)
        totals.update(counters)
        totals.update(dict(calls=calls,tokens=tokens,matched_calls=n,at_step_limit=int(calls>=24)))
        stops[stop]+=1
        if stop=="needs_plan":
            # Alternate diagnostic branch only, not a match against the original prefix.
            m,why=await prefix(prompt,tr,seed_general=True)
            record.update(seeded_calls=m,seeded_stop=why)
            totals["seeded_calls"]+=m
            seeded_stops[why]+=1
    runtime=(datetime.fromisoformat(job_meta["finished_at"])-datetime.fromisoformat(job_meta["started_at"])).total_seconds()
    return dict(mode="development_offline_read_only",version=__version__,recorded_seconds=round(runtime,2),
                offline_seconds=round(perf_counter()-start,3),trial_count=len(rows),counts=dict(totals),
                artifact_checks=dict(files),structure=dict(counts),prefix_stops=dict(stops),seeded_stops=dict(seeded_stops),
                job_started_at=job_meta["started_at"],rows=rows)

def compare(previous,current):
    if (previous.get("mode")!="development_offline_read_only"
            or current.get("job_started_at")!=previous.get("job_started_at")
            or current["rows"].keys()!=previous["rows"].keys()):
        raise ValueError("Compare identical completed jobs and selections only")
    result=dict(shorter_prefix=[],lost_output_check=[],route_changes=[],more_json_rejected=[])
    for task,now in current["rows"].items():
        before=previous["rows"][task]
        if before.get("calls")!=now.get("calls") or before.get("tokens")!=now.get("tokens"):
            raise ValueError("Different recording")
        if now.get("matched_calls",0)<before.get("matched_calls",0):
            result["shorter_prefix"].append(task)
        if before["outputs"]=="complete" and now["outputs"]!="complete":
            result["lost_output_check"].append(task)
        if before["route"]!=now["route"]:
            result["route_changes"].append(task)
        if now.get("checks",{}).get("json_rejected",0)>before.get("checks",{}).get("json_rejected",0):
            result["more_json_rejected"].append(task)
    return result

def save_report(path,data):
    path=path.resolve()
    if "jobs" in [s.lower() for s in path.parts] or path.suffix.lower()!=".json":
        raise ValueError("Use a new .json report outside jobs")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job",required=True,type=Path)
    parser.add_argument("--only",type=Path,help="Text file with one public ID per line")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--compare",type=Path,help="Previous offline report for the identical job and selection")
    args=parser.parse_args()
    only=set(args.only.read_text("utf-8-sig").splitlines()) if args.only else None
    if only is not None and (not only or not only<=data_index().keys()):parser.error("Invalid task list")
    result=asyncio.run(report(args.job.resolve(),only=only))
    if only and set(result["rows"])!=only:parser.error("Some requested trials are missing")
    if args.compare:result["changes_to_review"]=compare(read(args.compare),result)
    if args.out:
        if args.out.resolve().is_relative_to(args.job.resolve()):parser.error("Never write to a job")
        save_report(args.out,result)
    print("Offline only. No inference, task execution, score or submission.")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=False))
if __name__=="__main__":main()
