# BrainDead v1.8.8 · Hai bài GUI D5

**0/2 đạt kiểm tra nội bộ.** Cả hai bài dừng ở lần duyệt đầu tiên. Không có thư gửi, phiếu đóng hay tệp answer.json. Harbor ghi 16.078 token qua hai phản hồi v-pro. Lượt thử chạy song song từ 01:07:40 đến 01:09:33 ngày 24/12/2026 theo giờ máy, mất 1 phút 52,9 giây.

Bốn phiên bản đều chưa hoàn thành nghiệp vụ trên cặp bài này. Token giảm mạnh vì v1.8.8 dừng sớm. Chưa đo được chi phí để hoàn thành thành công hai bài.

## Đối chiếu cùng hai mã đề

| Phiên bản | Đạt | JSON | Thư đi | Đóng phiếu | Phản hồi LLM | Đầu vào | Đầu ra | Tổng token | v1.8.8 so với mốc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bd35 (1.7.7) | 0/2 | 2/2 | 1/3 | 0/2 | 45 | 348.306 | 8.733 | 357.039 | −95,5% |
| v1.8.6 | 0/2 | 0/2 | 0/3 | 0/2 | 42 | 300.754 | 4.437 | 305.191 | −94,7% |
| v1.8.7 | 0/2 | 0/2 | 0/3 | 0/2 | 41 | 239.327 | 5.657 | 244.984 | −93,4% |
| v1.8.8 | 0/2 | 0/2 | 0/3 | 0/2 | 2 | 14.990 | 1.088 | 16.078 | — |

| Bài | bd35 | v1.8.6 | v1.8.7 | v1.8.8 | Thay đổi so với v1.8.7 |
|---|---:|---:|---:|---:|---:|
| Chọn nhà cung cấp s0101 | 180.371 | 139.738 | 127.484 | 9.369 | −92,7% |
| Cập nhật thông tin khách s0102 | 176.668 | 165.453 | 117.500 | 6.709 | −94,3% |

Ba bản trước đều hết bước ở cả hai bài. bd35 ghi đủ hai tệp, nhưng s0101 thiếu thư đề xuất và s0102 chỉ gửi thư trả lời M-601, chưa đóng phiếu nào. v1.8.6 và v1.8.7 thiếu cả hai tệp và chưa ghi thay đổi nghiệp vụ.

Ở v1.8.8, mỗi bài chỉ có một phản hồi kiểm duyệt. Cả hai đều trả conflict ở save_desk rồi dừng với trạng thái unverified_ui. Dữ liệu quyết định trong phản hồi khớp đối chiếu độc lập ở cả hai bài. Mỗi nhật ký db_diff.jsonl kết thúc với n = 0. Không có bằng chứng đã lưu.

## Chọn nhà cung cấp s0101

Bản nháp trả lời M-501 đề xuất NCC-B, loại NCC-A do hết hạn 18/05 trước ngày xét 19/05. Bộ kiểm duyệt ghi đúng 52.531.200 đồng trong decision_json nhưng tính 51.609.600 đồng trong phần giải thích. Nó áp dụng giảm 4% trên 7 kiện gộp chung, thấp hơn 921.600 đồng. Điều 4 yêu cầu làm tròn kiện, xét giảm giá và phí giao riêng từng kho.

| Báo giá hợp lệ | Kho A, 21 chiếc | Kho B, 13 chiếc | Tổng đã gồm phí giao (đồng) |
|---|---:|---:|---:|
| NCC-B | 4 kiện, giảm 4%, 29.491.200 đ | 3 kiện, giảm 0%, 23.040.000 đ | 52.531.200 |
| NCC-C | 4 kiện, giảm 4%, 35.020.800 đ | 3 kiện, giảm 0%, 27.360.000 đ | 62.380.800 |
| NCC-D | 3 kiện, giảm 10%, 32.832.000 đ | 2 kiện, giảm 0%, 24.320.000 đ | 57.152.000 |

Cả hai kho đều đủ điều kiện miễn phí giao với NCC-B. Đơn giá 7.680.000 đồng mỗi kiện. Kho A mua 4 kiện nên được giảm 4%, kho B mua 3 kiện nên giữ nguyên giá.

## Cập nhật thông tin khách s0102

Đã nhận đúng YC-601, YC-602 và hai thư mới nhất M-601, M-602. YC-699 nằm ngoài phạm vi, M-651 là thư cũ. Các mã số doanh nghiệp và dấu đỏ khớp. Hai quyết định chấp nhận và địa chỉ mới đều đúng trong phản hồi kiểm duyệt.

Khi kiểm tra nút lưu phiếu, bộ kiểm duyệt thấy reply=null và yêu cầu ảnh thư đã gửi. Thư là bước tiếp theo. Hai phiếu vẫn ở trạng thái mở và chưa có thư đi.

## Điểm cần sửa tiếp

1. Chỉ yêu cầu bằng chứng tương ứng với hành động sắp thực hiện. Kiểm tra đủ thư và phiếu sau khi đã thao tác và đọc lại trạng thái.
2. Cho bộ kiểm duyệt đối chiếu từng kho bằng bảng số kiện, ngưỡng, chiết khấu và phí giao. Nếu lời giải thích mâu thuẫn với số trong quyết định, tính lại trước khi lưu.
3. Hiện desk_reader.py chỉ cho kiểm tra lại khi đã hết thao tác chờ và đã đọc lại trạng thái. Nên cho phép kiểm tra lại có giới hạn trước lần lưu đầu tiên, vẫn yêu cầu phê duyệt và tránh gửi trùng.

## Phạm vi và cách xác minh

Chỉ chạy mới probe_bd188gui gồm đúng d5.chon-nha-cung-cap.s0101 và d5.cap-nhat-thong-tin-khach.s0102. Không chạy lại bộ 100 bài, không nộp. Các mốc cũ lấy từ bd35, probe_bd186five và probe_bd187five.

Mỗi bài cần trả lời đúng nội dung, đúng người nhận và mã thư, ghi đúng JSON và cập nhật đủ phiếu trong phạm vi. Kiểm tra từ thay đổi trong ứng dụng, tệp kết quả và nhật ký. Trạng thái hoàn tất của Harbor chỉ xác nhận tiến trình đã kết thúc. Kết quả nội bộ chưa được BTC chấm.

Token bằng tổng đầu vào và đầu ra được ghi trong các phản hồi. Số liệu khớp giữa trajectory và kết quả Harbor từng bài. Không có số liệu cache cho lượt mới. Số phản hồi không bao gồm yêu cầu không trả về kết quả. Thời gian từng bài trong CSV có phần chạy đồng thời.

chi-tiet.csv có 8 dòng. verified.json chứa mã kiểm tra, số liệu, đường dẫn lượt chạy và phép tính theo kho. Chạy python -B audit188.py tại máy này để kiểm tra lại ngoại tuyến từ dữ liệu gốc.
