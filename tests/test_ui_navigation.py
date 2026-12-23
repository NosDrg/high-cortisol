import unittest
from types import SimpleNamespace as N
from braindead.vouchers import Workflow

def table(y):
    return [(45,y,'PC-211'),(170,y,'Phòng Mẫu'),(380,y,'30.000 đ'),(801,y,'Chờ duyệt')]

class Scrolling(unittest.IsolatedAsyncioTestCase):
    async def scan(self,pages,inline):
        w=Workflow.__new__(Workflow)
        w.env=N(screen_rows=table(260))
        w.dept='Phòng Mẫu'
        w.inline=inline
        w.scope={'PC-211':30000}
        w.info={}
        w.book=N(scope=set(w.scope))
        w.before=[]
        calls=[]
        async def read(op,**kw):
            calls.append(kw.get('key',op))
            w.env.screen_rows=pages.pop(0)
        w.read=read
        await w.scan_table()
        return calls,w.info

    async def test_same_ids_changed_coordinates(self):
        calls,_=await self.scan([table(160),table(160),table(260)],False)
        self.assertEqual(calls[-1],'Home')

    async def test_last_page_hides_active_link(self):
        links=[(45,615,'Trang'),(85,615,'1'),(120,615,'2')]
        one=table(260)+links+[(1150,260,'2 dòng')]
        two=[(60,334,'PC-212'),(170,334,'Phòng Khác')]+links[:2]
        orig=table(260)
        # The second page has no readable active digit. Return through browser history.
        calls,info=await self.scan([one,two,two,two,one,orig],True)
        self.assertIn('alt+Left',calls)
        self.assertEqual(info['table_pages'],2)
        self.assertEqual(info['observed_rows'],2)
