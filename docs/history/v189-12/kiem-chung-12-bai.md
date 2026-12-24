# BrainDead v1.8.9 · Thử 12 bài VNPT Track 2

**Chưa đạt ngưỡng 11/12.** Kết quả đối chiếu nội bộ là **3/12** (25,0%).

**6 bài thiếu tệp bắt buộc.** Trong 6 bài có đầu ra, 3 bài sai hoặc chưa đủ nội dung. D4 đối chiếu nhập kho được tính theo ba ô đã lưu trong ứng dụng.

Đã thử đúng 12 mã đề, giới hạn 24 bước. Không chạy 100 bài hoặc nộp bài.

Lượt probe_bd189twelve bị gián đoạn sau 8 bản xuất kết quả hoàn chỉnh. Ba bài hết thời gian có nhật ký thực thi nhưng chưa xuất được kết quả cuối. Khi đó, bài hạn mức công nợ chưa bắt đầu. Bài này được chạy riêng trong probe_bd189last12. Báo cáo tổng hợp ngoại tuyến và giữ nguyên thư mục gốc của từng lượt.

Riêng D6 hạn mức công nợ, bộ kit tự thử lại 1 lần do lỗi hạ tầng (InternalServerError). Đây vẫn là một đề trong 12 mã, chỉ lấy kết quả cuối do Harbor xuất.

**Ba bài hết thời gian** gồm hai bài D5 và công tác phí D6. Kiểm tra trực tiếp ba container đã dừng cho thấy cả ba thư mục /app/output trống. Mỗi đề đều bắt buộc có answer.json. Không có db_diff.jsonl để kết luận những thao tác nào đã được lưu.

Mẫu này gồm 12 dạng từng gặp lỗi ở bd35, trong đó 11 bài đã hết bước và một bài khôi phục sai dù báo hoàn tất. Các mã đề đều khác 11 bài đã thử ở v1.8.6. Tỷ lệ trên mẫu khó được chọn có chủ đích không dùng để suy ra điểm BTC hoặc tỷ lệ đạt của 100 bài.

**D1** 2/3 · **D2** 1/1 · **D3** 0/2 · **D4** 0/2 · **D5** 0/2 · **D6** 0/2

## Đối chiếu theo bài

| Nhóm | Bài | Đạt | Trạng thái agent | Bằng chứng |
|---|---|---|---|---|
| D1 | Điều chỉnh tồn kho s0106 | Không | step_budget | Không có answer.json. 0 thay đổi, cần 4 phiếu kiểm kê và chênh lệch −322.400 đ. Hết bước. |
| D1 | Duyệt phiếu chi GUI s0116 | Có | finished | 2/2 phiếu, đủ phạm vi, 0 cập nhật sai hoặc thừa. Cần duyệt 10.000.000 đ và từ chối 1 phiếu. JSON đúng. |
| D1 | Nhập kho theo phiếu giao s0105 | Có | finished | 2/2 phiếu, 8/8 dòng, 1 phiếu sai NCC, 7 chênh lệch, 153.097.000 đ. Giao dịch đúng, JSON đúng. |
| D2 | Duyệt chi quỹ s0101 | Có | finished | 5/5 phiếu, đủ phạm vi, 0 cập nhật sai hoặc thừa. Cần duyệt 2.800.000 đ và từ chối 4 phiếu. JSON đúng. |
| D3 | Khôi phục sao lưu s0101 | Không | finished | 3 gói hợp lệ, xuất 2 tệp, 0/4 tệp đúng cả đường dẫn và nội dung. JSON đúng. |
| D3 | Phân tích nhật ký s0100 | Không | step_budget | 20 tệp. Báo 1/14 sự cố và 3 khoảng thiếu, thực tế 0. Cần đủ 4 dịch vụ. Hết bước. |
| D4 | Đối chiếu nhập kho s0100 | Không | step_budget | 2/3 ô lưu đúng. Cần ghi Đường cát trắng, thiếu 4, thanh toán 26.449.200 đ. Hết bước. |
| D4 | Tổng theo cửa hàng s0104 | Không | step_budget | Thiếu bang_ke.xlsx. Cần tổng hợp 7 ảnh thành 3 cửa hàng. Hết bước. |
| D5 | Cập nhật hồ sơ khách s0100 | Không | interrupted | 3 hồ sơ cần xử lý. Thiếu answer.json, chưa có bản xuất giao dịch. |
| D5 | Chọn nhà cung cấp s0103 | Không | interrupted | Tính đúng NCC-A, 49.671.600 đ. Thiếu answer.json, chưa có bản xuất giao dịch. |
| D6 | Công tác phí s0103 | Không | interrupted | 4 hồ sơ cần xử lý. Thiếu answer.json, chưa có bản xuất giao dịch. |
| D6 | Hạn mức công nợ s0100 | Không | step_budget | Hết bước. Không có answer.json, 0/3 đơn thay đổi. Cần duyệt DH-40100, DH-44456 và từ chối DH-46408. |

## Những điểm cần xử lý trước khi mở rộng

- **D1 Điều chỉnh tồn kho s0106**. Agent đọc đúng 11 dòng biên bản rồi dừng ở bước xác minh số lượng trên phiếu sau ngày chốt. Hàm transfers trong kit/braindead/stock.py chỉ nhận dòng có đúng 4 ô. Cần đọc cột theo tiêu đề và kiểm tra lại phạm vi kho trước khi tính. Các lần xem lại bảng không tạo giao dịch nào.
- **D3 Khôi phục sao lưu s0101**. Agent báo xong khi JSON hợp lệ nhưng đường dẫn bị lặp phong_ke_toan hai lần. Hai tệp bổ sung bị thiếu và bản bao_cao.csv không khớp SHA-256 cuối chuỗi. Cần dựng đúng thứ tự gói 09 → 05 → 01 rồi kiểm tra cả đường dẫn và nội dung trước khi kết thúc.
- **D3 Phân tích nhật ký s0100**. Đoạn xử lý cuối chỉ chấp nhận auth. Agent bỏ qua billing, gateway và notify, đồng thời bộ đọc thời gian ISO không nhận hậu tố Z. Cần nạp đủ bảng ánh xạ, đổi múi giờ trước khi lọc và kiểm tra số dòng theo từng định dạng.
- **D4 Đối chiếu nhập kho s0100**. Agent tính được 26.449.200 đ. Sau lần kiểm duyệt yêu cầu xem lại biên bản, agent nhập lại dữ liệu. Trường tiền lưu chuỗi “26.449.200Đường cát trắng”. Cần đọc trạng thái đã lưu trước khi sửa, chỉ thay nội dung ô sai và kiểm tra cả ba ô sau khi lưu.
- **D4 Tổng theo cửa hàng s0104**. Trong 24 bước, agent dùng 7 lượt xem ảnh và 15 lượt Python. Việc tạo bang_ke.xlsx chỉ xuất hiện trong kế hoạch. Cần lưu số tiền sau khi đọc từng hóa đơn, tạo bảng ngay khi có số liệu, rồi dành bước cuối để mở lại và đối chiếu.
- **D5 Cập nhật hồ sơ khách s0100**. Bộ đọc màn hình desk_scan không được kích hoạt. Hai lần lập kế hoạch gặp lỗi thiếu hồ sơ và mã thư trùng hoặc ngoài phạm vi. Cần ghép đúng ba yêu cầu với thư mới nhất của từng khách, tách riêng thư cũ M-652 và đối chiếu hộp thư đi.
- **D5 Chọn nhà cung cấp s0103**. Kế hoạch đã tính đúng NCC-A, 49.671.600 đ. Agent phát hiện nội dung bị điền vào ô người nhận, sau đó không còn đủ thời gian kiểm duyệt và đọc lại. Cần xác định lại vị trí ô theo ảnh hiện tại trước khi điền và xác minh thư M-501.
- **D6 Công tác phí s0103**. Agent tốn nhiều bước tìm và lọc danh sách. Gần cuối, agent mở DN-4051 ngoài bốn hồ sơ cần xét. Cần lọc hồ sơ Phòng Dự án ở trạng thái chờ trước khi lấy chứng từ. Mốc đối chiếu độc lập là duyệt 9.300.000 đ và từ chối hai đề nghị quá hạn.
- **D6 Hạn mức công nợ s0100**. Agent ghi nhận đủ ba mã đơn nhưng quay lại đọc quy chế nhiều lần. Với DH-44456, ghi chú nêu 53.995.000 đ trong khi hai dòng hàng cộng thành 63.995.000 đ. Cần kiểm tra lại số lượng nhân đơn giá và xét đơn theo thời điểm đặt. Không có thay đổi nào được ghi nhận.

## Cách kiểm tra

Mỗi bài được tính trọn vẹn khi có đủ đầu ra theo đề, đúng giá trị và đúng thay đổi nghiệp vụ đã xuất. Bài bỏ sót hoặc còn sai một yêu cầu được tính 0. Trạng thái do agent báo được ghi riêng. Các bước đối chiếu chạy ngoại tuyến trên dữ liệu công khai và kết quả đã lưu.

- D1 và D2 đối chiếu từng dòng hàng, giá vốn, phiếu, chữ ký, hạn mức, lý do và tồn kho với các thay đổi ghi nhận trong ứng dụng.
- D3 dựng lại chuỗi sao lưu đến đúng mốc, kiểm tra đường dẫn và SHA-256 từng tệp. Với nhật ký, so từng thời điểm, dịch vụ, mã lỗi và khoảng thiếu sau khi đổi múi giờ, áp dụng lịch bảo trì và bàn giao.
- D4 tính lại tiền hàng, thuế và số lượng thiếu từ hai trang, kiểm tra ba ô đã lưu. Với bảng kê, tổng hợp số tiền tham chiếu cho ba cửa hàng từ bảy ảnh gốc. Agent thiếu tệp Excel.
- D5 xác định thư mới nhất, đối chiếu MST, dấu và giá sau chiết khấu cộng phí từng kho. Cả hai biến thể đều không có desk_scan trong nhật ký. Chưa xác minh được thư đã gửi và phiếu đã đóng.
- D6 kiểm tra ngày làm việc, quyết định cử đi, tiền phòng, chứng từ hợp lệ, hạn mức tích lũy và các khoản đã phân bổ. Chỉ đối chiếu giao dịch khi có bản xuất.

Các giá trị tham chiếu được tính từ tài liệu, dữ liệu ban đầu của đề và phần đọc ảnh thủ công. Chỉ kiểm tra tính nguyên vẹn của thư mục nguồn khi bộ kit xuất bản sao. Mỗi bản ghi trong verified.json có tên đề, đường dẫn tương đối của lần thử và mã SHA-256 của các tệp dùng để kiểm tra.

## Token có trong nhật ký

Nhật ký còn lưu 1.630.215 token, gồm 1.543.432 đầu vào và 86.783 đầu ra. Số liệu lấy từ kết quả Harbor và các bước còn lưu của các bài gián đoạn. Harbor thay nhật ký khi tự thử lại D6, do đó tổng này không bao gồm toàn bộ lần gọi bị lỗi và có thể thấp hơn số token tính phí của VNPT.

Đã kiểm tra 204 phản hồi có mã nhận dạng trong 12 nhật ký. 18 phản hồi từ v-flash, 140 phản hồi từ v-pro, 46 phản hồi từ v-swift. Có 7 bài ghi nhận ít nhất một yêu cầu mô hình quá thời gian chờ. D2 vẫn xử lý đủ cả năm phiếu sau một lần quá thời gian chờ.

Trạng thái do agent ghi nhận gồm 4 finished, 3 interrupted, 5 step_budget.

Chi tiết trong chi-tiet.csv và verified.json. Chạy python -B audit12.py trên máy lưu dữ liệu để tái tạo báo cáo ngoại tuyến.
