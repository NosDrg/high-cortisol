"""Travel reimbursement from user-visible forms, files and linked vouchers."""
import re
from datetime import datetime,timedelta
from .report_shape import pending_department
from .reviewed import require,encode

def select(d):
    t=d.env.task
    if (not d.gui and d.static_browser and d.env.web_helper and pending_department(t) and
        all('/app/files/'+p+'.pdf' in t for p in ('quy_che_cong_tac_phi','danh_sach_quyet_dinh_cu_di')) and
        set(d.env.report_keys)=={'tong_duyet','tu_choi'}):return travel

_READ=r'''
import json,re,subprocess,sys,hashlib
from pathlib import Path
sys.path.insert(0,'/tmp')
import bdweb as w
def pdf(data):
    assert data.startswith(b'%PDF') and len(data)<8000000
    return subprocess.run(['pdftotext','-layout','-','-'],input=data,check=True,capture_output=True,timeout=6).stdout.decode()
def doc(name):
    src=Path('/app/files')/(name+'.pdf')
    assert src.resolve()==src
    return pdf(src.read_bytes())
def pending():
    all_forms=w.submit(w.read(),0,{'loc':'Chờ duyệt'})
    facts={};pages={};other={}
    for cells,links in w.collect(all_forms,require_complete=True):
        key=cells[0]
        assert re.fullmatch(r'DN-\d+',key) and key not in pages and key not in other
        assert cells[7:]==['CD DD TC','','','']
        v=w.read(dict(links)[key])
        assert 'Số CT '+key+' ' in v.text
        m=re.search(r'Chức danh (.+?) Bộ phận (.+?) Nơi công tác (.+?) Thời gian ',v.text)
        assert m
        if m[2]!=department:
            other[key]=cells
            continue
        assert m[3]==cells[2] and cells[1]+' Chức danh' in v.text
        assert v.rows[-1][0]==cells[7:] and len(v.forms)==1
        assert {'TT['+key+']','LD['+key+']','SODUYET['+key+']'}<={x[0] for x in v.forms[0]['fields']}
        data=w.download(dict(v.links)[key+'.pdf'])
        facts[key]=dict(role=m[1],row=cells[:7],lines=[r for r,_ in v.rows[:-1]],
               receipt=pdf(data),sha=hashlib.sha256(data).hexdigest())
        pages[key]=v
    return dict(claims=facts,others=other,policy=doc('quy_che_cong_tac_phi'),authority=doc('danh_sach_quyet_dinh_cu_di')),pages
def signature(x):return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
'''
_APPLY=r'''
snapshot,pages=pending()
assert signature(snapshot)==expected and pages.keys()==plan.keys()
observed={}
for key,decision in plan.items():
    v=pages[key]
    fresh=w.read(v.url)
    assert fresh.rows==v.rows and fresh.text==v.text
    assert fresh.rows[-1][0]==['CD DD TC','','','']
    accept=type(decision) is int
    fields={'TT['+key+']':'DD' if accept else 'TC',('SODUYET' if accept else 'LD')+'['+key+']':str(decision)}
    try:w.submit(fresh,0,fields)
    except (OSError,ValueError,TimeoutError):pass
    after=w.read(v.url)
    assert 'Số CT '+key+' ' in after.text
    status,amount,reason,_=after.rows[-1][0]
    if accept:assert status=='DD' and int(amount.replace(',',''))==decision and not reason
    else:assert status=='TC' and reason==decision and not amount
    observed[key]=int(amount.replace(',','')) if accept else reason
remaining,_=pending()
assert not remaining['claims'] and remaining['others']==snapshot['others']
print(json.dumps(observed))
'''

def money(x):
    require(re.fullmatch(r'(?:\d+|\d{1,3}(?:[.,]\d{3})+)',x),'Số tiền')
    return int(re.sub('[.,]','',x))

def parsedate(v):
    return datetime.strptime(v.replace('.','/'),'%d/%m/%Y').date()

def workday(end,limit,holidays):
    require(type(limit)==int and 1<=limit<=90,'Thời hạn')
    while limit:
        end+=timedelta(days=1)
        if end.weekday()<5 and end not in holidays:limit-=1
    return end

def rules(text):
    t=' '.join(text.split())
    def match(expr):
        m=re.search(expr,t,re.I)
        require(m,'Quy chế không phù hợp')
        return m
    rate=lambda x:[money(a) for a in match(x+r'\s+([\d.]+)\s+([\d.]+)\b').groups()]
    regions=match(r'Vùng A gồm: (.*?)\. Các địa phương khác là vùng B')[1]
    zones=[v.strip() for v in regions.split(',')]
    daily=[money(a) for a in match(r'vùng A ([\d.]+) đồng/ngày, vùng B ([\d.]+) đồng/ngày').groups()]
    leaders=rate('Trưởng phòng, Phó trưởng phòng')
    employees=rate('Chuyên viên, Nhân viên')
    due=int(match(r'chậm nhất (\d+) ngày làm việc sau ngày kết thúc')[1])
    holidays={parsedate(d) for d in re.findall(r'\d\d/\d\d/\d{4}',match(r'thứ Hai đến thứ Sáu, trừ (.*?)\. Nộp quá hạn')[1])}
    require('QUA_HAN_NOP, THIEU_QUYET_DINH' in t and 'hóa đơn hoặc vé điện tử' in t and 'ngày đi và ngày về' in t and holidays,'Ưu tiên hoặc lịch')
    return dict(zones=zones,daily=daily,leaders=leaders,employees=employees,due=due,holidays=holidays)

def calculate(info,rule,authority):
    key,employee,place,depart,back,filed,asked=info['row']
    start,end,submitted=map(parsedate,(depart,back,filed))
    require(start<=end<=submitted and end.year in {d.year for d in rule['holidays']},'Khoảng thời gian')
    receipt=' '.join(info['receipt'].split())
    require(key in receipt and place in receipt and employee in receipt,'Đề nghị không khớp chứng từ')
    require(all(d.strftime('%d/%m/%Y') in receipt for d in (start,end)),'Thời gian không khớp')
    if submitted>workday(end,rule['due'],rule['holidays']):return 'QUA_HAN_NOP'
    refs=re.findall(r'\b\d+/QĐ-HB\b',receipt)
    require(len(refs)==1,'Cần xác minh số quyết định')
    if refs[0] not in set(re.findall(r'\b\d+/QĐ-HB\b',authority)):return 'THIEU_QUYET_DINH'
    level={'Trưởng phòng':'leaders','Phó trưởng phòng':'leaders','Nhân viên':'employees','Chuyên viên':'employees'}[info['role']]
    zone=0 if place in rule['zones'] else 1
    nights=(end-start).days
    total=(nights+1)*rule['daily'][zone]
    lines=info['lines']
    require([v[1] for v in lines]==['Phụ cấp lưu trú','Tiền thuê phòng','Vé đi lại','Taxi'] and sum(money(v[3]) for v in lines)==money(asked),'Tiền bảng kê')
    for i,(num,kind,desc,amount) in enumerate(lines,1):
        require(str(i)==num,'Số dòng')
        # The left and right cells can each wrap. Keep the original PDF columns.
        block=re.search(r'(?ms)^[ \t]*'+num+r'[ \t]+(.+?)(?=^[ \t]*(?:\d+[ \t]+(?:Tiền thuê|Vé đi lại|Taxi)|Tổng đề nghị))',info['receipt'])
        require(block,'Thiếu dòng chứng từ')
        head,*tail=block[1].splitlines()
        value=f'{money(amount):,}'.replace(',','.')
        amt=re.search(r'(?<![\d.])'+re.escape(value)+r'(?![\d.])',head)
        require(amt and head.startswith(' '.join(kind.split()[:2])),'Bảng kê và chứng từ không khớp')
        if i==1:continue
        col=block.start(1)-info['receipt'].rfind('\n',0,block.start(1))-1+amt.end()
        proof=' '.join(' '.join([head[amt.end():],*(line[col:] for line in tail)]).split())
        valid=bool(re.match(r'(?:Hóa đơn GTGT|Vé điện tử) số \d+',proof))
        missing=proof.startswith(('Không có hóa đơn','Không có vé'))
        require(valid!=missing,'Tình trạng chứng từ')
        if not valid:continue
        if i==2:
            require(desc.startswith(str(nights)+' đêm'),'Số đêm không khớp')
            total+=min(money(amount),nights*rule[level][zone])
        else:total+=money(amount)
    require(total>0,'Giá trị trống')
    return total

async def travel(s,opening):
    department=pending_department(s.env.task)
    prefix='department='+repr(department)+'\n'+_READ
    data,signature=await s.script(prefix+'\nfacts,_=pending()\nprint(json.dumps([facts,signature(facts)],ensure_ascii=False))',seconds=60)
    rule=rules(data['policy'])
    require(data['claims'],'Chưa thấy đề nghị')
    plan={key:calculate(info,rule,data['authority']) for key,info in data['claims'].items()}
    s.book.plan(plan)
    await s.verify('travel_check',plan,[data['policy'],data['authority'],department,encode(data['claims'])],
       'Kiểm tra độc lập đúng từng đề nghị đang chờ của phòng này. Dùng chức danh phần mềm, đếm ngày làm việc sau khi về, trừ lễ, kiểm tra quyết định, trần phòng và loại khoản không có chứng từ. Giá trị là tiền duyệt hoặc mã từ chối.')
    s.reserve(list(plan))
    committed=await s.script(prefix+f'\nexpected={signature!r}\nplan={plan!r}\n'+_APPLY,seconds=80)
    require(encode(committed)==encode(plan),'Kết quả khác phương án')
    s.observed(list(plan))
    await s.save(dict(tong_duyet=sum(v for v in committed.values() if type(v)==int),
                        tu_choi={k:v for k,v in committed.items() if isinstance(v,str)}))
