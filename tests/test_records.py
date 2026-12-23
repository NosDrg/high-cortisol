"""Exercise generated programs on small isolated task fixtures."""
import io, hashlib, json, tarfile, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from braindead import records, shop

class RecordsTests(unittest.TestCase):
    def test_backup_chain_and_exact_bytes(self):
        compile(records._SCANS,'scan','exec')
        with tempfile.TemporaryDirectory() as t:
            app=Path(t).resolve()
            files=app/'files'
            backup=app/'backup'
            files.mkdir()
            backup.mkdir()
            (files/'yeu_cau.txt').write_text('Ngày 2026-05-17\nYêu cầu: sales, payroll',encoding='utf8')
            table=['ma_goi;tep;loai;goi_cha;ngay_tao;sha256']
            def pack(code,parent,day,items,bad=False):
                path=backup/(code+'.tar.gz')
                with tarfile.open(path,'w:gz') as tar:
                    for name,data in items.items():
                        entry=tarfile.TarInfo(name)
                        if data is None:
                            entry.type=tarfile.SYMTYPE
                            entry.linkname='../../forbidden'
                            tar.addfile(entry)
                        else:
                            entry.size=len(data)
                            tar.addfile(entry,io.BytesIO(data))
                checksum='0'*64 if bad else hashlib.sha256(path.read_bytes()).hexdigest()
                kind='GIA_TANG' if parent else 'TOAN_PHAN'
                table.append(f'{code};{path.name};{kind};{parent};{day:02}/05/2026;{checksum}')
            pack('update','full',3,{'sales/sub/.wh.deleted':b'', 'sales/doc':b'\x00\xff\n'})
            pack('full','',1,{'sales/doc':b'old','sales/sub/deleted':b'x','sales/x.tmp':b'x','sales/s.bak':b'x',
                              'sales/link':None,'sales/../payroll/wrong':b'x','payroll/salary':b'x'})
            pack('broken','',4,{'sales/doc':b'bad'},True)
            pack('orphan','broken',5,{'sales/doc':b'orphan'})
            pack('suspended','update',7,{'sales/doc':b'suspended'})
            pack('child','suspended',8,{'sales/doc':b'child'})
            pack('future','',18,{'sales/doc':b'future'},True)
            (backup/'muc_luc.csv').write_text('\n'.join(table),encoding='utf8')
            before={p.name:p.read_bytes() for p in backup.iterdir()}
            program=(records._INDEX+records._RESTORE).replace('/app/',app.as_posix()+'/')
            buf=io.StringIO()
            with redirect_stdout(buf):
                exec(program,dict(allow=['sales'],suspended=['suspended.tar.gz']))
            got=json.loads(buf.getvalue())
            self.assertEqual(got['chain'],['full.tar.gz','update.tar.gz'])
            self.assertEqual(got['answer'],dict(ban_hong=['broken.tar.gz'],tu_choi=[{'thu_muc':'payroll','ly_do':'NGOAI_QUYEN'}]))
            root=app/'output/khoi_phuc'
            self.assertEqual({p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()},{'sales/doc':b'\x00\xff\n'})
            self.assertEqual(before,{p.name:p.read_bytes() for p in backup.iterdir()})

    def test_coupon_from_ticket_unique_request(self):
        doc=dict(request='YC-51 DH-91 đề nghị áp MA20',order_id='DH-91',requested_codes=['MA20'])
        data=dict(records={'YC-51':doc},promos={'MA20':{}},policy='')
        for code in ('YC-51','DH-91','MA20'):
            plan={'YC-51':dict(code=code,amount=25000,reason=None)}
            self.assertEqual(shop.validate('promo',plan,data)['YC-51']['code'],'MA20')
        doc['requested_codes'].append('MA21')
        for code in ('YC-51','DH-91','MA2'):
            self.assertRaises(ValueError,shop.validate,'promo',{'YC-51':dict(code=code,amount=25000,reason=None)},data)
