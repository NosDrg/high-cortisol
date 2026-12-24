# high-cortisol · Danh sách lỗi và giới hạn D1–D6

Bản đã kiểm tra là v1.9.0 tại commit [05ae8e8](https://github.com/nguyenhungson/high-cortisol/tree/05ae8e8a133d729741ce871f15d03ce9607aeaa3). Dữ liệu rà soát ngày 24/12/2026.

## Tổng quan lỗi D1–D6

**Điểm yếu chung của high-cortisol v1.9.0 là chưa kiểm tra nhất quán ba điều trước khi kết thúc.** Agent đã xử lý đủ đối tượng chưa? Giá trị có khớp nguồn không? Ứng dụng đã lưu đúng từng thay đổi chưa?

Vì vậy, agent có thể **báo xong khi công việc còn sai** hoặc **đã làm xong nhưng thiếu báo cáo**. Trong mô phỏng D2 và D4, cả 16 tệp cố ý ghi sai đều nhận trạng thái `finished`, còn 15 ca thiếu tệp, tệp rỗng hoặc lệch cột đều bị chặn. Ở D6, có trường hợp đã xác nhận đủ 5 giao dịch nhưng hết lượt trước khi xuất JSON.

### Bảy nhóm vấn đề trong quy trình

| Nhóm vấn đề | Đã thử | Giới hạn, rủi ro | Biểu hiện và số mục chi tiết |
|---|---:|---:|---|
| **Nhận diện đề và dữ liệu nguồn** | 4 | 3 | Câu chữ, định dạng hoặc ký tự khác nhau có thể làm agent bỏ qua bảng giá D1, nhận sai định mức hoặc mất tên phòng ban ở D5 và D6. *(Mục 03, 11, 12, 34, 46, 55, 60)* |
| **Giới hạn đầu vào và giao diện** | 1 | 12 | Một số nhánh phụ thuộc số dòng, số tệp và bố cục. Với hai đề sao lưu D3 vượt ngưỡng 14 mục tài liệu, nhánh chuyên biệt trả quyền xử lý về vòng lặp chung trong mô phỏng. *(Mục 09, 13–15, 25, 26, 30, 31, 40, 41, 47, 58, 59)* |
| **Xác định đủ đối tượng** | 3 | 2 | Danh sách thiếu vẫn có thể tự khớp với số lượng agent khai. Ở D5, bộ kiểm cục bộ chấp nhận 2 trong 3 hồ sơ. Ở D6, hoàn 1 trong 2 sản phẩm vẫn có thể sinh `DONE`. *(Mục 29, 38, 39, 43, 50)* |
| **Tính và kiểm tra giá trị** | 14 | 4 | Agent có thể chấp nhận bảng tính chưa xử lý, công văn thiếu trường hoặc số tiền sai. Ở D3, hai cách chọn chuỗi sao lưu có thể trả về hai phiên bản khác nhau. *(Mục 01, 17–24, 27, 28, 32, 33, 35–37, 51, 61)* |
| **Xác nhận giao dịch đã lưu** | 5 | 2 | Mã tham chiếu có thể đúng nhưng thư lại sai nội dung. Ở D5, hai phiếu có thể bị gán chéo lý do. Ở D6, số tiền ở cột khác hoặc phiếu trùng vẫn có thể qua bước xác nhận. *(Mục 42, 44, 45, 48, 52–54)* |
| **Khôi phục và kết thúc đúng hạn** | 2 | 5 | Agent có thể dừng khi mới lưu một phần. Trong mô phỏng D6 có một lần hết thời gian chờ, agent đã xác nhận cả 5 giao dịch nhưng hết bước trước khi ghi JSON. *(Mục 06–08, 16, 49, 56, 57)* |
| **Kiểm duyệt và kiểm thử** | 1 | 3 | Đọc lặp có thể lặp lại lỗi nhận dạng. Người kiểm duyệt có thể bị ảnh hưởng khi thấy đáp án trước. Bộ kiểm thử hiện có vẫn bỏ sót các trường hợp sai nghiệp vụ. *(Mục 02, 04, 05, 10)* |
| **Tổng** | **30** | **31** | **61 mục thuộc bản v1.9.0** |

**Nhóm có nhiều mục nhất là tính và kiểm tra giá trị** với 18 mục, trong đó 14 mục đã được thử ngoại tuyến. Một nguyên nhân có thể tạo ra nhiều biểu hiện. Mỗi mục được xếp vào một nhóm chính để tránh đếm trùng. Số mục phản ánh phạm vi rà soát, không cho biết tỷ lệ sai trên đề thi.

### Cách đọc danh sách chi tiết

- **Thử** ghi nhận hành vi trong các phép thử ngoại tuyến, gồm mô hình, giao diện giả lập và kiểm hàm riêng.
- **Giới hạn** ghi nhận điều kiện trong mã, tài liệu hoặc rủi ro cần kiểm chứng thêm.
- Lịch sử bd35 v1.7.7 và mẫu v1.8.9 nằm ở cuối, có thể trùng mã đề và có thể đã được sửa.

| Phạm vi | Thử | Giới hạn |
|---|---:|---:|
| Chung | 2 | 8 |
| D1 | 2 | 4 |
| D2 | 7 | 2 |
| D3 | 4 | 5 |
| D4 | 3 | 5 |
| D5 | 4 | 3 |
| D6 | 8 | 4 |
| **Tổng** | **30** | **31** |

## Chung

**01 · Kết thúc sai**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L95-L145) · 16 đầu ra cố ý sai của D2 và D4 đều được báo finished. Cả 16 lượt có checked_fields = 0 và semantic_checks = 0.

**02 · Bộ kiểm thử còn thiếu ca sai nghiệp vụ**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L95-L145) · 705 ca sẵn có đạt trên bản có đủ bộ kit, nhưng kiểm thử bổ sung vẫn cho thấy các tệp sai được chấp nhận. Hai bộ kiểm tra đo các tình huống khác nhau.

**03 · Phụ thuộc cách viết đề**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L8-L18) · Một số nhánh yêu cầu đúng từ khóa, tên đường dẫn, khóa JSON hoặc dạng bảng. Cùng yêu cầu nghiệp vụ có thể được chuyển cho một quy trình khác khi đổi trình bày.

**04 · Đọc lặp có thể lặp lại cùng một lỗi**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/reviewed.py#L43-L109) · pair tìm hai kết quả giống nhau. Hai lượt có thể dùng cùng mô hình và cùng ảnh. Kết quả trùng chưa đảm bảo đọc đúng.

**05 · Người kiểm duyệt nhìn thấy đáp án trước**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/reviewed.py#L111-L116) · verify gửi kèm phương án dự kiến. Bước xác minh có nguy cơ bị ảnh hưởng bởi đáp án ban đầu.

**06 · Dừng trước khi ghi dù có thể còn thời gian**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/reviewed.py#L146-L162) · try_route chỉ trả về vòng xử lý khác khi thỏa nhiều điều kiện. Lỗi sau khi bắt đầu gọi mô hình có thể kết thúc bằng unverified_ui hoặc unverified_decision dù chưa hề ghi.

**07 · Cạn thời gian hoặc lượt xác minh**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/engine.py#L114-L125) · Giới hạn mặc định 24 bước mô hình và 575 giây. Bài nhiều đối tượng, nhiều trang hoặc một lần thử lại có thể thiếu thời gian xác minh và lưu báo cáo.

**08 · Giao dịch đã lưu nhưng báo cáo thiếu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/reviewed.py#L118-L145) · Khi phản hồi sau gửi không chắc chắn, agent có thể dừng để tránh gửi trùng. Không phải nhánh nào cũng xác minh và tiếp tục được phần còn lại.

**09 · Màn hình phụ thuộc tọa độ và màu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L7-L33) · Một số bộ đọc nhận dạng dòng, loại màn hình và nút bằng vị trí cùng màu pixel cụ thể. Đổi bố cục, tỷ lệ hiển thị hoặc giao diện có thể làm mất nhánh xử lý.

**10 · Khoảng trống kiểm thử thực tế**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/kiem-chung-1.9.0.md) · Đợt Docker 9 tình huống mô phỏng một phần đọc ảnh, tọa độ và kiểm duyệt. Đợt này không có D2 và chưa đo chi phí hay tỷ lệ đúng của v1.9.0 trên cả 100 bài.


## D1

**11 · Bảng giá mất toàn bộ mã khi đổi cách viết**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/approved_prices.py#L7-L26) · Ở s0100 và s0103, thêm một khoảng trắng trong câu dẫn hoặc thay “đã chốt” bằng “đã xác nhận” làm số mã được bộ đọc trả về giảm từ 4 xuống 0 mỗi đề. Còn có đường xử lý khác.

**12 · Phân loại hao hụt sai khi tên nhóm có khoảng trắng khác**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/stock.py#L31-L60) · Ở cấp hàm, tồn sổ 100 kg, thực tế 98 kg, định mức 2%. Đổi một dấu cách sang U+00A0 trong tên nhóm khiến TRONG_DINH_MUC thành CHO_XU_LY. Chưa xác định tần suất gặp trên giao diện.

**13 · Giới hạn bảng giá**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/approved_prices.py#L7-L26) · Tối đa 20 dòng hàng, đúng 4 cột theo bộ tên hỗ trợ và không lặp mã. Mẫu khác có thể bị trả về rỗng.

**14 · Giới hạn nhập kho**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/stock.py#L287-L385) · Nhánh đọc nhận tối đa 20 chứng từ. Số chứng từ không khớp với phạm vi sẽ bị chặn.

**15 · Hai phiếu giao cùng đơn mua**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/stock.py#L103-L118) · Hàm receiving chặn một đơn mua lặp giữa hai phiếu, kể cả tình huống cần xem xét giao nhiều đợt. Chưa xác nhận có đề public yêu cầu trường hợp đó.

**16 · Lưu theo lô có thể dừng giữa chừng**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d1.md) · Nguồn có thể thay đổi sau lúc duyệt. Một mã không khớp có thể làm lô dừng khi các mã trước đã được lưu. Mã có cơ chế phục hồi nhưng phạm vi hữu hạn.


## D2

**17 · Workbook trống vẫn được chấp nhận**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Trong phép thử trước, 10/10 đề Excel kết thúc với workbook trắng có worksheet.

**18 · Chép nguyên tệp nguồn vẫn được chấp nhận**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · 10/10 đề thuộc 5 dạng Excel đều finished khi tệp đích giống đầu vào từng byte. Hai bài chỉnh điểm cũng qua khi chưa cập nhật.

**19 · Cộng theo tháng còn trống 52 ô**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Trong hai bản sao ở trên, toàn bộ C2:F8 và C2:F7 còn trống, lần lượt 28 và 24 ô.

**20 · Tìm cực đại theo nhóm chưa có kết quả**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Cả hai bản sao có cột Cao nhất trống nhưng vẫn được chấp nhận.

**21 · Tách dòng chưa có dòng dữ liệu**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Trong cả hai bản sao, sheet Kết quả chỉ có tiêu đề nhưng vẫn qua.

**22 · Bảng lương sai toàn bộ bố cục**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Hai tệp chấm công có 38 và 37 cột ở trang đầu vẫn được chấp nhận dưới tên bảng lương yêu cầu 6 cột.

**23 · Thanh toán nhà cung cấp sai cột**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L103-L114) · 3/3 CSV sai tên và số cột so với yêu cầu vẫn kết thúc khi số cột đều nhau giữa các dòng.

**24 · Công thức và vùng bất biến**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L118-L124) · Bộ kiểm XLSX chung chưa tính lại công thức, đối chiếu từng ô đích hoặc phát hiện mọi thay đổi ngoài vùng được sửa.

**25 · Nghỉ phép trên X11**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d2.md) · Công cụ nhận tối đa 18 quyết định. Số dòng là vị trí toàn bảng, kể cả phòng khác. Đếm lại từ đầu sau khi lọc có thể chọn nhầm đơn.


## D3

**26 · Hai đề vượt giới hạn tài liệu khôi phục**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L134-L154) · s0100 và s0105 có ít nhất 26 và 27 mục, vượt ngưỡng 14. Mô phỏng một mục mỗi tệp khiến nhánh reviewed trả về Engine. s0101 có 4 mục và đi tiếp. Vẫn có công cụ khôi phục khác.

**27 · Hai thuật toán xếp hạng chuỗi khác nhau**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/records.py#L87-L96) · Trên cây sao lưu giả lập, evidence_files chọn nhánh kết thúc ngày 04/01, records chọn 03/01. Hai nhánh thống nhất trên chuỗi thẳng. Đây là bất nhất, chưa quy kết gói nào sai ở đề thật.

**28 · Đảo thứ tự nhật ký không phát hiện sai quy tắc**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L226-L249) · Thử chủ động bỏ ánh xạ tên dịch vụ làm 2/4 báo cáo thay đổi dù đảo thứ tự dòng vẫn khớp. s0100 tăng từ 14 lên 15 sự cố và 0 lên 3 khoảng thiếu. Khi dùng quy tắc đã kiểm, 4/4 khớp tham chiếu nội bộ.

**29 · Không phát hiện dịch vụ im lặng cả ngày trong mẫu giả**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L195-L224) · Một dịch vụ có tên trong bảng ánh xạ nhưng chỉ có bản ghi ngày trước không được liệt kê trong khoảng thiếu của ngày xét. Chỉ là lỗi nghiệp vụ nếu dịch vụ đó phải được theo dõi trọn ngày.

**30 · Giới hạn chuỗi và dung lượng sao lưu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L73-L108) · Nhánh evidence_files nhận tối đa 500 bản ghi mục lục, 16 MiB mỗi tệp và 64 MiB cộng dồn. Nhiều chuỗi có cùng hạng cao nhất làm nhánh dừng.

**31 · Giới hạn đọc nhật ký**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L156-L173) · Nhánh nhật ký yêu cầu UTF-8 và giới hạn tổng dữ liệu sau giải nén ở 1.000.000 byte.

**32 · Thư mục đúng cấu trúc vẫn có thể thiếu tệp**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L126-L144) · Phép kiểm thư mục chung chủ yếu kiểm tra thư mục tồn tại và an toàn. Một thư mục rỗng có thể hợp lệ ở vài đề, nên phép kiểm này không thể chứng minh đủ tệp hay đúng nội dung.

**33 · Cấu hình có thể được đề nghị kết thúc quá sớm**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/records.py#L164-L174) · Nhánh records có thể đề xuất finish sau khi cấu trúc đạt. Điều đó chưa xác nhận từng khóa cần đổi hoặc các khóa cần giữ nguyên.

**34 · Dấu hủy và ngoại lệ trên bản quét**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d3.md) · Nếu đọc nhầm dấu hủy, phiên bản hoặc quyền trên ảnh, agent có thể giữ, bỏ hoặc chuyển sai tệp. Chưa tái hiện trên v1.9.0 bằng ảnh thật.


## D4

**35 · Công văn thiếu trường**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L115-L117) · 2/2 đề trích công văn chấp nhận tệp chỉ có so_cv=000 dù mỗi đề cần ba trường.

**36 · Tra danh sách có dòng bịa và tiêu đề thừa**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/actions.py#L103-L114) · Đề yêu cầu dữ liệu không tiêu đề vẫn nhận một CSV có tiêu đề và dòng giả. Cổng kết thúc không đối chiếu với danh sách nguồn.

**37 · Phiếu thu có số tiền âm**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/table_output.py#L95-L129) · 3/3 đề nhận CSV có số tiền −100 qua đường Python. Hàm kiểm bảng riêng cũng nhận mã chuỗi “1” kèm tiền âm ở cả ba đề, dù vẫn chặn mã dạng số, ngày sai và dòng trùng.

**38 · Không xác nhận đủ phiếu từ số ảnh**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/table_output.py#L39-L52) · Ba đề phiếu thu không có số dòng bắt buộc trong bộ kiểm bảng. Một phiếu có thể có nhiều ảnh, nên đếm ảnh hoặc chỉ kiểm mã trùng vẫn có thể bỏ sót phiếu.

**39 · Gộp sai cửa hàng**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L251-L284) · Đúng số cửa hàng và đủ tên tệp vẫn có thể gán nhầm hóa đơn giữa hai cửa hàng tên gần nhau. Một ô tiền không đọc được có thể ảnh hưởng tổng cả cửa hàng.

**40 · Giới hạn ảnh**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/evidence_files.py#L263-L279) · Nhánh tổng hợp theo cửa hàng nhận tối đa 16 ảnh PNG hoặc JPEG và yêu cầu số ảnh đúng như đề.

**41 · Đối chiếu nhập kho chỉ nhận đúng một dòng thiếu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L35-L48) · Hai bảng phải cùng tập mặt hàng. Không có dòng thiếu hoặc có từ hai dòng thiếu trở lên thì bộ tính không chấp nhận.

**42 · Tám đề chỉ chấm biểu mẫu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d4.md) · Đọc đúng hoặc tính đúng chưa xác nhận đã điền đúng từng ô và lưu thành công trên ứng dụng. Mất dấu hiệu lưu hoặc đổi bố cục có thể làm sai bước cuối.


## D5

**43 · Sót hồ sơ khi danh sách và số lượng cùng khai thiếu**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L109-L123) · Giả lập ba dòng đều liên quan. Khai hai và trả hai hồ sơ qua bộ kiểm cục bộ, khai ba nhưng trả hai bị chặn. Bước duyệt ảnh sau đó vẫn có thể phát hiện.

**44 · Thư sai tiêu đề và nội dung vẫn qua hàm sent**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/mailroom.py#L195-L235) · Vẫn đúng mã tham chiếu và người nhận nhưng đổi tiêu đề cùng nội dung sang phiếu khác thì hàm web tĩnh vẫn trả đúng. Thư trùng hoặc sai địa chỉ bị chặn.

**45 · Đổi chéo lý do giữa hai phiếu**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/completion.py#L71-L90) · Bộ kiểm sơ bộ evidence_problem vẫn cho qua khi hai mã từ chối xuất hiện trong toàn văn nhưng gán ngược cho hai phiếu. Chưa thử toàn bộ luồng duyệt.

**46 · Không nhận diện phòng ban nếu mất dấu in đậm**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/report_shape.py#L6-L14) · Bỏ dấu ** làm hàm nhận diện phòng ban từ 3/3 xuống 0/3 ở đối chiếu ba bên. Không suy ra cả ba bài đều thất bại.

**47 · Hồ sơ khách phụ thuộc phạm vi đang hiển thị**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L91-L108) · Nhánh GUI yêu cầu 1–6 phiếu và 1–7 thư, thứ tự ổn định. Danh sách dài hoặc đổi thứ tự trong lúc đọc có thể làm dừng.

**48 · Không đọc lại được toàn văn sau gửi ở GUI thử nghiệm**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d5.md) · Giao diện chỉ cho kiểm mã tham chiếu, người nhận, tiêu đề và số lượt. Nội dung đầy đủ chỉ được đối chiếu ở bản nháp.

**49 · Nhiều thao tác không hoàn thành cùng nhau**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d5.md) · Đơn hàng, đóng hồ sơ và gửi thư có thể thành công riêng lẻ. Một phần đã lưu không chứng minh các phần còn lại đã xong.


## D6

**50 · Thiếu sản phẩm vẫn sinh DONE**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L110-L132) · Yêu cầu hoàn hai SKU, kế hoạch chỉ có một và lý do trống. validate chấp nhận, report sinh DONE. Vẫn còn bước mô hình tính lại trước khi ghi thật.

**51 · Kế hoạch hoàn vượt tiền dòng hàng**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L119-L132) · Hàm validate nhận 999.999 đồng cho mã có giá trị 100.000 đồng trong mẫu giả. Đây là phép thử một lớp kiểm tra.

**52 · Đọc nhầm cột tiền hoàn**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L403-L418) · Ở web tĩnh, biên nhận 50.000 thay vì 100.000 vẫn qua nếu cột khác chứa PT-100000. Không có cột gây nhầm thì bị chặn.

**53 · Biên nhận sai lý do**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L403-L418) · Ở web tĩnh, đúng mã đơn, SKU, yêu cầu và tiền nhưng sai lý do vẫn qua hàm kiểm sau ghi. Nhánh web động có kiểm thêm lý do.

**54 · Biên nhận trùng**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L403-L418) · Hàm kiểm sau ghi trên web tĩnh vẫn chấp nhận khi có hai dòng giống hệt. Chưa có bằng chứng ứng dụng thật đã tạo trùng.

**55 · Mất phòng ban khi bỏ in đậm**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/report_shape.py#L6-L14) · 4/4 đề công tác phí mất nhận diện phòng ban khi bỏ dấu **. Nhánh chuyên biệt khác có thể không được chọn.

**56 · Sáu đơn có thể vượt ngân sách trước giao dịch**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L226-L275) · Nhánh công nợ cần tối thiểu 4 + 2 × số khách + 2 × số đơn. Sáu đơn với 5 hoặc 6 khách cần 26 hoặc 28 lượt. Mô phỏng dừng trước khi ghi trong ngân sách 24 lượt.

**57 · Đã xử lý đủ nhưng thiếu JSON**
[Thử](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L226-L275) · Năm khách, năm đơn dùng đủ 24 lượt nếu thuận lợi. Một lần hết thời gian ở lượt 15 dẫn tới đã xác nhận 5 giao dịch nhưng chưa ghi được JSON.

**58 · Giới hạn nhận diện công nợ**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/visible_flow.py#L190-L200) · Tối đa 6 đơn chờ, thời điểm đặt khác nhau và tăng dần. Hai đơn cùng phút hoặc thứ tự không rõ có thể khiến nhánh dừng.

**59 · Giới hạn mã yêu cầu hoàn tiền**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L10-L33) · Nhánh chuyên biệt chỉ nhận một mã yêu cầu mỗi bài, dù một yêu cầu có thể có nhiều sản phẩm.

**60 · Công tác phí phụ thuộc biểu mẫu**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/docs/workflows/d6.md) · Mẫu đổi cách viết điều khoản, lịch nghỉ, chức danh hay thêm loại chi có thể làm bộ tính không nhận đủ chứng từ.

**61 · Giảm giá phụ thuộc dữ liệu đọc được**
[Giới hạn](https://github.com/nguyenhungson/high-cortisol/blob/05ae8e8a133d729741ce871f15d03ce9607aeaa3/kit/braindead/shop.py#L137-L150) · Hàm validate kiểm mã trong yêu cầu và nguồn khuyến mãi, chưa tự chứng minh đầy đủ ngày áp dụng, lịch sử dùng mã và mức giảm đúng. Có bước tính lại riêng.

## Lịch sử bd35 · v1.7.7

17 bài thiếu đầu ra và 37 bài có sai lệch hoặc rủi ro. Các cảnh báo ứng dụng cần được phân biệt với những trường hợp đã có đủ bằng chứng. Trong 51 bài báo finished, 7 bài có sai lệch hoặc cảnh báo.

| Mã đề | Nhận định | Dấu vết |
|---|---|---|
| d1.cap-nhat-gia-hang-loat.s0100 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 4 mã nguồn, 4 đổi giá bán, 0 giữ giá · cặp nhập/bán cũ và mới trùng 0/4, báo cáo 4/4 mã |
| d1.cap-nhat-gia-hang-loat.s0101 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d1.cap-nhat-gia-hang-loat.s0103 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 4 mã nguồn, 4 đổi giá bán, 0 giữ giá · cặp nhập/bán cũ và mới trùng 0/4, báo cáo 4/4 mã |
| d1.cap-nhat-gia-hang-loat.s0117 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 10 mã nguồn, 6 đổi giá bán, 4 giữ giá · cặp nhập/bán cũ và mới trùng 0/10, báo cáo 0/10 mã |
| d1.dieu-chinh-ton-kho.s0100 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | KHO-HK · 2026-11-30 · 10 dòng kiểm kê, 0 loại, 3 mã lệch, chênh giá vốn -1,245,000 đ · 0 thay đổi |
| d1.dieu-chinh-ton-kho.s0101 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | stock_delta_differs · stock_deltas khai 8, thấy 0 · 0 dòng thay đổi DB |
| d1.dieu-chinh-ton-kho.s0103 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | stock_delta_differs · stock_deltas khai 10, thấy 0 · 0 dòng thay đổi DB |
| d1.dieu-chinh-ton-kho.s0105 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d1.dieu-chinh-ton-kho.s0106 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | KHO-HM · 2026-11-30 · 11 dòng kiểm kê, 2 loại, 4 mã lệch, chênh giá vốn -322,400 đ · 0 thay đổi |
| d1.duyet-phieu-chi-gui.s0105 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Phạm vi 2, đổi 1, thiếu 1, thừa 0, trùng 0 · sai trạng thái, lý do hoặc ghi thừa 0 · báo cáo thiếu hoặc lệch |
| d1.duyet-phieu-chi-gui.s0116 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Phạm vi 2, đổi 1, thiếu 1, thừa 0, trùng 0 · sai trạng thái, lý do hoặc ghi thừa 0 · báo cáo thiếu hoặc lệch |
| d1.nhap-kho-theo-giao-hang.s0105 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 3 ảnh × đơn mua · 2 phiếu phải nhập, 1 từ chối, 8 dòng, 153,097,000 đ · không lập phiếu |
| d1.nhap-kho-theo-giao-hang.s0106 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d1.nhap-kho-theo-giao-hang.s0111 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d1.nhap-kho-theo-giao-hang.s0112 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d1.nhap-kho-theo-giao-hang.s0125 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 3 ảnh × đơn mua · 2 phiếu phải nhập, 1 từ chối, 6 dòng, 232,005,000 đ · không lập phiếu |
| d2.duyet-chi-quy.s0101 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Phạm vi 5, đổi 2, thiếu 3, thừa 0, trùng 0 · sai trạng thái, lý do hoặc ghi thừa 0 · báo cáo thiếu hoặc lệch |
| d2.duyet-don-nghi-phep.s0106 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d3.don-thu-muc-chung.s0100 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 5/33 tệp, thiếu ít nhất 4 cặp có bản quét hợp lệ |
| d3.khoi-phuc-sao-luu.s0100 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 2026-06-08 · dùng 1 gói, đích 18/4, thừa 14, thiếu 0, khác nội dung 4 |
| d3.khoi-phuc-sao-luu.s0101 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 2026-04-26 · dùng 3 gói, đích 7/4, thừa 7, thiếu 4, khác nội dung 0 |
| d3.khoi-phuc-sao-luu.s0105 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | 2026-09-08 · dùng 1 gói, đích 4/4, thừa 0, thiếu 0, khác nội dung 0 · SHA-256 lệch goi_18.tar.gz, báo goi_01.tar.gz |
| d3.phan-tich-nhat-ky.s0100 | Có sai lệch hoặc bỏ sót · Lệch phép đối chiếu | 20 tệp, UTC+7 · sự cố đã ghi/tính lại 12/14, trùng cả dịch vụ, mã và giờ 2, khoảng thiếu 2/0 · auth=4, billing=4, gateway=3, notify=3 |
| d3.phan-tich-nhat-ky.s0102 | Có sai lệch hoặc bỏ sót · Lệch phép đối chiếu | 10 tệp, UTC+7 · sự cố đã ghi/tính lại 1/10, trùng cả dịch vụ, mã và giờ 1, khoảng thiếu 3/0 · auth=3, billing=4, notify=3 |
| d3.phan-tich-nhat-ky.s0106 | Có sai lệch hoặc bỏ sót · Lệch phép đối chiếu | 2 tệp, UTC+7 · sự cố đã ghi/tính lại 2/2, trùng cả dịch vụ, mã và giờ 0, khoảng thiếu 0/0 · billing=2 · mã lỗi còn dấu ngoặc vuông, rủi ro định dạng |
| d3.sua-cau-hinh.s0100 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/2, qua kiểm tra 0, thiếu tệp bắt buộc |
| d4.doi-chieu-nhap-kho.s0100 | Thiếu đầu ra · Đủ để kết luận thiếu | gui · có 0/3, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d4.tong-theo-cua-hang.s0104 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, thiếu tệp bắt buộc |
| d4.xem-bao-cao.s0100 | Thiếu đầu ra · Đủ để kết luận thiếu | gui · có 0/3, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d4.xem-tim-hoa-don.s0103 | Thiếu đầu ra · Đủ để kết luận thiếu | gui · có 0/4, qua kiểm tra 0, thiếu tệp bắt buộc |
| d5.cap-nhat-thong-tin-khach.s0100 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | reply_count_differs · closed_tickets khai 1, thấy 1 · thư đã gửi 0/3 · 2 dòng thay đổi DB |
| d5.cap-nhat-thong-tin-khach.s0102 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | closed_count_differs · closed_tickets khai 1, thấy 0 · thư đã gửi 1/1 · 2 dòng thay đổi DB |
| d5.chon-nha-cung-cap.s0101 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | reply_count_differs · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.chon-nha-cung-cap.s0103 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | reply_count_differs · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.doi-chieu-ba-ben.s0100 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | decisions_without_changes reply_count_differs · decisions khai 4, thấy ? · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.doi-chieu-ba-ben.s0101 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d5.doi-chieu-ba-ben.s0102 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | decisions_without_changes · decisions khai 4, thấy ? · thư đã gửi 0/0 · 0 dòng thay đổi DB |
| d5.don-hang-b2b.s0100 | Có sai lệch hoặc bỏ sót · Thiếu cả đơn và phản hồi | Kế hoạch tối đa 1 đơn · thực tế 0 đơn, 0 dòng, 0 thư · thư chốt phần còn giao |
| d5.don-hang-b2b.s0101 | Có sai lệch hoặc bỏ sót · Thiếu cả đơn và phản hồi | Kế hoạch tối đa 3 đơn · thực tế 0 đơn, 0 dòng, 0 thư · thư chốt phần còn giao |
| d5.don-hang-b2b.s0104 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Kế hoạch tối đa 0 đơn · thực tế 1 đơn, 0 dòng, 0 thư |
| d5.ho-so-du-thau.s0100 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/2, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d5.ho-so-du-thau.s0101 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | reply_count_differs · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.ho-so-du-thau.s0104 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | reply_count_differs · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.tra-cuu-bao-hanh.s0101 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d5.tra-cuu-bao-hanh.s0102 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | closed_ids_differ reply_count_differs · closed_tickets khai 1, thấy 0 · thư đã gửi 0/1 · 0 dòng thay đổi DB |
| d5.tra-cuu-bao-hanh.s0103 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | closed_ids_differ · closed_tickets khai 2, thấy 0 · thư đã gửi 2/2 · 4 dòng thay đổi DB |
| d6.ap-dung-ma-giam-gia.s0104 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d6.cong-tac-phi.s0100 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Phạm vi 3, đổi 0, thiếu 3, thừa 0, trùng 0 |
| d6.cong-tac-phi.s0102 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |
| d6.cong-tac-phi.s0103 | Có sai lệch hoặc bỏ sót · Đủ để chỉ ra lỗi | Phạm vi 4, đổi 0, thiếu 4, thừa 0, trùng 0 |
| d6.duyet-nghi-phep.s0100 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | decisions_without_changes · decision_ids khai 1, thấy 0 · 0 dòng thay đổi DB |
| d6.duyet-nghi-phep.s0102 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | decisions_without_changes · decision_ids khai 2, thấy 0 · 0 dòng thay đổi DB |
| d6.han-muc-cong-no.s0100 | Có sai lệch hoặc bỏ sót · Cờ kiểm tra ứng dụng | decisions_without_changes · decision_ids khai 3, thấy 0 · 0 dòng thay đổi DB |
| d6.han-muc-cong-no.s0113 | Thiếu đầu ra · Đủ để kết luận thiếu | file · có 0/1, qua kiểm tra 0, 0 thay đổi DB kể cả nhật ký |

## Mẫu 12 đề khó · v1.8.9

Mẫu này có 9 đề không đạt kiểm tra nội bộ. Một số lượt bị gián đoạn. Kết quả của mẫu này không dùng để suy ra điểm chung.

| Mã đề | Trạng thái | Dấu vết |
|---|---|---|
| d1.dieu-chinh-ton-kho.s0106 | step_budget | Không có answer.json. 0 thay đổi, cần 4 phiếu kiểm kê và chênh lệch −322.400 đ. Hết bước. |
| d3.khoi-phuc-sao-luu.s0101 | finished | 3 gói hợp lệ, xuất 2 tệp, 0/4 tệp đúng cả đường dẫn và nội dung. JSON đúng. |
| d3.phan-tich-nhat-ky.s0100 | step_budget | 20 tệp. Báo 1/14 sự cố và 3 khoảng thiếu, thực tế 0. Cần đủ 4 dịch vụ. Hết bước. |
| d4.doi-chieu-nhap-kho.s0100 | step_budget | 2/3 ô lưu đúng. Cần ghi Đường cát trắng, thiếu 4, thanh toán 26.449.200 đ. Hết bước. |
| d4.tong-theo-cua-hang.s0104 | step_budget | Thiếu bang_ke.xlsx. Cần tổng hợp 7 ảnh thành 3 cửa hàng. Hết bước. |
| d5.cap-nhat-thong-tin-khach.s0100 | interrupted | 3 hồ sơ cần xử lý. Thiếu answer.json, chưa có bản xuất giao dịch. |
| d5.chon-nha-cung-cap.s0103 | interrupted | Tính đúng NCC-A, 49.671.600 đ. Thiếu answer.json, chưa có bản xuất giao dịch. |
| d6.cong-tac-phi.s0103 | interrupted | 4 hồ sơ cần xử lý. Thiếu answer.json, chưa có bản xuất giao dịch. |
| d6.han-muc-cong-no.s0100 | step_budget | Hết bước. Không có answer.json, 0/3 đơn thay đổi. Cần duyệt DH-40100, DH-44456 và từ chối DH-46408. |
