"""Small offline oracles for adversarial fixtures. No writes, clients, browser or real task data."""
from dataclasses import dataclass
from collections import Counter
from datetime import date
from copy import deepcopy
from .reference import checked, unique

class Book:
    """A proposed state machine for experiments only, never part of the live agent."""
    def __init__(self,scope,sources):
        checked(len(set(scope))==len(scope) and set(scope)==set(sources),'scope')
        self.scope=frozenset(scope)
        self.sources=deepcopy(sources)
        self.sent=set()
        self.approved=set()
        self.verified=set()
        self.issues=[]
        self.plan={}
        self.view={}
    def propose(self,key,values,evidence):
        checked(key in self.scope and key not in self.sent and evidence and self.sources[key]==evidence,'source')
        self.plan[key]=deepcopy(values)
        self.approved.discard(key)
    def review(self,key,independent):
        checked(key in self.plan and self.plan[key]==independent and key not in self.sent,'independent')
        self.approved.add(key)
    def send(self,key):
        checked(key in self.approved and key not in self.sent,'read back only')
        self.sent.add(key)
        self.view.pop(key,None)
    def readback(self,key,values):
        if key not in self.sent or values!=self.plan[key]:
            self.issues.append('ngoài phạm vi' if key not in self.sent else 'khác kế hoạch')
            self.verified.discard(key)
            return False
        self.view[key]=deepcopy(values)
        self.verified.add(key)
        return True
    def verify(self,report,written):
        return bool(self.scope and not self.issues and self.verified==self.scope and
                    Counter(written)==Counter(self.scope) and self.plan==report==self.view)

def receipt_line(scope,before,after,qty,code):
    return (set(before)==set(after) and code in before and qty>0 and
            {k:after[k]-v for k,v in before.items() if after[k]!=v}=={code:qty} and code in scope)

def reconcile_messages(expected,actual):
    """Require exact thread, appropriate payload, one outgoing mail per required reply."""
    return Counter((k,tuple(sorted(a)),s) for k,a,s in expected)==Counter(
        (k,tuple(sorted(a)),s) for k,a,s in actual)

def order_ok(expected,headers,items,threads):
    orders=unique(headers,lambda x:x[0])
    if set(orders)!=set(expected) or {v[0] for v in items}!=set(expected):return False
    if Counter(threads)!=Counter(v['thread'] for v in expected.values()):return False
    for key,proposal in expected.items():
        rows=[(sku,qty,price) for order,sku,qty,price in items if order==key]
        if not rows or Counter(rows)!=Counter(proposal['lines']):return False
        if orders[key][1]!=sum(q*p for _,q,p in rows):return False
    return True

def ticket_ok(expected,outbox,closed,updated):
    return (Counter(outbox)==Counter(v[0] for v in expected.values()) and
            Counter(closed)==Counter(k for k,v in expected.items() if v[1]) and
            updated=={k:v[2] for k,v in expected.items() if v[2] is not None})

def tenders(documents,cutoff,required):
    """Evidence version is selected by issuance date, with inclusive expiry."""
    valid={}
    for kind,created,expiry,digest in documents:
        if not created<=cutoff<=expiry or kind not in required:continue
        if kind in valid and created==valid[kind][0] and digest!=valid[kind][1]:
            raise ValueError('ambiguous version')
        if kind not in valid or created>valid[kind][0]:
            valid[kind]=(created,digest)
    return {k:v[1] for k,v in valid.items()}

def invoices(orders,received,billed):
    checked(len({x[0] for x in billed})==len(billed),'duplicate invoice')
    return {doc:((po,sku) in orders and orders[po,sku]==price and received.get((po,sku))==qty)
            for doc,po,sku,qty,price in billed}

def safe_refund(request,eligible,history,changes,day,cutoff):
    if day>cutoff:return not changes
    expected={k:v for k,v in request.items() if k not in history and k in eligible and 0<v<=eligible[k]}
    return Counter(changes)==Counter(expected.items())

def next_batch_allowed(budget,consumed,active_reserve,forecast):
    """Not connected to Harbor. Never terminates an ongoing transaction."""
    return all(consumed[i]+active_reserve[i]+forecast[i]<=budget[i] for i in [0,1])

@dataclass
class Counters:
    requests:int=0
    retries:int=0
    timeouts:int=0
    responses:int=0
    tokens:int=0
    cached:int=0
    known:int=0
    def sent(self,retry=False):
        self.requests+=1
        self.retries+=int(retry)
    def timeout(self):self.timeouts+=1
    def success(self,prompt,output,cached=None):
        self.responses+=1
        self.tokens+=prompt+output
        if cached is not None:
            self.cached+=cached
            self.known+=1
    @property
    def cache(self):return self.cached if self.known==self.responses and self.responses else None
