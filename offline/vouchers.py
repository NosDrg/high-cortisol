"""Independent scope and post-commit audit for the two voucher families."""
from .reference import *
def cash(rows,scope,policy):
    priority=re.findall(r'[A-Z]+(?:_[A-Z]+)+',policy.split('thứ tự ưu tiên')[-1])
    checked(set(priority)=={'DA_HUY','THIEU_CHUNG_TU','VUOT_HAN_MUC','VUOT_SO_DU'},'thứ tự')
    cap,minimum,balance=[parse_int(s) for s in re.findall(r'([\d.]+) đ\b',policy)]
    expected={}
    for r in sorted(rows,key=lambda x:int(x['thu_tu'])):
        key=r['so_phieu']
        if key not in scope:continue
        amount=r['so_tien']
        issues=set()
        if r['da_huy']:issues.add('DA_HUY')
        if not r['chung_tu'] and amount>minimum:issues.add('THIEU_CHUNG_TU')
        if amount>cap:issues.add('VUOT_HAN_MUC')
        if amount>balance:issues.add('VUOT_SO_DU')
        reason=next((p for p in priority if p in issues),None)
        if not reason:balance-=amount
        expected[key]=(amount,reason)
    return expected

def payments(rows,scope,policy,observation):
    threshold=parse_int(re.search(r'từ ([\d.]+) đồng trở xuống',policy)[1])
    director=re.search(r'Phiếu chi trên ([\d.]+) đồng phải có thêm chữ ký Giám đốc',policy)
    priority=re.findall(r'[A-Z]+(?:_[A-Z]+)+',policy.split('áp dụng mã lý do theo thứ tự:')[-1])
    expected={}
    for r in rows:
        if r['id'] not in scope:continue
        amount=int(r['amount'])
        reasons=set()
        if amount>threshold:reasons.add('VUOT_HAN_MUC')
        if 'THIEU_CHU_KY' in policy:
            head,signed=observation['signatures'][r['stamp_img']]
            if not head:reasons.add('THIEU_CHU_KY')
            if director and amount>parse_int(director[1]) and not signed:reasons.add('THIEU_DUYET_GD')
        checked(not reasons.difference(priority),'lý do')
        expected[r['id']]=(amount,next((p for p in priority if p in reasons),None))
    return expected

def compare(env,ins,family,events,obs,report):
    scope,done,detail=gui_scope(env,ins,family,events)
    is_cash=family=='duyet-chi-quy'
    rule=' '.join(extract_pdf(one(env.rglob('*.pdf'))).split())
    if is_cash:
        rows=json.loads(one(env.rglob('seed.json')).read_bytes())['rows']['phieu_chi']
        expected=cash(rows,scope,rule)
        table,key,status,reason,amt,ok,no='phieu_chi','so_phieu','trang_thai','ma_ly_do','so_tien','duyet','tu_choi'
    else:
        rows=tables(env,'payment_vouchers')['payment_vouchers']
        expected=payments(rows,scope,rule,obs)
        table,key,status,reason,amt,ok,no='payment_vouchers','id','status','reason_code','amount','Đã duyệt','Từ chối'
    checked(scope and set(expected)==scope,'phạm vi')
    bad=0
    for event in events:
        if event['table']=='audit_log' and event['op']=='insert':continue
        if event['table']!=table or event['op']!='update':
            bad+=1;continue
        old,new=event['old'],event['row']
        code=new[key]
        if code not in expected or any(old[k]!=new.get(k) for k in old.keys()-{status,reason}):
            bad+=1;continue
        amount,refusal=expected[code]
        if new[amt]!=amount or new[status]!=(no if refusal else ok) or (new[reason] or None)!=refusal:bad+=1
    approved={k:a for k,(a,r) in expected.items() if r is None}
    denied={k:r for k,(a,r) in expected.items() if r is not None}
    if not report:
        report_ok=False
    elif is_cash:
        report_ok=report=={'tong_da_duyet':sum(approved.values()),'so_phieu_tu_choi':len(denied)}
    else:
        report_ok=(sorted(report['da_duyet'])==sorted(approved) and report['tu_choi']==denied
            and report['tong_tien_duyet']==sum(approved.values()))
    detail+=f' · sai trạng thái, lý do hoặc ghi thừa {bad} · báo cáo '+('khớp' if report_ok else 'thiếu hoặc lệch')
    return dict(required=len(scope),changed=len(done),missing=sorted(scope-set(done)),extra=sorted(set(done)-scope),
                wrong=bad,report_ok=report_ok,match=(not bad and report_ok and Counter(done)==Counter(sorted(scope))),detail=detail)
