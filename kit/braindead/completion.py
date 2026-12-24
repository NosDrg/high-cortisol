"""Completion contract shared by guided and fallback tools. No task IDs or stored answers."""
from __future__ import annotations
import re
from .lifecycle import encode
from .report_shape import strict_json

def requires_receipt(env,gui):
    if not any(p.lower().endswith('.json') for p in env.artifacts):return False
    task=' '.join(env.task.casefold().split())
    if not (gui or '/app/.session' in task or 'trên web' in task or getattr(env,'web_helper',False)
            or re.search(r'https?://[\w.-]+\.local\b',task)):return False
    return bool(re.search(r'\b(?:xử lý|lập phiếu|phê duyệt|duyệt|từ chối|thanh toán|nhập kho|kiểm kê|gửi|trả lời|đổi giá|'
                          r'cập nhật|điều chỉnh|lưu thay đổi|hoàn tiền|khuyến mãi|mã giảm giá|đóng phiếu|'
                          r'tạo (?:một )?(?:đơn|phiếu)|đặt hàng|approve|reject|submit|refund|reply|update|create order)\b',task)
                or set(env.report_keys)&{'phieu_chi','da_duyet','gia_lech','khach_hang','da_doi_gia_ban','dieu_chinh',
                                         'chenh_lech','so_phieu_tu_choi','yeu_cau','tong_duyet','so_don_duyet'})

def source_ids(wf):
    data=getattr(wf,'data',None)
    if not isinstance(data,dict):return {}
    table={'match':('vouchers','phieu_chi'),'warranty':('requests',getattr(getattr(wf,'contract',None),'outer','yeu_cau'))}
    if getattr(wf,'kind',None) not in table:return {}
    src,dest=table[wf.kind]
    return {dest:set(data[src])} if data.get(src) else {}

def matches_scope(book,obj):
    if not isinstance(obj,dict):return False
    if book.seen_pending:
        rows=obj.get('phieu_chi')
        if not isinstance(rows,dict) or not book.seen_pending<=rows.keys():return False
    for key,ids in book.required_ids.items():
        if not isinstance(obj.get(key),dict) or set(obj[key])!=ids:return False
    return True

def exact(text,ident):
    return bool(re.search(r'(?<![\w-])'+re.escape(ident)+r'(?![\w-])',text))

def note_pending(book,text):
    """A visible subset is a lower bound. Keep it across paging and subsequent writes."""
    from .report_shape import pending_department
    if 'phieu_chi' not in book.task:return
    dept=pending_department(book.task)
    if not dept:return
    for line in text.splitlines():
        if not line.startswith('Dòng phiếu\t'):continue
        cells=[re.sub(r'^[^\w]+','',x).strip() for x in line.split('\t')[1:]]
        ids=[x for x in cells if re.fullmatch(r'PC-\d+',x)]
        if dept in cells and 'Chờ duyệt' in cells and len(ids)==1:book.seen_pending.add(ids[0])

def evidence_problem(book,obj,observations,writes):
    """Cheap necessary conditions. The separate reviewer must still reconstruct all values."""
    if not matches_scope(book,obj):return 'Phạm vi khác danh sách nguồn.'
    if {'gia_lech','khong_nhan'}<=obj.keys():
        # These two lists can legitimately be empty. They say nothing about
        # a saved order. Only the line-level reader can certify this report.
        if book.expected is None or book.refresh() or book.interrupted:
            return 'Chưa đối chiếu chính xác mã hàng, số lượng và đơn giá từng dòng trên chi tiết đơn.'
    text='\n'.join(observations)
    if not text.strip():return 'Thiếu bản đọc mới từ ứng dụng.'
    if book.refresh():
        # A transferred plan is still binding. Require each referenced ID, not just the count.
        if not writes:return 'Chưa có giao dịch cho phạm vi đang theo dõi.'
        for key in book.refresh():
            parts=key.split('/')
            required=[parts[0]]
            if len(parts)>1:
                if parts[1]=='line':required.append(parts[-1])
                if parts[1]=='reply':required.append(str(book.items[key]))
            if not all(exact(text,k) for k in required):
                return 'Thiếu trạng thái sau lưu của '+key
    if 'phieu_chi' in obj:
        rows=obj['phieu_chi']
        if not isinstance(rows,dict):return 'Thiếu bảng quyết định.'
        if rows and not writes:return 'Chưa có giao dịch nào cho các phiếu khai đã xử lý.'
        if len(rows)>writes:return 'Chưa đủ lần ghi cho từng phiếu đã kê khai.'
        for key,row in rows.items():
            if not isinstance(row,dict) or row.get('status') not in ('Đã duyệt','Từ chối'):
                return 'Trạng thái không xác định.'
            # A marker in a different row, a draft or a free-form agent note is not a receipt.
            lines=[v for v in text.splitlines() if exact(v,key) and
                   not (set(re.findall(r'\bPC-\d+\b',v))-{key})]
            flags={s.casefold() for v in lines for s in re.findall(r'(?i)\b(?:Đã duyệt|Từ chối|Chờ duyệt)\b',v)}
            if flags!={row['status'].casefold()}:
                return 'Chưa thấy trạng thái đã lưu của '+key
            reason=row.get('reason_code')
            if row['status']=='Từ chối':
                if not isinstance(reason,str) or not reason.strip() or not any(exact(v,reason) for v in lines):
                    return 'Thiếu lý do của '+key
                if not re.search(r'(?i)đã gửi|trả lời thư|in reply to|sent mail',text):
                    return 'Cần đối chiếu thư đi sau khi từ chối.'
            elif reason is not None:return 'Phiếu được duyệt còn mã từ chối.'
    if not writes and any(obj.get(k) for k in ('dieu_chinh','da_doi_gia_ban','da_duyet','yeu_cau','khach_hang','de_xuat','hop_le')):
        return 'Chưa có giao dịch tương ứng với báo cáo.'
    if book.required_mail and (not writes or not re.search(r'(?i)đã gửi|trả lời thư|in reply to|sent mail',text)):
        return 'Chưa có bằng chứng thư đã gửi.'
    return ''

def reread_matches(raw,observed):
    try:return encode(strict_json(raw))==encode(strict_json(observed))
    except (ValueError,TypeError,RecursionError):return False
