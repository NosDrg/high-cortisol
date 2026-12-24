"""Replay local GUI screenshots with no app, model, filesystem lookup by agent, or network."""
import unittest
from pathlib import Path
from PIL import Image
from functools import lru_cache
from braindead.desk_mail import quotes,profiles
from braindead.desk_reader import choose_messages
from braindead.desk_pixels import View
from offline.desk_examples187 import PROFILES,SUPPLIER

@lru_cache(12)
def frame(kind,i):
    file=Path(__file__).resolve().parents[1]/'reports'/'evidence'/kind/f'{i:02}.png'
    with Image.open(file) as im:return View(im.convert('RGB').tobytes())

class QuotePixels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box=frame('supplier',1).inbox('supplier')

    def test_letter_and_request_not_inferred(self):
        v=frame('supplier',2)
        item=v.request('M-501',self.box['M-501'])
        self.assertEqual(item,{k:SUPPLIER[k] for k in ('date','demand','mail','days','to')})
        self.assertTrue(frame('supplier',3).policy())
        self.assertFalse(v.policy())

    def test_rebuild_whole_quote_from_pixels(self):
        got={}
        for key,idx in zip(('M-505','M-504','M-503','M-502'),(5,6,7,9)):
            who,fields=frame('supplier',idx).quote(key,self.box[key])
            got[who]=fields
        self.assertEqual(got,SUPPLIER['quotes'])
        self.assertEqual(got['NCC-B'][:2],[6,7680000])
        self.assertEqual(got['NCC-B'][6],10)
        self.assertEqual(quotes(dict(SUPPLIER,quotes=got))[0]['tong_gia_tri'],52531200)

    def test_parked_on_another_mail(self):
        self.assertRaises(ValueError,frame('supplier',6).quote,'M-503',self.box['M-503'])

    def test_wrong_sender(self):
        self.assertRaises(ValueError,frame('supplier',7).quote,'M-503',self.box['M-502'])

    def test_confirmation_part_of_different_quote(self):
        report,letters,_,_=quotes(SUPPLIER)
        v=frame('supplier',14)
        self.assertTrue(v.confirm(letters['M-501'],report))
        self.assertRaises(ValueError,v.confirm,letters['M-501'],dict(report,tong_gia_tri=57152000))
        self.assertRaises(ValueError,v.confirm,dict(letters['M-501'],mail='M-505'),report)

    def test_outbox_read(self):
        self.assertEqual(frame('supplier',18).sent('supplier'),[('M-501',SUPPLIER['to'])])
        frame('supplier',1).empty_supplier_outbox()
        self.assertRaises(ValueError,frame('supplier',18).empty_supplier_outbox)

    def test_form_not_confirmation(self):
        self.assertTrue(frame('supplier',11).form('supplier'))
        self.assertRaises(ValueError,frame('supplier',11).confirm,{},{})

class CustomerPixels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box=frame('profiles',1).inbox('profiles')
        cls.rows=frame('profiles',2).tickets()

    def test_scope_and_versions(self):
        scope,msg=choose_messages(self.box,self.rows)
        self.assertEqual(set(self.rows),{'YC-601','YC-602','YC-699'})
        self.assertEqual(set(scope),{'KH-601','KH-602'})
        self.assertEqual(scope['KH-602'][2],'M-602')
        self.assertEqual(sorted(msg),sorted(PROFILES['messages']))

    def test_both_certificates_from_pixels(self):
        scope,msg=choose_messages(self.box,self.rows)
        tickets={}
        for c,i in [('KH-601',4),('KH-602',5)]:
            mail=scope[c][2]
            tickets[c]=scope[c][:2]+frame('profiles',i).certificate(mail,self.box[mail])
        self.assertEqual(tickets,PROFILES['tickets'])
        self.assertEqual(profiles(dict(count=2,tickets=tickets,messages=msg)),profiles(PROFILES))

    def test_refuse_old_certificate(self):
        self.assertRaises(ValueError,frame('profiles',5).certificate,'M-651',self.box['M-651'])

    def test_do_not_save_if_an_extra_ticket_selected(self):
        v=frame('profiles',8)
        v.mark_check(self.rows,{'YC-601','YC-602'})
        self.assertRaises(ValueError,v.mark_check,self.rows,{'YC-602'})
        self.assertRaises(ValueError,v.mark_check,self.rows,{'YC-601','YC-602','YC-699'})

    def test_ticket_read_after_write(self):
        status=frame('profiles',24).tickets()
        self.assertEqual({k:v[1] for k,v in status.items()},{'YC-601':False,'YC-602':False,'YC-699':True})
        self.assertEqual(status['YC-699'],self.rows['YC-699'])

    def test_incremental_outbox(self):
        expected={'M-601':PROFILES['messages'][1][2],'M-602':PROFILES['messages'][0][2]}
        for n,i in enumerate([1,17,23]):
            self.assertEqual(frame('profiles',i).sent('profiles'),list(expected.items())[:n])
