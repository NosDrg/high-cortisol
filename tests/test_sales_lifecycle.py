"""Offline tests for order amendments, no container, no credentials."""
import unittest,json
from datetime import date
from types import SimpleNamespace as N
from braindead.mailroom import bind_order, sales_plan, _SHEETS
from braindead.sales import _WRITE
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image,ImageDraw
from unittest.mock import patch

class SalesTest(unittest.TestCase):
    def test_date_and_price_only(self):
        current=date(2025,5,1)
        for mail in ('Nhận lúc: 2025-05-01 chỉ hỏi giá','Nhận lúc: 2025-04-30 xác nhận đặt'):
            self.assertRaises(ValueError,bind_order,'M-8',mail,{},dict(),current)

    def test_reverse_reconciliation_rejects_related_id_and_cross_warehouse(self):
        from braindead.mailroom import reconcile_allocations,quantities
        def line(place,n,status,qty,day='2026-05-14'):
            return dict(kho=place,sku='DR',lan=str(n),duyet=status,so_luong_chot=str(qty),hieu_luc=day)
        rows=[line('TRU_SO',2,'DA_CHOT',23),line('TRU_SO',3,'HUY_DIEU_CHINH',0),
              line('TRU_SO',1,'DA_CHOT',15),line('WH',1,'DA_CHOT',7),line('WH',2,'DU_THAO',1),
              line('TRU_SO',4,'DA_CHOT',80,'2026-05-17'),line('EX',1,'DA_CHOT',2),line('EX',2,'DA_CHOT',0)]
        delivered=[('F-9','DR','TRU_SO','DA_NHAN','2026-05-13',3),('F-9-OLD','DR','TRU_SO','DA_NHAN','2026-05-13',9),
                   ('F-9','DR','EX','DA_NHAN','2026-05-13',20),('F-9','DR','WH','DANG_GIAO','2026-05-13',5)]
        args=({'DR':20},rows,delivered,'F-9',date(2026,5,14))
        result,proof=reconcile_allocations(*args)
        self.assertEqual(result,{'DR':19})
        self.assertEqual(result,quantities(*args))
        self.assertEqual(sum(r['con_giao'] for r in proof),19)
        rows.append(line('WH',1,'DA_CHOT',0))
        self.assertRaises(ValueError,reconcile_allocations,*args)

    def test_latest_amendment(self):
        rows=[('Khách hàng',[['KH-2','Company','client@example.test','Lẻ']]),
              ('Bảng giá hiện hành',[['BOX','One','item',125,100,110,'Đang bán']]),
              ('Sổ giao hàng',[['order','sku','wh','status','date','qty'],['PO-72','BOX','TRU_SO','DA_NHAN','2025-04-30',2]]),
              ('M-3 delta.csv','lan,hieu_luc,duyet,sku,kho,so_luong_chot\n1,2025-04-25,DA_CHOT,BOX,TRU_SO,5')]
        data=dict(mail={'M-3':['Đơn','client@example.test Nhận lúc: 2025-05-01 PO-72.pdf delta.csv']},notes=rows)
        req={'stop':[],'requests':{'KH-2':dict(mail='M-3',create=True,lines={'BOX':9},pdf='PO-72.pdf')}}
        result=sales_plan(data,req,date(2025,5,1),True)
        self.assertEqual(result['requests']['KH-2']['lines'],[['BOX',3,125]])
        self.assertEqual(result['requests']['KH-2']['total'],375)
        req['requests']['KH-2']['appendix']='wrong.csv'
        self.assertRaises(ValueError,sales_plan,data,req,date(2025,5,1),True)

    def test_labelled_contact_sheets(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            rows=[]
            for i in range(8):
                page=Image.new('RGB',(600,720),'white')
                ImageDraw.Draw(page).rectangle((66,34,508,180),fill='black')
                src=root/f'page-{i}.png'
                page.save(src)
                rows.append(['M-2','M-2 document.pdf',str(src)])
            code=_SHEETS.replace("root=Path(tempfile.mkdtemp(prefix='mail-evidence-'))","root=base").replace(
                '    assert re.fullmatch(r', '    assert p.parent==base or re.fullmatch(r')
            out=[]
            exec(code,dict(rows=rows,base=root,print=out.append))
            paths=json.loads(out[0])
            self.assertLess(len(paths),len(rows))
            total=0
            for _,_,p in paths:
                with Image.open(p) as img:
                    self.assertLessEqual(img.height,1510)
                    total+=img.height
            self.assertGreater(total,8*148)

    def test_image_command_loads_the_installed_renderer(self):
        import sys,asyncio,subprocess
        from braindead.mailroom import order_images
        from braindead.actions import program
        self.assertIn(" -S ",program("print(1)",isolated=True).splitlines()[0])
        checks=[]
        async def run(command,seconds):
            options=command.splitlines()[0].split(' - <<')[0].split()[1:]
            checks.append(options)
            self.assertIn('-I',options)
            self.assertNotIn('-S',options)
            proc=subprocess.run([sys.executable,*options,'-c','from PIL import Image,ImageFont;print(Image.new("RGB",(5,2)).width)'],
                                capture_output=True,timeout=seconds)
            self.assertEqual((proc.returncode,proc.stdout.strip()),(0,b'5'))
            return json.dumps([['','Pages','/tmp/mail-evidence-example/p.png']])
        results=asyncio.run(order_images(N(_exec=run),[['owner','file','source']]*7))
        self.assertEqual((len(checks),len(results)),(1,1))

    def test_static_writes_followed_by_exact_read(self):
        from contextlib import redirect_stdout
        import io
        data=[]
        changed=[]
        page=N(forms=[{'method':'POST','fields':[('customer_id','input')]}])
        lines=N(text='DH-2 Company',rows=[],forms=[{'method':'POST','fields':[(k,'input') for k in ['qty','price','sku']]}])
        def submit(p,i,fields):
            if p is page:
                self.assertEqual(fields['customer_id'],'KH-2')
                data.append((['DH-2','Company'],[('DH-2','visible')]))
            elif p is lines:
                lines.rows.append(([fields['sku'],'BOX',fields['price'],fields['qty']],[]))
            changed.append(fields)
            return lines
        fake=N(submit=submit,read=lambda url:lines,collect=lambda page:list(data))
        req={'KH-2':dict(customer='Company',mail='M-3',create=True,lines=[['A',1,125],['B',3,459]],body='')}
        out=io.StringIO()
        def one(v):
            a,=set(v)
            return a
        with redirect_stdout(out):
            exec(_WRITE,dict(one=one,requests=req,w=fake,menu=lambda *n:page,spa=False,__builtins__=__builtins__,re=__import__('re')))
        self.assertTrue(out.getvalue().strip().endswith('ALL_CHECKED'))
        self.assertEqual(len(changed),3)
        self.assertEqual(out.getvalue().count('CHECKED KH-'),3)
