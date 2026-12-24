# Kiểm chứng high-cortisol v1.9.0

Ngày 24/12/2026 · Kiểm thử ngoại tuyến của đội

## Phạm vi

Đội chọn lại 9 bài chưa đạt từ mẫu 12 bài v1.8.9. Cả 9 tình huống đã khớp phần đầu ra được kiểm tra trên bản sao Docker cô lập. Phần đọc hình ảnh, một số tọa độ và quyết định kiểm duyệt được mô phỏng. Thao tác, lưu tệp và đọc lại kết quả diễn ra trên bản sao ứng dụng.

Mục tiêu 11/12 vẫn cần kiểm tra với API VNPT trên [cùng 12 bài](../sample12.txt). Ba bài đã đạt ở phiên bản trước được giữ làm mốc riêng. Kết quả này không xác định điểm BTC, độ chính xác trên bài private hoặc chi phí token của lần chạy thật.

| Tình huống | Đã đối chiếu |
|---|---|
| D1 · Kiểm kê | Tạo 4 phiếu, loại 2 dòng, tổng chênh lệch −322.400 đồng. |
| D3 · Khôi phục | Đủ 4 tệp, khớp đường dẫn và SHA-256. |
| D3 · Nhật ký | Đọc 20 tệp và so đủ 14 sự cố theo dịch vụ, mã lỗi, thời điểm UTC+7. |
| D4 · Nhập kho | Lưu đúng tên hàng, số lượng thiếu 4 và tổng thanh toán 26.449.200 đồng. |
| D4 · Tổng theo cửa hàng | Đọc lại tên sheet, tiêu đề và 3 dòng tổng từ 7 hóa đơn. |
| D5 · Hồ sơ khách | Chỉ đóng 1 yêu cầu hợp lệ, trả lời đúng 3 thư mới nhất, không gửi trùng. |
| D5 · Chọn nhà cung cấp | Hai báo giá hợp lệ, tổng tối ưu 49.671.600 đồng, đúng 1 thư trình duyệt. |
| D6 · Công tác phí | 2 phiếu được duyệt, tổng 9.300.000 đồng. Từ chối 2 phiếu quá hạn và giữ nguyên 3 phiếu chờ ngoài phòng. |
| D6 · Công nợ | Duyệt 2 đơn, từ chối 1 đơn vượt hạn mức, danh sách chờ trống. |

Đối với thư, toàn văn được kiểm tra trên bản nháp. Hộp thư đi cho phép kiểm tra số lượt gửi, mã tham chiếu, người nhận và tiêu đề. Giao diện này không hiện lại toàn văn sau gửi.

## Tái lập

Bản ứng viên ban đầu đã đạt 704/704 kiểm thử, gồm 478 kiểm thử mã và 226 kiểm thử ngoại tuyến. Đợt đóng gói tách kiểm tra danh mục chính thức khỏi phép thử danh mục giả lập để có thể chạy từ một bản clone sạch. Mã agent giữ nguyên.

| Cách kiểm tra bản GitHub | Kết quả |
|---|---|
| Clone sạch, chưa có bộ kit | 475 đạt và 4 bỏ qua do cần bộ kit |
| Có bộ kit và dữ liệu kiểm thử nội bộ | 705/705 đạt, gồm 479 kiểm thử mã và 226 kiểm thử ngoại tuyến |

Không có lượt gọi VNPT hoặc lượt nộp nào trong lần kiểm tra đóng gói.

Bộ hồi quy lịch sử cần bộ kit, các lần chạy đã lưu và bộ bằng chứng nội bộ. Đặt `BD_AUDIT_SOURCE` và `BD_AUDIT_REFERENCE` trỏ tới hai thư mục tham chiếu của đội. Khôi phục `reports/checks.json` cùng `reports/evidence/` từ bản sao nội bộ. Bước này đọc lại 127 bản ghi lịch sử, không gửi yêu cầu mới đến mô hình.

```powershell
python -B -X utf8 run_review.py
```

Để chạy các bản sao ứng dụng, dùng Windows có Docker Desktop, bộ kit và ảnh Docker đã tải sẵn. Cần bộ tham chiếu của các lần chạy trước cho bước so sánh. Bộ mô phỏng dùng dữ liệu riêng trong `scratch-gui/`.

```powershell
python -B -X utf8 offline/fixture_check190.py inventory backup logs viewer stores profiles supplier travel credit
python -B -X utf8 offline/compare190.py
```

Không kết hợp dữ liệu mô phỏng với lượt chạy thật. Chỉ so sánh token khi các phiên bản đã hoàn thành đúng cùng một phạm vi nghiệp vụ.
