# BrainDead v1.8.8 · Kiểm tra lại hai bài GUI D5

**Lượt 2 đạt 0/2 theo kiểm tra nội bộ.** Harbor ghi 16.203 token trong 2 phản hồi, gồm 14.990 token đầu vào và 1.213 token đầu ra.
Hai bài chạy song song từ 01:16:13 ngày 24/12/2026 theo giờ máy trong 3 phút 13,2 giây.

## Kết quả trên đúng hai mã đề

| Phiên bản | Đạt | JSON | Thư đi | Đóng phiếu | Phản hồi | Token s0101 | Token s0102 | Tổng token | Lượt mới so với mốc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bd35 (1.7.7) | 0/2 | 2/2 | 1/3 | 0/2 | 45 | 180.371 | 176.668 | 357.039 | −95,5% |
| v1.8.6 | 0/2 | 0/2 | 0/3 | 0/2 | 42 | 139.738 | 165.453 | 305.191 | −94,7% |
| v1.8.7 | 0/2 | 0/2 | 0/3 | 0/2 | 41 | 127.484 | 117.500 | 244.984 | −93,4% |
| v1.8.8 lần 1 | 0/2 | 0/2 | 0/3 | 0/2 | 2 | 9.369 | 6.709 | 16.078 | +0,8% |
| v1.8.8 lần 2 | 0/2 | 0/2 | 0/3 | 0/2 | 2 | 9.450 | 6.753 | 16.203 | — |

Cả hai bài đều hết bước trong bd35, v1.8.6 và v1.8.7. bd35 ghi hai tệp nhưng chỉ gửi một thư trả lời M-601 và chưa đóng phiếu nào. v1.8.6 và v1.8.7 đều thiếu tệp và không ghi giao dịch.

## Nhật ký hai lượt v1.8.8

| Bài | Lượt | Trạng thái agent | Quyết định kiểm duyệt | Thư đi | Phiếu đóng | JSON | Token vào | Token ra |
|---|---:|---|---|---|---|---|---:|---:|
| Chọn nhà cung cấp s0101 | 1 | unverified_ui | conflict | — | — | Thiếu | 8.747 | 622 |
| Chọn nhà cung cấp s0101 | 2 | unverified_ui | conflict | — | — | Thiếu | 8.747 | 703 |
| Cập nhật thông tin khách s0102 | 1 | unverified_ui | conflict | — | — | Thiếu | 6.243 | 466 |
| Cập nhật thông tin khách s0102 | 2 | unverified_ui | conflict | — | — | Thiếu | 6.243 | 510 |

**Lỗi lặp lại.** Cả hai lần, hai bài đều dừng trước khi lưu. Mỗi nhật ký thay đổi trong ứng dụng ghi 0 sự kiện. Mức giảm 93,4% token so với v1.8.7 chủ yếu phản ánh việc dừng sớm. Chưa đo được lượng token cần để hoàn thành hai bài.

**s0101 · Chọn nhà cung cấp.** Bản nháp đề xuất NCC-B với 52.531.200 đồng. Kho A đủ 4 kiện nên được giảm 4%, còn 29.491.200 đồng. Kho B chỉ có 3 kiện, giá đúng là 23.040.000 đồng. Bộ kiểm duyệt tính kho B còn 22.118.400 đồng, làm tổng thấp hơn 921.600 đồng. Lần 1, bộ kiểm duyệt giải thích sai nhưng vẫn ghi số tiền đúng trong quyết định. Lần 2, bộ kiểm duyệt ghi luôn 51.609.600 đồng trong quyết định. Cả hai lần đều chặn thư trả lời M-501.

**s0102 · Cập nhật thông tin khách.** Agent nhận diện đúng YC-601, YC-602 và hai thư M-601, M-602. Cả hai lần, bộ kiểm duyệt đòi bằng chứng của bước thư khi đang duyệt lưu phiếu. Lần 1 yêu cầu ảnh thư đã gửi. Lần 2 yêu cầu ảnh soạn thư. Hai phiếu vẫn mở và chưa có thư đi.

**Thời gian và hạn mức.** Lần 2 mất 193,2 giây so với 112,9 giây lần 1. Cả hai bài lần 2 đều ghi nhận hết thời gian chờ khi duyệt, sau đó nhận được phản hồi. Harbor không chạy lại bài nào. Token đầu vào giữ nguyên 14.990. Token đầu ra tăng từ 1.088 lên 1.213. Nhật ký không cho biết VNPT có tính token cho yêu cầu hết thời gian chờ hay không.

**Ưu tiên sửa.** Kiểm tra ngưỡng giảm giá bằng phép tính riêng từng kho. Khi duyệt lưu phiếu, chỉ kiểm tra phiếu và chứng từ liên quan. Sau khi gửi, đọc lại thư đi và trạng thái phiếu trước khi ghi JSON.

## Cách đối chiếu

Chỉ chạy mới probe_bd188gui2. Đọc lại kết quả của bd35, probe_bd186five, probe_bd187five và probe_bd188gui. Mã kiểm tra của từng đề khớp ở cả năm lượt. Không chạy bộ 100 bài và không nộp bài.

Đối chiếu nội dung JSON với đề, kiểm tra người nhận, mã thư, các dòng tiếng Việt và trạng thái phiếu trong nhật ký thay đổi của ứng dụng. Bản nháp hoặc quyết định trong phản hồi kiểm duyệt chưa chứng minh giao dịch đã được lưu.

Tổng token khớp giữa nhật ký phản hồi và báo cáo Harbor. Thời gian từng bài trong CSV có phần chạy đồng thời. Số phản hồi chỉ tính những lượt có kết quả ghi lại. Không suy ra chi phí tiền, tỷ lệ cache hay điểm BTC từ hai bài.

Có thể chạy python -B audit_repeat.py để kiểm tra lại bằng dữ liệu trên máy này. Bảng chi-tiet.csv có 10 dòng. Tệp verified.json chứa các chỉ số, mã kiểm tra và đường dẫn đến từng kết quả gốc.
