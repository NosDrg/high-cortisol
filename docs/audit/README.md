# Rà soát v1.9.0 trên D1–D6

[Hướng dẫn chạy lại](../ban-giao.md) · [Các phiên bản trước](../history/README.md) · [Quy trình chung](../../README.md)

**Ưu tiên kiểm tra quyết định trước khi agent ghi dữ liệu và đọc lại từng thay đổi trước khi báo xong.** Các phép thử dưới đây gọi từng hàm với dữ liệu giả lập. Một bước kiểm duyệt tiếp theo vẫn có thể chặn kế hoạch sai. Chưa có căn cứ để suy ra tỷ lệ lỗi thực tế trên đề private.

## Những trường hợp cần kiểm tra khi sửa

| Nhóm | Cách tái hiện ở v1.9.0 | Điều cần giữ đúng |
|---|---|---|
| D1 | Nhận 8/10 sản phẩm ở lần giao cuối. Quy chế cấm đóng đơn thiếu hàng nhưng [hàm lập kế hoạch](../../kit/braindead/stock.py) trả về `close=True`. | Giữ đơn mở khi điều kiện đóng đơn chưa thỏa. |
| D2 | [Hàm đọc số tiền](../../kit/braindead/voucher_rules.py) đổi `-1.200.000` thành `1200000`. | Phân biệt số âm và số dương, hoặc từ chối giá trị không hợp lệ trước khi cộng. |
| D3 | Thêm ngày ban hành quy chế vào trước ngày cần báo cáo. [Bộ phân tích nhật ký](../../kit/braindead/evidence_files.py) chọn ngày đầu tiên và đếm 0 thay vì 2 lỗi giả lập trong cả 4 đề. | Dùng đúng ngày mục tiêu, kể cả khi văn bản có nhiều ngày. |
| D4 | Đổi `dd/mm/yyyy` thành `ngày/tháng/năm`. [Bộ kiểm tra bảng](../../kit/braindead/table_output.py) chấp nhận `31/02/2026` ở cả 3 đề hóa đơn viết tay. | Luôn kiểm tra tính hợp lệ của ngày sau khi chuẩn hóa. |
| D5 | Với thư “Xin báo giá, không đặt các mặt hàng…”, [hàm lập kế hoạch](../../kit/braindead/mailroom.py) vẫn đề xuất tạo đơn. | Chỉ tạo đơn khi có ý định mua rõ ràng. |
| D6 | [Hàm kiểm tra hoàn tiền](../../kit/braindead/shop.py) chấp nhận đề xuất 1.000.000 đồng khi hồ sơ chỉ còn 100.000 đồng và quy chế loại lý do này. | Đối chiếu từng dòng với số tiền còn được hoàn và điều kiện áp dụng. |

Hai kiểm tra khác cùng liên quan đến [cách áp dụng quy tắc](../../kit/braindead/rules.py). Đổi “thấp nhất” thành “thấp hơn cả” khiến lựa chọn chuyển từ nhà cung cấp giá 1 triệu sang 1,5 triệu. Với cùng quy định thưởng 10% doanh thu thuần, truyền nhầm cột doanh thu gộp làm kết quả tăng từ 100.000 lên 150.000 đồng.

## Độ nhạy với đề và định dạng

[53 biến thể trên 49 đề](variants.json) đều làm đổi ít nhất một kết quả ở hàm được chọn. Cả 53 đối chứng chỉ thêm dòng trắng đều giữ nguyên kết quả. Đây là các trường hợp đã chọn để tái hiện vấn đề. Một số biến thể đổi cả tên trường, tệp hoặc định dạng nên cần xem [chi tiết từng thay đổi](../../README.md#rủi-ro-overfit) trước khi kết luận.

Trong một phép thử riêng, thay phần mở rộng JSON của đầu ra bằng CSV làm số đề bật `ledger.protected` lúc khởi tạo giảm từ 54 xuống 0. Phép thử đo cờ bảo vệ tại thời điểm khởi tạo. Nó chưa kiểm tra các hàng rào ở bước thực thi.

## Tệp đối chiếu

| Tệp | Phạm vi |
|---|---|
| [Danh sách vấn đề](danh-sach-loi-D1-D6.md) · [CSV](danh-sach-loi-D1-D6.csv) | 124 dòng gồm lỗi, giới hạn và các ghi nhận lịch sử. Nhiều dòng có thể cùng một nguyên nhân. |
| [37 dạng](37-dang-bai.csv) · [100 đề của bd35](100-de-lich-su-bd35.csv) | Phân loại và bằng chứng từ lịch sử. |
| [checks.json](checks.json) | 127 bản kiểm tra trước đây thuộc 5 lượt, có thể có cùng mã đề ở nhiều lượt. |
| [probes.json](probes.json) | Kết quả gốc của [kiểm tra thành phần](../../tools/audit_components.py). |
| [variants.json](variants.json) | Kết quả gốc của [kiểm tra biến thể và quyết định nghiệp vụ](../../tools/audit_variants.py). |

Hai công cụ ghi kết quả mới vào `reports/`. So sánh với các tệp trên sau khi sửa. Kết quả khác cần được đọc cùng điều kiện nghiệp vụ, vì tái hiện chính xác lỗi cũ chỉ xác nhận môi trường kiểm thử.
