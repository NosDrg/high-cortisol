# Lịch sử thử nghiệm và chi phí

[Hướng dẫn bàn giao](../ban-giao.md) · [Rà soát D1–D6](../audit/README.md) · [Agent v1.9.0](../../README.md)

Các bảng lưu kết quả theo từng lượt với tên dự án cũ BrainDead. Bài, phiên bản và mức độ kiểm tra khác nhau giữa các lượt. Khi so sánh, hãy ghép theo mã đề và đối chiếu nghiệp vụ trước khi so token. Những bài được chọn vì từng gặp lỗi không đại diện cho toàn bộ 100 bài.

| Phiên bản | Nội dung | Số liệu |
|---|---|---|
| v1.7.7 · bd35 | [Đối chiếu 100 bài](bd35/doi-chieu-100.csv) · [Phiếu chi](bd35/phieu-chi.csv) | [Hiệu năng](bd35/hieu-nang.csv) · [Ngân sách](bd35/ngan-sach.csv) · [So sánh 15 bài](bd35/so-sanh-15.csv) |
| v1.8.6 | [11 bài D1 và D5](v186/doi-chieu-11-bai.md) | [CSV](v186/chi-tiet-11-bai.csv) |
| v1.8.7 | [5 bài còn lỗi](v187/so-sanh-5-bai.md) | [CSV](v187/chi-tiet.csv) |
| v1.8.8 | [2 bài GUI](v188/so-sanh-2-bai.md) · [Thử lại](v188-repeat/so-sanh-2-bai-lan-2.md) | [CSV lần 1](v188/chi-tiet.csv) · [CSV lần 2](v188-repeat/chi-tiet.csv) |
| v1.8.9 | [2 bài GUI](v189-gui/kiem-chung-v1.8.9.md) | [Chi tiết](v189-gui/chi-tiet.csv) · [Token](v189-gui/token.csv) |
| v1.8.9 | [12 bài D1–D6](v189-12/kiem-chung-12-bai.md) | [CSV](v189-12/chi-tiet.csv) |
| v1.9.0 | [9 tình huống có mô phỏng trong Docker](../kiem-chung-1.9.0.md) | [Rà soát ngoại tuyến](../audit/README.md) |

Báo cáo 12 bài v1.8.9 tổng hợp các phần của hai lượt thử sau gián đoạn. Không dùng báo cáo này làm một batch nộp. Mốc 37,4 điểm của bd35 do đội ghi nhận. Các tỷ lệ trong báo cáo kiểm thử là kết quả đối chiếu nội bộ.

Bản công khai bỏ đường dẫn thư mục chạy và cột định danh thư mục khi có. Các tệp xác minh gốc, ảnh, nhật ký và một số script đo lịch sử có đường dẫn riêng của máy chạy được giữ trong gói khôi phục nội bộ. Để tái kiểm tra mã hiện tại, dùng [các lệnh ngoại tuyến](../ban-giao.md).
