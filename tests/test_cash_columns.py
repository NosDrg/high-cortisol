import unittest
from braindead.voucher_rules import cash_rows

class JoinedCells(unittest.TestCase):
    def setUp(self):
        self.row=[(55,47,'Số phiếu'),(51,67,'PC2345-01'),(310,67,'Hành chính 12/04/2026'),(498,67,'17.000.000. Chờ xử lý')]

    def test_joined_fields(self):
        self.assertEqual(cash_rows(self.row),([['PC2345-01','12/04/2026',17000000]],{'PC2345-01':(51,67)}))

    def test_mixed_status_or_two_dates(self):
        for other in ['Đã duyệt','15.000.000 đ Chờ xử lý','01/04/2026']:
            case=self.row[:-1]+[(500,67,other)] if other=='Đã duyệt' else self.row+[(290,68,other)]
            self.assertRaises(ValueError,cash_rows,case)
