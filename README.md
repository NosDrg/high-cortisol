# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Quy trình chung](#quy-trình) · [Hạn chế chung](#hạn-chế-chung) · [Hạn chế D1–D6](#hạn-chế-theo-nhóm) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

**high-cortisol** là bộ điều khiển (harness) giúp mô hình VNPT AI đọc chứng từ, thao tác trên web hoặc máy tính ảo và kiểm tra kết quả đã lưu.

## Phạm vi xử lý

Bộ đề public có **100 bài thuộc 37 dạng**. Chọn nhóm để xem từng dạng, hạn chế và bài mẫu tương ứng. Sáu bài mẫu được tính riêng.

| Nhóm tác vụ | Số dạng | Bài public | Đầu ra cần kiểm tra |
|---|---:|---:|---|
| [D1 · Giá, kho và phiếu chi](docs/workflows/d1.md) | 4 | 17 | Giá, phiếu kho và quyết định trên ứng dụng, kèm JSON |
| [D2 · Bảng tính, lương và phê duyệt](docs/workflows/d2.md) | 8 | 17 | Ô và hàng trong XLSX, quyết định trong CSV hoặc trạng thái trên ứng dụng kèm JSON |
| [D3 · Tệp, sao lưu và nhật ký](docs/workflows/d3.md) | 5 | 17 | Nội dung và đường dẫn tệp, cấu hình, mốc thời gian và JSON |
| [D4 · Ảnh, PDF và biểu mẫu](docs/workflows/d4.md) | 9 | 16 | Giá trị trích từ chứng từ, lưu vào CSV, XLSX, TXT hoặc trực tiếp trên biểu mẫu |
| [D5 · Thư, hồ sơ và giao dịch](docs/workflows/d5.md) | 6 | 16 | Hồ sơ, đơn, thư trả lời, gói dự thầu khi cần và báo cáo JSON |
| [D6 · Yêu cầu và phê duyệt theo chính sách](docs/workflows/d6.md) | 5 | 17 | Giảm giá, hoàn tiền, công tác phí, nghỉ phép hoặc công nợ, kèm JSON |
| **Tổng** | **37** | **100** | |

## Quy trình

Cả sáu nhóm dùng chung quy trình dưới đây. Agent chọn nhánh chuyên biệt khi nhận diện được nghiệp vụ hoặc dùng vòng lặp tổng quát để chọn công cụ ở từng bước.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-dark.png">
  <img src="docs/workflow.png" width="934" alt="Sáu nhóm D1 đến D6 dùng chung bước chọn quy trình chuyên biệt hoặc vòng lặp tổng quát. Agent lập kế hoạch, kiểm duyệt, thực hiện và đọc lại từng kết quả. Nếu thiếu bằng chứng, agent xem xét lại phương án. Nếu giao dịch chưa rõ trạng thái, agent chặn gửi trùng.">
</picture>

[Bản vẽ Excalidraw](docs/workflow.excalidraw) · [Nền sáng](docs/workflow.png) · [Nền tối](docs/workflow-dark.png)

1. [Chọn cách xử lý](kit/braindead/engine.py) dựa trên đề, dữ liệu và công cụ có sẵn.
2. [Kiểm duyệt độc lập](kit/braindead/safety.py) bằng cách đối chiếu quyết định với dữ liệu gốc. Nếu vẫn thiếu căn cứ, agent có thể dừng trước khi ghi.
3. [Theo dõi từng giao dịch](kit/braindead/lifecycle.py) để phân biệt yêu cầu đã gửi với kết quả đã xác nhận. Khi trạng thái chưa rõ, agent chỉ đọc lại để tránh gửi trùng.
4. [Kiểm tra đầu ra](kit/braindead/delivery.py) theo đề, từ tệp JSON, Excel đến giá trị lưu trực tiếp trên giao diện.

### Bài D6 về công tác phí

Trong 7 phiếu chờ của [bài thử trên Docker](docs/kiem-chung-1.9.0.md#phạm-vi), chỉ 4 phiếu thuộc Phòng Dự án. Agent [duyệt 2 phiếu và từ chối 2 phiếu quá hạn](kit/braindead/expense_flow.py), sau đó kiểm tra 3 phiếu còn lại vẫn ở trạng thái chờ. Tổng tiền duyệt là 9.300.000 đồng. Đội mô phỏng bước kiểm duyệt độc lập trong lần thử này.

## Hạn chế chung

- **Thời gian và số bước.** Giới hạn mặc định là [24 bước mô hình và 575 giây mỗi bài](kit/braindead/engine.py#L112-L125). Bài có nhiều trang hoặc nhiều lần xác minh có thể hết thời gian trước khi agent lưu đủ kết quả.
- **Đọc và hiểu dữ liệu.** Mô hình có thể đọc nhầm số, bỏ sót ngoại lệ hoặc chọn sai dòng khi ảnh mờ hay giao diện đổi bố cục. Hai lần đọc cùng một ảnh mờ vẫn có thể cho ra cùng một kết quả sai.
- **Khôi phục sau gián đoạn.** Khi ứng dụng mất phản hồi sau khi gửi, agent [chặn gửi lại](kit/braindead/lifecycle.py#L262-L266) để tránh trùng. Một số giao dịch có thể đã lưu dù báo cáo chưa hoàn tất.
- **Mức độ kiểm chứng.** Trong [9 tình huống ngoại tuyến](docs/kiem-chung-1.9.0.md#phạm-vi), đội mô phỏng việc đọc ảnh, một số tọa độ và quyết định kiểm duyệt. Kết quả này chưa xác định độ chính xác trên đề private, điểm chính thức hay chi phí token khi chạy qua API VNPT.

### Hạn chế theo nhóm

Các ngưỡng dưới đây áp dụng cho từng nhánh xử lý của v1.9.0. Chọn mã nhóm để xem điều kiện cụ thể và mã nguồn liên quan.

| Nhóm | Hạn chế cần lưu ý |
|---|---|
| [D1](docs/workflows/d1.md#hạn-chế) | Bộ đọc bảng giá đã chốt nhận tối đa 20 dòng hàng. Cập nhật theo lô có thể dừng giữa chừng. |
| [D2](docs/workflows/d2.md#hạn-chế) | Tệp XLSX có thể đúng cấu trúc nhưng sai giá trị ô. Công cụ duyệt phép trên X11 nhận tối đa 18 quyết định. |
| [D3](docs/workflows/d3.md#hạn-chế) | Bộ đọc nhật ký giới hạn tổng dữ liệu sau giải nén ở 1.000.000 byte. |
| [D4](docs/workflows/d4.md#hạn-chế) | Nhánh tổng hợp theo cửa hàng nhận tối đa 16 ảnh. Tám bài chỉ chấm dữ liệu lưu trên biểu mẫu. |
| [D5](docs/workflows/d5.md#hạn-chế) | Hộp thư đi trong ứng dụng thử nghiệm không hiển thị lại toàn văn thư đã gửi. |
| [D6](docs/workflows/d6.md#hạn-chế) | Nhánh công nợ trên giao diện nhận tối đa 6 đơn chờ và cần xác định được thứ tự đơn. |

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

- Điểm khởi chạy của agent là [`braindead.agent:BrainDead`](kit/braindead/agent.py).
- Xem nhật ký tại `kit/jobs/<id>/` và báo cáo tại `reports/<id>/coverage.md`.

## Kết quả v1.9.0

| Phạm vi | Kết quả nội bộ |
|---|---|
| Windows, chưa cài bộ kit | 475 kiểm thử đạt, 4 bỏ qua |
| Có bộ kit và dữ liệu nội bộ | 705/705 kiểm thử hồi quy đạt |
| 9 tình huống từng lỗi trên Docker | 9/9 khớp phần đầu ra đã kiểm tra. Đội mô phỏng phần đọc ảnh và kiểm duyệt. |

**Mục tiêu 11/12 bài đúng trên API VNPT vẫn cần kiểm chứng.** v1.9.0 chưa có điểm chính thức. Số bài trong bảng D1–D6 chỉ thể hiện phạm vi của bộ đề.
