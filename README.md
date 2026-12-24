# BrainDead · VNPT AI Hackathon 2026 · Track 2

**v1.9.0 · Bản thử nghiệm nội bộ** · [Bản tải về](https://github.com/nguyenhungson/vnpt-track2-braindead/releases/tag/v1.9.0) · [Kết quả kiểm chứng](docs/kiem-chung-1.9.0.md) · [Danh sách 12 bài đại diện](sample12.txt)

BrainDead là agent chạy trong Harbor, xử lý chứng từ, bảng tính, tệp và giao dịch trên ứng dụng web hoặc desktop ảo. Agent theo dõi từng đối tượng trong phạm vi công việc, kiểm tra bằng chứng trước khi thực hiện và đọc lại kết quả sau lưu. Khi chưa rõ một giao dịch đã thành công hay chưa, agent chặn việc gửi lại.

**705/705 kiểm thử hồi quy đạt** với bộ kit và dữ liệu kiểm thử nội bộ. Đã thử lại trên Docker 9 tình huống từng lỗi. Phần trích xuất dữ liệu và kiểm duyệt dùng phản hồi mô phỏng. Lượt API trước của v1.8.9 đạt 3/12 bài theo đối chiếu nội bộ. v1.9.0 chưa có kết quả API cho cùng bộ 12 bài và chưa có điểm chính thức.

## Chạy kiểm thử không dùng API

Dùng Python 3.12 tại thư mục gốc. Ví dụ trên PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -X utf8 offline_suite.py tests
```

Bộ kiểm thử này chặn yêu cầu mạng. Khi chưa cài bộ kit, các kiểm thử phụ thuộc trực tiếp vào dữ liệu của BTC được đánh dấu bỏ qua. Một số kiểm thử về chế độ chia sẻ tệp chỉ áp dụng trên Windows.

## Tích hợp với bộ kit của BTC

1. Giải nén bộ kit public chính thức vào thư mục tạm. Chép nội dung bên trong `kit/` của BTC vào `kit/` ở đây, giữ nguyên `kit/braindead/`.
2. Kiểm tra có `kit/CHECKSUMS.json`, `kit/tasks/` và `kit/track2/`. Cài phụ thuộc bằng hướng dẫn chính thức của bộ kit. Để chạy tác vụ cần Docker và môi trường Harbor tương thích.
3. Dùng lớp `braindead.agent:BrainDead` từ thư mục `kit/`. Giới hạn mặc định là 24 bước mô hình và 575 giây mỗi bài.
4. Kiểm tra đúng phạm vi 12 bài bằng lệnh sau tại thư mục gốc trong môi trường đã cài Harbor. Giữ cờ `--dry-run` để chỉ kiểm tra bộ lọc.

```powershell
python -B tools/probe_cases.py --only sample12.txt --id probe_check190 --dry-run
```

Lưu khóa API bên ngoài kho. Bộ kit, dữ liệu đề, thông tin phiên đăng nhập, thư mục job, ảnh màn hình gốc và bản xuất chi tiết của các lượt chạy được quản lý riêng. Các tập mẫu kiểm thử do đội chuẩn bị nằm trong `offline/` và không được nạp vào agent.

## Cấu trúc dự án

| Thành phần | Công dụng |
|---|---|
| [kit/braindead](kit/braindead) | Mã nguồn agent. Điểm khởi chạy ở [agent.py](kit/braindead/agent.py), điều phối ở [engine.py](kit/braindead/engine.py). |
| [tests](tests) | Kiểm thử mã, bộ lọc, thao tác và xác nhận đầu ra. |
| [offline](offline) | Kiểm tra nghiệp vụ, chạy ứng dụng mô phỏng, so sánh với kết quả tham chiếu. |
| [tools](tools) | Công cụ chạy thử, phân tích và kiểm tra điều kiện nộp. |
| [run.ps1](run.ps1) | Chạy các bước tại máy Windows đã cài bộ kit. Chế độ mặc định là kiểm thử. |
| [sample12.txt](sample12.txt) và [sample15.txt](sample15.txt) | Hai danh sách bài thử độc lập. |
| [Hướng dẫn trước v1.9.0](HUONG_DAN_1.8.4.md) | Lịch sử phiên bản và lệnh thao tác chi tiết của các bản trước. |

Gói dự án chứa mã của đội, bộ kiểm thử, công cụ và tài liệu. Gói agent riêng chỉ chứa thư mục `braindead/`. Cả hai gói đều phục vụ phát triển. Để có gói nộp hợp lệ, đội phải dùng quy trình đóng gói của BTC với kết quả từ một lượt chạy hợp lệ.
