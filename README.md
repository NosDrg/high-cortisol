# high-cortisol · VNPT AI Hackathon 2026 · Track 2

[Bản thử nghiệm v1.9.0](https://github.com/nguyenhungson/high-cortisol/releases/tag/v1.9.0) · [Quy trình chung](#quy-trình) · [Điểm yếu hiện tại](#hạn-chế-chung) · [Hạn chế D1–D6](#hạn-chế-theo-nhóm) · [Rủi ro overfit](#rủi-ro-overfit) · [Cài đặt](docs/huong-dan.md) · [Báo cáo kiểm thử](docs/kiem-chung-1.9.0.md)

**high-cortisol** là bộ điều khiển (harness) giúp mô hình VNPT AI đọc chứng từ, thao tác trên web hoặc máy tính ảo và kiểm tra kết quả đã lưu.

**[Khôi phục trên máy khác](docs/ban-giao.md)** · [Cấu hình mẫu](config/.env.team.example) · [Các lỗi có thể tái hiện](docs/audit/README.md) · [Lịch sử thử nghiệm và token](docs/history/README.md)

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

### Rủi ro overfit

**Một số nhánh của v1.9.0 phụ thuộc vào cách viết và bố cục của đề public.** Chỉ đổi `UTC+7` thành `UTC+07:00` đã khiến cả 4 đề nhật ký mất nhánh phân tích chuyên biệt. Trong phép thử kiểm kê, một dấu cách khác kiểu còn làm đổi kết quả phân loại.

| Nhóm | Điều đã tái hiện ngoại tuyến | Rủi ro khi gặp đề mới |
|---|---|---|
| D1 · Giá và kho | Sổ ghi 100 kg, thực tế có 98 kg, định mức hao hụt 2%. Chỉ thay dấu cách sau dấu phẩy trong “Đường, bột rời” bằng `U+00A0` khiến [hàm đối chiếu](kit/braindead/stock.py#L31-L60) đổi từ `TRONG_DINH_MUC` sang `CHO_XU_LY`. | Tên nhóm nhìn giống nhau nhưng không khớp chính sách. Hàm dùng định mức 0% khi không tìm thấy tên. |
| D2 · Phê duyệt | Đổi khóa `so_don_duyet` thành `so_don_da_duyet` khiến [bộ nhận diện](kit/braindead/desk.py#L13-L19) bỏ qua nhánh nghỉ phép ở cả 2 đề. | Tên một trường trong báo cáo có thể quyết định cách agent thao tác trên ứng dụng. |
| D3 · Tệp và nhật ký | Đổi tên thư mục đích ở 3 đề sao lưu khiến [bộ chọn nhánh](kit/braindead/evidence_files.py#L8-L17) bỏ qua `restore`. | Cùng dữ liệu và quy tắc khôi phục, đường dẫn mới có thể khiến agent phải tự dựng lại các bước kiểm tra. |
| D4 · Chứng từ | Diễn đạt lại yêu cầu làm tròn khiến [nhánh đối chiếu](kit/braindead/visible_flow.py#L10-L19) không kích hoạt ở cả 2 đề nhập kho. Khi thử riêng [hàm tính](kit/braindead/visible_flow.py#L35-L48), hàm chấp nhận 1 dòng thiếu và từ chối cả hai trường hợp có 0 hoặc 2 dòng thiếu. | Công cụ xem tài liệu vẫn được chọn dù bước tính chênh lệch tự động bị bỏ qua. |
| D5 · Đơn hàng và hồ sơ | Đổi tên tệp bảng giá khiến [bộ nhận diện đơn B2B](kit/braindead/mailroom.py#L65-L77) bỏ qua cả 3 đề. Trên màn hình giả lập, dịch các dấu mốc xuống 1 pixel khiến [hàm tìm dòng hồ sơ](kit/braindead/visible_flow.py#L7-L18) thấy 0 thay vì 3 dòng. | Tên tệp hoặc bố cục mới có thể làm mất căn cứ để kiểm tra đủ đơn, hồ sơ và thư cần xử lý. |
| D6 · Hoàn tiền và công nợ | Đổi `refund_vnd` thành `so_tien_hoan` khiến cả 5 đề hoàn tiền chuyển sang [chỉ đọc](kit/braindead/shop.py#L646-L667). Khi khách có nợ quá hạn và đơn mới khiến dư nợ vượt hạn mức, [hàm xét công nợ](kit/braindead/visible_flow.py#L214-L230) ưu tiên `NO_QUA_HAN`. | Agent cần tự ánh xạ trường mới trước khi ghi. Nếu quy chế đảo thứ tự ưu tiên, dùng lại phép tính cũ có thể cho sai lý do từ chối. |

<details>
<summary>Phạm vi kiểm tra và 53 biến thể từ 49 đề public</summary>

Mỗi lần thử thay một chi tiết trên bản sao đề trong bộ nhớ rồi so kết quả của cùng một hàm trước và sau thay đổi. Bốn đề công tác phí có hai biến thể riêng cho mỗi đề. Các ca giả lập về số liệu và giao diện được tính riêng.

| Nhóm | Thay đổi trong đề, kèm số đề đã thử | Kết quả tại hàm được kiểm tra |
|---|---|---|
| D1 | Thêm khoảng trắng sau “đã chốt” (2) · `tong_tien_duyet` → `tong_da_duyet` (3) | [Bộ đọc bảng giá](kit/braindead/approved_prices.py#L7-L25) trả về 0 thay vì 4 mã mỗi đề. [Bộ nhận diện phiếu chi](kit/braindead/desk.py#L13-L19) không chọn `payments`. |
| D2 | `so_don_duyet` → `so_don_da_duyet` (2) · “Sổ quỹ” → “Sổ quản lý quỹ” (2) | Mất nhánh nghỉ phép hoặc [chi quỹ](kit/braindead/queue_ui.py#L115-L126) tương ứng. |
| D3 | `UTC+7` → `UTC+07:00` (4) · `/app/output/khoi_phuc/` → `/app/output/da_phuc_hoi/` (3) · `chinh_sach_thay_doi.pdf` → `quy_dinh_thay_doi.pdf` (3) | Mất nhánh nhật ký, khôi phục hoặc [cập nhật cấu hình](kit/braindead/records.py#L128-L140) tương ứng. |
| D4 | “làm tròn xuống đồng” → “làm tròn xuống đến đơn vị đồng” (2) · “tổng tiền thanh toán” → “tổng số tiền thanh toán” (1) | Không chọn nhánh đối chiếu nhập kho hoặc [tổng hợp theo cửa hàng](kit/braindead/evidence_files.py#L14-L17). |
| D5 | Bỏ dấu in đậm `**` ở đề đối chiếu ba bên (3) · `bang_gia.xlsx` → `don_gia.xlsx` (3) · `/app/ho_so/` → `/app/tai_lieu/` (3) · “đang mở” → “chưa đóng” (3) | [Không xác định được phòng ban](kit/braindead/mailroom.py#L642-L650) hoặc không nhận diện được nhánh [B2B, dự thầu, bảo hành](kit/braindead/mailroom.py#L31-L77). |
| D6 | Đổi `refund_vnd` → `so_tien_hoan` (5), `discount_vnd` → `so_tien_giam` (4), `tong_duyet` → `tong_duoc_duyet` (4) · bỏ `**` ở đề công tác phí (4) · “duyệt công nợ” → “duyệt hạn mức công nợ” (2) | Ba thay đổi khóa khiến [nhánh giao dịch](kit/braindead/shop.py#L10-L30) chuyển sang chỉ đọc. Hai thay đổi sau làm mất nhánh công tác phí hoặc [công nợ](kit/braindead/queue_ui.py#L115-L126). |

Khi đối chứng bằng cách thêm dòng trống cuối đề, cả 53 phép so sánh đều cho kết quả như ban đầu. Đổi riêng tên tệp Excel trong 3 đề bảo hành vẫn giữ được nhánh xử lý vì [bộ đọc lấy đường dẫn từ đề](kit/braindead/mailroom.py#L41-L60).

</details>

Các phép thử nhắm vào từng điều kiện cụ thể trong mã. [Vòng lặp tổng quát](kit/braindead/engine.py#L250-L267) vẫn có thể tiếp tục khi nhánh chuyên biệt bị bỏ qua. Chế độ chỉ đọc giúp tránh ghi theo mẫu cũ. **Số biến thể không cho biết số bài sẽ sai hoặc điểm private.**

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
