# high-cortisol · Agent xử lý nghiệp vụ trên máy tính

**Bản thử nghiệm 1.8.0 · VNPT AI Hackathon 2026 – Track 2**

## Bản 1.8.0

Mỗi bài có một sổ công việc riêng trong `lifecycle.py`. Bước bắt đầu ghi lại các đối tượng và dòng hàng cần xử lý. Sau khi đã thực hiện một phần, kế hoạch mới không được loại bỏ các đối tượng đang chờ. Các nhánh đơn hàng, nhập kho và cập nhật giá so lại số liệu sau thao tác. Nhánh phiếu chi giữ cả danh sách gốc và bằng chứng giao diện. Việc nhận dạng ảnh và việc chọn đúng phạm vi vẫn có thể sai.

Bước kiểm duyệt nhận nguồn độc lập với ghi chú của người lập kế hoạch. Khi mâu thuẫn, agent nhận thông tin về vị trí cần kiểm tra, giữ nguyên giao dịch đã xác nhận và có thể tính lại. Quy trình khôi phục hồ sơ kiểm tra nội dung từng tệp và phạm vi thư mục trước khi thay bản nháp. Nếu đã bắt đầu gửi hoặc có thay đổi chưa rõ nguồn, quy trình dừng sửa. Những thao tác chưa rõ kết quả không được tự động lặp lại.

Phần chỉ dẫn ổn định và lịch sử đi trước thông tin thay đổi theo từng bước. Số token cache chỉ được ghi khi cổng mô hình có cung cấp. Độ dài phần đầu giống nhau chỉ là phép đo cấu trúc yêu cầu. Quá trình đánh giá tiếp tục giữ trần 24 bước. Có ba phép kiểm riêng gồm kiểm thử cục bộ, phát lại dữ liệu đã ghi và chạy thử trong Harbor. Khi phát lại, dừng so sánh ở điểm tách nhánh hoặc thiếu bằng chứng. Đối chiếu sau khi chạy sử dụng tệp đã xuất của lượt thử và tách biệt với mã agent.

Khi đề có bảng giá đã chốt và quy chế yêu cầu áp dụng cho mọi dòng, agent tìm từng mặt hàng bằng liên kết trên danh mục. Nhánh này kiểm tra từng cặp giá cũ trước khi gửi, chỉ điền hai ô giá trên đúng biểu mẫu, sau đó mở lại trang chi tiết để đối soát. Không tự suy ra mã lý do giữ giá.

Với đơn B2B có phụ lục, một phép tính áp dụng lần lượt các thay đổi theo thời gian, một phép khác lần ngược lịch sử để tìm lần chốt còn hiệu lực. Cả hai phân biệt mã đơn gốc, hàng, kho và trạng thái giao. Phải khớp số lượng trước khi chuyển qua kiểm duyệt. Ảnh được gộp có nhãn khi trình dựng ảnh khả dụng. Mã lỗi công cụ và xung đột nghiệp vụ được xử lý riêng.

Khi đã xác định được phạm vi phiếu chi trên màn hình, agent chỉ ghi báo cáo qua công cụ kiểm tra JSON. Trước khi gửi thao tác chuột phím cho bước duyệt độc lập, mã kiểm tra tính hợp lệ của chuỗi thao tác và vùng bấm. Đọc nhãn, xác định đúng dòng và việc bảng có thay đổi sau thao tác vẫn phụ thuộc chất lượng quan sát.

Các mục từ 1.7.5 trở xuống mô tả lịch sử phát triển và kết quả của từng phiên bản cũ.

## Bản 1.7.5

Khi đã đọc đủ bảng ảnh và có một thư mục nguồn cùng danh mục tên tệp, công cụ assemble_files nhận số thứ tự các tài liệu được chọn. Công cụ kiểm tra mã, đối chiếu nội dung trùng, sao chép không ghi đè và đọc lại báo cáo. Agent tiếp tục thao tác trên trang bằng phiên đã đăng nhập. Chế độ gửi có chuỗi thao tác chỉ để xem được hạ xuống chế độ đọc.

## Bản 1.7.4

Khi đề yêu cầu dùng bảng mã loại và tên tệp bắt buộc, agent chép danh mục từ nguồn trước khi xử lý nhóm tài liệu tiếp theo. Chương trình kiểm tra mã trong các danh sách, đối chiếu thư mục và báo cáo trước khi gửi. Mô hình cần kiểm tra lại bảng trong ảnh gốc khi xét thao tác. Độ chính xác vẫn phụ thuộc đọc ảnh. Danh mục chỉ tồn tại trong bài hiện tại.

## Bản 1.7.3

Công cụ browser_step dùng trang đã đăng nhập trong môi trường bài. Agent mở menu, xem tên trường, điền dữ liệu và yêu cầu gửi một lần ở cuối. Chế độ read không cho gửi giao dịch. Lệnh tự nạp phiên bị từ chối trước bước đối chiếu.

Khi hai phương án giao dịch chưa khớp, bộ điều phối yêu cầu tính lại trước khi cho đổi kế hoạch, ghi báo cáo hoặc kết thúc. Agent không nhìn thấy phương án của người tính thứ hai khi thử lại. Lịch tham khảo liệt kê từng ngày và thứ trong tuần nếu đọc được hai mốc rõ ràng. Lượt tính độc lập vẫn nhận ngày gốc. Replay kiểm tra cả tình huống chuyển sang ghi tệp trong lúc quyết định còn mâu thuẫn và đối chiếu tệp với các thay đổi ứng dụng quan sát được.

## Bản 1.7.2

Xem [quy trình kiểm thử nhanh](KIEM_THU_NHANH.md) để kiểm tra định tuyến, chạy kiểm thử liên quan, phát lại phản hồi cũ và lập danh sách bài cần thử. Công cụ phát lại chỉ dùng trong phát triển. Các tệp của lượt chạy và báo cáo kiểm thử không được đưa vào gói mã nguồn.

Với yêu cầu cửa hàng đã đọc đủ chứng từ và nhận diện được mẫu báo cáo, bộ điều phối lập sẵn các bước kiểm tra. Tác nhân vẫn có thể chuyển hướng nếu không phù hợp. Sau khi công cụ xác minh giao dịch và lưu tệp, vòng chạy kiểm tra lại cấu trúc cục bộ và kết thúc nếu không còn mâu thuẫn. Cả hai thay đổi đều giữ bước tính độc lập. Không thay đổi giới hạn tốc độ, số bước hoặc mức song song.

## Bản 1.7.1

Với các yêu cầu cửa hàng đã nhận diện, lượt tính thứ hai chỉ đọc nguồn và trả phương án. Mã Python so sánh hai kết quả. Nếu ba lần tính chưa thống nhất, agent dừng và ghi trạng thái chưa xác minh. Với nhóm thư bảo hành, bước duyệt nạp chứng từ theo đúng các phiếu sắp xử lý. Khi đọc nhiều tài liệu, agent theo dõi số bảng ảnh kế tiếp và ghi chú của mỗi nhóm. Nếu mô hình hết thời gian, agent rút gọn ngữ cảnh rồi thử lại mà không phát lại thao tác.

## Bản 1.7.0

Bộ quy tắc xử lý dấu phân cách tiền Việt, kiểm tra hướng so sánh và chỉ cộng các dòng đã chọn sau xếp hạng. Agent kiểm tra nhãn đầu ra, dữ liệu rỗng và kiểu giá trị khi đề cung cấp đủ thông tin.

Trước khi xử lý yêu cầu trên cửa hàng, một lượt mô hình riêng đọc lại dữ liệu nguồn, lập phương án và so khớp với phương án đầu. Với các thao tác khác được nhận diện là có rủi ro, lượt kiểm tra xem đề xuất cùng bằng chứng sẵn có. Mọi lượt kiểm tra đều dùng ngân sách chung. Hai lượt có thể mắc cùng lỗi. Chỉ có thể kết luận về các luồng đã thử.

Bộ hỗ trợ web ghi nhận yêu cầu trước khi gửi, chặn gửi trùng và yêu cầu đọc lại sau thay đổi chưa xác minh. Trên giao diện chung, thao tác nhập chưa đủ để kết thúc. Agent cần xem phản hồi sau thao tác lưu và chụp mới để đối chiếu. Khả năng nhận diện thao tác, thông báo và chỉ dẫn gây nhiễu trong tài liệu vẫn có giới hạn. Các bước đọc, ghi hoặc kiểm tra thất bại có thể khiến bài thiếu tệp.

## Thay đổi ở bản 1.6.3

Khi mô hình trả lặp các mã đã đọc từ nhóm trước, bộ điều phối chỉ giữ nhóm hiện tại nếu mọi giá trị đã xác nhận vẫn giống cũ. Dữ kiện xung đột hoặc mã chưa biết bị từ chối. Khi thiếu phép tính làm chuẩn, công cụ đối chiếu chỉ rõ cần kiểm tra lại nguồn và không cho gọi lặp vô hạn. Báo cáo ngoại tuyến sau lượt thử đối chiếu thêm tổng tiền trong các phiếu hoàn đã ghi, tách biệt với dữ liệu tác nhân được phép quan sát trong lượt chạy.

## Thay đổi ở bản 1.6.2

Công cụ read_packet hỗ trợ đọc các thư mục ảnh và PDF theo nhóm, loại bản trùng từng byte trong lúc xem, giữ chỉ số tệp và số trang. Với trang JavaScript, công cụ có thể xem chi tiết qua liên kết chứa mã và đọc PDF đính kèm cùng nguồn từ danh sách đang hiển thị. Công cụ không bảo đảm bao quát các trang khác, liên kết không có mã, tài liệu không phải PDF hoặc tệp có giao diện tải riêng. Mô hình vẫn cần kiểm tra phân trang, số lượng và quyền truy cập. Mỗi lần trả tối đa năm bảng ảnh. Đọc nhiều nhóm có thể làm mất chi tiết ở các trang trước.

## Thay đổi ở bản 1.6.1

Bộ nhớ đếm từng ảnh trong kết quả công cụ, giữ trọn nhóm mới nhất và chuyển nhóm cũ thành văn bản khi chạm giới hạn. Nếu gateway báo vượt độ dài ngữ cảnh, hệ thống rút gọn trước khi gọi mô hình lần nữa. Tác vụ đã thực thi không được phát lại. Đề và bằng chứng ban đầu vẫn được giữ, nên một đầu vào ban đầu quá lớn vẫn có thể vượt giới hạn.

## Thay đổi ở bản 1.6.0

Kế hoạch làm việc và dữ liệu trích từ đề, tài liệu nằm trong bộ nhớ riêng của mỗi bài. Mô hình chọn công cụ chung hoặc xác nhận quy trình đã chuẩn bị sau khi đọc phạm vi. Có thể lập lại kế hoạch nếu giả định sai. Công cụ tính quy tắc sử dụng Decimal và các phép so sánh được phép. Khi thiếu căn cứ hoặc có nhiều tỷ lệ, công cụ yêu cầu kiểm tra lại. Trích dẫn khớp không bảo đảm hiểu đúng ngoại lệ, dấu phủ định hay dữ liệu của từng dòng. Mô hình phải đọc lại bằng chứng. Bộ kiểm tra chỉ xác nhận trường được đối chiếu, không suy ra điểm.

Mỗi bài vẫn dùng tối đa 24 lượt và 575 giây. Chế độ thử chỉ dùng công cụ chung loại các luồng chuyên biệt khỏi phép đo. Các bài màn hình có thể gộp thao tác theo tọa độ do mô hình quan sát. Với trang JavaScript, tiện ích trình duyệt chặn POST lặp theo địa chỉ và nội dung có dữ liệu, không ghi nội dung biểu mẫu ra nhật ký riêng. Đổi trường, thay mã phiên hoặc gửi ngoài tiện ích có thể không bị chặn. Nếu hai lần gửi giống hệt đều hợp lệ thì lần sau cũng có thể bị chặn.

## 1. Mục tiêu và kiến trúc

Hệ thống tiếp nhận đề bằng tiếng Việt, đọc dữ liệu trong môi trường do BTC cấp, thực thi tác vụ và kiểm tra đầu ra. Một bộ điều phối chạy độc lập cho mỗi nhiệm vụ. Mỗi vòng đi qua bốn bước gồm đọc trạng thái, gọi mô hình, thực hiện công cụ và ghi nhận quan sát. Công cụ và lời nhắc được chọn theo mô tả nhiệm vụ, không dựa vào mã đề hoặc lời giải cố định.

Bản public có 100 bài thuộc 37 dạng nếu gộp các mã khác nhau ở hậu tố. Đội phân loại theo kênh thao tác chính gồm 38 bài tệp, 39 bài web và 23 bài màn hình. Trong 23 bài màn hình có 12 bài X11 và 11 bài desktop từ xa. Có 8 bài chỉ xét biểu mẫu lưu trong ứng dụng. Cách phân loại này dùng để thiết kế lớp công cụ.

## 2. Mô hình và công cụ

Bộ điều phối sử dụng AsyncOpenAI và Chat Completions qua gateway BTC. V Swift xử lý lượt thông thường. Khi phát hiện lỗi công cụ hoặc thao tác lặp, bộ điều phối ưu tiên V Pro. V Flash được ưu tiên khi thời gian còn dưới 48 giây. Chọn một hành động mỗi lần gọi để quan sát trạng thái trước khi ghi tiếp. Chưa có thử nghiệm loại trừ chứng minh chính sách này tối ưu.

- **Tệp và số liệu.** Python xử lý các phép tính, chuẩn hóa ngày, đối chiếu mã và ghi tệp. Với Excel, bộ điều phối thử chuẩn bị openpyxl trong môi trường bài qua kho gói được phép.
- **Tài liệu.** Công cụ PDF thử lấy chữ của trang trước. Nếu ít chữ, công cụ chuyển sang ảnh. Khi cần kiểm tra dấu, chữ ký hoặc bố cục bảng, mô hình có thể yêu cầu ảnh trực tiếp.
- **Web.** Với bài cho phép, tác nhân dùng phiên mô phỏng trong container để đọc trang và thao tác trên biểu mẫu. Phiên được giữ ở môi trường bài. Lời nhắc yêu cầu kiểm tra đúng đối tượng và đọc lại sau thay đổi.
- **Màn hình.** Theo giao diện từng bài, tác nhân dùng X11 hoặc dịch vụ desktop nội bộ. Ảnh chụp sau thao tác giúp kiểm tra tiêu điểm, trường đã nhập và trạng thái lưu.

### Kiểm tra thao tác và tài liệu trong bản 1.4

Với phiếu chi và nghỉ phép, tác nhân dò nhãn trên màn hình bằng OCR. Mô hình đọc chứng từ, bảng trực và quy chế. Công cụ chỉ thao tác với các dòng thỏa điều kiện về phòng ban và trạng thái. Mỗi quyết định cần có trạng thái quan sát được sau khi thực hiện. Nếu không xác minh được, tác nhân dừng gửi để tránh lặp. Báo cáo khi đó có thể chỉ chứa các dòng đã xác nhận.

Với thông báo giá, tác nhân đối chiếu tên nhà cung cấp, mã mặt hàng và tình trạng chương trình khuyến mãi trên giao diện. Trước khi lưu, công cụ so sánh giá đang hiển thị với danh mục ban đầu. Sau khi lưu, nó mở lại trang để đối chiếu giá.

Với kho tài liệu chung, công cụ ghép trang của cùng một bản scan theo thứ tự và gửi từng nhóm cho mô hình đọc. Nó loại dự thảo, xét ngày chốt và chọn bản mới nhất theo dự án và loại. Mục giu_lai chỉ dành cho tài liệu niêm phong còn hiệu lực. Mục trung_lap căn cứ vào dữ liệu giống nhau từng byte. Với hóa đơn, tác nhân giữ cả bộ ảnh nhỏ và phóng to phần ngày giờ, tổng tiền của ảnh đích. Sai sót nhận dạng vẫn có thể ảnh hưởng kết quả.

## 3. Kiểm soát lỗi và thời gian

Bộ điều phối dành 575 trong 600 giây cho tối đa 24 bước, giới hạn thời gian từng yêu cầu và rút gọn lịch sử theo từng cặp yêu cầu – kết quả. Hai ảnh gần nhất được ưu tiên. Khi có lỗi API tạm thời, bộ điều phối giới hạn số lần thử lại trước khi chuyển lỗi cho Harbor. Công cụ đọc lại đầu ra để kiểm tra đường dẫn và cấu trúc JSON, CSV hoặc XLSX. Các kiểm tra này không chứng minh số tiền hay quyết định nghiệp vụ chính xác.

Phiên bản 1.1.0 giới hạn các lần bắt đầu gọi mô hình cách nhau tối thiểu 2,55 giây trong cùng vòng lặp sự kiện. Khi gateway báo lỗi 429, agent thử lại tối đa bốn lần với khoảng chờ tăng dần nếu vẫn còn thời gian. Đây là lựa chọn của đội sau các lần chạy thử. Agent được nhắc gộp thao tác đọc và tính toán, ghi kết quả trước lượt 15 rồi dành thời gian kiểm tra.

Mỗi bước ghi ATIF vào `agent/trajectory.json`, gồm ID phản hồi, nội dung, lời gọi công cụ, mô tả quan sát và số token nếu gateway cung cấp. Hệ thống không nhúng khóa đội vào mã hoặc image. Việc cô lập thi hành dựa trên container và chính sách mạng do Harbor tạo.

## 4. Tái lập

Dùng Python 3.12, bản `public-100`, Harbor 0.27.0 và Docker có Compose, Buildx cùng khả năng lọc mạng tương thích. Cài bộ kit theo README, cấu hình gateway bằng khóa riêng do BTC cấp. Từ thư mục kit, lớp cần nạp là `braindead.agent:BrainDead`.

```bash
track2 doctor
track2 run -p tasks/examples --agent-import-path braindead.agent:BrainDead -n 2
track2 batch run --batch-id bd01 --agent-import-path braindead.agent:BrainDead -n 2
track2 submit pack bd01 --harness-version 1.4.3
```

Dùng mã mới cho mỗi batch mới. Nếu đã bắt đầu batch, tiếp tục theo hướng dẫn `track2 batch resume`. Không sửa kết quả, cấu hình hay checksum. Có thể xem tổng hợp số lượt, thời gian và token bằng `tools/metrics.py` từ thư mục dự án.

## 5. Phạm vi kiểm chứng

Đã đối chiếu checksum bộ đề và kiểm thử mã. Bài tích hợp tự tạo kết hợp ảnh, CSV và JSON đã được kiểm tra độc lập với bộ chấm. Kết quả này không phải điểm thi. Điểm mẫu phải lấy từ verifier, điểm public từ cổng thi. Khi đánh giá độ ổn định cần chạy lại cùng một ví dụ trên nhiều môi trường sạch. Các rủi ro còn lại gồm chữ viết tay, nhầm đối tượng có tên gần giống nhau, hạn mức gọi API, độ trễ khi đọc nhiều trang và thao tác không thể hoàn tác.


## 6. Kết quả thử nghiệm trước khi đổi giới hạn bước

| Bài mẫu | Điểm | Ghi chú |
|---|---:|---|
| Tra cứu doanh số | 0,375 | Đúng 3/4 câu hỏi. Số doanh thu thuần chưa khớp. |
| Tra nhiều mã | 1,000 | Bộ chấm xác nhận bảng tính. |
| Chuyển dữ liệu cũ | 0,000 | Agent dừng khi hết ngân sách thời gian. |
| Tổng tiền hóa đơn | 1,000 | Đạt điểm tối đa. |
| Xếp lịch phỏng vấn | 0,000 | Sai một số khung giờ, có thư trả lời trùng trong ứng dụng mô phỏng. |
| Hủy và đổi đơn | 1,000 | Đạt điểm tối đa. |

Trung bình sáu bài là 0,5625/1. Bốn bài lấy từ lượt thử 1.0.0, hai bài gặp giới hạn API được chạy lại riêng với bản 1.0.1. Cả hai phiên bản dùng tối đa 60 bước. Sau đó đội chuyển sang 24 bước cho bản 1.1.0 để giảm thời gian chạy. Điểm mẫu trên chưa đo chất lượng của phiên bản 24 bước. Các bài public được đóng gói riêng theo một batch duy nhất và chỉ được chấm trên hệ thống của ban tổ chức.


## 7. Bản sửa thử riêng 1.2.1

Bản 1.2.1 được kiểm tra trong thư mục riêng. Batch public `bd14` chạy nguyên bản 1.1.0. Không thay thế tệp bài làm hay ghép lượt. Bản thử dùng đúng trường `type` của dịch vụ màn hình, chuyển tổ hợp phím thành `keys`, cuộn thành `dy` và tọa độ đích thành `to_x`, `to_y`. Khi phản hồi thao tác bị cắt, bộ điều phối kiểm tra lại màn hình để tránh lặp thao tác đã ghi.

Agent kiểm tra trên đĩa trong khi làm bài, phân biệt thiếu tệp, sai cấu trúc và chưa xác minh. Nếu vẫn thiếu, hệ thống dành lượt cho Python hoặc công cụ ghi JSON theo đường dẫn đề yêu cầu. Công cụ ghi nguyên tử kiểm tra tệp trước và sau khi thay thế. Không tự điền câu trả lời mặc định. Tám bài chỉ chấm trạng thái ứng dụng được miễn kiểm tra tệp.

**Kiểm thử.** Đạt 57/57 kiểm thử ngoại tuyến, bao gồm đối chiếu đường dẫn yêu cầu của 106 bài trong kit. Trên desktop ảo trống, 9 lần gọi công cụ nhận lại ảnh. Ca phản hồi mô phỏng 24 bước tạo được tệp JSON thật ở lượt cuối và nhật ký ATIF hợp lệ. Ca tích hợp CSV và ảnh tự tạo với API VNPT trên bản 1.2.0 trả đúng 3.990, ghi nhận 10.091 token. Các kết quả này chỉ kiểm tra cơ chế kỹ thuật. Chưa có điểm public cho bản 1.2.1 và chưa đo được mức cải thiện so với bản 1.1.0.


### Nhật ký trên Windows

Bản 1.2.1 tránh đọc nhật ký của một lượt khi lượt đó chưa có thời điểm hoàn tất. Khi Windows tạm chặn thay thế tệp, agent thử lại riêng thao tác đổi tên theo các khoảng chờ tăng dần, tối đa 7 lần. Tệp nhật ký cũ vẫn còn nguyên cho đến khi thay thế thành công. Thao tác trong ứng dụng và yêu cầu mô hình không được phát lại trong bước thử ghi này.

Bộ kiểm thử bao gồm giữ mở tệp trên Windows, mô phỏng ba lần từ chối liên tiếp rồi cho phép đổi tên, giữ nguyên lỗi khác và bỏ qua nhật ký đang ghi. Các ca này đo cơ chế khôi phục lỗi tạm thời. Nếu ổ đĩa hết chỗ hoặc quyền truy cập bị chặn lâu dài thì vẫn cần xử lý môi trường.

## 8. Bản thử 1.3.0

Agent đọc trước trang nội bộ khi đề cấp phiên, giữ nội dung web trong phần dữ liệu và giới hạn công cụ hỗ trợ vào cùng nguồn. Sau khi xem ảnh màn hình, agent có thể nhập các trường liên tiếp bằng Tab, sau đó phải lưu riêng. Nếu chỉ còn thiếu tệp JSON ở hai bước cuối sau khi đã thao tác, agent ưu tiên ghi báo cáo dựa trên dữ liệu đã kiểm tra và có thể bỏ qua khi thiếu bằng chứng. Công cụ kiểm tra độc lập đọc đầu ra và trường biểu mẫu đã lưu. Chỉ chạy thử những dạng thiếu đầu ra, chưa xác định điểm public.

## 9. Bản kiểm chứng 1.3.1

Bản này dùng Chromium có sẵn trong môi trường bài thi để đọc trang động được cấp phiên, giữ thao tác desktop theo giao diện riêng. Agent dùng lưới 100 pixel, cảnh báo khi ảnh không đổi, phát hiện lệnh lặp và kiểm tra cấu trúc JSON theo mẫu. Báo cáo sau khi chạy đối chiếu riêng số tệp, dữ liệu đã lưu và bằng chứng thao tác. Tệp đúng cấu trúc chưa chứng minh nội dung hoặc quyết định nghiệp vụ đúng.

Với bảng lập từ ảnh, agent có thể giữ tối đa chín ảnh gần nhất và dùng công cụ ghi bảng theo tiêu đề, số dòng, tên sheet nêu trong đề. Công cụ dùng CSV hoặc openpyxl, ghi tệp tạm và mở lại trước khi chuyển sang đường dẫn đích.
