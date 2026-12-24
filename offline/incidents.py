"""Read immutable log files as data and compare full incident/gap multisets."""
import gzip, re, json, shlex
from collections import defaultdict, Counter
from datetime import datetime, timezone, timedelta
from .reference import checked, tree

VN=timezone(timedelta(hours=7))

def decode(line):
    if line.startswith('{'):
        x=json.loads(line)
        stamp,offset=x['timestamp'],x['tz']
        level,service,code=x['severity'],x['service'],x['err_code']
    elif line.startswith('ts='):
        x=dict(part.split('=',1) for part in shlex.split(line))
        stamp,offset=x['ts'].replace('-','/'),x['tz']
        level,service,code=x['level'],x['svc'],x.get('err')
    elif line.startswith('['):
        stamp,rest=line[1:].split('] ',1)
        stamp,offset=stamp.rsplit(' ',1)
        level,service,*rest=rest.split()
        code=rest[0].strip('()') if rest else None
    else:
        ts,level,service,*rest=line.split()
        dt=datetime.fromisoformat(ts)
        checked(dt.tzinfo is not None,"múi giờ")
        return dt.astimezone(VN),level,service,rest[0].strip('[]') if rest else None
    dt=datetime.strptime(stamp+' '+(' +0000'.strip() if offset in ('Z','UTC') else offset),'%d/%m/%Y %H:%M:%S %z')
    return dt.astimezone(VN),level,service,code

def compute(lines,day,aliases,maintenance,switches):
    seen=defaultdict(set)
    incidents=[]
    for line in lines:
        if not line.strip() or line.startswith((' ','\t')):continue
        dt,level,raw,code=decode(line)
        if dt.date().isoformat()!=day:continue
        service=aliases.get(raw,raw)
        for key,when,dst in sorted(switches,key=lambda t:t[1]):
            if raw==key and dt>=datetime.fromisoformat(when).replace(tzinfo=VN):service=dst
        seen[service].add(dt.hour)
        if level=='ERROR' and '[PROBE]' not in line and dt.hour not in maintenance.get(service,[]):
            checked(code and re.fullmatch(r"ERR-\d+",code),"mã lỗi")
            incidents.append((service,code,dt.strftime('%Y-%m-%d %H:%M:%S')))
    gaps=[]
    for service,hours in seen.items():
        start=None
        for h in range(25):
            if h<24 and h not in hours and h not in maintenance.get(service,[]):
                if start is None:start=h
            elif start is not None:
                if h-start>=2:gaps.append((service,f'{day} {start:02d}:00',f'{day} {h-1:02d}:00'))
                start=None
    return incidents,gaps

def compare(folder,app,instruction,r,notes):
    day=re.search(r'\d{4}-\d\d-\d\d',instruction)[0]
    logs=folder/'logs'
    checked(tree(logs)==tree(app/'logs') and bool(tree(logs)),"thiếu tệp nhật ký")
    paths=sorted(p for p in logs.rglob('*') if p.is_file())
    lines=[]
    for p in paths:
        data=gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes()
        lines.extend(data.decode('utf-8-sig').splitlines())
    expected,gaps=compute(lines,day,**notes)
    reported=[(v['dich_vu'],v['ma_loi'],v['thoi_diem_vn']) for v in r['su_co']]
    reported_gaps=[(v['dich_vu'],v['tu_gio_vn'],v['den_gio_vn']) for v in r['khoang_thieu']]
    ok=(day==r['ngay_bao_cao'] and len(expected)==r['tong_loi'] and
        Counter(reported)==Counter(expected) and Counter(reported_gaps)==Counter(gaps) and
        dict(Counter(item[0] for item in expected))==r['theo_dich_vu'])
    return ok,(f'{len(paths)} tệp, UTC+7 · sự cố đã ghi/tính lại {len(reported)}/{len(expected)}, '
      f'trùng cả dịch vụ, mã và giờ {(Counter(reported)&Counter(expected)).total()}, '
      f'khoảng thiếu {len(reported_gaps)}/{len(gaps)} · '
      +', '.join(f'{k}={v}' for k,v in sorted(Counter(row[0] for row in expected).items())))
