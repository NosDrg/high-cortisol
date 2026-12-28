"""Match visible voucher rows to the current task and recompute decisions from the current policy."""
from __future__ import annotations
import re
from .desk import plain, point, row_targets

def limits(policy):
    text=plain(policy)
    def money(pattern):
        match=re.findall(pattern,text)
        if len(match)!=1:raise ValueError('Quy chế thiếu mốc duy nhất')
        return int(re.sub(r'[.,]','',match[0]))
    cap=money(r'han muc mot phieu chi tien mat\s*:\s*([\d.]+)\s*d')
    minimum=money(r'so tien tren\s*([\d.]+)\s*d phai kem')
    cash=money(r'so du quy tuan nay la\s*([\d.]+)\s*d')
    order=re.search(r'thu tu uu tien[:\s]+([\s\S]{1,400}?)(?:\n\s*\n|$)',text)
    if not order or 'theo thu tu nop' not in text or 'dung bang han muc van hop le' not in text:
        raise ValueError('Cần quy chế thứ tự nộp và hạn mức')
    raw_labels=re.findall(r'\b(?:THIEU_CHUNG_TU|VUOT_HAN_MUC|DA_HUY|VUOT_SO_DU)\b',order[1].upper())
    labels=list(dict.fromkeys(raw_labels))
    if len(labels)!=4 or set(labels)!={'THIEU_CHUNG_TU','VUOT_HAN_MUC','DA_HUY','VUOT_SO_DU'}:
        raise ValueError('Cần đủ bốn lý do và thứ tự áp dụng')
    return cap,minimum,cash,labels


def cash_plan(policy,scope,details):
    """The model transcribes observations. Amounts and eligibility are derived locally."""
    cap,minimum,cash,labels=limits(policy)
    if not isinstance(details,dict) or set(details)!=set(scope):raise ValueError('Thiếu chứng từ đúng tuần')
    positions=set()
    queue=[]
    for key,record in details.items():
        if not isinstance(record,list) or len(record)!=4:raise ValueError('Cần bốn trường trên từng phiếu')
        position,amount,attached,cancelled=record
        if type(position)!=int or position<1 or position in positions:raise ValueError('Kiểm tra thứ tự nộp từng phiếu')
        if type(amount)!=int or amount!=scope[key]:raise ValueError('Đối chiếu lại số tiền với bảng và chứng từ')
        if type(attached)!=bool or type(cancelled)!=bool:raise ValueError('Cần xác nhận chứng từ và dấu hủy')
        positions.add(position)
        queue.append((position,key,amount,attached,cancelled))
    result={}
    for _,key,amount,attached,cancelled in sorted(queue):
        failures=dict(THIEU_CHUNG_TU=amount>minimum and not attached,VUOT_HAN_MUC=amount>cap,
                      DA_HUY=cancelled,VUOT_SO_DU=amount>cash)
        reason=next((key for key in labels if failures[key]),'APPROVE')
        if reason=='APPROVE':cash-=amount
        result[key]=reason
    return result

def decisions(values,scope,reasons):
    if not isinstance(values,dict) or set(values)!=set(scope):raise ValueError('Phải đủ mỗi mã trong phạm vi một lần')
    if any(not isinstance(v,str) or v not in {'APPROVE',*reasons} for v in values.values()):
        raise ValueError('Sai mã quyết định')
    return values

def make_report(scope,result,kind):
    if not scope or set(result)!=set(scope):raise ValueError('Còn phiếu chưa xác nhận')
    approved=[key for key in scope if result[key]=='APPROVE']
    denied={key:result[key] for key in scope if key not in approved}
    amount=sum(scope[key] for key in approved)
    if kind=='cash':
        return dict(tong_da_duyet=amount,so_phieu_tu_choi=len(denied))
    return dict(da_duyet=approved,tu_choi=denied,tong_tien_duyet=amount)


def require(condition,description):
    if not condition:raise ValueError(description)


def amount(line):
    values=re.findall(r'(?<![\d-])(?:-)?\d{1,3}(?:[.,]\d{3})+(?!\d)',line)
    require(len(values)==1,'Không xác định duy nhất số tiền')
    return int(re.sub('[.,]','',values[0]))


def same_line(rows,y):
    return [(x,b,t) for x,b,t in rows if abs(y-b)<9]



def page_links(rows):
    anchors=[(x,y) for x,y,s in rows if x<160 and 100<y<680 and plain(s)=='trang']
    if len(anchors)!=1:return {}
    a,b=anchors[0]
    links={int(t):(x,y) for x,y,t in rows if a<x<500 and abs(y-b)<4 and re.fullmatch('[1-9][0-9]?',t)}
    return links if 1 in links and 2 in links and links[1][0]<links[2][0] else {}


def short_status(value):
    found=re.fullmatch(r'\W*(cd|dd|tc)\s*[v∨⌄]?\W*',plain(value))
    return found[1] if found else ''


def glyph_mask(rgb,width,height,*,selected):
    """Read only text pixels. In the focused X11 field the glyphs are white on blue."""
    require(len(rgb)==3*width*height,'Ảnh ô chọn bị thiếu')
    points=set()
    for y in range(height):
        for x in range(width):
            idx=(width*y+x)*3
            r,g,b=rgb[idx:idx+3]
            if (r>152 and r!=217 and b>173) if selected else (r<111 and g<111 and b<111):
                points.add((x,y))
    if len(points)<55:return set()
    xmin=min(x for x,y in points)
    ymin=min(y for x,y in points)
    return {(x-xmin,y-ymin) for x,y in points}


def recognize_choice(samples,actual):
    if not actual or len(samples)<2 or any(not s for s in samples.values()):return None
    scores=sorted(((len(a&actual)/len(a|actual),key) for key,a in samples.items()),reverse=True)
    return scores[0][1] if scores[0][0]>=.73 and scores[0][0]-scores[1][0]>=.23 else None


def observed_payments(rows,dept):
    """Map each visible code to its status if it belongs to this department."""
    found={}
    for x,y,key in rows:
        if not (x<165 and 94<y<685 and re.fullmatch(r'PC-\d+',key)):continue
        cells=[plain(t) for a,b,t in same_line(rows,y)]
        status=''
        if plain(dept) in cells:
            statuses={short_status(s) or s for s in cells if short_status(s) or s in ('da duyet','cho duyet','tu choi')}
            require(len(statuses)<=1,'Hai trạng thái trên một dòng')
            if statuses:status=statuses.pop()
        found[key]=status
    return found


def visible_conflicts(rows,decisions):
    """Never accept a planned action when a fresh table still contradicts it."""
    conflict=set()
    for x,y,key in rows:
        if not (x<170 and 92<y<685 and key in decisions):continue
        cells=[plain(s).strip(" |'") for a,b,s in same_line(rows,y) if a>550]
        for value in cells:
            code=short_status(value) or {'da duyet':'dd','cho duyet':'cd','tu choi':'tc'}.get(value)
            if code and code!=('dd' if decisions[key]=='APPROVE' else 'tc'):conflict.add(key)
    return sorted(conflict)


def payment_rows(rows,dept):
    targets=row_targets(rows,dept)
    require(1<=len(targets)<=5,'Cần phạm vi rõ trên một màn hình')
    result={}
    for key,(x,y) in targets.items():
        require(20<=x<160 and 180<y<665,'Dòng ngoài bảng')
        line=same_line(rows,y)
        require(sum(key==s for _,_,s in rows)==1,'Trùng mã phiếu')
        result[key]=amount(' '.join(s for _,_,s in line))
    return result


def cash_rows(rows):
    title=point(rows,r'^so phieu$')
    require(title and title[0]<500 and title[1]<90,'Không thấy cột số phiếu')
    table=[]; coords={}
    for x,y,key in sorted(rows,key=lambda r:r[1]):
        if not re.fullmatch(r'PC\d+-\d+',key) or abs(x-title[0])>30 or y<=title[1]:continue
        cells=[s for a,b,s in same_line(rows,y) if a<600]
        # Sparse OCR can merge department + date or amount + status into one text run.
        line=' '.join(cells)
        date=re.findall(r'(?<!\d)\d\d/\d\d/\d{4}(?!\d)',line)
        pending=[s for s in cells if re.search(r'\bcho xu ly$',plain(s))]
        require(len(date)==len(pending)==1,'Bảng chưa rõ ngày hoặc trạng thái')
        require(key not in coords and 17<=y-(table and coords[table[-1][0]][1] or title[1])<=23,'Thiếu dòng hoặc trùng mã')
        coords[key]=(x,y)
        table.append([key,date[0],amount(' '.join(cells))])
    require(table and len(table)==sum(x<600 and y>title[1] and 'cho xu ly' in plain(s) for x,y,s in rows),
            'Số dòng chờ khác số mã trên bảng')
    return table,coords


def selected(rows,key):
    # The selected row can disappear from OCR due to highlighting. Check the large preview.
    codes=[t for x,y,t in rows if x>570 and 70<y<390 and re.fullmatch(r'PC\d+-\d+',t)]
    require(codes==[key],'Mã chứng từ đang mở khác mã cần xử lý')


def check_preview(rows,key,y,active,digest,known,initial):
    codes=[s for x,b,s in rows if x>570 and 70<b<390 and re.fullmatch(r'PC\d+-\d+',s)]
    if codes:selected(rows,key)
    require(15<=len(active)<=24 and max(active)-min(active)+1==len(active)
            and abs(sum(active)/len(active)-y)<5,'Dòng đang chọn khác dòng cần xử lý')
    require(isinstance(digest,str) and re.fullmatch(r'[0-9a-f]{64}',digest),'Không đọc được vùng mã phiếu')
    if initial:
        require(key not in known and digest not in known.values(),'Trùng ảnh chứng từ')
        known[key]=digest
    else:require(known.get(key)==digest,'Ảnh mã hoặc ngày không khớp lần đọc đầu')


def normalize_label(t):
    return re.sub('[^A-Z]','',plain(t).upper())


def choice(rows,reason,combo):
    cx,cy=combo
    labels=[(x,y) for x,y,s in rows if abs(x-cx)<180 and cy+10<y<cy+145
            and normalize_label(s)==normalize_label(reason)]
    require(len(labels)==1,'Chưa định vị đúng mục trong danh sách lý do')
    return labels[0]


def edit_steps(rows,key,reason):
    positions=[(x,y) for x,y,s in rows if x<160 and s==key]
    require(len(positions)==1,'Khác danh sách trước duyệt')
    x,y=positions[0]
    status=point(same_line(rows,y),r'^cd$')
    field=point(rows,r'^ma ld$')
    require(status and field and x<status[0]<field[0] and field[1]<y,'Không thấy ô chờ và cột mã')
    return ([list(status),['key','Home'],['key','Down'],['key','Enter']] if reason=='APPROVE' else
            [list(status),['key','End'],['key','Enter'],[field[0]+35,y],['key','ctrl+a'],['type',reason]])


def contains_key(rows,key,low=110,high=215):
    return any(low<y<high and re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',s) for x,y,s in rows)


def check_classic(rows,key):
    require(contains_key(rows,key) and any('trang thai' in plain(t) and 'cho duyet' in plain(t)
            for _,_,t in rows),'Sai phiếu hoặc đã xử lý')
    require(any('duyet phieu' in plain(t) for _,y,t in rows if 150<y<330) and
            any('tu choi phieu' in plain(t) for _,y,t in rows if 210<y<418),'Không thấy cả hai hành động')


def classic_edges(edges):
    boxes=[(x,(y+b)//2,w) for x,y,w in edges for a,b,c in edges
           if x==a and abs(w-c)<3 and 17<=b-y<=26]
    groups=[((x,y),(a,b),(p,q)) for x,y,w in boxes if x<125 and 58<=w<=125
            for a,b,c in boxes if 130<c<245 and x<a and 55<b-y<125
            for p,q,r in boxes if 55<=r<=143 and a<p and abs(q-b)<4 and abs((p-r/2)-(a+c/2))<25]
    require(len(groups)==1,'Cần ba ô điều khiển tách biệt')
    return groups[0]
