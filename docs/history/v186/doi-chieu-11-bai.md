# BrainDead v1.8.6 so với v1.7.7 (bd35) trên 11 bài D1 và D5

**6/11 bài đạt kiểm tra nghiệp vụ nội bộ, tăng từ 0/11. Tổng token giảm 60,4%, tiết kiệm 1.820.714 token.** Bốn bài hết bước và một bài báo hoàn tất sai. Năm bài này dùng 852.977 token, chiếm 71,4% tổng token của v1.8.6 trên mẫu này.

Đã chọn 11 bài từng có lỗi, phủ 10 dạng nghiệp vụ. Trong đó, 7 bài từng tốn nhiều token nhất trong dạng của mình. Mẫu chiếm 37,7% lượng token D1 và D5 của bd35. Hạng 1 là bài tốn nhiều token nhất trong 33 bài D1 và D5 ở bd35. Đây là cách chọn bài khó để kiểm tra lỗi. Kết quả không đại diện cho 100 bài và không quy đổi được thành điểm BTC.

## Kết quả theo nhóm

| Nhóm | Số bài | Đạt bd35 | Đạt v1.8.6 | Token bd35 | Token v1.8.6 | Thay đổi |
|---|---:|---:|---:|---:|---:|---:|
| D1 | 4 | 0 | 2 | 896.294 | 439.789 | −50,9% |
| D5 | 7 | 0 | 4 | 2.119.604 | 755.395 | −64,4% |
| Tổng | 11 | 0 | 6 | 3.015.898 | 1.195.184 | −60,4% |

## Từng bài theo mức tiêu thụ token ở bd35

| Hạng | Bài | Token bd35 | Token v1.8.6 | Thay đổi | v1.8.6 | Bằng chứng |
|---:|---|---:|---:|---:|---|---|
| 1 | D5 · Đơn B2B có phụ lục s0101 | 509.483 | 136.051 | −73,3% | **Đạt** | Từ 0 đơn lên 3 đơn, 9 dòng hàng, 3 thư. Giá sau thông báo đổi nhóm của KH-203 và tổng tiền đều khớp. |
| 2 | D5 · Đối chiếu ba bên s0100 | 455.197 | 19.728 | −95,7% | **Đạt** | bd35 ghi 4 quyết định nhưng ứng dụng chưa đổi. Bản mới duyệt đúng 4/4 phiếu, không cần gửi thư. |
| 4 | D5 · Hồ sơ dự thầu s0100 | 341.007 | 151.551 | −55,6% | **Đạt** | Từ 0 tệp và 0 thư lên 4/4 tệp khớp bản nguồn và 1 thư trả lời đúng luồng M-401. |
| 8 | D1 · Cập nhật giá s0117 | 283.091 | 13.027 | −95,4% | **Đạt** | Từ 0 lên 10/10 mã khớp. Đổi 6 giá bán, giữ 4. Báo cáo đủ 10 mã. |
| 13 | D1 · Nhập kho theo phiếu giao s0112 | 246.294 | 222.104 | −9,8% | **Chưa đạt** | Cả hai đều 0/2 phiếu, 0/6 dòng hàng. Bản mới không tìm thấy phiếu sau khi nhập, sau đó gặp 11 lỗi Page limit. |
| 17 | D5 · Tra cứu bảo hành s0103 | 229.593 | 7.135 | −96,9% | **Đạt** | Cả hai gửi đủ 2 thư. Số phiếu đóng tăng từ 0 lên 2/2, nội dung và người nhận khớp. |
| 18 | D5 · Đơn B2B theo thư s0104 | 227.285 | 135.739 | −40,3% | **Chưa đạt** | Cả hai chỉ tạo phần đầu đơn KH-204, thiếu 3/3 dòng hàng. Bản mới báo hoàn tất sai. |
| 24 | D1 · Điều chỉnh tồn kho s0105 | 188.756 | 189.943 | +0,6% | **Chưa đạt** | Cả hai lượt đều 0/3 dòng thay đổi. Bản mới lập kế hoạch đủ 3 mã, đọc lại không khớp, sau đó gặp 8 lỗi Page limit. |
| 27 | D5 · Chọn nhà cung cấp s0101 | 180.371 | 139.738 | −22,5% | **Chưa đạt** | bd35 chọn đúng NCC-B với 52.531.200 đồng nhưng thiếu thư. Bản mới thiếu cả báo cáo và thư. |
| 28 | D1 · Duyệt phiếu chi s0105 | 178.153 | 14.715 | −91,7% | **Đạt** | Từ 1 lên 2/2 phiếu. Đã xử lý cả PC-4509. Trạng thái, lý do và báo cáo khớp. |
| 29 | D5 · Cập nhật hồ sơ khách s0102 | 176.668 | 165.453 | −6,3% | **Chưa đạt** | Từ 1/2 thư xuống 0/2, cả hai đóng 0/2 phiếu. Bản mới gặp hai lần kiểm duyệt mâu thuẫn, thiếu JSON. |

## Chỉ số vận hành

| Chỉ số trên cùng 11 bài | bd35 | v1.8.6 |
|---|---:|---:|
| Agent tự báo hoàn tất | 0 | 7 |
| Đạt kiểm tra nghiệp vụ độc lập | 0 | 6 |
| Có answer.json | 8 | 7 |
| Đủ cấu trúc theo bộ lọc nội bộ | 6 | 6 |
| Có thay đổi dữ liệu ứng dụng | 4 | 7 |
| Hết bước | 9 | 4 |
| Hết thời gian | 2 | 0 |
| Phản hồi LLM ghi nhận | 228 | 127 |
| Token đầu vào | 2.964.607 | 1.173.787 |
| Token đầu ra | 51.291 | 21.397 |
| Token trung bình mỗi bài | 274.173 | 108.653 |
| Tổng thời gian từng bài | 74 phút 27 giây | 47 phút 58 giây |

Hai lượt v1.8.6 chạy tối đa 3 bài song song, giới hạn 24 bước mỗi bài. Nhóm 6 bài chạy 7 phút 03 giây, nhóm 5 bài chạy 12 phút 12 giây. Tổng thời gian từng bài trong bảng tính cả các khoảng chạy đồng thời.

## Năm bài cần sửa trước lượt kế tiếp

1. **B2B s0104**. Hai lần xử lý thư gặp KeyError. Sau khi chuyển sang kế hoạch chung, bộ theo dõi có 0 mục. Cần buộc kiểm tra lại từng mã hàng, số lượng và đơn giá trong chi tiết đơn trước khi xác nhận. Kiểm thử thêm trường hợp không phát sinh chênh lệch giá nhưng thiếu dòng hàng.
2. **Điều chỉnh tồn s0105 và nhập kho s0112**. Ưu tiên kiểm tra phản hồi ghi, sau đó tìm trực tiếp theo mã phiếu hoặc mã hàng. Giới hạn số trang và tránh gửi lại khi chưa xác định kết quả lần ghi trước. Có 19 lỗi Page limit sau các lần đọc lại thất bại. Nhật ký chưa đủ để quy nguyên nhân lần ghi đầu tiên cho phân trang.
3. **Chọn nhà cung cấp s0101 và cập nhật hồ sơ khách s0102**. Hai bài này mất cả phần đầu ra đã có ở bd35. Giữ bằng chứng cho từng đối tượng, dành bước ghi báo cáo, kiểm tra thư đã gửi và trạng thái từng phiếu. Kiểm thử tình huống bước duyệt bị lặp hoặc mâu thuẫn.

## Cách kiểm tra và giới hạn

- Đối chiếu cùng mã bài và nội dung đề, kiểm tra tệp đầu ra, thay đổi dữ liệu ứng dụng và thư hoặc tài liệu liên quan. Chỉ tính đạt khi các điều kiện nghiệp vụ được kiểm tra đều khớp. Một thay đổi trong ứng dụng hoặc một tệp JSON riêng lẻ chưa chứng minh hoàn tất.
- Token bằng tổng đầu vào và đầu ra đã ghi trong nhật ký. Không có đủ dữ liệu tách phần dùng bộ nhớ đệm hoặc quy đổi thành chi phí thực thu. Số phản hồi không bao gồm các lần thử không có phản hồi được ghi nhận.
- Dữ liệu gốc nằm tại các thư mục công việc bd35, probe_bd186six và probe_bd186five. Chỉ chạy 11 bài thử, không nộp bài. Các phép kiểm tra này dành riêng cho các tình huống đã chọn và nằm ngoài mã agent.

[Bảng chi tiết và thời gian từng bài](chi-tiet-11-bai.csv)
