# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Quy trình chung](#quy-trình) · [Sơ đồ D1–D6](#xem-nhanh-sơ-đồ-d1-d6) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

**high-cortisol** là bộ điều khiển (harness) giúp mô hình VNPT AI đọc chứng từ, thao tác trên web hoặc máy tính ảo và kiểm tra kết quả đã lưu.

**[Ví dụ công tác phí trên Docker](#bài-d6-về-công-tác-phí)**. Trong 7 phiếu chờ, chỉ 4 phiếu thuộc Phòng Dự án. Agent duyệt 2 phiếu với tổng 9.300.000 đồng, từ chối 2 phiếu quá hạn và giữ nguyên 3 phiếu ngoài phạm vi.

## Phạm vi xử lý

Chọn một nhóm để xem sơ đồ, cách xử lý từng dạng và bài mẫu đi kèm. **100 bài public thuộc 37 dạng**. Sáu bài mẫu được tính riêng.

| Nhóm và sơ đồ | Số dạng | Bài public | Đầu ra cần kiểm tra |
|---|---:|---:|---|
| [D1 · Giá, kho và phiếu chi](docs/workflows/d1.md) | 4 | 17 | Giá, phiếu kho và quyết định trên ứng dụng, kèm JSON |
| [D2 · Bảng tính, lương và phê duyệt](docs/workflows/d2.md) | 8 | 17 | Ô và hàng trong XLSX, quyết định trong CSV hoặc trạng thái trên ứng dụng kèm JSON |
| [D3 · Tệp, sao lưu và nhật ký](docs/workflows/d3.md) | 5 | 17 | Nội dung và đường dẫn tệp, cấu hình, mốc thời gian và JSON |
| [D4 · Ảnh, PDF và biểu mẫu](docs/workflows/d4.md) | 9 | 16 | Giá trị trích từ chứng từ, lưu vào CSV, XLSX, TXT hoặc trực tiếp trên biểu mẫu |
| [D5 · Thư, hồ sơ và giao dịch](docs/workflows/d5.md) | 6 | 16 | Hồ sơ, đơn, thư trả lời, gói dự thầu khi cần và báo cáo JSON |
| [D6 · Yêu cầu và phê duyệt theo chính sách](docs/workflows/d6.md) | 5 | 17 | Giảm giá, hoàn tiền, công tác phí, nghỉ phép hoặc công nợ, kèm JSON |
| **Tổng** | **37** | **100** | |

## Quy trình

Agent chọn cách xử lý theo yêu cầu, dữ liệu và công cụ có sẵn. Nhãn D1–D6 giúp tra cứu nghiệp vụ. Số bài trong bảng thể hiện phạm vi đề, còn [báo cáo kiểm thử](docs/kiem-chung-1.9.0.md) ghi nhận kết quả đã kiểm chứng.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-dark.png">
  <img src="docs/workflow.png" width="934" alt="Sáu nhóm D1 đến D6 dùng chung bước chọn quy trình chuyên biệt hoặc vòng lặp tổng quát. Agent lập kế hoạch, kiểm duyệt, thực hiện và đọc lại từng kết quả. Nếu thiếu bằng chứng, agent xem xét lại phương án. Nếu giao dịch chưa rõ trạng thái, agent chặn gửi trùng.">
</picture>

[Bản vẽ Excalidraw](docs/workflow.excalidraw) · [Nền sáng](docs/workflow.png) · [Nền tối](docs/workflow-dark.png)

1. [Chọn cách xử lý](kit/braindead/engine.py) dựa trên đề, dữ liệu và công cụ có sẵn.
2. [Kiểm duyệt độc lập](kit/braindead/safety.py) bằng cách đối chiếu quyết định với dữ liệu gốc. Nếu vẫn thiếu căn cứ, agent có thể dừng trước khi ghi.
3. [Theo dõi từng giao dịch](kit/braindead/lifecycle.py) để phân biệt yêu cầu đã gửi với kết quả đã xác nhận. Khi trạng thái chưa rõ, agent chỉ đọc lại để tránh gửi trùng.
4. [Kiểm tra đầu ra](kit/braindead/delivery.py) theo đề, từ tệp JSON, Excel đến giá trị lưu trực tiếp trên giao diện.

### Xem nhanh sơ đồ D1-D6

Mỗi cột trong sơ đồ nhóm mô tả một cách xử lý tùy đề. Bảng tra cứu đi kèm nêu rõ dữ liệu nguồn, thao tác và kết quả cần kiểm tra.

<details>
<summary><strong>D1 · Giá, kho và phiếu chi</strong> (4 dạng, 17 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d1-dark.png">
  <img src="docs/workflows/d1.png" width="934" alt="Sau khi chọn đúng mã hàng, kho hoặc phòng ban, agent đi theo nhánh giá, kho hoặc phiếu chi. Đọc lại từng thay đổi trước khi tổng hợp JSON. Nếu thiếu xác nhận, mở lại bản ghi trước khi xử lý tiếp.">
</picture>

[Tra cứu 4 dạng và bài mẫu D1](docs/workflows/d1.md) · [Bản vẽ Excalidraw](docs/workflows/d1.excalidraw)

</details>

<details>
<summary><strong>D2 · Bảng tính, lương và phê duyệt</strong> (8 dạng, 17 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d2-dark.png">
  <img src="docs/workflows/d2.png" width="934" alt="Có ba nhánh gồm xử lý bảng tính, tính lương hoặc thanh toán, và duyệt chi hoặc nghỉ phép. Kết quả cần khớp với đúng ô, đúng dòng hoặc đúng phiếu đã xử lý.">
</picture>

[Tra cứu 8 dạng và bài mẫu D2](docs/workflows/d2.md) · [Bản vẽ Excalidraw](docs/workflows/d2.excalidraw)

</details>

<details>
<summary><strong>D3 · Tệp, sao lưu và nhật ký</strong> (5 dạng, 17 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d3-dark.png">
  <img src="docs/workflows/d3.png" width="934" alt="Kiểm kê đầu vào, kiểm tra quyền và ngoại lệ. Chọn nhánh quản lý tệp, khôi phục và cấu hình hoặc phân tích nhật ký. So đầu ra với nguồn và giữ nguyên dữ liệu gốc.">
</picture>

[Tra cứu 5 dạng và bài mẫu D3](docs/workflows/d3.md) · [Bản vẽ Excalidraw](docs/workflows/d3.excalidraw)

</details>

<details>
<summary><strong>D4 · Ảnh, PDF và biểu mẫu</strong> (9 dạng, 16 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d4-dark.png">
  <img src="docs/workflows/d4.png" width="934" alt="Chọn nhánh PDF, ảnh chụp hoặc chứng từ trong ứng dụng. Đối chiếu các trường với tài liệu nguồn. Lưu vào tệp hoặc biểu mẫu đúng theo yêu cầu của bài.">
</picture>

[Tra cứu 9 dạng và bài mẫu D4](docs/workflows/d4.md) · [Bản vẽ Excalidraw](docs/workflows/d4.excalidraw)

</details>

<details>
<summary><strong>D5 · Thư, hồ sơ và giao dịch</strong> (6 dạng, 16 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d5-dark.png">
  <img src="docs/workflows/d5.png" width="934" alt="Liên kết thư với chứng từ rồi xử lý theo hồ sơ khách, báo giá và dự thầu, đơn B2B hoặc đối chiếu ba bên. Xác nhận thao tác và thư đã gửi trước khi ghi báo cáo.">
</picture>

[Tra cứu 6 dạng và bài mẫu D5](docs/workflows/d5.md) · [Bản vẽ Excalidraw](docs/workflows/d5.excalidraw)

</details>

<details>
<summary><strong>D6 · Yêu cầu và phê duyệt theo chính sách</strong> (5 dạng, 17 bài public)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflows/d6-dark.png">
  <img src="docs/workflows/d6.png" width="934" alt="Khoanh vùng yêu cầu hoặc đơn chờ. Áp dụng chính sách cho từng sản phẩm, đề nghị nội bộ hoặc hạn mức công nợ. Đọc lại trạng thái và số tiền trước khi kết luận.">
</picture>

[Tra cứu 5 dạng và bài mẫu D6](docs/workflows/d6.md) · [Bản vẽ Excalidraw](docs/workflows/d6.excalidraw)

</details>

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
