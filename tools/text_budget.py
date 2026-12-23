"""Offline text proxy on recorded ATIF windows. Never run recorded actions or call an API."""
import argparse
import json
from pathlib import Path
import sys
from collections import Counter, defaultdict

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'kit'))
from braindead.engine import compact
from braindead.prompt import lean_history,system_prompt


def chars(messages):
    return len(json.dumps(messages,ensure_ascii=False,separators=(',',':')))


def compare(job):
    groups=defaultdict(Counter)
    trials=set()
    for path in sorted(job.glob('*/agent/trajectory.json')):
        result=json.loads((path.parents[1]/'result.json').read_text('utf8'))
        k=result['task_name'].split('/')[-1]
        if k in trials:raise ValueError('Duplicate task')
        trials.add(k)
        trace=json.loads(path.read_text('utf8'))
        sysmsg,task,*steps=trace['steps']
        if sysmsg['source']!='system' or task['source']!='user':raise ValueError('Unexpected roles')
        old=sysmsg['message']
        new=system_prompt(task['message'])
        g=groups[k.split('.')[0]]
        g.update(tasks=1,old_system=len(old),new_system=len(new))
        history=[]
        for step in steps:
            if step['source']!='agent':continue
            calls=step.get('tool_calls') or []
            metrics=step.get('metrics') or {}
            total=sum(metrics.get(f,0) for f in ('prompt_tokens','completion_tokens'))
            g.update(responses=1,recorded_tokens=total)
            if any(c['function_name'] in ('audit_decision','derive_decision') for c in calls):
                g.update(independent=1,independent_tokens=total)
            # Identical fixed text window in both arms. An ATIF cannot recreate live image inputs.
            context=compact(history,limit=52000)
            g.update(before=len(old)+len(task['message'])+chars(context),
                     after=len(new)+len(task['message'])+chars(lean_history(context)))
            turn=[dict(role='assistant',content=step.get('message') or '',tool_calls=[
                dict(id=c['tool_call_id'],type='function',function=dict(name=c['function_name'],
                     arguments=json.dumps(c.get('arguments') or {},ensure_ascii=False))) for c in calls])]
            for result in (step.get('observation') or {}).get('results') or []:
                turn.append(dict(role='tool',tool_call_id=result.get('source_call_id'),content=result.get('content','')))
            history.append(turn)
    if not trials:raise ValueError('No traces')
    total=sum(groups.values(),Counter())
    def pct(x,y):return round((1-y/x)*100,3) if x else None
    return dict(method=('Recorded ATIF system and instruction plus reconstructed serialised text, '
                         'same 52000 character window before each response. Includes a simulated window for '
                         'independent reviews. Omits actual images, tool definitions, dynamic hints and plan memory. '
                         'Only recorded_tokens and independent_tokens are observed token counts. No live requests.'),
                summary=total,system_reduction_pct=pct(total['old_system'],total['new_system']),
                text_reduction_pct=pct(total['before'],total['after']),domains=groups)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job',type=Path)
    ap.add_argument('--out',required=True,type=Path)
    a=ap.parse_args()
    if a.out.resolve().is_relative_to(a.job.resolve()):ap.error('Store reports outside the job')
    report=compare(a.job)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open('x',encoding='utf8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print(report['summary']['tasks'],report['system_reduction_pct'],report['text_reduction_pct'])
