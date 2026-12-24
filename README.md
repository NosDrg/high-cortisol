# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

**high-cortisol** là bộ điều khiển (harness) giúp mô hình VNPT AI đọc chứng từ, thao tác trên web hoặc máy tính ảo và kiểm tra kết quả đã lưu.

**[Ví dụ công tác phí trên Docker](#bài-d6-về-công-tác-phí)**. Trong 7 phiếu chờ, chỉ 4 phiếu thuộc Phòng Dự án. Agent duyệt 2 phiếu với tổng 9.300.000 đồng, từ chối 2 phiếu quá hạn và giữ nguyên 3 phiếu ngoài phạm vi.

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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-dark.png">
  <img src="docs/workflow.png" width="934" alt="Agent chọn quy trình chuyên biệt hoặc vòng lặp tổng quát, lập kế hoạch theo từng mục và kiểm duyệt trước khi thực hiện. Sau khi lưu, agent đọc lại kết quả, chặn gửi trùng và đối chiếu đầu ra với yêu cầu.">
</picture>

[Bản vẽ Excalidraw](docs/workflow.excalidraw) · [Nền sáng](docs/workflow.png) · [Nền tối](docs/workflow-dark.png)

1. [Chọn cách xử lý](kit/braindead/engine.py) dựa trên đề, dữ liệu và công cụ có sẵn.
2. [Kiểm duyệt độc lập](kit/braindead/safety.py) bằng cách đối chiếu quyết định với dữ liệu gốc. Nếu vẫn thiếu căn cứ, agent có thể dừng trước khi ghi.
3. [Theo dõi từng giao dịch](kit/braindead/lifecycle.py) để phân biệt yêu cầu đã gửi với kết quả đã xác nhận. Khi trạng thái chưa rõ, agent chỉ đọc lại để tránh gửi trùng.
4. [Kiểm tra đầu ra](kit/braindead/delivery.py) theo đề, từ tệp JSON, Excel đến giá trị lưu trực tiếp trên giao diện.

### Bài D6 về công tác phí

Trong [bài thử trên Docker](docs/kiem-chung-1.9.0.md), đội mô phỏng bước kiểm duyệt. Agent [xử lý từng phiếu](kit/braindead/expense_flow.py) trên bản sao ứng dụng, đọc lại số tiền hoặc mã từ chối và kiểm tra 3 phiếu ngoài phòng vẫn ở trạng thái chờ trước khi ghi báo cáo JSON.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/d6-cong-tac-phi-dark.png">
  <img src="docs/d6-cong-tac-phi.png" width="934" alt="Trong 7 phiếu chờ, 4 phiếu thuộc Phòng Dự án. Agent duyệt 2 phiếu với tổng 9.300.000 đồng, từ chối 2 phiếu quá hạn và giữ nguyên 3 phiếu ngoài phòng.">
</picture>

[Bản vẽ Excalidraw của bài D6](docs/d6-cong-tac-phi.excalidraw) · [Nền sáng](docs/d6-cong-tac-phi.png) · [Nền tối](docs/d6-cong-tac-phi-dark.png)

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
