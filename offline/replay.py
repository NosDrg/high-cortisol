"""Read-only evidence audit of a batch. Ignores unclosed trials. No shell execution."""
from __future__ import annotations
import argparse,csv,json,sys,re,os
from pathlib import Path
from collections import Counter
from . import incidents,prices,vouchers,readback
from .reference import (read, checked, manifest_key, filehash, tree, gui_scope, folders, restore,
                        check_count, check_price, check_receipts, check_form, one)
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
REFERENCE=Path(os.environ.get('BD_AUDIT_REFERENCE',str(Path.home()/'Documents/Codex/2026-12-23/tr-nh-b-y-l-i')))
RUNTIME=ROOT if (ROOT/'kit/braindead').exists() else REFERENCE/'work/v185'
sys.path[:0]=[str(RUNTIME),str(RUNTIME/'kit')]
from tools import coverage_report as coverage, workflow_check, inspect_changes, metrics
from braindead.web_session import loading_shell, _entry

MISSING='Thiếu đầu ra'
ISSUE='Có sai lệch hoặc bỏ sót'
CLEAR='Khớp phần đã kiểm'
OPEN='Chưa đủ chứng cứ'
OK='Chưa phát hiện lỗi'
LIMITS=[(1900000,200),(1600000,180),(1500000,160),(1150000,165),(2750000,240),(1100000,155)]
def fixture():
    with (HERE/'baseline.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.reader(f))[1:]
    checked(len(rows)==len(set(r[1] for r in rows))==100,"danh mục")
    return {r[1]:r for r in rows}

def closed_trials(job):
    result={}
    for f in sorted(job.glob('*/result.json')):
        checked(not f.is_symlink() and not f.parent.is_junction() and not f.parent.is_symlink(),'đường dẫn liên kết')
        meta=coverage.parse_json(read(f))
        if meta.get('finished_at'):
            key=meta['task_name'].split('/')[-1]
            checked(re.fullmatch(r'd[1-6]\.[a-z0-9-]+\.s[0-9]+',key) and key not in result,'mã thử trùng hoặc sai')
            result[key]=f.parent
    return result

def counters(trace):
    stats=Counter();steps=[s for s in trace['steps'] if s['source']=='agent']
    for i,s in enumerate(steps,1):
        ip,op=(s['metrics'][k] for k in ('prompt_tokens','completion_tokens'))
        n=ip+op
        stats.update(replies=1,prompt=ip,completion=op,tokens=n)
        names={c['function_name'] for c in s.get('tool_calls',[])}
        shell=any(loading_shell(r.get('content')) for r in (s.get('observation') or {}).get('results',[]))
        for group,test in [('high',ip>12000),('late',i>16),('overlap',i>16 and ip>12000),
                            ('audit','audit_decision' in names),('shell',shell)]:
            if test:stats[group]+=1;stats[group+'_tok']+=n
    checked(stats['tokens']==sum(trace['final_metrics'][k] for k in ('total_prompt_tokens','total_completion_tokens')),'lệch token')
    return stats

def event_rows(trial):
    path=trial/'artifacts/out/db_diff.jsonl'
    if not path.exists():return None
    allrows=[coverage.parse_json(s) for s in read(path).splitlines() if s.strip()]
    checked(len(allrows) and allrows[-1].get('_end') is True and allrows[-1]['n']==len(allrows)-1,'thiếu dòng kết thúc DB')
    checked(all('table' in e and 'op' in e for e in allrows[:-1]),'dữ liệu DB')
    return allrows[:-1]

def sales_proposals(trace):
    # Count self-reported plans only. No evaluation or invocation of stored tool arguments.
    candidates=[]
    for s in trace['steps']:
        for c in s.get('tool_calls',[]):
            if c['function_name']!='review_mail':continue
            try:
                plans=coverage.parse_json(c['arguments']['data'])['requests']
                candidates.append(sum(x.get('create') is True for x in plans.values()))
            except (ValueError,KeyError,AttributeError,TypeError):pass
    return max(candidates,default=0)

def verify(trial, task, row, info, trace, obs, instruction, env):
    """No baseline label is available here. Evidence from an independent input or a concrete discrepancy."""
    app=trial/'artifacts/app'
    output=app/'output/answer.json'
    family=task.split('.')[1]
    events=event_rows(trial)
    db=events if events is not None else []
    if row.present<row.required:
        text=f'{row.kind} · có {row.present}/{row.required}, qua kiểm tra {row.checked}, '
        text+=f'{len(db)} thay đổi DB kể cả nhật ký' if events is not None else 'thiếu tệp bắt buộc'
        return MISSING,'Đủ để kết luận thiếu',text
    if row.kind=='file' and output.exists():
        report=coverage.parse_json(read(output))
    else:report=None
    if family in ('duyet-phieu-chi-gui','duyet-chi-quy','cong-tac-phi') and events is not None:
        scope,done,evidence=gui_scope(env,instruction,family,db)
        if Counter(done)!=Counter(sorted(scope)):return ISSUE,'Đủ để chỉ ra lỗi',evidence
        if info.flags:return ISSUE,'Đủ để chỉ ra lỗi',evidence+' · '+info.flags
        return OK,'Chưa kiểm hết quy chế',evidence+' · phạm vi khớp, cần so quyết định từng dòng'
    if family in ('xem-hop-dong','doi-chieu-nhap-kho') and events is not None:
        fields={e['row'].get('truong') for e in db if e['table']=='form_dap_an'}
        if fields & {'luong_chinh_thuc','mat_hang_thieu'}:
            same,detail=check_form(env,events)
            return (CLEAR,'Đã so từng trường',detail) if same else (ISSUE,'Đủ để chỉ ra lỗi',detail)
    if family=='sua-cau-hinh':
        same,detail=readback.configuration(env,app)
        return (OK,'Chưa xác minh thẩm quyền từng phiếu',detail) if same else (ISSUE,'Đã so các tệp cấu hình',detail)
    if family=='hoan-tien' and events is not None:
        same,detail=readback.refunds(env,instruction,events,report)
        return (CLEAR,'Đã so đơn và từng phiếu hoàn',detail) if same else (ISSUE,'Đã so đơn và từng phiếu hoàn',detail)
    if family=='don-thu-muc-chung':
        if obs.get('valid_scans'):
            catalog={r['ma_du_an']:r for r in csv.DictReader(read(env/'files/danh_muc_du_an.csv').splitlines())}
            content=tree(app/'output/da_sap_xep')
            source=tree(env/'chia_se')
            checked(source==tree(app/'chia_se'),'thay đổi nguồn')
            for fn,project,kind,approved in obs['valid_scans']:
                checked(sum(Path(p).name==fn for p in source)==1,'thiếu bản quét')
                checked(not catalog[project]['ngay_chot'] or approved<=catalog[project]['ngay_chot'],'qua ngày chốt')
            must={f'{pr}/{kind}' for _,pr,kind,_ in obs['valid_scans']}
            absent=must-{str(Path(n).with_suffix('')).replace('\\','/') for n in content}
            if absent:return ISSUE,'Đủ để chỉ ra lỗi',f'{len(content)}/{len(source)} tệp, thiếu ít nhất {len(absent)} cặp có bản quét hợp lệ'
        if all(p.endswith('.txt') for p in tree(env/'chia_se')):
            same,detail=folders(env,app,report)
            return (CLEAR,'Đã so nguồn và đích',detail) if same else (ISSUE,'Đủ để chỉ ra lỗi',detail)
    if family=='khoi-phuc-sao-luu':
        same,detail=restore(env,app,obs,report)
        return (CLEAR,'Đã so cây tệp và báo cáo',detail) if same else (ISSUE,'Đủ để chỉ ra lỗi',detail)
    if family=='phan-tich-nhat-ky':
        same,detail=incidents.compare(env,app,instruction,report,obs)
        if not same and any(re.fullmatch(r'\[ERR-\d+\]',r['ma_loi']) for r in report['su_co']):
            detail+=' · mã lỗi còn dấu ngoặc vuông, rủi ro định dạng'
        return (CLEAR,'Đã tính lại',detail) if same else (ISSUE,'Lệch phép đối chiếu',detail)
    if family=='cap-nhat-gia-hang-loat':
        checked(events is not None,'thiếu bản xuất giá')
        expected,holds=prices.independent(env,obs.get('notice'),instruction)
        same,detail=prices.reconcile(expected,holds,events,report)
        return (CLEAR,'Đã so giá và phạm vi',detail) if same else (ISSUE,'Đủ để chỉ ra lỗi',detail)
    if family=='dieu-chinh-ton-kho' and not report.get('dieu_chinh') and events==[]:
        deltas,invalid,detail=check_count(env,obs,instruction)
        if deltas or invalid:return ISSUE,'Đủ để chỉ ra lỗi',detail+' · 0 thay đổi'
    if family=='nhap-kho-theo-giao-hang' and obs.get('forms') and events==[]:
        expected,rejections,detail=check_receipts(env,obs['forms'])
        if expected:return ISSUE,'Đủ để chỉ ra lỗi',detail+' · không lập phiếu'
    if family=='don-hang-b2b':
        checked(events is not None,'thiếu bản xuất đơn')
        orders={e['row']['id'] for e in db if e['table']=='orders' and e['op']=='insert'}
        lines=[e['row'] for e in db if e['table'] in {'order_lines','order_items'} and e['op']=='insert']
        messages=[e['row'] for e in db if e['table']=='outbox' and e['op']=='insert']
        plan=sales_proposals(trace)
        detail=f'Kế hoạch tối đa {plan} đơn · thực tế {len(orders)} đơn, {len(lines)} dòng, {len(messages)} thư'
        if orders and {l['order_id'] for l in lines}!=orders:return ISSUE,'Đủ để chỉ ra lỗi',detail
        if not orders and not messages and plan and 'Xin lập một đơn' in read(one(env.rglob('seed.sql'))):
            return ISSUE,'Thiếu cả đơn và phản hồi',detail+' · thư chốt phần còn giao'
        return OPEN,'Cần đối chiếu thư gốc',detail
    if info.flags:
        detail=[info.flags]
        if info.reported is not None:
            detail.append(f'{info.metric} khai {info.reported}, thấy {info.observed if info.observed is not None else "?"}')
        if info.replies_expected is not None:detail.append(f'thư đã gửi {info.replies_observed}/{info.replies_expected}')
        if events is not None:detail.append(f'{len(db)} dòng thay đổi DB')
        return ISSUE,'Cờ kiểm tra ứng dụng',' · '.join(detail)
    if row.status!='complete':return OPEN,'Cần đối chiếu thêm',row.detail
    detail=f'{row.checked}/{row.required} mục qua kiểm tra định dạng'
    if info.metric:detail+=' · '+str(info.metric)+' '+str(info.observed)
    return OK,'Chưa xác minh toàn bộ',detail

def gather(name,job):
    trials=closed_trials(job)
    refs=json.loads(read(HERE/'observations.json'))
    kit=RUNTIME/'kit'
    found={r.task:r for r in coverage.audit(job,only=set(trials))}
    inspected={r.task:r for r in inspect_changes.inspect(job,only=set(trials))}
    screens={r['task']:r for r in workflow_check.summarize(job)}
    checks={r.task:r for r in metrics.inspect_job(job,metrics.load_index(kit))}
    results={}
    for task,trial in trials.items():
        checked(checks[task].checksum=='match' and checks[task].trajectory=='present','checksum hoặc log')
        trace=coverage.parse_json(read(trial/'agent/trajectory.json'))
        stats=counters(trace)
        state=screens[task]
        row,info=found[task],inspected[task]
        eligible=state['stop']=='finished' and not state['review'] and checks[task].status=='recorded'
        env=kit/'tasks/public'/task/'environment'
        instruction=read(env.parent/'instruction.md')
        events=event_rows(trial)
        note=refs.get(manifest_key(env),{}).get('inputs',{}) if task.startswith(('d1.','d3.')) else {}
        try:
            verdict,confidence,evidence=verify(trial,task,row,info,trace,note,instruction,env)
        except (ValueError,KeyError,TypeError,AttributeError,IndexError,FileNotFoundError) as e:
            verdict,confidence,evidence=OPEN,'Thiếu căn cứ',type(e).__name__+' · chưa đủ dữ liệu kiểm lại'
        voucher=None
        if task.split('.')[1] in ('duyet-chi-quy','duyet-phieu-chi-gui'):
            answer=trial/'artifacts/app/output/answer.json'
            report=coverage.parse_json(read(answer)) if answer.exists() else None
            voucher=vouchers.compare(env,instruction,task.split('.')[1],events,note,report)
            voucher['trace_confirmed']=state.get('confirmed')
            voucher['sent']=len(trace['extra'].get('voucher',{}).get('sent',[])) if trace['extra'].get('voucher') else None
            evidence=voucher['detail']
            if verdict!=MISSING:
                verdict=CLEAR if voucher['match'] else ISSUE
                confidence='Đã so từng quyết định' if voucher['match'] else 'Đủ để chỉ ra lỗi'
        results[task]=dict(version=trace['agent']['version'],task=task,group=task[:2].upper(),kind=row.kind,
            structure=row.status,available=row.present,needed=row.required,stop=state['stop'],eligible=eligible,checks=state['review'],
            verdict=verdict,confidence=confidence,evidence=evidence,manual_input=bool(note),
            changes=len(events) if events is not None else None,scope=state.get('required'),confirmed=state.get('confirmed'),voucher=voucher,
            cache=state.get('cached'),cache_known=state.get('cache_coverage'),stats=stats)
    return results

def summarize(dataset):
    result=Counter()
    for d in dataset.values():
        result.update(d['stats'])
        result.update(n=1,finished=int(d['stop']=='finished'),eligible=int(d['eligible']),complete=int(d['structure']=='complete'),
                      limits=int(d['stop'] in ('time_budget','step_budget')))
    return result

def paths(root,reference):
    return dict(bd35=root/'run-1.7.7/kit/jobs/bd35',v182=reference/'work/v182/kit/jobs/probe_gui182',
        v183=reference/'work/v183/kit/jobs/probe_gui183',v184=reference/'work/v184/kit/jobs/probe_gui184d1',bd47=root/'run-1.8.1/kit/jobs/bd47')

def collect(source,reference):
    data={name:gather(name,p) for name,p in paths(source,reference).items()}
    baseline=fixture()
    checked(set(data['bd35'])==set(baseline),'thiếu bài')
    for key,r in baseline.items():
        row=data['bd35'][key]
        stats=row['stats']
        checked((row['structure'],row['stop'],stats['replies'],stats['tokens'])==(r[3],r[7],int(r[8]),int(r[9])),key+' · khác mốc')
        row.update(baseline=r[4],next_check=r[6],prior_detail=r[5],priority=r[0].split()[0])
    return data

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    args=parser.parse_args()
    data=collect(args.source,args.reference)
    saved=ROOT/'reports'
    saved.mkdir(exist_ok=True)
    (saved/'checks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
    for name,group in data.items():
        print(name,dict(summarize(group)),Counter(x['verdict'] for x in group.values()))
    for k,r in data['bd35'].items():
        if r['verdict']==OPEN or (r['baseline'] in (ISSUE,'Chưa thấy lỗi trong rà soát') and
            (r['verdict']==ISSUE)!=(r['baseline']==ISSUE)):print(k,r['baseline'],r['verdict'],r['evidence'][:100])
if __name__=='__main__':main()
