# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Quy trình chung](#quy-trình) · [Điểm yếu hiện tại](#hạn-chế-chung) · [Hạn chế D1–D6](#hạn-chế-theo-nhóm) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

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

**Ở v1.9.0, trạng thái `finished` chưa đủ để kết luận bài làm đúng.** Agent có thể báo xong khi còn thiếu đối tượng hoặc sai giá trị. Ngược lại, giao dịch có thể đã lưu nhưng agent hết bước trước khi ghi báo cáo.

Trong mô phỏng D2 và D4, agent chấp nhận **16/16 tệp cố ý sai nội dung** với hai bộ đếm `checked_fields` và `semantic_checks` đều bằng 0. [Bộ kiểm tra đầu ra](kit/braindead/actions.py#L95-L124) chặn cả 15 ca thiếu tệp, tệp rỗng hoặc CSV có số cột không đều. Phép thử này đo khả năng phát hiện lỗi, không cho biết tỷ lệ làm sai trên đề thi.

| Khâu xử lý | Điểm yếu hiện tại |
|---|---|
| Nhận diện đề | [Bộ đọc tên phòng ban](kit/braindead/report_shape.py#L6-L14) phụ thuộc dấu in đậm Markdown. Bỏ `**` khiến bộ đọc mất tên phòng ở 3 đề đối chiếu ba bên và 4 đề công tác phí. |
| Đọc dữ liệu và giao diện | Một số nhánh giới hạn số tệp, số dòng hoặc [dựa vào tọa độ và màu pixel](kit/braindead/visible_flow.py#L7-L33). Đổi bố cục có thể khiến agent bỏ qua nhánh chuyên biệt. |
| Xác định phạm vi | Nếu mô hình bỏ sót cùng một hồ sơ khi đếm và khi lập danh sách, [hai kết quả vẫn tự khớp](kit/braindead/visible_flow.py#L109-L122). |
| Tính và kiểm tra giá trị | [Kiểm tra cấu trúc](kit/braindead/delivery.py#L214-L229) có thể bỏ qua ô chưa tính, trường bắt buộc bị thiếu hoặc số tiền sai. |
| Kiểm duyệt | [Hai lượt đọc](kit/braindead/reviewed.py#L93-L116) có thể lặp lại cùng lỗi nhận dạng. Khi xác minh, mô hình thấy trước phương án dự kiến nên dễ thiên về phương án đó. |
| Xác nhận giao dịch | [Bước kiểm tra sơ bộ](kit/braindead/completion.py#L76-L90) vẫn cho qua khi hai phiếu bị gán chéo mã lý do từ chối. |
| Phục hồi và kết thúc | [Một số nhánh có thể dừng](kit/braindead/reviewed.py#L146-L162) sau lần gọi mô hình đầu tiên dù chưa ghi dữ liệu. Với [24 bước và 575 giây mỗi bài](kit/braindead/engine.py#L112-L125), một lần thử lại cũng có thể làm thiếu lượt ghi báo cáo. |

### Hạn chế theo nhóm

Các phép thử dùng mô hình, giao diện hoặc dữ liệu giả lập. Lỗi lọt qua một hàm vẫn có thể bị chặn ở bước kiểm duyệt tiếp theo.

| Nhóm | Đã tái hiện ngoại tuyến | Giới hạn của nhánh xử lý |
|---|---|---|
| [D1 · Giá và kho](docs/workflows/d1.md#hạn-chế) | Ở cả hai đề thử, thêm một khoảng trắng trong câu dẫn khiến [bộ đọc bảng giá](kit/braindead/approved_prices.py#L7-L26) bỏ sót cả 4 mã hàng. | Tối đa 20 dòng giá hoặc 20 chứng từ nhập kho ở các nhánh tương ứng. |
| [D2 · Bảng tính](docs/workflows/d2.md#hạn-chế) | Agent báo xong cả 10 bài dù chỉ chép nguyên tệp đầu vào. Riêng hai bài cộng theo tháng còn trống tổng cộng 52 ô cần tính. | [Bộ kiểm XLSX](kit/braindead/actions.py#L118-L124) chưa tính lại công thức. Công cụ duyệt phép trên X11 nhận tối đa 18 quyết định. |
| [D3 · Sao lưu và nhật ký](docs/workflows/d3.md#hạn-chế) | Trên cùng cây sao lưu phân nhánh, [một thuật toán](kit/braindead/evidence_files.py#L91-L93) chọn gói ngày 04/01, [thuật toán còn lại](kit/braindead/records.py#L89-L95) chọn gói ngày 03/01. | Nhánh khôi phục có bước kiểm duyệt nhận tối đa 14 mục tài liệu. Nhánh nhật ký đọc tối đa 1.000.000 byte sau giải nén. |
| [D4 · Tài liệu và biểu mẫu](docs/workflows/d4.md#hạn-chế) | Agent báo xong cả 6 bài dù 3 CSV phiếu thu ghi tiền âm, 2 công văn thiếu trường và 1 CSV chứa dữ liệu ngoài nguồn. | Nhánh tổng hợp theo cửa hàng nhận tối đa 16 ảnh. [Đối chiếu nhập kho](kit/braindead/visible_flow.py#L35-L48) yêu cầu đúng một mặt hàng nhận thiếu. |
| [D5 · Hồ sơ và thư](docs/workflows/d5.md#hạn-chế) | Bước kiểm phạm vi chấp nhận 2 trong 3 hồ sơ khi mô hình cũng khai tổng là 2. [Hàm kiểm thư trên web](kit/braindead/mailroom.py#L195-L199) vẫn chấp nhận thư sai nội dung nếu đúng mã tham chiếu và người nhận. | Nhánh hồ sơ trên GUI nhận tối đa 6 yêu cầu và 7 thư. Hộp thư đi trên giao diện thử nghiệm không hiện lại toàn văn. |
| [D6 · Hoàn tiền và công nợ](docs/workflows/d6.md#hạn-chế) | [Hàm tạo báo cáo](kit/braindead/shop.py#L170-L180) trả `DONE` khi kế hoạch chỉ hoàn 1 trong 2 sản phẩm và bỏ trống lý do. Trong thử nghiệm 5 khách và 5 đơn, sau một lần chờ quá hạn, agent xác nhận đủ 5 giao dịch nhưng hết lượt ghi JSON. | [Nhánh công nợ](kit/braindead/visible_flow.py#L226-L275) nhận tối đa 6 đơn. Nếu 6 đơn thuộc 5 khách, nhánh này cần ít nhất 26 lượt, vượt mức mặc định 24. |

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
