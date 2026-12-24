"""Read only visible pixels from the desktop. Masks come from a synthetic alphabet.
For the native 1280x720 layout. Unsupported layouts never authorize a button click.
"""
from __future__ import annotations
import base64,json,re,string,zlib
from datetime import datetime
from .desk_mail import need
from functools import lru_cache

W,H=1280,720
EMAIL=string.ascii_lowercase+string.digits+'-._@'
NUM=string.digits+'.,:/'
CODE=string.digits+string.ascii_uppercase+'-'
BITS=54

@lru_cache(1)
def alphabet():
    from .desk_glyphs import MASKS
    return json.loads(zlib.decompress(base64.b64decode(MASKS)))

@lru_cache(32)
def glyphs(font,letters):
    out=[]
    for c,groups in alphabet()[font].items():
        if letters and c not in letters:continue
        for group in groups:
            n=len(group)
            out.append((sum(x<<(i*BITS) for i,x in enumerate(group)),(1<<(BITS*n))-1,n,c,group[0]))
    return out

def unpack(raw):
    dec=zlib.decompressobj()
    rgb=dec.decompress(base64.b64decode(raw,validate=True),W*H*3+1)
    need(dec.eof and len(rgb)==W*H*3,'Ảnh hiển thị không đủ dữ liệu')
    return rgb

class View:
    def __init__(self,pixels):
        if len(pixels)!=W*H*3:raise ValueError('Kích thước ảnh')
        self.rgb=pixels
        self.red=pixels[::3]
    def pixel(self,x,y):
        i=(W*y+x)*3
        return self.rgb[i:i+3]
    def crop(self,x,y,w,h):
        return [self.red[r*W+x:r*W+x+w] for r in range(y,y+h)]
    def read(self,x,baseline,w,font='13',letters='',*,underline=False,debug=False,fg=20,caret=False):
        """Align variable width characters by minimizing distance over the line."""
        rows=self.crop(x,baseline-14,w,18)
        if underline:rows[15]=rows[16]=b'\xff'*w
        cols=[0]*w
        for j,r in enumerate(rows):
            for i,v in enumerate(r):
                if v<205:cols[i]|=(1+2*(v<128+fg//2)+4*(v<60+fg//2))<<(3*j)
        # A blinking, one-pixel insertion bar can cover the last glyph column.
        # Ignore only that column on the final focused line, never a digit in the amount.
        hidden=None
        if caret:
            last=next((i for i in range(w-1,-1,-1) if cols[i]),None)
            if last is not None and bytes(r[last] for r in rows)==b'\xff'+bytes(16)+b'\xff':
                hidden=last
                cols[last]=0
        patterns=glyphs(font,letters)
        costs=[0]+[10**7]*w
        path=[None]*(w+1)
        for i,col in enumerate(cols):
            skip=col.bit_count()+int(bool(col))
            if costs[i]+skip<costs[i+1]:
                costs[i+1]=costs[i]+skip
                path[i+1]=i,'',0
            if not col:continue
            window=sum(z<<(BITS*j) for j,z in enumerate(cols[i:i+20]))
            for bits,limit,n,c,first in patterns:
                if i+n>w or (col^first).bit_count()>16:continue
                delta=(window^bits)&limit
                if hidden is not None and i<=hidden<i+n:
                    delta &= ~(((1<<BITS)-1)<<(BITS*(hidden-i)))
                loss=delta.bit_count()
                cost=costs[i]+loss+2
                if cost<costs[i+n]:
                    costs[i+n]=cost
                    path[i+n]=i,c,loss
        parts=[]
        j=w
        while j:
            i,c,d=path[j]
            if c:parts.append((i,j,c,d))
            j=i
        out=''
        last=0
        for a,b,c,d in reversed(parts):
            if out and a-last>=(4 if font=='b13' else 5):out+=' '
            out+=c
            last=b
        if debug:return out,costs[w],list(reversed(parts))
        return out

    def line(self,x,y,w,font='13',chars='',*,link=False,tolerance=17,caret=False):
        value,cost,glyph=self.read(x,y,w,font,chars,underline=link,debug=True,caret=caret)
        need(glyph and cost<=tolerance*len(glyph) and max(d for _,_,_,d in glyph)<=36,
             f'Chưa đọc chắc dòng ở {x},{y}')
        return value.strip()

    def bar(self,x,y,w,hexcolor):
        return self.rgb[(W*y+x)*3:(W*y+x+w)*3]==bytes.fromhex(hexcolor)*w

    def columns(self,y,start,end,color):
        return [i for i in range(start,end) if self.pixel(i,y)==bytes.fromhex(color)]

    def empty_supplier_outbox(self):
        need(self.layout('supplier') and 'Không có dòng nào' in self.read(242,654,236,'14'),
             'Chưa thấy hộp thư đi trống, không gửi trùng')

    def layout(self,kind):
        if kind=='supplier':
            return self.bar(245,245,925,'e5e7eb') and self.bar(245,279,925,'e5e7eb')
        return self.bar(30,261,1170,'b5c3d1') and self.bar(30,289,1170,'b5c3d1')

    def count(self,kind):
        if kind=='supplier':
            label=self.read(242,225,185,'14')
            need(re.search(r'1/1$',label),'Nhiều trang báo giá')
        else:label=self.read(1150,236,96)
        m=re.match(r'(\d+)\s*dòng',label)
        need(m and 1<=int(m[1])<=10,'Không thấy đủ số dòng')
        return int(m[1])

    def inbox(self,kind):
        need(self.layout(kind),'Không ở đầu hộp thư')
        result={}
        supplier=kind=='supplier'
        font='14' if supplier else '13'
        if supplier:
            cols=self.columns(282,240,1250,'e5e7eb')
            top=279
            bottom=[y for y in range(280,649) if self.bar(248,y,60,'e5e7eb') and self.bar(1030,y,94,'e5e7eb')]
        else:
            cols=self.columns(292,21,1245,'d5dde6')
            top=289
            bottom=[y for y in range(290,669) if self.bar(30,y,90,'d5dde6') and self.bar(1030,y,94,'d5dde6')]
        n=self.count(kind)
        need(len(cols)==6 and len(bottom)>=n,'Bảng thư thiếu cột hoặc hàng')
        for end in bottom[:n]:
            need(end-top in ((34,55,76) if supplier else (31,)),'Thư bị cắt')
            mid=(top+end)//2
            y=mid+(5 if supplier and end-top==34 else 6 if supplier else 5)
            def col(j,alphabet='',link=False):
                return self.line(cols[j]+3,y,cols[j+1]-cols[j]-6,font,alphabet,link=link)
            mail=col(0,CODE,True)
            need(re.fullmatch(r'M-\d+',mail) and mail not in result,'Mã thư thiếu hoặc trùng')
            sender=col(1,EMAIL)
            need(re.fullmatch(r'[\w.+-]+@[\w.-]+\.\w+',sender),'Người gửi không rõ')
            item=dict(point=[cols[0]+14,mid],sender=sender)
            if supplier:
                ext=self.read(cols[4]+4,y,cols[5]-cols[4]-7,font,EMAIL)
                need(ext.endswith(('.pdf','.png','.jpg')),'Không xác định được tệp báo giá')
                item['policy']=ext.endswith('.pdf')
            else:
                header=self.read(cols[2]+3,y,cols[3]-cols[2]-6)
                keys=re.findall(r'\bKH-\d+\b',header)
                has_file=any(min(row)<125 for row in self.crop(cols[4]+3,y-11,cols[5]-cols[4]-6,11))
                need(not has_file or len(keys)==1,'Chưa xác định khách trên thư đính kèm')
                item['customer']=keys[0] if len(keys)==1 else None
                item['stamp']=datetime.strptime(col(3,NUM),'%d.%m.%Y %H:%M').strftime('%Y-%m-%d %H:%M')
            result[mail]=item
            top=end
        if supplier:need(sum(row['policy'] for row in result.values())==1,'Cần một yêu cầu và quy chế')
        return result

    def tickets(self):
        need(self.bar(30,334,1170,'b5c3d1'),'Chưa thấy bảng phiếu')
        cols=self.columns(336,24,1251,'d5dde6')
        need(len(cols)==6,'Thiếu cột phiếu')
        rows={}
        for i in range(self.count('profiles')):
            y=353+31*i
            need(self.bar(30,y+12,1170,'d5dde6'),'Thiếu hàng phiếu')
            key=self.line(32,y,84,'13',CODE,link=True)
            need(re.fullmatch(r'YC-\d+',key) and key not in rows,'Mã phiếu thiếu hoặc trùng')
            body=self.read(cols[3]+3,y,cols[4]-cols[3]-8)
            who=re.findall(r'\bKH-\d+\b',body)
            tax=re.findall(r'MST\s*(\d{10}(?:-?\d{3})?)\b',body)
            opened=self.pixel(cols[4]+52,y-3)==bytes.fromhex('a9b7c6')
            closed=self.pixel(cols[4]+7,y-3)==bytes.fromhex('c9d2dc')
            need(opened or closed,'Thiếu trạng thái phiếu')
            unrelated='hỏilịchgiao' in body.lower().replace(' ','')
            need(unrelated or (len(who)==1 and len(tax)==1 and 'Hồ sơ' in body),'Nội dung phiếu chưa rõ')
            rows[key]=(None if unrelated else (who[0],tax[0]),opened,[cols[4]+44,y-4])
        return rows

    def stamp(self,x,y,w,h):
        # Red ink must occur inside the document and include more than a red border.
        def red(i):
            r,g,b=self.rgb[i:i+3]
            return r>130 and g<95 and b<95 and r>g+75
        ink=sum(red(i) for j in range(y,y+h) for i in range((W*j+x)*3,(W*j+x+w)*3,3))
        need(ink==0 or ink>530,'Dấu đỏ chưa rõ')
        return bool(ink)

    def certificate(self,mail,meta):
        need(self.line(195,269,106,'b13',CODE)==mail and
             self.line(797,269,397,'b13',EMAIL)==meta['sender'],'Thư chi tiết không khớp')
        stamp=datetime.strptime(self.line(797,292,227,'b13',NUM),'%d.%m.%Y %H:%M')
        need(stamp.strftime('%Y-%m-%d %H:%M')==meta['stamp'],'Thư không cùng thời điểm')
        need(self.bar(50,420,666,'991b1b') or self.bar(50,420,666,'8c1b1b') or
             (self.bar(30,403,718,'b5c3d1') and self.bar(30,664,718,'b5c3d1')),'Giấy chứng nhận chưa hiện đủ')
        mst=self.line(223,496,98,'b13',NUM)
        need(re.fullmatch(r'\d{10}',mst),'Chưa đọc đủ MST trên giấy')
        address=self.line(217,516,506,'b13')
        need(len(address)>=8 and ',' in address,'Địa chỉ bị cắt')
        return [mail,mst,self.stamp(516,539,213,70),address]

    def sender(self,mail,meta):
        need(self.line(405,116,80,'12',CODE,tolerance=23)==mail,'Trang chi tiết chưa chuyển đúng mã thư')
        raw=self.read(257,211,639,'14')
        addresses=re.findall(r'[\w.+-]+@[\w.-]+',raw)
        need(addresses and addresses[0]==meta['sender'],'Sai địa chỉ thư gốc')

    def request(self,mail,meta):
        self.sender(mail,meta)
        line=self.read(611,323,559,'14')
        date,limit=one(re.findall(r'(\d\d/\d\d/\d{4}).{1,25}?(\d+) *ngày',line))
        demand=[int(v) for v in re.findall(r':\s*(\d+)\s*chiếc',self.read(258,344,840,'14'))]
        need(demand and '.pdf' in self.read(320,421,320,'14',underline=True),'Thiếu yêu cầu hoặc quy chế')
        return dict(mail=mail,to=meta['sender'],date=datetime.strptime(date,'%d/%m/%Y').date().isoformat(),
                    days=int(limit),demand=demand)

    def quote(self,mail,meta):
        self.sender(mail,meta)
        label=one(re.findall(r'NCC-[A-Z0-9]+',self.read(259,323,864,'14')))
        printed=one(re.findall(r'NCC-[A-Z0-9]',self.read(480,451,412,'b16',CODE)))
        need(label==printed,'Báo giá không cùng mã nhà cung cấp')
        fields=[self.line(x,543,w) for x,w in [(304,110),(417,139),(558,152),(712,146),(862,176)]]
        numbers=[re.findall(r'\d+(?:\.\d{3})*',v) for v in fields]
        need(list(map(len,numbers))==[1,1,2,1,1] and '%' in fields[2] and 'kiện' in fields[0],
             'Không đọc đủ cột báo giá')
        values=[int(x.replace('.','')) for row in numbers for x in row]
        lead,until=one(re.findall(r'(\d+)\s*ngày.*?(\d\d/\d\d/\d{4})',self.line(299,578,561)))
        signed=self.stamp(792,583,274,63)
        return label,values+[int(lead),datetime.strptime(until,'%d/%m/%Y').date().isoformat(),signed,signed]


    def policy(self):
        return (self.pixel(385,154)==b'\xff\xff\xff' and self.pixel(365,156)[0]<90 and
                all(sum(v<132 for row in self.crop(436,y,670,27) for v in row)>600
                    for y in (210,254,375,430,505)))

    def mark_check(self,rows,close):
        for key,(_,opened,(x,y)) in rows.items():
            marked=self.pixel(x+17,y)[2]<205
            need(marked==(key in close),'Có thay đổi trên phiếu ngoài danh sách hoặc thiếu lựa chọn')
        need(self.pixel(44,274)[2]>self.pixel(44,274)[0]+50,'Nút lưu chưa bật')

    def form(self,kind):
        if kind=='profiles':
            need(all(self.pixel(179,y)==bytes.fromhex('a9b7c6') for y in (433,465,497,585))
                 and self.bar(37,417,125,'b5c3d1') and self.bar(188,417,414,'d5dde6')
                 and self.pixel(38,390)==bytes.fromhex('2f5d8a'),'Chưa ở biểu mẫu gửi thư')
            return (252,433),(72,391)
        need(all(self.pixel(444,y) in (b'\x76'*3,b'\x4f'*3) for y in (413,447,484,581))
             and self.pixel(250,655)==bytes.fromhex('2563eb'),'Chưa thấy biểu mẫu tờ trình')
        return (540,407),(280,661)

    def draft_button(self,kind,letter,report):
        """Read back the reply ID and fields on the filled form before a submit."""
        if kind=='supplier':
            need(self.pixel(250,655)==bytes.fromhex('2563eb')
                 and self.line(450,487,339,'14',CODE)==letter['mail'],'Sai biểu mẫu hoặc thư tham chiếu')
            for y,expected in zip((523,544,565),letter['body'].splitlines(),strict=True):
                visible=self.line(450,y,339,'14',caret=y==565)
                need(''.join(visible.split())==''.join(expected.split()),'Dòng tờ trình khác bản nháp')
            return (280,661)
        customer=letter['customer']
        flag=report['khach_hang'][customer]['ket_qua']
        need(self.pixel(38,390)[2]>self.pixel(38,390)[0]+50
             and self.line(182,501,120,'13',CODE)==letter['mail']
             and self.line(182,533,493,'13').endswith(': '+flag)
             and self.line(289,552,200,'13',CODE)==customer,'Sai thư hoặc mã khách trên bản nháp')
        return (72,391)

    def confirm(self,letter,report):
        need(self.bar(262,306,925,'e5e7eb') and self.pixel(265,235)==bytes.fromhex('2563eb'),
             'Không có trang xác nhận riêng')
        need(self.line(414,328,740,'14',EMAIL)==letter['to'] and
             self.line(414,396,196,'14',CODE)==letter['mail'],'Sai địa chỉ hoặc thư tham chiếu')
        body=self.read(416,430,804,'14')
        need(re.findall(r'NCC-[A-Z0-9]+',body)==[report['de_xuat'],*sorted(report['bi_loai'])]
             and str(report['tong_gia_tri']) in re.findall(r'\b\d+\b',body),'Nội dung tờ trình chưa khớp')
        return (294,245)

    def sent(self,kind):
        # The sent table has a distinct header and includes reply IDs and recipients.
        if kind=='supplier':
            need(all(self.bar(245,y,984,'e5e7eb') for y in (276,310,344)),'Không thấy một thư gửi đi')
            cols=self.columns(313,241,1245,'e5e7eb')
            need(len(cols)==6,'Bảng thư đi sai cột')
            return [(self.line(cols[3]+3,332,cols[4]-cols[3]-5,'14',CODE),
                     self.line(cols[1]+3,332,cols[2]-cols[1]-5,'14',EMAIL))]
        edges=[y for y in range(405,670) if self.bar(32,y,1187,'b5c3d1')]
        if not edges:
            need(self.bar(30,552,1081,'d5dde6'),
                 'Chưa thấy khung thư đã gửi')
            return []
        need(len(edges)>=2 and edges[1]-edges[0]==27,'Chưa thấy đủ đầu bảng thư đi')
        cols=self.columns(edges[1]+3,23,1240,'d5dde6')
        need(len(cols)==6,'Bảng thư đi thiếu cột')
        rows=[]
        top=edges[1]
        while top+31<682 and self.bar(30,top+31,1171,'d5dde6'):
            y=top+20
            rows.append((self.line(cols[3]+3,y,cols[4]-cols[3]-5,'13',CODE),
                         self.line(cols[1]+3,y,cols[2]-cols[1]-5,'13',EMAIL)))
            top+=31
        need(rows and top<=632,'Không đọc đủ bảng thư đi')
        return rows

def one(items):
    need(len(items)==1,'Thiếu dữ liệu hoặc dữ liệu không duy nhất')
    return items[0]
