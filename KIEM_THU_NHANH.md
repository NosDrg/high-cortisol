# Kiểm thử nhanh high-cortisol

Chạy PowerShell từ thư mục có `test-nhanh-vnpt.ps1`. Script chỉ chạy ngoại tuyến, không đọc khóa đội, không gọi gateway, không mở Docker và không nộp bài. Tất cả tham số đường dẫn tương đối được tính từ thư mục dự án.

## Vòng sửa một mô-đun

```powershell
.\test-nhanh-vnpt.ps1 -Pattern 'test_stock*.py'
.\test-nhanh-vnpt.ps1 -Quick
.\test-nhanh-vnpt.ps1 -Affected -Changed stock
.\test-nhanh-vnpt.ps1
```

- `-Pattern` chạy riêng các tệp kiểm thử phù hợp. Dùng cách này khi đã biết chính xác tệp kiểm thử cần chạy.
- `-Quick` đối chiếu 100 mô tả đề với bộ kit trước đó, thử thay mẫu đề trong bộ nhớ và kiểm tra công cụ chung. Script trả mã lỗi nếu thiếu đề hoặc thiếu công cụ chung. Thay đổi phân luồng vẫn cần được xem xét.
- `-Affected` lập danh sách bài liên quan và chạy các mô-đun unittest liên quan. Nếu bỏ `-Changed`, script so sánh nội dung tệp Python trong `kit/braindead` với `-Previous`. Danh sách này ước lượng theo mã nguồn và công cụ có thể sử dụng. Nó có thể bỏ sót phụ thuộc gián tiếp. Khi sửa bộ điều phối nên chạy thêm toàn bộ kiểm thử.
- Không truyền tham số sẽ chạy kiểm tra định tuyến rồi toàn bộ unittest.

Máy hiện tại dùng Python của bộ công cụ Codex, có Pillow và openpyxl. Có thể chỉ định `-Python` với Python 3.12 trở lên có đủ hai thư viện, `-Baseline` cho cây mã tin cậy 1.5.2 và `-Previous` cho mốc so sánh thay đổi 1.7.0. Chỉ dùng thư mục mã tin cậy vì kiểm tra định tuyến nạp mã Python của mốc so sánh.

## Dùng log đã kết thúc

```powershell
.\test-nhanh-vnpt.ps1 -Replay -OutFolder reports\local01
.\test-nhanh-vnpt.ps1 -Replay -CompareReport reports\local01\replay.json
$job = 'D:\VNPT-Track2-2026\probe-1.7.0\kit\jobs\probe_bd28'
.\test-nhanh-vnpt.ps1 -Replay -Job $job -OutFolder reports\case01
.\test-nhanh-vnpt.ps1 -Impact -Recent reports\case01\replay.json -Limit 2 -OutFolder reports\plan01
```

Nếu bỏ `-Job`, script đọc log cũ của bd14. Dùng `-Only` kèm đường dẫn danh sách mã để thu hẹp phạm vi. Mỗi lần xuất cần chọn tên thư mục còn trống. Tệp báo cáo không chứa nội dung câu lệnh, tài liệu, thông tin đăng nhập hay câu trả lời của mô hình.

1. Script đối chiếu mã và checksum của bài trong bản ghi với bộ kit. Phần kiểm tra thành phần xem từng lệnh cũ độc lập, ghép kết quả theo mã gọi, kiểm tra tham số, quy tắc, thao tác lặp, mốc đọc tài liệu và tệp JSON, CSV, XLSX đã xuất. Dữ liệu ứng dụng xuất sau lượt chỉ dùng để kiểm tra bên ngoài.
2. Phần mô phỏng chạy bộ lập kế hoạch chung, dùng lệnh cũ cùng phản hồi văn bản đã ghi. Nó không thực thi mã trong log. Khi cần ảnh, dữ liệu bị cắt, công cụ mới, quyết định khác hoặc kiểm tra thực tế, mô phỏng dừng tại đó. `matched_calls` đếm các bước phù hợp đến điểm dừng. `seeded_calls` là thử nghiệm tách riêng với kế hoạch chung giả lập cho phiên bản cũ thiếu bước lập kế hoạch. Không cộng hai số này.
3. `-CompareReport` chỉ đối chiếu hai báo cáo cùng lượt và cùng tập mã. Các mục khác biệt cần người phát triển kiểm tra. Ví dụ, bộ kiểm tra chặt hơn có thể phát hiện đầu ra sai mà bản trước bỏ lọt.
4. `-Impact` chỉ lập kế hoạch. Mô-đun ảnh hưởng rộng, lịch sử lỗi, công cụ liên quan và độ đa dạng nghiệp vụ được dùng để xếp thứ tự. Dùng `-Allow` để chỉ định danh sách được phép. Nếu có `failures.txt` ở thư mục dự án hoặc `reports`, script mặc định giới hạn đề xuất ở danh sách này. Nếu không có cả hai, phạm vi đề xuất là toàn bộ đề public. Danh sách thử tối đa 2–6 bài tùy `-Limit`, có thể ngắn hơn khi thiếu bài liên quan. `representatives` trong báo cáo là một mã tham khảo cho từng dạng để dùng trong lần đánh giá sau.

## Khi cần chạy thật

Chỉ sau khi kiểm tra ngoại tuyến đạt, dùng danh sách nhỏ cho một lượt Harbor độc lập. Kiểm tra số tệp có dữ liệu, thay đổi thực tế trên ứng dụng, số lần gọi và thời gian. Nếu còn lỗi, quay lại sửa và kiểm thử. Chỉ xem xét mở rộng sang 37 dạng và 100 bài khi có quyết định riêng. Script này không tự mở rộng phạm vi. Chỉ kết quả gốc từ bộ kit mới dùng để chấm. Không chép log, báo cáo replay hoặc kết quả thử vào job hay gói nộp.

## Cách đọc cảnh báo

`at_step_limit` đếm bài có ít nhất 24 phản hồi trong log. `step_budget_status` đếm bài được agent gắn trạng thái hết ngân sách, kể cả khi có bước không nhận được phản hồi. `replayed_conflicts` đếm lần phương án không khớp được tái hiện. `unresolved_transition_blocked` cho biết mã mới đã chặn lần đổi hướng trước khi giải quyết mâu thuẫn trong log. `app_check` và `flags` giúp tìm trường hợp có JSON nhưng chưa thấy thay đổi tương ứng trong ứng dụng. Dữ liệu xuất có thể không đủ để xác minh mọi yêu cầu. Không suy ra điểm từ các cờ này.
