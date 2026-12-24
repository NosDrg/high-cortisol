"""Task-local obligations. Plans and transport receipts never certify their own completion."""
from __future__ import annotations
import json,re
from copy import deepcopy
from .desk import plain

def encode(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def difference(a,b):
    """Report the location of a conflict without giving either solver the other answer."""
    if not isinstance(a,dict) or not isinstance(b,dict):return []
    result=[]
    for k in sorted(a.keys()|b.keys()):
        if k in a and k in b and encode(a[k])==encode(b[k]):continue
        if k in a and k in b and isinstance(a[k],dict) and isinstance(b[k],dict):
            keys=sorted(f for f in a[k].keys()|b[k].keys() if f not in a[k] or f not in b[k]
                        or encode(a[k][f])!=encode(b[k][f]))
            result.extend(str(k)+'.'+f for f in keys)
        else:result.append(str(k))
    return [p for p in result if re.fullmatch(r'[\w.-]{1,75}',p)][:12]

class Ledger:
    def __init__(self,task):
        self.task=task
        self.items={}
        self.sent=set()
        self.checked=set()
        self.expected=None
        self.protected=False
        self.required_ids={}
        self.seen_pending=set()
        self.required_mail=False
        self.draft=None
        self.revision=0
        self.evidence=[]
        self.owner=None
        self.authorized=None
        self.recovered=set()
        self.transfers=0
        self.scope=set()
        self.cash={}
        self.gui_done=set()
        self.fields=0
        self.problem=''
        self.manual_review=False
        self.interrupted=False
        self.notes={}
        self.stats={}
        self.refresh()

    def refresh(self):
        pending=sorted(self.items.keys()-self.checked)
        self.stats.update(required=len(self.items),confirmed=len(self.checked),pending=len(pending),
                          transfers=self.transfers,recovered=len(self.recovered),revision=self.revision,
                          dispatched=len(self.sent),awaiting_readback=len(self.sent-self.checked),
                          visible=len(self.scope)+len(self.cash),screen_confirmed=len(self.gui_done),
                          value_checks=self.fields,unresolved=bool(self.problem or self.interrupted))
        return pending

    def plan(self,items):
        # Never let a later, shorter plan erase a completed or partially executed group.
        items=deepcopy(dict(items))
        if self.checked or self.sent or self.interrupted or self.authorized is not None:
            if items!=self.items:raise ValueError("Cần đối chiếu lại phần đã thực hiện. Không thay phạm vi.")
        else:
            self.items=items
            self.expected=None
            self.draft=None
        self.refresh()

    def dispatch_group(self,keys):
        """Reserve dispatched IDs before transport. A missing receipt is ambiguous."""
        keys=list(keys)
        if (not keys or self.interrupted or not set(keys)<=self.items.keys()
                or len(keys)!=len(set(keys)) or set(keys)&(self.sent|self.checked)):
            raise ValueError("Nhóm ghi trùng, chưa được xác minh hoặc ngoài phạm vi")
        self.sent.update(keys)
        self.invalidate()
        self.interrupted=True
        self.refresh()

    def invalidate(self):
        self.revision+=1
        self.authorized=None
        self.expected=None
        self.evidence.clear()

    def remember(self,observation):
        if not observation or observation in self.evidence:return
        self.evidence.append(observation)
        self.evidence=self.evidence[-10:]

    def retain(self,workflow):
        from .completion import source_ids
        for key,ids in source_ids(workflow).items():
            if key in self.required_ids and ids!=self.required_ids[key]:
                raise ValueError('Phạm vi nguồn đã thay đổi')
            self.required_ids[key]=ids

    def handover(self,workflow):
        self.retain(workflow)
        if workflow is not None:
            self.owner=workflow
            self.transfers+=1
        self.refresh()

    def may_write(self,obj):
        from .completion import matches_scope
        if self.issue():return self.issue()
        if self.required_ids and not matches_scope(self,obj):return 'Còn mã thiếu hoặc thừa so với danh sách gốc.'
        if self.expected is not None:return self.compare(obj)
        if self.protected or self.scope or self.cash or self.items:
            if self.authorized!=(self.revision,encode(obj)):
                return 'Cần xác minh trạng thái ứng dụng trước khi ghi báo cáo.'
        return ''

    def release_unstarted(self,keys):
        """Only for the suffix after an explicit loop stop, never on a lost response."""
        ids=list(keys)
        if not self.interrupted or not set(ids)<=self.sent-self.checked or len(set(ids))!=len(ids):
            raise ValueError('Chưa chứng minh được nhóm chưa gửi')
        self.sent.difference_update(ids)
        self.interrupted=bool(self.sent-self.checked)
        self.refresh()

    def readback_group(self,keys):
        keys=list(keys)
        if not self.interrupted or not set(keys)<=self.sent-self.checked:
            raise ValueError("Kết quả đọc lại sai phạm vi")
        self.confirm(keys)
        self.interrupted=bool(self.sent-self.checked)
        self.refresh()

    def confirm(self,keys):
        keys=list(keys)
        if not set(keys)<=self.items.keys() or len(keys)!=len(set(keys)):
            raise ValueError("Xác nhận không khớp mã công việc")
        self.checked.update(keys)
        self.refresh()

    def expect(self,obj):
        from .completion import matches_scope
        if self.refresh() or self.interrupted:raise ValueError("Chưa đủ kết quả đã đọc lại")
        if not matches_scope(self,obj) and self.required_ids:raise ValueError('Không khớp phạm vi gốc')
        self.expected=encode(obj)
        self.authorized=(self.revision,self.expected)
        self.draft=None
        self.problem=''
        self.refresh()

    def register_cash(self,rows):
        from datetime import datetime
        dates=re.findall(r'\b\d\d/\d\d/\d{4}\b',self.task)
        if len(dates)<2:raise ValueError('Chưa rõ thời gian xử lý')
        parse=lambda value:datetime.strptime(value,'%d/%m/%Y').date()
        lo,hi=map(parse,dates[:2])
        if lo>hi or not isinstance(rows,list) or not 1<=len(rows)<=100:raise ValueError('Cần đầy đủ các dòng trên bảng')
        seen=set()
        wanted={}
        for line in rows:
            if not isinstance(line,list) or len(line)!=3:raise ValueError('Mỗi dòng gồm mã, ngày, số tiền')
            key,day,money=line
            if (not isinstance(key,str) or not re.fullmatch(r'[A-Z]{1,8}[\d-]{2,22}',key)
                    or key in seen or type(money)!=int or money<=0):raise ValueError('Sai mã, số tiền hoặc trùng phiếu')
            seen.add(key)
            if lo<=parse(day)<=hi:wanted[key]=money
        if not wanted:raise ValueError('Kiểm tra lại phạm vi của bảng trên ảnh')
        if self.cash and self.cash!=wanted:raise ValueError('Không được ghi đè phạm vi đã lập')
        self.cash=wanted
        self.refresh()

    def possible_totals(self,obj):
        if not isinstance(obj,dict) or set(obj)!={'tong_da_duyet','so_phieu_tu_choi'}:return False
        amount,n=obj['tong_da_duyet'],obj['so_phieu_tu_choi']
        if type(amount)!=int or type(n)!=int or not 0<=n<=len(self.cash):return False
        count=len(self.cash)-n
        values=sorted(self.cash.values())
        return sum(values[:count])<=amount<=sum(values[n:])

    def cash_summary(self,decision,report):
        if not isinstance(decision,dict) or set(decision)!=set(self.cash):return False
        if any(type(v)!=int or v not in (0,self.cash[k]) for k,v in decision.items()):return False
        expected={'tong_da_duyet':sum(decision.values()),'so_phieu_tu_choi':sum(v==0 for v in decision.values())}
        if encode(expected)!=encode(report):return False
        # Valid arithmetic does not prove that a click persisted in the application.
        self.fields+=len(expected)
        self.refresh()
        return True

    def payment_summary(self,decision,report):
        if not isinstance(decision,dict) or not isinstance(report,dict):return False
        accepted=report.get("da_duyet")
        denied=report.get("tu_choi")
        if not isinstance(accepted,list) or not isinstance(denied,dict):return False
        if not all(type(k)==str for k in accepted) or len(set(accepted))!=len(accepted):return False
        if set(accepted)&set(denied) or set(decision)!=(set(accepted)|set(denied)) or self.scope!=set(decision):return False
        if any(type(decision[k])!=int or decision[k]<=0 for k in accepted):return False
        if any(not isinstance(v,str) or not v.strip() or decision[k]!=v for k,v in denied.items()):return False
        total=report.get("tong_tien_duyet")
        if type(total)!=int or sum(decision[k] for k in accepted)!=total:return False
        self.fields+=3
        self.refresh()
        return True

    def screen(self,rows):
        # A visible row is scoped by its own label and pending status, not by a mention in an LLM note.
        if 'tong_tien_duyet' not in self.task:return
        candidates=[plain(x) for x in re.findall(r'\*\*(.*?)\*\*',self.task) if 'phong ' in plain(x)]
        if not candidates:return
        for x,y,name in rows:
            if not re.fullmatch(r'PC-\d+',name):continue
            line=[plain(v) for a,b,v in rows if abs(b-y)<10]
            if not any(v.startswith('phong ') and any(re.search(r'\b'+re.escape(v)+r'$',c) for c in candidates) for v in line):continue
            if any(v in ('cho duyet','cd') for v in line):
                self.scope.add(name)
                self.gui_done.discard(name)
            elif name in self.scope and any(v in ('da duyet','tu choi','dd','tc') for v in line):
                self.gui_done.add(name)
        self.refresh()

    def hint(self):
        pending=self.refresh()
        parts=[]
        if pending:parts.append("Việc chưa xác nhận "+", ".join(pending[:18]))
        if self.scope-self.gui_done:parts.append("Kiểm tra lại phiếu "+", ".join(sorted(self.scope-self.gui_done)))
        if self.cash:parts.append("Phiếu theo thứ tự cần đối chiếu trạng thái trên bảng "+str(list(self.cash.items())[:20]))
        if self.notes:parts.append("Ghi chú theo mã, cần so ảnh "+encode(self.notes)[-930:])
        if self.problem:parts.append(self.problem)
        if self.interrupted:parts.append("Có thao tác chưa rõ kết quả, đọc lại trước, không gửi lại.")
        return " · ".join(parts)

    def compare(self,obj):
        if self.expected is not None:
            if encode(obj)!=self.expected:
                wrong=difference(json.loads(self.expected),obj)
                return "Báo cáo khác kết quả đã xác nhận. Kiểm tra "+', '.join(wrong)
            self.fields+=len(obj) if isinstance(obj,dict) else 1
        if self.scope:
            if not isinstance(obj,dict):return "Chưa có báo cáo phiếu chi"
            accept,deny=obj.get('da_duyet'),obj.get('tu_choi')
            if not isinstance(accept,list) or not isinstance(deny,dict) or not all(isinstance(k,str) for k in accept):
                return "Thiếu danh sách quyết định"
            if len(accept)!=len(set(accept)) or set(accept)&set(deny):return "Một mã có nhiều quyết định"
            keys=set(accept)|set(deny)
            extra=keys-self.scope
            if extra:return "Phiếu ngoài phạm vi "+', '.join(sorted(map(str,extra)))
            missing=self.scope-keys
            if missing:return "Còn thiếu quyết định cho "+', '.join(sorted(missing))
            if any(not isinstance(reason,str) or not reason.strip() for reason in deny.values()):
                return "Thiếu lý do từ chối trên phiếu"
        self.refresh()
        return ""

    def watch(self,fn,args,result):
        if fn=='work_queue' and isinstance(result,list):
            note=str(args.get('note',''))[:320]
            for code in re.findall(r'\b[A-Z]{2,6}\d*-\d+(?:-\d+)?\b',note):
                if len(self.notes)<24 or code in self.notes:self.notes[code]=note[:150]
        if fn in ('python','shell') and '/app/output' in str(args):self.manual_review=True

    def issue(self):
        pending=self.refresh()
        if self.interrupted:return "Có yêu cầu chưa rõ trạng thái. Chỉ đọc lại, không gửi trùng."
        if pending:return "Còn việc chưa được xác minh "+', '.join(pending[:12])
        return ""
