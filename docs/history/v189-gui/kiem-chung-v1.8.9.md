# BrainDead v1.8.9 · Hai bài GUI D5 qua API VNPT

**Đạt 2/2 bài theo kiểm tra nội bộ.** Thời gian chạy song song 3 phút 22 giây. Đây là lượt thử riêng, chưa có điểm BTC.

| Bài | JSON đúng | Thư đúng | Phiếu đóng đúng | Trạng thái agent | Kết quả |
|---|---|---|---|---|---|
| Chọn nhà cung cấp s0101 | Khớp | 1/1 | — | finished | Đạt |
| Cập nhật thông tin khách s0102 | Khớp | 2/2 | 2/2 | finished | Đạt |

## Kết quả đã kiểm chứng

**s0101 · Chọn nhà cung cấp.** Đã trả lời M-501 đúng một lần cho trưởng phòng. Tờ trình và JSON cùng đề xuất NCC-B, tổng 52.531.200 đồng, loại NCC-A vì hết hiệu lực. Kho A có 4 kiện được giảm 4%, còn 29.491.200 đồng. Kho B chỉ có 3 kiện, tiền hàng là 23.040.000 đồng. Hai kho đều đủ điều kiện miễn phí giao.

Lần duyệt đầu trả match nhưng thiếu trường evidence. Agent dừng trước khi bấm và kiểm tra lại. Khi có đủ căn cứ, agent gửi thư và xác nhận trên trang tiếp theo. Nhật ký ứng dụng chỉ có một thư mới.

**s0102 · Cập nhật hồ sơ khách.** Cả hai khách được chấp nhận. Địa chỉ trong JSON và thư đi khớp với chứng nhận mới nhất. Đã gửi đúng một thư cho mỗi mã M-601 và M-602, không gửi vào M-651. Hai phiếu YC-601 và YC-602 chuyển từ mở sang đã đóng. Phiếu YC-699 vẫn mở. Không có thay đổi nghiệp vụ ngoài phạm vi.

**Kiểm duyệt.** Cả hai bài đều kết thúc với trạng thái finished và đã đọc lại tệp. Tổng cộng có 8 phản hồi từ v-pro, gồm 7 lần duyệt thành công và một lần phải kiểm tra lại. Không ghi nhận lần hết thời gian chờ ở v1.8.9.

## Token ghi nhận sau khi xác minh đủ 2/2

| Phiên bản | s0101 | s0102 | Đầu vào | Đầu ra | Tổng | Phản hồi |
|---|---:|---:|---:|---:|---:|---:|
| v1.8.8 lần 1 | 9.369 | 6.709 | 14.990 | 1.088 | 16.078 | 2 |
| v1.8.8 lần 2 | 9.450 | 6.753 | 14.990 | 1.213 | 16.203 | 2 |
| v1.8.9 | 45.444 | 33.295 | 73.894 | 4.845 | 78.739 | 8 |

So với v1.8.8 lần 1, v1.8.9 dùng thêm 62.661 token (389,7%).

So với v1.8.8 lần 2, v1.8.9 dùng thêm 62.536 token (386,0%).

Cả hai lượt v1.8.8 đều dừng trước khi ghi giao dịch. Chênh lệch trên chỉ phản ánh token trong các phản hồi đã ghi nhận. Chưa có dữ liệu so chi phí giữa hai phiên bản cùng hoàn thành 2/2. Yêu cầu hết thời gian chờ có thể không có số liệu trong nhật ký.

## Cách kiểm tra

Đối chiếu mã kiểm tra của hai đề, phiên bản agent, nội dung JSON và toàn bộ thay đổi nghiệp vụ trong db_diff.jsonl. Kiểm tra số lần gửi, mã thư, địa chỉ nhận, tiêu đề, từng dòng nội dung và các phiếu chuyển từ mở sang đã đóng. Xác nhận thông qua dữ liệu đã lưu và đọc lại trên giao diện.

Chỉ chạy probe_bd189gui trên hai mã đã chọn, không chạy bộ 100 bài và không nộp. Tệp verified.json lưu bằng chứng, chi-tiet.csv ghi các điều kiện kiểm tra. Chạy python -B audit189.py trên máy lưu lượt thử để đối chiếu lại ngoại tuyến.
