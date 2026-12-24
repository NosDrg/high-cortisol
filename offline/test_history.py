"""Per-trial regressions for the offline auditor (not a replay of any agent commands)."""
from collections import Counter
import os, unittest, json
from pathlib import Path
from offline.replay import (HERE,ROOT,fixture,read,collect,summarize,ISSUE,OPEN,OK,CLEAR,MISSING)

# Test fixtures only. No identifiers are passed to the runtime agent.
PRIOR_CLEAR='Chưa thấy lỗi trong rà soát'
PRIOR_FALSE_POSITIVE='Cảnh báo nhầm đã đối chiếu'
PRIOR_PENDING='Cần xác minh'
CONTROL_FINDINGS={
    'd3.khoi-phuc-sao-luu.s0105':'SHA-256 lệch goi_18.tar.gz',
    'd3.phan-tich-nhat-ky.s0102':'1/10,',
    'd3.phan-tich-nhat-ky.s0106':'ngoặc vuông',
}
NEW_EVIDENCE={
 'd1.cap-nhat-gia-hang-loat.s0117':'0/10',
 'd1.dieu-chinh-ton-kho.s0100':'3 mã lệch',
 'd1.dieu-chinh-ton-kho.s0106':'4 mã lệch',
 'd1.nhap-kho-theo-giao-hang.s0105':'8 dòng',
 'd1.nhap-kho-theo-giao-hang.s0125':'6 dòng',
 'd3.phan-tich-nhat-ky.s0100':'12/14',
 'd4.doi-chieu-nhap-kho.s0102':'42217200',
 'd4.xem-hop-dong.s0100':'11438000',
 'd6.cong-tac-phi.s0100':'thiếu 3',
 'd6.cong-tac-phi.s0103':'thiếu 4',
}
class HistoricalTrials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=os.environ.get('BD_AUDIT_SOURCE')
        ref=os.environ.get('BD_AUDIT_REFERENCE')
        if not source or not ref:
            raise RuntimeError('Set BD_AUDIT_SOURCE and BD_AUDIT_REFERENCE for read-only trial checks')
        cls.data=collect(Path(source),Path(ref))
        cls.primary=cls.data['bd35']
        cls.snapshot=json.loads(read(ROOT/'reports/checks.json'))
        cls.stored=cls.snapshot['bd35']

    def test_all_archived_observations_unchanged(self):
        self.assertEqual(set(self.snapshot),set(self.data))
        for name,records in self.data.items():
            self.assertEqual(set(self.snapshot[name]),set(records))
            for key,row in records.items():
                with self.subTest(sample=name,task=key):
                    self.assertEqual(row,self.snapshot[name][key])

    def test_paired_metrics(self):
        sample=self.data['v182']
        pairs={k:self.primary[k] for k in sample}
        for group,expected in [(pairs,(15,229,2604949,5)),(sample,(15,246,2216933,4)),(self.primary,(100,1607,16594714,45))]:
            values=summarize(group)
            self.assertEqual(tuple(values[x] for x in ['n','replies','tokens','eligible']),expected)
        self.assertEqual(Counter((pairs[k]['eligible'],sample[k]['eligible']) for k in pairs),
             Counter({(False,True):2,(True,False):3,(True,True):2,(False,False):8}))

    def test_selected_logs_only(self):
        self.assertEqual({name:len(x) for name,x in self.data.items()},{'bd35':100,'v182':15,'v183':4,'v184':2,'bd47':6})
        self.assertEqual([summarize(self.data[k])['shell'] for k in ('bd35','v182','bd47')],[0,17,0])
        self.assertEqual(summarize(self.data['v182'])['shell_tok'],201307)
        self.assertFalse(any(r['cache'] is not None for group in self.data.values() for r in group.values()))

    def test_vouchers_after_lost_confirmation(self):
        rows=[r for r in self.data['v184'].values() if r['voucher']]
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r['voucher']['changed']==2 and not r['voucher']['wrong'] and not r['voucher']['missing'] for r in rows))
        self.assertEqual(sorted(r['voucher']['report_ok'] for r in rows),[False,True])
        self.assertEqual(sorted(r['voucher']['trace_confirmed'] for r in rows),[0,2])

    def test_incomplete_batch_remains_separate(self):
        self.assertEqual(Counter(r['verdict'] for r in self.data['bd47'].values()),Counter({ISSUE:4,MISSING:1,CLEAR:1}))

    def test_disjoint_costs(self):
        c=summarize(self.primary)
        self.assertEqual((c['late']+c['high']-c['overlap'],c['late_tok']+c['high_tok']-c['overlap_tok']),(626,9586289))
        self.assertEqual((c['audit'],c['audit_tok']),(114,656092))

    def test_controls_and_flags_are_separate(self):
        self.assertEqual(Counter(r['baseline'] for r in self.primary.values()),Counter({PRIOR_CLEAR:45,PRIOR_FALSE_POSITIVE:2,
            MISSING:17,ISSUE:26,PRIOR_PENDING:10}))
        self.assertEqual(Counter(r['verdict'] for r in self.primary.values()),Counter({OK:34,CLEAR:12,ISSUE:37,MISSING:17}))
        self.assertEqual(sum(r['structure']=='complete' and r['verdict']==ISSUE for r in self.primary.values()),29)

def regression(name,row):
    def check(self):
        rec=self.primary[name]
        self.assertEqual(rec,self.stored[name])
        self.assertEqual(rec['structure'],row[3])
        self.assertEqual(rec['baseline'],row[4])
        self.assertTrue(rec['evidence'])
        self.assertNotEqual(rec['verdict'],OPEN)
        if row[4]==MISSING:
            self.assertLess(rec['available'],rec['needed'])
            self.assertEqual(rec['verdict'],MISSING)
            self.assertTrue(rec['stop'] in ('unverified_ui','unverified_decision','step_budget','time_budget','interrupted'))
        elif row[4]==ISSUE:
            self.assertEqual(rec['verdict'],ISSUE)
            self.assertTrue(rec['checks'] or rec['changes'] is not None)
        elif row[4]==PRIOR_PENDING:
            self.assertIn(NEW_EVIDENCE[name],rec['evidence'])
            self.assertEqual(rec['verdict'],CLEAR if name.startswith('d4.') else ISSUE)
        elif row[4]==PRIOR_FALSE_POSITIVE:
            self.assertEqual(rec['verdict'],CLEAR)
            self.assertIn('6 nguồn · 3/3',rec['evidence'])
        else:
            self.assertTrue(rec['eligible'])
            if name in CONTROL_FINDINGS:
                self.assertEqual(rec['verdict'],ISSUE)
                self.assertIn(CONTROL_FINDINGS[name],rec['evidence'])
            elif '.hoan-tien.' in name:self.assertEqual(rec['verdict'],CLEAR)
            elif '.sua-cau-hinh.' in name:self.assertIn('Cấu hình gốc nguyên vẹn',rec['evidence'])
            else:self.assertIn(rec['verdict'],(OK,CLEAR))
    return check

for name,row in fixture().items():
    setattr(HistoricalTrials,'test_'+name.replace('.','_').replace('-','_'),regression(name,row))
