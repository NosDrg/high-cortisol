# BrainDead · VNPT AI Hackathon 2026 · Track 2

BrainDead là trợ lý AI đọc chứng từ, xử lý bảng tính và thao tác trên ứng dụng web hoặc máy tính ảo.

Khi duyệt công tác phí, BrainDead đối chiếu từng đề nghị với quy chế, ghi quyết định vào ứng dụng rồi đọc lại kết quả trước khi lập báo cáo. Nếu chưa xác nhận được giao dịch, BrainDead dừng để tránh gửi trùng.

## Kiểm thử ngoại tuyến

Dùng Python 3.12 và PowerShell tại thư mục gốc. Không cần khóa API.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -X utf8 offline_suite.py tests
```

**v1.9.0** đạt 705/705 kiểm thử hồi quy với đầy đủ dữ liệu nội bộ. Trong 9 bài thử trên Docker, đội mô phỏng phần đọc ảnh và kiểm duyệt. Chưa có điểm chính thức.

[Hướng dẫn cài bộ kit](docs/huong-dan.md) · [Kết quả kiểm thử](docs/kiem-chung-1.9.0.md) · [Tải v1.9.0](https://github.com/nguyenhungson/vnpt-track2-braindead/releases/tag/v1.9.0)
