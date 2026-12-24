# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

**high-cortisol** là bộ điều khiển (harness) giúp mô hình VNPT AI đọc chứng từ, thao tác trên web hoặc máy tính ảo và kiểm tra kết quả đã lưu.

**Ví dụ từ bài thử công tác phí trên Docker.** Trong 7 phiếu chờ, chỉ 4 phiếu thuộc Phòng Dự án. Agent duyệt 2 phiếu với tổng 9.300.000 đồng, từ chối 2 phiếu quá hạn và giữ nguyên 3 phiếu ngoài phạm vi.

## Phạm vi xử lý

| Nhóm | Ví dụ tác vụ | Kết quả cần kiểm tra |
|---|---|---|
| D1 | Nhập hàng, kiểm kê kho | Tồn kho sau điều chỉnh, chênh lệch từng mã hàng |
| D2 | Duyệt chi quỹ | Trạng thái từng phiếu, tổng tiền duyệt và số phiếu từ chối |
| D3 | Khôi phục dữ liệu, phân tích nhật ký | Nội dung tệp, mã sự cố và thời điểm theo giờ Việt Nam |
| D4 | Đối chiếu chứng từ, tổng hợp hóa đơn | Giá trị đã lưu trên biểu mẫu hoặc trong bảng Excel |
| D5 | Cập nhật hồ sơ khách, chọn nhà cung cấp | Hồ sơ đã xử lý, thư trả lời, tổng chi phí theo kho |
| D6 | Duyệt công tác phí, kiểm soát công nợ | Số tiền, hạn mức và mã lý do từ chối |

## Quy trình

```mermaid
flowchart TD
    scope["Đọc đề và xác định phạm vi"] --> plan["Lập kế hoạch và đối chiếu<br/>với dữ liệu gốc"]
    plan -->|Đủ căn cứ| act["Thao tác trên ứng dụng<br/>hoặc tạo tệp"]
    plan -->|Thiếu căn cứ| evidence["Bổ sung bằng chứng"]
    evidence --> plan
    act --> check{"Kết quả đọc lại<br/>khớp với đề?"}
    check -->|Đúng và đủ| done(["Hoàn thành"])
    check -->|Còn mục chưa xử lý| plan
    check -->|Chưa xác nhận được| hold["Chặn gửi lại giao dịch"]

    style done fill:#dcfce7,stroke:#15803d,color:#14532d
    style hold fill:#fef3c7,stroke:#b45309,color:#78350f
```

1. [Lập kế hoạch](kit/braindead/engine.py) theo yêu cầu và xác định từng đối tượng cần xử lý.
2. [Đối chiếu phương án](kit/braindead/safety.py) với chứng từ gốc trước khi thao tác.
3. [Theo dõi giao dịch](kit/braindead/lifecycle.py) và đọc lại trạng thái sau khi lưu. Khi chưa rõ kết quả, agent chặn gửi lại để tránh trùng.
4. [Kiểm tra đầu ra](kit/braindead/delivery.py) theo đề, từ tệp JSON, Excel đến giá trị lưu trực tiếp trên giao diện.

## Chạy thử

### Kiểm thử ngoại tuyến

Dùng Python 3.12 và PowerShell tại thư mục gốc. Không cần khóa API.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -X utf8 offline_suite.py tests
```

### Kiểm tra danh sách bài trong Harbor

[Chép bộ kit của BTC](docs/huong-dan.md) vào `kit/`, giữ nguyên `kit/braindead/`, rồi chạy hai lệnh sau.

```powershell
.\.venv\Scripts\python.exe -m pip install .\kit
.\.venv\Scripts\python.exe -B tools/probe_cases.py --only sample12.txt --id probe_check190 --dry-run
```

Cờ `--dry-run` chỉ kiểm tra [danh sách 12 bài](sample12.txt), không gọi mô hình.

### Chạy với API VNPT

**Bước này tiêu hao hạn mức của đội.** Cần Docker hỗ trợ lọc mạng của Harbor. Trong lệnh trên, dùng `--id` mới bắt đầu bằng `probe_` và thay `--dry-run` bằng `--keys "C:\duong-dan\api-keys.json"`. Thay đường dẫn mẫu bằng vị trí tệp khóa bên ngoài kho.

- Agent [`braindead.agent:BrainDead`](kit/braindead/agent.py) mặc định có tối đa 24 bước mô hình và 575 giây mỗi bài.
- Xem nhật ký tại `kit/jobs/<id>/` và báo cáo tại `reports/<id>/coverage.md`.

## Kết quả v1.9.0

| Phạm vi | Kết quả nội bộ |
|---|---|
| Windows, chưa cài bộ kit | 475 kiểm thử đạt, 4 bỏ qua |
| Có bộ kit và dữ liệu nội bộ | 705/705 kiểm thử hồi quy đạt |
| 9 tình huống từng lỗi trên Docker | 9/9 khớp phần đầu ra đã kiểm tra. Đội mô phỏng phần đọc ảnh và kiểm duyệt. |

**Mục tiêu 11/12 bài đúng trên API VNPT vẫn cần kiểm chứng.** v1.9.0 chưa có điểm chính thức.
