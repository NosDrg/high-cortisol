"""Offline impact analysis. The output is a proposed test list, never a job."""
from pathlib import Path
import argparse,re,sys,json,hashlib
from collections import Counter
from trajectory_replay import ROOT,ID,data_index,read,save_report,Version
from braindead import __version__

COMMON={"actions","agent","delivery","engine","generalist","prompt","safety","special","rules"}
SCREEN={"screen_reader","gui_steps","queue_ui","desk"}
EXTRA_TESTS={
    "safety":["engine","transaction_safety","planning","packet"],
    "web_session":["transaction_safety","planning","web_session","safety"],
    "generalist":["planning","unseen","safety","context"],
    "rules":["rule_variation","unseen","planning"],
    "mailroom":["mailroom","mail_variations"],
    "report_shape":["output_audit","outputs","delivery"],
    "actions":["outputs","delivery","output_audit","engine","atomic"],
    "engine":["engine","context","unseen","safety","replay"],
    "stock":["stock","stock_variations"],
    "packet":["packet","safety","replay"],
    "desk":["application","delivery"],"leave_ui":["application","queue_ui"],
    "agent":["engine","config"],"pricing":["application","planning"],
    "screen_reader":["gui_steps","application"],"test_impact":["replay"],
    "trajectory_replay":["replay"],
}
def snapshot(root):
    return {p.stem:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (root/"kit/braindead").glob("*.py") if p.name!="__init__.py"}

def changes(root,previous):
    a,b=snapshot(root),snapshot(previous)
    if not a or not b:raise ValueError("Missing source tree")
    return {k for k in set(a)|set(b) if a.get(k)!=b.get(k)}

def impacted_suites(modules,root=ROOT):
    suites={p.stem:p.name for p in (root/"tests").glob("test_*.py")}
    wanted={"test_"+suffix for m in modules for suffix in [m,*EXTRA_TESTS.get(m,[])]}
    direct=set()
    for key,file in suites.items():
        text=(root/"tests"/file).read_text("utf-8")
        if any(re.search(r"(?m)^(?:from|import) braindead[^\n]*\b"+re.escape(m)+r"\b",text)
               for m in modules if m not in COMMON):
            direct.add(key)
    return sorted(suites[k] for k in (wanted&set(suites))|direct)

def related(task,version):
    route=version.route(task)
    used=set(COMMON)
    if route:used.add(route.split(".")[0])
    if route=="folder_check":used.add("archive")
    if route and route.startswith("desk.leave"):used.add("leave_ui")
    if version.special._desktop(task):used.update(SCREEN)
    elif ".session" in task:
        used.add("web_session")
        if re.search(r"\b(?:tồn kho|nhập kho|kiểm kê|phiếu giao hàng|hàng thực nhận)\b",task,re.I):
            used.add("stock")
        if re.search("giá nhập và giá bán",task,re.I):used.add("pricing")
    # Candidate capability, not evidence the model will choose it.
    if ".json" in task.lower():used.add("report_shape")
    if re.search(r"\.(csv|xlsx)\b",task,re.I):used.add("table_output")
    if version.delivery.photo_read.schema(task):used.add("photo_read")
    if not version.special._desktop(task) and (".pdf" in task.lower() or re.search(
            r"/app/[\w-]+/",task.replace("/app/output/",""))):
        used.add("packet")
    return route or "general",used

def choose(rows,limit):
    if type(limit)!=int or not 2<=limit<=6:raise ValueError("Choose 2 to 6")
    ordered=sorted(rows,key=lambda k:(-rows[k]["priority"],k))
    picked=[]
    families=set()
    for key in ordered:
        family=key.rsplit(".",1)[0]
        if family not in families:
            families.add(family)
            picked.append(key)
            if len(picked)==limit:return picked
    return (picked+[k for k in ordered if k not in picked])[:limit]

def plan(modules,limit=2,allow=None,recent=None,root=ROOT):
    version=Version(root,"_impact")
    index=data_index(root)
    if not modules<=set(snapshot(root))|{"trajectory_replay","test_impact"}:raise ValueError("Unknown module")
    if allow is not None and (not allow or not allow<=index.keys()):raise ValueError("Unknown or empty allowlist")
    if recent and (recent.get("mode")!="development_offline_read_only" or not recent["rows"].keys()<=index.keys()):
        raise ValueError("Use a replay report for this kit")
    rows={}
    coverage={}
    for key in sorted(index):
        instruction=(root/"kit/tasks/public"/key/"instruction.md").read_text("utf-8-sig")
        route,used=related(instruction,version)
        family=key.rsplit(".",1)[0]
        coverage.setdefault(family,key)
        overlap=modules & used
        if not overlap or (allow is not None and key not in allow):continue
        trace=(recent or {}).get("rows",{}).get(key,{})
        problem=bool(trace and (trace.get("outputs")!="complete" or trace.get("exception")!="none" or trace.get("flags") or trace.get("checks",{}).get("replayed_conflicts")))
        previous=set(trace.get("tools",{}))
        evidence=bool((("packet" in modules and "read_packet" in previous) or
                       ("shop" in modules and "settle_requests" in previous) or
                       ("safety" in modules and {"audit_decision","derive_decision"} & previous)))
        priority=100*int(problem)+25*int(evidence)+5*len(overlap-COMMON)+len(overlap)
        rows[key]=dict(priority=priority,route=route,modules=sorted(overlap),
                       recent_issue=problem,tool_evidence=evidence)
    return dict(mode="offline_plan_only",version=__version__,changed=sorted(modules),
                tests=impacted_suites(modules,root),candidates=len(rows),selected=choose(rows,limit),
                representatives=list(coverage.values()),rows=rows)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--previous",type=Path)
    p.add_argument("--changed",nargs="+")
    p.add_argument("--limit",type=int,choices=range(2,7),default=2)
    p.add_argument("--allow",type=Path)
    p.add_argument("--recent",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--list",type=Path)
    p.add_argument("--run-tests",action="store_true")
    args=p.parse_args()
    if not (args.changed or args.previous):p.error("Need --previous or --changed")
    modules={Path(x).stem for x in args.changed} if args.changed else changes(ROOT,args.previous)
    allow=set(args.allow.read_text("utf-8-sig").splitlines()) if args.allow else None
    result=plan(modules,args.limit,allow,read(args.recent) if args.recent else None)
    if args.out:save_report(args.out,result)
    if args.list:
        path=args.list.resolve()
        if path.suffix.lower()!=".txt" or "jobs" in [s.lower() for s in path.parts] or not result["selected"]:
            p.error("Need a new .txt path outside jobs and at least one matching case")
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x",encoding="utf-8") as dest:dest.write("\n".join(result["selected"])+"\n")
    print("Offline plan only. No live jobs or API calls.")
    print("Changed modules",result["changed"])
    print("Unit suites",result["tests"])
    print("Candidates",result["candidates"],"Suggested",result["selected"])
    print("Families for a separate future evaluation",len(result["representatives"]))
    if args.run_tests:
        import unittest
        if not result["tests"]:p.error("No related test modules, run full discovery")
        sys.path.insert(0,str(ROOT/"tests"))
        suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(Path(file).stem)
                                 for file in result["tests"])
        if not suite.countTestCases() or not unittest.TextTestRunner().run(suite).wasSuccessful():
            raise SystemExit(1)

if __name__=="__main__":main()
