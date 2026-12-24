# Tiếp tục high-cortisol trên máy khác

[README](../README.md) · [Rà soát lỗi D1–D6](audit/README.md) · [Các lượt thử và token](history/README.md) · [Cài đặt](huong-dan.md)

**Mã agent hiện tại là v1.9.0.** Nhánh `main` có thêm công cụ khôi phục và tài liệu sau khi phát hành. Dùng nhánh này khi chuyển máy. Tên `braindead` vẫn được dùng khi nạp agent.

## 1. Khởi động từ GitHub

Dùng PowerShell, Git và Python 3.12. Giữ đường dẫn ngắn, ví dụ `C:\hc`. Lần cài phụ thuộc cần kết nối tới kho gói Python. Các lệnh kiểm thử sau đó chạy ngoại tuyến.

```powershell
git clone https://github.com/nguyenhungson/high-cortisol.git
cd high-cortisol
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt
& $py -B -X utf8 offline_suite.py tests
```

Khi dùng bản sao dự phòng đã có mã, bắt đầu tại thư mục `high-cortisol` và bỏ qua hai lệnh đầu. Trên Windows với mã v1.9.0, bản clone chưa có kit chạy 479 kiểm thử, 475 đạt và 4 được bỏ qua.

## 2. Ghép bộ kit public-100

Giữ tệp `vnptai-track2-kit-public-100.zip` của BTC ở ngoài kho. [Công cụ khôi phục](../tools/restore_kit.py) mặc định tìm trong `Downloads` của tài khoản hiện tại. Có thể truyền đường dẫn khác như dưới đây.

```powershell
$zip = "$HOME\Downloads\vnptai-track2-kit-public-100.zip"
& $py -B -X utf8 tools/restore_kit.py $zip
& $py -B -X utf8 tools/restore_kit.py $zip --check
& $py -B -X utf8 offline_suite.py tests
& $py -B -X utf8 tools/audit_components.py
& $py -B -X utf8 tools/audit_variants.py
```

Công cụ chỉ bổ sung tệp thiếu, giữ nguyên mã agent và dừng nếu tệp hiện có khác nội dung. `--check` chỉ so sánh 1.393 tệp với ZIP. SHA-256 của bản ZIP đội đã dùng là `325980dc8ddaaf4cbecec05763d5c6d982659174d1bac2d5c204ed1e8bf34b9a`. Nếu BTC đổi kit, hãy xác minh phiên bản riêng trước khi dùng. Xem [cách đọc kết quả](audit/README.md) để so sánh hai tệp trong `reports/`.

## 3. Giữ cấu hình riêng

- Kiểm thử ngoại tuyến và `--dry-run` không cần khóa. Tệp [.env.team.example](../config/.env.team.example) ghi tên biến, URL và danh sách mô hình mà [tools/connect.py](../tools/connect.py) sử dụng.
- Khi chạy thật, dùng tệp `api-keys.json` do BTC cấp. [Mẫu JSON](../config/api-keys.json.example) chỉ mô tả trường `llmVirtualKey` mà công cụ cần. Sao lưu tệp thật trong kho riêng được bảo vệ, ngoài thư mục mã và ngoài gói bàn giao.
- Với `tools/probe_cases.py`, truyền đường dẫn qua `--keys`. [Trình chạy](../tools/runner.py) tạo `kit/.env.team` tạm và xóa tệp do nó tạo khi thoát bình thường. Không cần tạo `.env` ở gốc. Nếu đã có `kit/.env.team`, lượt thử sẽ dừng. Kiểm tra tệp tồn dư sau khi tắt máy đột ngột và giữ riêng mọi khóa trong đó.
- Không đưa khóa thật vào tệp mẫu đã được Git theo dõi. Trước khi chia sẻ, kiểm tra `git status --short` và `git diff --cached`. Các thư mục chạy, ảnh màn hình, hồ sơ đăng nhập và bộ đề gốc chỉ lưu nội bộ.

## 4. Kiểm tra phạm vi trước khi tiêu quota

Chỉ cần bước này nếu chuẩn bị chạy qua bộ kit. Cài CLI của BTC và Harbor theo `kit/README.md`. Chạy từ gốc dự án.

```powershell
& $py -m pip install .\kit
& $py -B -X utf8 tools/probe_cases.py --only sample12.txt --id probe_check190 --dry-run
```

Giữ `--dry-run` để kiểm tra danh sách, không chạy tác vụ. Khi thực sự cần thử, kiểm tra Docker và điều kiện của BTC, dùng mã lượt mới bắt đầu bằng `probe_`, thay `--dry-run` bằng `--keys` kèm đường dẫn tới tệp riêng. Thao tác đó tiêu quota. Các bước ở trên không gửi bài lên BTC.

## 5. Mốc kỹ thuật cần bàn giao

- [v1.8.9](history/v189-12/kiem-chung-12-bai.md) đạt 3/12 theo đối chiếu nội bộ khi dùng API. [v1.9.0](kiem-chung-1.9.0.md) đã khớp 9 tình huống trước đó trong Docker có mô phỏng. Chưa có kết quả thực tế xác nhận 11/12 hay điểm BTC cho v1.9.0.
- Đọc [các ca tái hiện](audit/README.md). Ưu tiên xử lý đủ từng đối tượng, đọc lại trạng thái trên ứng dụng và đối chiếu giá trị với nguồn. Đánh giá đúng trước, sau đó mới so chi phí token trên cùng mã đề.
- Giữ giới hạn đang dùng là 24 bước và 575 giây mỗi bài. Mục tiêu tiếp theo của đội là thử lại [12 đề](../sample12.txt) có kiểm soát trước khi cân nhắc 100 bài. Chỉ đóng gói bài nộp từ một lượt hợp lệ theo hướng dẫn BTC.

## 6. Khôi phục từ bản sao riêng

Gói dự phòng nội bộ có `START-HERE.md`, `high-cortisol.bundle`, cây mã đã ghép kit, `materials/` và `private/`. Gói này chứa dữ liệu chạy, không dùng để chia sẻ công khai. Giải nén ở đường dẫn ngắn và đọc `START-HERE.md`. Có thể lấy riêng lịch sử Git bằng `git clone -b main .\high-cortisol.bundle hc-source`.

Để chạy lại cả bộ kiểm thử lịch sử cần các thư mục kết quả gốc và bằng chứng tương ứng. Trong thư mục `high-cortisol` đã giải nén, sau khi cài phụ thuộc như bước 1, dùng cùng một cửa sổ PowerShell.

```powershell
$env:BD_AUDIT_SOURCE = (Resolve-Path ..\private).Path
$env:BD_AUDIT_REFERENCE = $env:BD_AUDIT_SOURCE
& $py -B -X utf8 run_review.py
```

Tệp [checks.json](audit/checks.json) trên GitHub dùng để đọc và so sánh. Các kiểm thử lịch sử còn cần dữ liệu riêng để tự tính lại kết quả. Không gộp các lượt cũ thành batch mới.
