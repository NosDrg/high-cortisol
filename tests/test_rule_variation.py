"""Offline, synthetic policy changes. No model invocation or application writes."""
from copy import deepcopy
from decimal import Decimal
import unittest
from braindead.rules import apply


def refund(rate=80):
    return dict(quote=f"Hoàn {rate}% nếu còn nguyên và trong vòng 7 ngày.",
                rows=[dict(id="A",days=7,intact=True,price=1000),
                      dict(id="B",days=8,intact=True,price=400),
                      dict(id="C",days=1,intact=False,price=400)],
                conditions=[["days","<=",7],["intact","==",True]],
                base="price",percent=rate)


class Variation(unittest.TestCase):
    def test_changed_policy_and_data(self):
        for rate in (80,60,0,100):
            spec=refund(rate)
            for value in (1000,2400):
                spec["rows"][0]["price"]=value
                out=apply(spec,["  "+spec["quote"].upper().replace(" ", "\n  ")])
                self.assertEqual(out["total"],value*rate//100)
                self.assertEqual([v["match"] for v in out["rows"].values()],[True,False,False])
        self.assertRaises(ValueError,apply,refund(60),[refund(80)["quote"]])
        spec=refund(60)
        spec["percent"]=80
        self.assertRaises(ValueError,apply,spec,[spec["quote"]])

    def test_numeric_boundaries(self):
        for literal in ("17","7.5","7,5","007.5","1,7","70","-7","SKU-7","7%","7/12"):
            spec=refund()
            spec["quote"]=spec["quote"].replace("7 ngày",literal+" ngày")
            self.assertRaises(ValueError,apply,spec,[spec["quote"]])
        spec=refund()
        spec["quote"]=spec["quote"].replace("7 ngày","7,5 ngày")
        spec["conditions"][0][-1]=7.5
        self.assertEqual(apply(spec,[spec["quote"]])["total"],800)

    def test_substring_cannot_create_a_threshold_or_rate(self):
        for excerpt,source in (("7 ngày kể từ khi mua","17 ngày kể từ khi mua"),
                               ("Số ngày tối đa 7","Số ngày tối đa 7,5"),
                               ("Số ngày tối đa 7.","Số ngày tối đa 7.5"),
                               ("80% theo quy chế","180% theo quy chế")):
            self.assertRaises(ValueError,apply,dict(quote=excerpt,rows=[dict(id="Z")]),[source])

    def test_percent_and_rounding(self):
        for token,rate in (("0.8",80),("80% hoặc 60%",80),("80–90%",90),("80%%",80),
                           ("−80%",80),("1000%",1000),("80%",.8),("80%",True),("0,80%",80)):
            spec=refund()
            spec["quote"]=spec["quote"].replace("80%",token)
            spec["percent"]=rate
            self.assertRaises(ValueError,apply,spec,[spec["quote"]])
        spec=refund(12.5)
        spec["quote"]=spec["quote"].replace("12.5%","12,5 %")
        self.assertEqual(apply(spec,[spec["quote"]])["total"],125)
        spec["rows"][0]["price"]=101
        self.assertRaises(ValueError,apply,spec,[spec["quote"]])

    def test_conditions_reject_bool_number_confusion_and_unknowns(self):
        for clause in (["intact","==",1],["days","==",True],["intact",">",True],
                       ["days","eval",7],["missing","==",7],["days","<=",None],["days"]):
            spec=refund()
            spec["conditions"]=[clause]
            self.assertRaises(ValueError,apply,spec,[spec["quote"]])
        spec=refund()
        spec["quote"]=spec["quote"].replace("trong vòng","dưới")
        spec["conditions"]=[["intact","!=",False],["days","<",7]]
        self.assertEqual(apply(spec,[spec["quote"]])["total"],0)

    def test_missing_fields_and_unsupported_types(self):
        src=[refund()["quote"]]
        for spec in (None,{},dict(quote=src[0]),dict(rows=[]),dict(quote=src[0],rows=[{}])):
            self.assertRaises(ValueError,apply,spec,src)
        for change in (dict(quote=7),dict(quote=""),dict(rows=[]),dict(rows=[dict(id=" ")]),
                       dict(mode="unknown"),dict(join=None),dict(conditions=None),dict(percent=None),
                       dict(base="missing"),dict(base=[]),dict(rank="missing"),dict(rank=[]),
                       dict(limit=1),dict(rank="days",limit=True),dict(percent=float("nan"))):
            self.assertRaises(ValueError,apply,{**refund(),**change},src)
        for bad_source in (src[0],[None],[],[src[0][:10],src[0][10:]]):
            self.assertRaises(ValueError,apply,refund(),bad_source)

    def test_join_reordered_and_ranked(self):
        spec=dict(quote="Điểm từ 7, xếp các hồ sơ hợp lệ theo điểm.",rows=[dict(id="a"),dict(id="b"),dict(id="c")],
                  join=[dict(id="c",score=6),dict(id="b",score=8),dict(id="a",score=7)],
                  conditions=[["score",">=",7]],rank="score",limit=2)
        clone=deepcopy(spec)
        self.assertEqual(apply(spec,[spec["quote"]])["ranked"],["b","a"])
        self.assertEqual(spec,clone)
        for rows in (spec["join"][:-1],spec["join"]+[spec["join"][0]],
                     [dict(id="a",score=9),dict(id="c",score=4),dict(id="wrong",score=8)]):
            self.assertRaises(ValueError,apply,{**spec,"join":rows},[spec["quote"]])
        spec["rows"][0]["score"]=True
        self.assertRaises(ValueError,apply,spec,[spec["quote"]])

    def test_cutoff_ties_require_an_explicit_tiebreak(self):
        spec=dict(quote="Xếp hạng giảm dần theo điểm.",rank="score",limit=1,
                  rows=[dict(id="x",score=Decimal("0.1")),dict(id="y",score=0.1),dict(id="z",score=0)])
        self.assertRaises(ValueError,apply,spec,[spec["quote"]])
        spec["limit"]=2
        self.assertEqual(apply(spec,[spec["quote"]])["ranked"],["x","y"])

    def test_vietnamese_grouping_and_comma_decimals(self):
        for literal,threshold in (("500.000 đồng",500000),("1.000.000₫",1000000),
                                  ("2.500.000,50 VND",2500000.5),("7,50 điểm",7.5)):
            q=f"Chỉ duyệt khi tổng tiền từ {literal} trở lên."
            s=dict(quote=q,rows=[dict(id="below",x=threshold-1),dict(id="bound",x=threshold)],
                   conditions=[["x",">=",threshold]])
            out=apply(s,[q])
            self.assertFalse(out["rows"]["below"]["match"])
            self.assertTrue(out["rows"]["bound"]["match"])
            for bad in (500,1000,2500,50):
                self.assertRaises(ValueError,apply,{**s,"conditions":[["x",">=",bad]]},[q])

    def test_temporal_threshold_direction_and_omissions(self):
        q="Chỉ hoàn 80% nếu yêu cầu được gửi trong vòng 7 ngày."
        s=dict(quote=q,rows=[dict(id="X",days=10,amount=100000)],base="amount",percent=80)
        self.assertEqual(apply({**s,"conditions":[["days","<=",7]]},[q])["total"],0)
        for op in ("<",">",">=","==","!="):
            self.assertRaises(ValueError,apply,{**s,"conditions":[["days",op,7]]},[q])
        self.assertRaises(ValueError,apply,s,[q])

    def test_supported_comparisons_and_negation(self):
        for text,op in (("không vượt quá 7","<="),("tối đa 7","<="),("ít nhất 7",">="),
                        ("không muộn hơn 7","<="),("không ít hơn 7",">="),
                        ("7 điểm trở lên",">="),("7 ngày trở xuống","<="),("dưới 7","<"),
                        ("đúng 7","=="),("không bằng 7","!="),("≥ 7",">="),("vượt quá 7",">")):
            q=f"Chỉ khi có {text} mới được tính."
            s=dict(quote=q,rows=[dict(id="X",x=7)],conditions=[["x",op,7]])
            self.assertEqual(apply(s,[q])["rows"]["X"]["match"],op in ("==","<=",">="))
            self.assertRaises(ValueError,apply,{**s,"conditions":[["x",">" if op!=">" else "<",7]]},[q])

    def test_uncertain_scope_or_rates_refused(self):
        for q in ("Hoàn 80% nếu trong vòng 7 ngày, ngoại trừ hàng lỗi.",
                  "Hoàn 80% trong vòng 7 ngày trừ trường hợp đã đổi.",
                  "Không hoàn 80% trong vòng 7 ngày.",
                  "Hoàn không quá 80% trong vòng 7 ngày.",
                  "Hoàn từ 80% trong vòng 7 ngày.",
                  "Hoàn 80% trong vòng 7 triệu đồng.",
                  "Hoàn 80% trong vòng 7 ngày nếu hàng không nguyên vẹn.",
                  "Hoàn 80% nếu không trên 7 ngày."):
            s=dict(quote=q,rows=[dict(id="T",days=2,cost=100)],conditions=[["days","<=",7]],
                   base="cost",percent=80)
            self.assertRaises(ValueError,apply,s,[q])
        q="Hoàn 80% trong vòng 7 ngày"
        s=dict(quote=q,rows=[dict(id="T",days=2,cost=100)],conditions=[["days","<=",7]],
               base="cost",percent=80)
        for full in ("Không "+q,q+", trừ trường hợp giao sai.",q+". Ngoại trừ hàng đã bóc.",q+" chỉ khi có hóa đơn."):
            self.assertRaises(ValueError,apply,s,[full])

    def test_only_ranked_rows_receive_amount(self):
        q="Chỉ thưởng 10% cho người đứng đầu."
        s=dict(quote=q,rows=[dict(id="A",score=10,salary=1000),dict(id="B",score=9,salary=2000)],
               base="salary",percent=10,rank="score",limit=1)
        out=apply(s,[q])
        self.assertRaises(ValueError,apply,{**s,"limit":2},[q])
        self.assertEqual(out["ranked"],["A"])
        self.assertEqual([v["amount"] for v in out["rows"].values()],[100,0])
        self.assertEqual(out["total"],100)
        s["rows"].append(dict(id="C",score=12,salary=123))
        s["quote"]=q+" Chỉ xét người có điểm không vượt quá 10."
        s["conditions"]=[["score","<=",10]]
        out=apply(s,[s["quote"]])
        self.assertEqual(out["ranked"],["A"])
        self.assertEqual(out["total"],100)
        self.assertFalse(out["rows"]["C"]["match"])

    def test_limit_from_quote_and_ascending_price(self):
        q="Chọn 2 nhà cung cấp có giá thấp nhất để hỗ trợ 10%."
        spec=dict(quote=q,rows=[dict(id="AX",price=1000),dict(id="CX",price=400),dict(id="ZY",price=540)],
                  rank="price",limit=2,base="price",percent=10)
        res=apply(spec,[q])
        self.assertEqual(res["ranked"],["CX","ZY"])
        self.assertEqual(res["total"],94)
        self.assertRaises(ValueError,apply,{**spec,"limit":1},[q])
        for changed in ("Chọn top 1 người nhận 10%.", "Chọn 2 người có điểm cao nhất và thấp nhất, hỗ trợ 10%."):
            self.assertRaises(ValueError,apply,{**spec,"quote":changed},[changed])
