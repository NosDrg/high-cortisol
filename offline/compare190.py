"""Compare local synthetic runs to the previously audited references, never model scores."""
from pathlib import Path
from collections import Counter
import hashlib,json,os,sys,shutil
ROOT=Path(__file__).resolve().parents[1]
work=ROOT/'scratch-gui'
dest=ROOT/'reports/verified190'
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def compare(name,data,ref):
    obj=data['output']
    if name=='inventory':
        assert obj==ref and sorted(data['receipts'])==sorted(x['ma_hang'] for x in ref['dieu_chinh'])
    elif name=='backup':assert obj['files']==ref['sha256'] and obj['report']==ref['bao_cao']
    elif name=='logs':
        for key in ('su_co','khoang_thieu'):
            as_set=lambda a:Counter(json.dumps(x,sort_keys=True) for x in a[key])
            assert as_set(obj)==as_set(ref)
        assert {**obj,'su_co':ref['su_co'],'khoang_thieu':ref['khoang_thieu']}==ref
    elif name=='viewer':
        tr=read(work/name/'trajectory.json')
        steps=tr['steps']
        tool=next(x for x in steps if x.get('extra',{}).get('phase')=='viewer_draft')['tool_calls'][0]
        result=json.loads(tool['arguments']['decision_json'])['values']
        real=ref['can_luu']
        assert result==[real['mat_hang_thieu'],str(real['so_luong_thieu']),str(real['so_tien_thanh_toan'])]
        data['mock_draft']=result
        data['manual_check']='Inspect saved screen. The simulated reviewer alone does not prove the form was saved.'
    elif name=='stores':
        assert obj[0]==['Cửa hàng','Tổng tiền'] and len(obj)==len(ref)+1 and dict(obj[1:])==ref
    else:
        assert obj==ref['bao_cao']
        keys=[k.split(' ',1)[1] for k in data['steps'] if k.startswith('readback ')]
        if name in ['profiles','supplier']:assert sorted(keys)==sorted(ref['thu_can_gui']+ref['dong'])
        if name=='credit':assert sorted(keys)==sorted(obj['da_duyet']+list(obj['tu_choi']))
        if name=='travel':
            assert data['observed']=={k:(x['reason_code'] or x['approved_amount']) for k,x in ref['can_luu'].items()}
    assert data.get('mock_calls',0)<=24
    if name!='inventory':assert data['steps'][-1]=='verified'
def main():
    src=Path(os.environ.get('BD_AUDIT_SOURCE','D:/VNPT-Track2-2026'))/'probe-1.8.9-twelve/reports/kiem-chung-12-bai/verified.json'
    x=read(src)
    refs={row['task']:row for row in x['results'] if not row['verified']}
    assert len(refs)==9 and x['verified']==3 and x['threshold']==11
    evidence={}
    for name in ('inventory','backup','logs','viewer','stores','profiles','supplier','travel','credit'):
        folder=work/name
        data=read(folder/'check.json')
        row=refs.pop(data['task'])
        compare(name,data,row['reference'])
        dst=dest/name
        dst.mkdir(parents=True,exist_ok=True)
        images={}
        for i in range(1,data.get('screens',0)+1):
            p=folder/(f'{i:02}.jpg' if name=='viewer' else f'{i:02}.png')
            shutil.copyfile(p,dst/p.name)
            images[p.name]=digest(dst/p.name)
        data.update(previous=row['detail'],screens_sha256=images)
        (dst/'evidence.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
        evidence[name]=dict(task=data['task'],source='mock transcription and review, isolated Docker operations',
            result=digest(dst/'evidence.json'),screens=len(images))
        print(name,'reference matched',len(images),'screens')
    assert not refs
    index=dict(version='1.9.0',old_audit_sha256=digest(src),cases=evidence,real_api_calls=0,
               official_score=None,real_12_result=None,notice='Diagnostic replay only. Never combine with previous API runs.')
    (dest/'index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2)+'\n','utf8')
if __name__=='__main__':main()
