"""Read-only post-run checks on a selected Harbor job. No model or application calls."""
from pathlib import Path
import json,argparse,collections,csv
if __package__:
    from .inspect_changes import inspect,read_diff
    from .coverage_report import audit,parse_json
else:
    from inspect_changes import inspect,read_diff
    from coverage_report import audit,parse_json

def stock_checks(events,report):
    if not report or not events:return []
    def changed(table):
        return [e for e in events if e['table']==table]
    slips={e['row']['id']:e['row'] for e in changed('stock_slips') if e['op']=='insert'}
    items=[e['row'] for e in changed('stock_slip_items') if e['op']=='insert']
    if not slips:return []
    if not items:return ['receipt_without_lines']
    actual=collections.Counter()
    products=collections.Counter()
    for r in items:
        slip=slips[r['slip_id']]
        actual[slip['warehouse_id'],r['sku']]+=r['qty']
        products[slip['po_id'],r['sku']]+=r['qty']
    inventory={(e['row']['warehouse_id'],e['row']['sku']):e['row']['qty']-e['old']['qty'] for e in changed('stock')}
    rows=changed('purchase_order_items')
    order={(e['row']['po_id'],e['row']['sku']):e['row']['qty_received']-e['old']['qty_received'] for e in rows}
    total=sum((e['row']['qty_received']-e['old']['qty_received'])*e['row']['price'] for e in rows)
    flags=[]
    if dict(actual)!=inventory:flags.append('inventory_delta')
    if dict(products)!=order:flags.append('order_delta')
    if {v['slip_id'] for v in items}!=set(slips):flags.append('slip_scope')
    if 'tong_gia_tri_nhap' in report and total!=report['tong_gia_tri_nhap']:flags.append('receipt_total')
    return flags

def lifecycle_flags(state,events,report,job_status):
    flags=[]
    if state.get('pending') or state.get('unresolved'):flags.append('open_work')
    if state.get('visible',0)>state.get('screen_confirmed',0):flags.append('unconfirmed_screen_scope')
    if state.get('required',0)!=state.get('confirmed',0):flags.append('scope_count')
    if job_status!='finished':flags.append('not_finished')
    if report and 'tong_da_duyet' in report and 'so_phieu_tu_choi' in report:
        slips=[e for e in events if e['table']=='phieu_chi']
        changed=[e['row'] for e in slips if e.get('op')=='update' and e['old']['trang_thai']=='cho_xu_ly'
                 and e['row']['trang_thai'] in ('duyet','tu_choi')
                 and e['row']['so_phieu']==e['old']['so_phieu'] and e['row']['so_tien']==e['old']['so_tien']]
        if len(changed)!=len(slips) or len({r['so_phieu'] for r in changed})!=len(changed):
            flags.append('unexpected_cash_change')
        if state.get('visible') and len(changed)!=state['visible']:flags.append('cash_scope_differs')
        if sum(r['so_tien'] for r in changed if r['trang_thai']=='duyet')!=report['tong_da_duyet']:
            flags.append('cash_total_differs')
        if sum(r['trang_thai']=='tu_choi' for r in changed)!=report['so_phieu_tu_choi']:
            flags.append('cash_denials_differ')
        if not changed:flags.append('check_empty_cash_queue')
    if report and 'gia_lech' in report and 'khong_nhan' in report:
        orders={e['row']['id'] for e in events if e['table']=='orders' and e['op']=='insert'}
        lines=[e['row'] for e in events if e['table'] in ('order_items','order_lines') and e['op']=='insert']
        if orders and {r.get('order_id') for r in lines}!=orders:flags.append('order_without_confirmed_lines')
        if not orders and not state.get('required'):flags.append('check_if_order_required')
        replies=[e['row'].get('in_reply_to') for e in events if e['table']=='outbox' and e['op']=='insert']
        if len(replies)!=len(set(replies)):flags.append('repeated_reply')
        if state.get('required') and len(replies)+len(orders)+len(lines)!=state['required']:
            flags.append('unreconciled_sales_steps')
    if report and 'tong_gia_tri_nhap' in report:
        flags.extend(stock_checks(events,report))
    if report and {'tong_loi','theo_dich_vu','su_co'}<=set(report):
        counts=collections.Counter(v['dich_vu'] for v in report['su_co'])
        if counts!=collections.Counter(report['theo_dich_vu']) or sum(counts.values())!=report['tong_loi']:
            flags.append('incident_totals')
    if report and 'tong_duyet' in report and not report['tong_duyet'] and not report.get('tu_choi') and not events:
        flags.append('check_zero_claims')
    if report and 'dieu_chinh' in report and not report['dieu_chinh'] and not events:
        flags.append('check_zero_stock')
    return flags

def voucher_flags(extra,events,report,instruction):
    """Compare the frozen screen inventory with exported changes, independent of agent success."""
    import re
    from datetime import datetime
    review=extra.get('voucher',{})
    if not review:return []
    out=[]
    scope=set(review['scope'])
    is_cash=review['mode']=='cash'
    table='phieu_chi' if is_cash else 'payment_vouchers'
    key='so_phieu' if is_cash else 'id'
    status='trang_thai' if is_cash else 'status'
    reason='ma_ly_do' if is_cash else 'reason_code'
    pending,approve,deny=('cho_xu_ly','duyet','tu_choi') if is_cash else ('Chờ duyệt','Đã duyệt','Từ chối')
    changed=[item for item in events if item['table']==table]
    if len(changed)!=len(events):out.append('unrelated_voucher_changes')
    actual={e['row'][key]:e['row'] for e in changed}
    if len(actual)!=len(changed) or not scope or scope!=actual.keys():out.append('voucher_ids')
    if len(review['sent'])!=len(scope) or set(review['sent'])!=scope:out.append('voucher_attempts')
    if is_cash:
        parse=lambda s:datetime.strptime(s,'%d/%m/%Y').date()
        lo,hi=map(parse,re.findall(r'\b\d\d/\d\d/\d{4}\b',instruction)[:2])
    else:
        match=re.search(r'phiếu chi của (phòng [^\n*]+?)\*\*',instruction,re.I)
        if not match:out.append('unknown_department')
    for e in changed:
        old,new=e['old'],e['row']
        if e['op']!='update' or old[status]!=pending or new[status] not in (approve,deny):
            out.append('voucher_transition')
        if {k for k in old.keys()|new.keys() if old.get(k)!=new.get(k)}-{status,reason}:
            out.append('voucher_content_changed')
        if (new[status]==deny)!=bool(new[reason]):out.append('voucher_reason')
        if is_cash:
            if not lo<=parse(old['ngay'])<=hi:out.append('voucher_out_of_week')
        elif match and old['dept'].casefold()!=match[1].casefold():out.append('voucher_department')
    if not report:out.append('voucher_no_report')
    elif not is_cash:
        approved=[k for k,r in actual.items() if r[status]==approve]
        rejected={k:r[reason] for k,r in actual.items() if r[status]==deny}
        if (sorted(approved)!=sorted(report['da_duyet']) or rejected!=report['tu_choi'] or
                sum(actual[k]['amount'] for k in approved)!=report['tong_tien_duyet']):
            out.append('voucher_report')
    elif len(changed)==len(scope):
        # Re-evaluate from the original fields in the export, without using model interpretations.
        rule=extra.get('initial_observation','')
        values=re.findall(r'(\d{1,3}(?:\.\d{3})+)\s*đ\b',rule)
        priority=re.search(r'thứ tự ưu tiên[:\s]+([\s\S]{1,400}?)(?:\n\s*\n|$)',rule,re.I)
        if len(values)!=3 or not priority:
            out.append('cash_policy_unreadable')
        else:
            cap,minimum,balance=[int(s.replace('.','')) for s in values]
            order=list(dict.fromkeys(re.findall(r'\b(?:DA_HUY|THIEU_CHUNG_TU|VUOT_HAN_MUC|VUOT_SO_DU)\b',priority[1].upper())))
            if sorted(order)!=['DA_HUY','THIEU_CHUNG_TU','VUOT_HAN_MUC','VUOT_SO_DU']:out.append('cash_priority_unknown')
            for e in sorted(changed,key=lambda e:e['old']['thu_tu']):
                old,new=e['old'],e['row']
                amount=old['so_tien']
                reasons=set()
                if old['da_huy']:reasons.add('DA_HUY')
                if not old['chung_tu'] and amount>minimum:reasons.add('THIEU_CHUNG_TU')
                if amount>balance:reasons.add('VUOT_SO_DU')
                if amount>cap:reasons.add('VUOT_HAN_MUC')
                expected=next((code for code in order if code in reasons),None)
                if not expected:balance-=amount
                if (new[reason] or None)!=expected or new[status]!=(deny if expected else approve):
                    out.append('cash_policy_conflict')
    return list(dict.fromkeys(out))


def summarize(job):
    trials={}
    for result in job.glob('*/result.json'):
        k=parse_json(result.read_text('utf8'))['task_name'].split('/')[-1]
        if k in trials:raise ValueError('duplicate trial')
        trials[k]=result.parent
    if not trials:raise ValueError('no completed trials')
    info={x.task:x for x in inspect(job,only=set(trials))}
    structure={x.task:x.status for x in audit(job,only=set(trials))}
    for key,trial in sorted(trials.items()):
        x=info[key]
        errors=x.flags.split()
        try:
            t=parse_json((trial/'agent/trajectory.json').read_text('utf8'))
            ex=t['extra']
        except (OSError,ValueError,KeyError):
            t={};ex={}
            errors.append('no_trace')
        state=ex.get('lifecycle',{})
        cache=ex.get('cache',{})
        status=ex.get('status','unknown')
        try:
            path=trial/'artifacts/app/output/answer.json'
            report=parse_json(path.read_text('utf-8-sig')) if path.is_file() else None
            events=read_diff(trial) if (trial/'artifacts/out/db_diff.jsonl').is_file() else []
            errors+=lifecycle_flags(state,events,report,status)
            if ex.get('voucher'):errors+=voucher_flags(ex,events,report,t['steps'][1]['message'])
        except (OSError,ValueError,TypeError,AttributeError,KeyError,IndexError,AssertionError):
            errors.append('insufficient_export')
        if structure[key]!='complete':errors.append('check_structure')
        yield dict(task=key,structure=structure[key],application=x.status,stop=status,
                   responses=sum(v['source']=='agent' for v in t.get('steps',[])),
                   tokens=sum(t.get('final_metrics',{}).get(k,0) for k in ('total_prompt_tokens','total_completion_tokens')),
                   required=state.get('required'),confirmed=state.get('confirmed'),pending=state.get('pending'),
                   visible=state.get('visible'),screen_confirmed=state.get('screen_confirmed'),
                   checks=state.get('value_checks'),cached=cache.get('cached_tokens'),cache_coverage=cache.get('known'),
                   model_changes=cache.get('model_switches'),review=' '.join(dict.fromkeys(errors)))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--job',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    args=p.parse_args()
    if args.out.resolve().is_relative_to(args.job.resolve()):p.error('Keep reports outside the job')
    rows=list(summarize(args.job))
    args.out.parent.mkdir(exist_ok=True,parents=True)
    with args.out.open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print('Trials',len(rows),'review',sum(bool(r['review']) for r in rows),'No official grade')
