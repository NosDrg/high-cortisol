# BrainDead v1.8.7 · Kiểm tra 5 bài D1/D5 bằng API VNPT

**3/5 bài đạt đối chiếu nghiệp vụ nội bộ**, 3/5 bài có `answer.json`. Tổng 268.854 token, −68,5% so với v1.8.6 và −73,6% so với bd35.

Harbor chạy đúng 5 bài trong `probe_bd187five`, tối đa 3 bài đồng thời, giới hạn 24 bước mỗi bài. Thời gian thực của lượt mới là **10 phút 29,4 giây**. Hai mốc cũ được đọc từ kết quả đã lưu. Chưa chạy lại bộ 100 bài và chưa nộp lên BTC.

Bộ lọc tự động của kit báo 2/5 bài đầy đủ. Khi đối chiếu thêm dữ liệu trong ứng dụng, bài B2B cũng đạt dù bị gắn cờ vì danh sách rỗng. Hai bài D5 chưa đạt đều hết bước và thiếu tệp kết quả.

## Đối chiếu cùng 5 mã bài

| Phiên bản | Đạt nghiệp vụ | Có JSON | Hết bước | Hết giờ | Phản hồi LLM | Đầu vào | Đầu ra | Tổng token |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bd35 (1.7.7) | 0/5 | 3/5 | 5 | 0 | 117 | 994.484 | 24.890 | 1.019.374 |
| v1.8.6 | 0/5 | 1/5 | 4 | 0 | 109 | 839.456 | 13.521 | 852.977 |
| v1.8.7 | 3/5 | 3/5 | 2 | 0 | 47 | 261.163 | 7.691 | 268.854 |

| Bài | bd35 | v1.8.6 | v1.8.7 | So với 1.8.6 | So với bd35 | Kết quả 1.8.7 |
|---|---:|---:|---:|---:|---:|---|
| D1 · Điều chỉnh tồn kho s0105 | 188.756 | 189.943 | 7.206 | −96,2% | −96,2% | Đạt |
| D1 · Nhập kho theo phiếu giao s0112 | 246.294 | 222.104 | 9.660 | −95,7% | −96,1% | Đạt |
| D5 · Đơn B2B theo thư s0104 | 227.285 | 135.739 | 7.004 | −94,8% | −96,9% | Đạt |
| D5 · Chọn nhà cung cấp s0101 | 180.371 | 139.738 | 127.484 | −8,8% | −29,3% | Chưa đạt |
| D5 · Cập nhật hồ sơ khách s0102 | 176.668 | 165.453 | 117.500 | −29,0% | −33,5% | Chưa đạt |

## Thay đổi thực tế trong ứng dụng

| Bài | bd35 | v1.8.6 | v1.8.7 |
|---|---|---|---|
| Điều chỉnh tồn kho | 0/3 phiếu kiểm kê, 0/3 mã thay đổi, phân loại thiếu hoặc sai | 0/3 phiếu kiểm kê, 0/3 mã thay đổi, phân loại thiếu hoặc sai | 3/3 phiếu kiểm kê, 3/3 mã thay đổi, phân loại khớp |
| Nhập kho theo phiếu giao | 0/2 phiếu nhập, 0/6 dòng hàng | 0/2 phiếu nhập, 0/6 dòng hàng | 2/2 phiếu nhập, 6/6 dòng hàng, tồn kho và 2 đơn mua khớp |
| Đơn B2B theo thư | 1 đơn, 0 dòng hàng, 0 thư | 1 đơn, 0 dòng hàng, 0 thư | 1 đơn, 3 dòng hàng, 0 thư, 65.458.000 đ |
| Chọn nhà cung cấp | 0/1 thư đề xuất, báo cáo khớp | 0/1 thư đề xuất, báo cáo thiếu hoặc sai | 0/1 thư đề xuất, báo cáo thiếu hoặc sai |
| Cập nhật hồ sơ khách | 1/2 thư, 0/2 phiếu đã đóng | 0/2 thư, 0/2 phiếu đã đóng | 0/2 thư, 0/2 phiếu đã đóng |

## Vì sao ba bài đầu giảm mạnh

Điều chỉnh tồn, nhập kho và đơn B2B dùng tổng 23.870 token với 6 phản hồi. Cùng ba mã bài này, v1.8.6 dùng 547.786 token với 67 phản hồi và bd35 dùng 662.335 token với 72 phản hồi.

Mỗi bài v1.8.7 có một lượt lập kế hoạch bằng `plan_stock` hoặc `review_mail` và một lượt `audit_decision`. Sau khi duyệt, agent thực hiện các thao tác, đọc lại trạng thái và kiểm tra tệp bằng mã cục bộ. Cả ba nhật ký đều ghi `verified_workflow_and_files`.

- **Ba phiếu kiểm kê** của KHO-LB tham chiếu BBKK-2611-LB. LAC-NHAN giảm 8 trong định mức. KDR-NT18 giảm 3 và DG-HL34 giảm 9, cả hai chờ xử lý. Số trên phiếu, biến động tồn và phân loại trong JSON khớp nhau.
- **Hai phiếu nhập kho** ghi nhận một phần DMH-6234 và nhận đủ DMH-6238. Sáu dòng nhập khớp số tăng trong kho và trên đơn mua. Báo cáo ghi thiếu 10 LED-DL-9, thừa 40 LED-T8-22 và từ chối PGH2611-0978.
- **Đơn B2B của KH-204** gồm 12 MIN-CN2900, 10 UPS-SA1000 và 3 MUC-HP12, tổng 65.458.000 đồng. Bộ lọc định dạng gắn cờ `empty_collections` vì cả hai danh sách ngoại lệ đều rỗng. Đối chiếu từng dòng hàng, đơn giá và yêu cầu cho thấy hai danh sách rỗng là hợp lệ. v1.8.6 cũng báo `finished` và ghi hai danh sách rỗng, nhưng đơn chỉ có phần đầu.

## Hai bài cần thao tác màn hình

Nhóm này dùng **244.984 token**, chiếm 91,1% tổng token v1.8.7. Cột bước lập kế hoạch đếm theo thứ tự phản hồi LLM có trong nhật ký.

| Bài | Trạng thái | Phản hồi | Có work_queue | Lần đầu gọi plan_desk_mail | fill_reply | save_desk | Có JSON |
|---|---|---:|---:|---:|---:|---:|---|
| Chọn nhà cung cấp | step_budget | 22 | 19 | 16 | 1 | 1 | Thiếu |
| Cập nhật hồ sơ khách | step_budget | 19 | 17 | 16 | 0 | 0 | Thiếu |

### Chọn nhà cung cấp · s0101

M-501 yêu cầu 21 và 13 chiếc theo từng kho, xét ngày 19/05/2026 và giao trong tối đa 10 ngày. Ở phản hồi thứ 16, đầu vào cho công cụ tính giá gán cho NCC-B mức 4 chiếc/kiện, 6.480.000 đồng/kiện và 12 ngày giao hàng. Ảnh IMG_0003.png trong M-503 ghi 6 chiếc/kiện, 7.680.000 đồng/kiện và 10 ngày giao hàng. Một số trường khác như chiết khấu, phí giao và hạn hiệu lực cũng bị đọc sai.

Với dữ liệu agent nhập, kế hoạch loại nhầm NCC-B và chọn NCC-D giá 57.152.000 đồng. Khi chỉ thay bản ghi NCC-B bằng dữ liệu đọc từ ảnh gốc trong bộ nhớ và gọi lại hàm tính giá ngoại tuyến, kết quả là NCC-B với 29.491.200 + 23.040.000 = **52.531.200 đồng**. Chênh lệch 4.620.800 đồng. Chỉ NCC-A bị loại vì hết hiệu lực. Thử nghiệm này dùng `kiem-tra-bao-gia.py` và giữ nguyên toàn bộ kết quả Harbor.

Agent đã điền bản nháp. Lệnh lưu bị chặn vì thiếu thời gian để duyệt và đọc lại. Trạng thái cuối là `step_budget`, không có thư đi và thiếu `answer.json`. Cần xử lý cả lỗi lấy dữ liệu lẫn việc đến bước lưu quá muộn.

### Cập nhật hồ sơ · s0102

Phạm vi đúng gồm YC-601 và YC-602. YC-699 chỉ hỏi lịch giao hàng. Thư mới nhất là M-601 và M-602, trong đó M-602 thay M-651. Ảnh giấy chứng nhận của cả hai có dấu và khớp mã số doanh nghiệp. Yêu cầu là hai thư phản hồi, hai phiếu đóng và báo cáo đúng địa chỉ.

Ở phản hồi 4, agent đã đọc được YC-601, YC-602 và nhận ra YC-699 ngoài phạm vi. Đến phản hồi 16 và 18, cả hai kế hoạch đều khai 4 yêu cầu nhưng truyền 5 khóa theo mã phiếu, có cả YC-603 và YC-604 không tồn tại, cùng YC-699. Công cụ cần 2 khóa theo mã khách hàng. Cả hai lần đều bị chặn với thông báo “Thiếu hồ sơ trong phạm vi”. Kết quả cuối cùng ghi nhận 0/2 thư, 0/2 phiếu đã đóng.

### Ưu tiên tiếp theo

1. Sau mỗi lần mở thư, xác nhận mã thư và nhà cung cấp trên màn hình trước khi lưu các trường. Nếu thiếu ảnh đúng, yêu cầu đọc lại đúng thư đó. Đối chiếu riêng các giá trị có thể làm đổi quyết định như số ngày giao và giá mỗi kiện.
2. Chốt danh sách phiếu thuộc phạm vi ngay khi đọc được bảng. Khi phải quay lại trang hoặc thử lại sau một lần gọi quá hạn, giữ danh sách này và tiếp tục từ mục còn thiếu. Chừa số bước cần thiết cho lưu, xác nhận, đọc lại và xuất tệp.

## Cách kiểm chứng

- `audit187.py` ghép theo mã bài đầy đủ và kiểm tra mã đối chiếu của đề, phiên bản agent, nhật ký phản hồi và dữ liệu Harbor. Đã kiểm tra lại dấu vết tệp gốc của hai lượt cũ. Mã hậu kiểm dùng lại `postcheck.py` và `measure.py` trong thư mục báo cáo v1.8.6 trên máy này. Kết quả mới được ghi riêng.
- Kiểm tra nghiệp vụ yêu cầu đồng thời JSON đúng và thay đổi ứng dụng đúng. Phần đối chiếu dựa vào `db_diff.jsonl`, bỏ các dòng nhật ký hệ thống, kiểm tra số lượng dòng, mã, trạng thái, giá trị và thư gửi đi theo yêu cầu của từng bài.
- Token là tổng đầu vào và đầu ra từ các phản hồi ghi trong `trajectory.json`. Đã đối chiếu số này với tổng của từng bài và bộ đếm Harbor. Cả hai bài màn hình đều có cờ `model_timeout` ở ba phiên bản. Số phản hồi có thể thấp hơn số bước vì lần chờ quá hạn cũng có thể dùng một bước. Nhật ký không đủ để xác nhận phí thực thu, token cache hoặc lượng token phía dịch vụ có thể đã xử lý cho yêu cầu quá hạn.
- Đây là năm bài từng lỗi được chọn có chủ đích, mỗi bài chạy một lần ở v1.8.7. Kết quả chưa cho biết điểm BTC hay tỷ lệ đạt trên 100 bài.

Chi tiết 15 dòng nằm trong `chi-tiet.csv`. Tệp `verified.json` lưu số liệu, danh sách công cụ theo từng phản hồi và dấu vết tệp để kiểm tra lại.
