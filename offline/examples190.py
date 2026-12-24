"""Hand-read test facts. No entry in this module is available to the agent."""
def visual(name,phase):
    if name=='viewer':
        if '"next"' in phase:return dict(next=[283,768])
        if '"first"' in phase:return dict(first=[1156,596],save=[969,689])
        lines=[('Bột giặt túi 3 kg',18,25000,18),('Giấy ăn túi 100 tờ',44,25000,44),('Đường cát trắng',15,105000,11),
               ('Mì gói gia vị',57,250000,57),('Mì ăn liền ly',11,65000,11),('Nước rửa chén 800 ml',44,155000,44)]
        return dict(vat=8,subtotal=24910000,invoice={k:[n,p,n*p] for k,n,p,a in lines},received={k:a for k,n,p,a in lines})
    if name=='supplier':return dict(rule='packs_per_warehouse_net',mail='M-501',to='truong.phong@hoabinh.vn',date='2026-07-20',days=7,demand=[9,26],count=2,
       quotes={'NCC-A':[4,5160000,5,7,600000,27000000,6,'2026-08-02',True,True],'NCC-B':[6,8700000,3,10,1400000,30000000,6,'2026-08-04',True,True]})
    if name=='profiles':return dict(count=3,order={'YC-601':1,'YC-602':2,'YC-603':3},
       messages=[['KH-603','M-603','hoso@phumy.vn','2026-05-20 10:12'],['KH-602','M-602','ketoan@saoviet.vn','2026-05-20 09:11'],
                 ['KH-601','M-601','admin@minhthanh.vn','2026-05-20 09:10'],['KH-603','M-652','hoso@phumy.vn','2026-05-20 08:12']],
       tickets={'KH-601':['YC-601','0106112201','M-601','0106112201',False,'108 Trần Duy Hưng, Cầu Giấy, Hà Nội'],
       'KH-602':['YC-602','0106112202','M-602','0106112288',True,'250 Hai Bà Trưng, Quận 1, TP.HCM'],
       'KH-603':['YC-603','0307223303','M-603','0307223303',True,'64 Điện Biên Phủ, Hồng Bàng, Hải Phòng']})
    if name=='credit':
        rows=[['DH-40100','KH-4809','2026-12-02 07:36',32067000],['DH-46408','KH-4809','2026-12-02 07:38',19080000],['DH-44456','KH-1637','2026-12-02 07:59',63995000]]
        if '"orders"' in phase:return dict(days=15,orders=rows,count=3)
        if 'KH-4809' in phase:return dict(customer='KH-4809',grade='Bạc',limit=150000000,debt=117933000,invoices={'HD-69159':[175833000,'2026-12-21',57900000],'HD-65197':[32500000,'2026-09-01',32500000]})
        return dict(customer='KH-1637',grade='Bạc',limit=200000000,debt=106105000,invoices={'HD-66372':[127505000,'2026-12-03',21400000],'HD-66107':[47500000,'2026-10-09',47500000]})
    raise AssertionError(name)
def expected(name):
    if name=='travel':return dict(tong_duyet=9300000,tu_choi={'DN-5057':'QUA_HAN_NOP','DN-5063':'QUA_HAN_NOP'})
    if name=='credit':return dict(da_duyet=['DH-40100','DH-44456'],tu_choi={'DH-46408':'VUOT_HAN_MUC'})
    if name=='supplier':return dict(de_xuat='NCC-A',tong_gia_tri=49671600,bi_loai={})
    if name=='profiles':
        return dict(khach_hang={k:dict(ket_qua='TU_CHOI' if r else 'CHAP_NHAN',reason_code=r,dia_chi_moi=a) for k,r,a in [
          ('KH-601','THIEU_DAU',None),('KH-602','SAI_MST',None),('KH-603',None,'64 Điện Biên Phủ, Hồng Bàng, Hải Phòng')]})
    raise AssertionError(name)
