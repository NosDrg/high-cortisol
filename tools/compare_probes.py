"""Compare matched task IDs, never alter trials and never combine outputs."""
from pathlib import Path
import argparse, csv, json
from collections import Counter
from coverage_report import audit, write_report
from inspect_changes import inspect, write_report as write_changes
from metrics import read, first_exception, count_tokens


def summarize(job, ids, save=None):
    rows = {r.task:r for r in audit(job,only=ids)}
    events = {r.task:r for r in inspect(job,only=ids)}
    assert set(rows)==ids==set(events)
    if save:
        write_report(job,save,list(rows.values()))
        write_changes(job,save,list(events.values()))
    metadata = {}
    for f in job.glob('*/result.json'):
        m=read(f)
        if not m or not m.get('finished_at'):continue
        key=str(m.get('task_name')).rsplit('/',1)[-1]
        if key not in ids or rows[key].trial not in ('finished','error'):continue
        assert key not in metadata and not f.parent.is_symlink()
        trace=read(f.parent/'agent'/'trajectory.json') or {}
        st=[s for s in trace.get('steps',[]) if s.get('source')=='agent']
        e=first_exception(m)
        status=str(e.get('exception_type','error')).split('.')[-1] if e else trace.get('extra',{}).get('status','unknown')
        gui400=sum('Desktop HTTP 400' in str(s.get("observation","")) for s in st)
        metadata[key]=(status,len(st),sum(v or 0 for v in count_tokens(trace,m)),gui400)
    if set(metadata)!=ids:raise ValueError("Có bài chưa xong hoặc không hợp lệ.")
    return rows, events, metadata


def describe(r, ev):
    if r.trial!='finished':return 'Lỗi lượt chạy'
    if r.kind=='gui':
        return f'Lưu {r.checked}/{r.required} trường'
    if r.status=='none':return 'Chưa có đầu ra'
    if r.status=='partial':return 'Thiếu một phần đầu ra'
    if r.status=='review':
        if 'empty_collections' in r.detail:return 'Chỉ có danh sách hoặc đối tượng rỗng'
        if 'schema' in r.detail:return 'Sai trường hoặc kiểu dữ liệu'
        return 'Cần kiểm tra nội dung'
    if ev.status=='files_only':return 'Đủ cấu trúc tệp'
    if ev.status=='unverified':return 'Chưa kiểm tra được ứng dụng'
    if ev.flags:return 'Cần đối chiếu thay đổi'
    if ev.db_rows==0:return 'Đủ cấu trúc, chưa thấy thay đổi ứng dụng'
    return 'Đủ cấu trúc, có thay đổi ứng dụng'


def stats(group):
    rows, events, meta = group
    f=[r for r in rows.values() if r.kind=='file']
    g=[r for r in rows.values() if r.kind=='gui']
    full=[r for r in f if r.present==r.required]
    ok=[r for r in f if r.status=='complete']
    return {
        "Có dữ liệu ở đủ đường dẫn":f'{len(full)}/{len(f)}' if f else '—',
        "Qua kiểm tra cấu trúc tệp":f'{len(ok)}/{len(f)}' if f else '—',
        "Đủ trường trong ứng dụng":f'{sum(r.status=="complete" for r in g)}/{len(g)}' if g else '—',
        "Số trường có dữ liệu":f'{sum(r.checked for r in g)}/{sum(r.required for r in g)}' if g else '—',
        "Có thay đổi ngoài nhật ký ở bài cần JSON và ứng dụng":f'{sum(bool(ev.db_rows) for ev in events.values())}/{sum(ev.db_rows is not None for ev in events.values())}',
        "Đủ tệp theo cấu trúc hoặc đủ trường":f'{sum(r.status=="complete" for r in rows.values())}/{len(rows)}',
        "Lượt báo lỗi":sum(r.trial=='error' for r in rows.values()),
        "Lượt hết bước":sum(m[0]=='step_budget' for m in meta.values()),
        "Số thao tác báo Desktop HTTP 400":sum(m[3] for m in meta.values()),
        "Token ghi nhận":f'{sum(m[2] for m in meta.values()):,}'.replace(',','.')
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only",type=Path,required=True)
    parser.add_argument("--base",type=Path,required=True)
    parser.add_argument("--job",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    ids={s.strip() for s in a.only.read_text("utf-8-sig").splitlines() if s.strip()}
    assert 0<len(ids)<100 and a.base.resolve()!=a.job.resolve()
    for folder in [a.base,a.job]:
        if a.out.resolve().is_relative_to(folder.resolve()):raise ValueError("Out must be external.")
    base=summarize(a.base,ids,a.out/'before')
    current=summarize(a.job,ids,a.out/'after')
    bs,cs=stats(base),stats(current)
    before,after=a.base.name,a.job.name
    lines=[f'# Đối chiếu {len(ids)} bài từng thiếu đầu ra','',
           f'Hai cột dùng cùng {len(ids)} mã bài. Mỗi lượt được kiểm tra riêng. Các bài được chọn vì từng thiếu đầu ra, nên không dùng tỷ lệ của mẫu này để dự báo 100 bài hoặc điểm thi.',
           '',f'| Chỉ tiêu | {before} | {after} |','|---|---:|---:|']
    lines += [f'| {k} | {bs[k]} | {v} |' for k,v in cs.items()]
    lines += ['','Kiểm tra cấu trúc gồm trường JSON, dòng CSV, dữ liệu XLSX và tệp con trong thư mục. Danh sách rỗng có thể đúng theo đề nhưng cần kiểm chứng. Giá trị 0 có thể qua kiểm tra cấu trúc. Với biểu mẫu, chỉ tính trường thực sự có giá trị sau khi lưu. Chưa xác minh đáp án nghiệp vụ hay điểm chấm.',
              '','[Chi tiết từng đường dẫn](after/coverage.csv) · [Đối chiếu thay đổi ứng dụng](after/changes.csv) · [So sánh từng mã](comparison.csv)',
              '','| Mã bài | Kết quả kiểm tra lượt sau | Bước |','|---|---|---:|']
    with (a.out/'comparison.csv').open('w',newline='',encoding='utf-8-sig') as f:
        out=csv.writer(f)
        out.writerow(['Mã bài',before,after,'Đường dẫn hoặc trường cần có','Có dữ liệu','Qua kiểm tra','Dòng thay đổi ứng dụng','Dấu hiệu','Kết thúc','Bước','Token','HTTP 400 GUI'])
        for k in sorted(ids):
            r,ev,info=[x[k] for x in current]
            note=describe(r,ev)
            out.writerow([k,describe(base[0][k],base[1][k]),note,r.required,r.present,r.checked,ev.db_rows,ev.flags,*info])
            lines.append(f'| {k} | {note} | {info[1]} |')
    (a.out/'comparison.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print('\n'.join(lines[4:16]))


if __name__=='__main__':
    main()
