# BrainDead · VNPT AI Hackathon 2026, Track 2

Mã nguồn của đội nằm trong `kit/braindead/`. Kho riêng tư này chỉ chứa mã nguồn, kiểm thử và hướng dẫn. Dữ liệu, bộ công cụ của ban tổ chức và khóa API được lưu riêng.

## Cài đặt từ mã nguồn

Giải nén bộ kit public chính thức vào thư mục tạm, rồi chép nội dung bên trong thư mục `kit/` của BTC vào `kit/` tại đây. Giữ nguyên `kit/braindead/`. Xác nhận có `kit/CHECKSUMS.json`, `kit/tasks/` và `kit/track2/`. Cài các phụ thuộc theo README của kit, dùng Python 3.11 trở lên và Docker. Để chạy kiểm thử cục bộ, cài thêm Pillow và openpyxl. Chạy các lệnh bên dưới tại gốc repo. Luôn giữ tệp khóa bên ngoài repo.

## Bản thử 1.8.4

Mẫu kiểm thử `sample15.txt` gồm đúng 15 bài D1–D6, trong đó có 4 bài duyệt phiếu. Mã bài chỉ dùng trong danh sách chạy thử. Agent nhận diện giao diện, đọc bảng, kiểm tra quy chế và đối chiếu quyết định trước khi ghi. Khi gặp lỗi ở khâu chuẩn bị, agent có thể chuyển sang chế độ thao tác chung. Sau khi gửi một quyết định, thiếu xác nhận sẽ chặn gửi lại.

Để kiểm tra bộ lọc mà không gọi mô hình, dùng `python -B tools/probe_cases.py --only sample15.txt --id probe_check15 --dry-run`. Khi cần chạy thật, bỏ `--dry-run` và thêm `--parallel 2 --keys <đường_dẫn_tệp_khóa>`. Mỗi lần chạy thật cần một mã mới bắt đầu bằng `probe_`. Không dùng lệnh public nếu chỉ định chạy mẫu.

Bản này chưa được chấm chính thức. Xem báo cáo riêng để phân biệt lần chạy 15 bài với các lần kiểm tra lại GUI.

## Nền tảng 1.8.0

Đây là bản thử nghiệm với giới hạn 24 bước. Agent theo dõi từng phần việc, giữ ảnh và dữ liệu nguồn cho bước kiểm duyệt, đọc lại kết quả thao tác rồi so với báo cáo trước khi kết thúc. Khi thao tác có thể đã được gửi nhưng chưa rõ kết quả, agent yêu cầu đọc lại ứng dụng và chặn gửi trùng. Chỉ được dựng lại bộ hồ sơ do agent vừa tạo khi chưa gửi, chưa bị sửa và còn đủ bằng chứng.

Để kiểm tra cục bộ, dùng Python có các phụ thuộc của bộ kit cùng Pillow và openpyxl. Đặt `PYTHONPATH` tới thư mục `kit`, chạy `python -B -m unittest discover -s tests` từ thư mục gốc. Kiểm tra một lượt thử đã hoàn tất bằng `python -B tools/workflow_check.py --job kit/jobs/TEN_LUOT_THU --out reports/kiem-tra-moi.csv`. Đặt tên tệp đầu ra mới ở ngoài thư mục lượt thử.

Bảng kiểm nêu số phần việc đã ghi nhận, số đã xác nhận, trạng thái dừng và dấu hiệu cần rà soát. Các số này phụ thuộc vào khả năng nhận đủ phạm vi ban đầu. Một hàng trống cảnh báo vẫn cần kiểm tra nội dung với nguồn. Không dùng báo cáo này để suy ra điểm chính thức hoặc ghép kết quả giữa các lượt.

### Chỉ số và điều kiện nộp nội bộ

Công cụ `tools/text_budget.py` mô phỏng lượng chữ trên lịch sử ATIF cũ. Ví dụ chạy `python -B tools/text_budget.py kit/jobs/TEN_LUOT_THU --out reports/van-ban.json`. Công cụ giữ cùng cửa sổ hội thoại ở hai phương án. Kết quả không bao gồm ảnh hay token thực của lời gọi mới.

Công cụ `tools/pre_submit.py` kiểm tra một lượt public đã hoàn tất. Chạy `python -B tools/pre_submit.py kit/jobs/TEN_BATCH --archive kit/batch_TEN_BATCH.zip --reviews reports/xac-minh.json`. Không truyền `--reviews` nếu mới sàng lọc. Tệp xác minh độc lập nằm ngoài lượt chạy, ghi mã SHA-256 của đúng gói và ánh xạ từng mã bài tới tham chiếu bằng chứng.

```json
{"sha256":"<mã SHA-256 của gói>","verified":{"<mã bài>":"<tham chiếu đối soát độc lập>"}}
```

Cần tối thiểu 86 mã đồng thời qua kiểm tra và có tham chiếu xác minh do đội cung cấp. Trình kiểm tra so gói với tệp gốc và kiểm tra sự hiện diện của tham chiếu. Đội chịu trách nhiệm đọc và xác thực nội dung tham chiếu. Mã thoát 1 nghĩa là chưa đạt hoặc dữ liệu không đầy đủ. Công cụ không gửi bài. Mục tiêu 10 triệu token và tối đa 10 bài hết bước cần đo riêng trên một lượt đủ 100 bài.

### Kiểm thử hẹp

`tools/probe_cases.py` chỉ lấy các mã trong tệp `--only`, mặc định chạy hai bài song song và có thể chọn `--parallel 1`, `--parallel 2` hoặc `--parallel 3`. Luôn dùng mã lượt mới. Dùng `--dry-run` để xem số bài mà không gọi mô hình. Không gộp tệp của các lượt thử vào bài nộp.

## Bản 1.7.7

Bảng tính ngày lịch dùng Python để kiểm tra phép cộng ngày trong ghi chú. Chứng từ gốc vẫn quyết định mốc và quy tắc. Bộ đối chiếu đưa căn cứ trước kết luận. Sau ba lần chưa xác nhận được một thao tác gửi kèm hồ sơ đã tập hợp, agent dừng mà không ép thực hiện.

Mỗi nhóm ảnh được đề nghị tối đa ba lần. Sau hai lần đọc thực tế gặp lỗi hoặc trả nguồn rỗng, bộ lập kế hoạch cho phép đổi công cụ để khôi phục. Áp dụng cả khi phản hồi mô hình bị mất trước lúc gọi công cụ.

## Bản 1.7.6

Khi chỉ có một thư mục nguồn nêu rõ trong đề, bước ghi danh mục từ thư có thể trả luôn bảng ảnh đầu tiên. Sau lỗi chờ mô hình, bộ lập kế hoạch dựa vào nhóm đã đọc thành công để tiếp tục. Công cụ ghi JSON từ chối mã không có trong danh mục hoặc lặp giữa các nhóm.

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

## Bản 1.6.0

Agent lập kế hoạch theo đề bằng work_plan và có thể chuyển về bộ công cụ chung khi quy chế, màn hình hoặc dữ liệu khác dự kiến. Công cụ apply_rules đối chiếu câu trích, ngưỡng và tỷ lệ, ghép dữ liệu theo mã, tính số tiền hoặc xếp hạng. Công cụ verify_work mở lại tệp để so sánh những trường đã chỉ định với kết quả tính. Thao tác trên ứng dụng cần được kiểm tra riêng.

Chạy kiểm thử ngoại tuyến từ thư mục dự án. Đặt PYTHONPATH tới thư mục kit trước khi chạy. Dùng môi trường Python của bộ kit và Pillow cho kiểm thử ảnh. Lệnh thứ hai cần thư mục chứa mã phiên bản đối chứng và một tên báo cáo mới.

~~~powershell
python -B -m unittest discover -s tests -q
python -B tools/route_audit.py --baseline ../probe-1.5.2 --out reports/routes.json
~~~

Trong lượt thử chọn lọc, thêm --general-only vào tools/probe_cases.py để vô hiệu hóa các quy trình chuyên biệt. Khi đánh giá theo từng dạng, giữ nguyên toàn bộ mã của dạng cần khảo sát trong cùng một danh sách và chạy đối chứng với danh sách giống nhau. Không dùng kết quả khác phiên bản để suy ra tác động riêng của một thay đổi. Các kiểm tra nhận diện trên văn bản hoặc dùng mô hình giả lập không đo điểm private.

## Kiểm thử theo nhóm

Ưu tiên chạy kiểm thử ngoại tuyến. Khi thử với Harbor, hãy tạo một thư mục riêng cho bản mã nguồn và đặt biến môi trường PYTHONPATH tới thư mục kit. Mỗi dòng trong danh sách chọn phải là một mã bài công khai đầy đủ. Lệnh dưới đây chỉ kiểm tra bộ lọc, không gọi mô hình.

```powershell
python tools/probe_cases.py --only danh-sach.txt --id probe_local --dry-run
```

Trong các bài cần ghi vào ứng dụng, hãy so sánh báo cáo với dữ liệu thay đổi sau lượt chạy. Công cụ tools/inspect_changes.py chỉ đọc kết quả đã kết thúc. Một tệp đúng cấu trúc có thể thiếu thao tác. Không đưa báo cáo đối chiếu vào thư mục job, không ghép các lượt thử và không dùng gói mã nguồn để nộp.

## Lệnh cho toàn bộ quy trình khi đội quyết định chạy chính thức

Trong PowerShell, tại thư mục dự án trên ổ D, dùng môi trường Python ở thư mục `env` cùng cấp với `project`.

```powershell
.\run.ps1 tests
.\run.ps1 check
.\run.ps1 all -Batch bd01 -Parallel 1
```

Lệnh `all` kiểm tra Docker, chạy lời giải mẫu Excel, kiểm tra gateway, chạy sáu bài mẫu với agent rồi chạy 100 bài public và đóng gói nếu các bước kiểm tra đạt. Mỗi mã batch chỉ dùng một lần. Script đọc `llmVirtualKey` trong tệp `api-keys.json` ở Downloads. Có thể chỉ định vị trí khác bằng `-Keys`. Chỉ khi cần mới tạo `kit/.env.team` và xóa đúng tệp tạm đó khi lệnh kết thúc bình thường hoặc báo lỗi. Không mở hai lệnh dùng cùng tệp cấu hình đồng thời. Nếu máy bị tắt đột ngột, kiểm tra tệp này trước khi chia sẻ thư mục. Không chia sẻ thư mục jobs, bản ghi phiên hoặc tệp khóa.

Cần Docker Engine ở chế độ Linux có Compose, Buildx và hỗ trợ lọc mạng của Harbor. Đặt mục tiêu ít nhất 30 GB trống cho vùng lưu Docker theo README của BTC. Với ổ C gần đầy, hãy theo dõi dung lượng ngay cả khi dự án nằm ở D. Docker Desktop thường có ổ dữ liệu riêng.

## Bản thử nghiệm độc lập 1.2.1

Bản này sửa định dạng thao tác desktop từ xa và kiểm tra tệp trong khi chạy, vẫn giữ tối đa 24 bước. Batch `bd14` sử dụng phiên bản 1.1.0. Giữ nguyên thư mục của batch đó. Chỉ thử bản này trong một thư mục riêng với một mã mới nếu đội quyết định chạy lại.

Để kiểm thử mà không dùng đề thi hoặc gọi API, cài môi trường Python theo hướng dẫn dưới đây, chạy `python -B -m unittest discover -s tests -q` với `PYTHONPATH` trỏ đến thư mục `kit`, sau đó chạy `python tools/test_recovery.py` khi có Docker và các image trong bộ kit. Ca thử desktop dùng giao diện trống, dữ liệu giả và mạng bị tắt. Ca thử bước cuối dùng phản hồi mô phỏng để kiểm tra khả năng lưu tệp thật trong Docker.

## Các giai đoạn riêng lẻ

| Lệnh PowerShell | Kết quả |
|---|---|
| `.\run.ps1 tests` | Kiểm thử không gọi API. |
| `.\run.ps1 smoke` | Chạy dữ liệu tự tạo trong Docker tạm không mạng, dùng API từ host, có tiêu tốn hạn mức. |
| `.\run.ps1 oracle -Batch demo1` | Kiểm tra bộ chấm trên một ví dụ Excel, không gọi mô hình. |
| `.\run.ps1 examples -Batch demo2` | Chạy sáu ví dụ mới và đọc điểm từ verifier. |
| `.\run.ps1 public -Batch bd02 -Parallel 1` | Chạy đủ 100 bài và kiểm tra gói, không chạy lại sáu ví dụ. |
| `.\run.ps1 status -Batch bd02` | Đọc tiến độ, không thay đổi job. Với ví dụ dùng tên `demo2_examples`. |
| `.\run.ps1 resume -Batch bd02` | Tiếp tục đúng batch đã gián đoạn theo quy định BTC. |
| `.\run.ps1 pack -Batch bd02` | Kiểm tra tính đầy đủ rồi gọi CLI đóng gói. Không gửi lên cổng. |

Kết quả nằm trong `kit/jobs/<mã>`. Tệp ZIP do BTC tạo là `kit/batch_<mã>.zip`. Không chỉnh sửa thư mục job hay ghép dữ liệu nhiều lần chạy. Chỉ bài mẫu có điểm tại máy. Các thông báo về cấu trúc tệp và số bài có log không đo độ chính xác nghiệp vụ. Xem thêm `kit/README.md` và tài liệu API của BTC.

## Cài trên Linux hoặc WSL đủ quyền Docker

Dùng Python 3.12 hoặc mới hơn và bộ kit đã giải nén. Tạo môi trường riêng, không cần GPU. Tên lệnh chính thức là `track2`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install ./kit
PYTHONPATH=kit python -B -m unittest discover -s tests -q
python tools/runner.py check --keys ~/Downloads/api-keys.json
python tools/runner.py all --keys ~/Downloads/api-keys.json --id bd03 -n 1
```

Có thể dùng `kit/.env.team` do đội tự chuẩn bị theo hướng dẫn BTC thay cho tham số `--keys` trên Linux. Khi chuyển sang máy dùng chung, bảo vệ tệp bằng quyền riêng của tài khoản. Không đưa khóa vào tham số dòng lệnh, git, ZIP hoặc Docker image.

## Chi tiết kỹ thuật

- `agent.py` triển khai Harbor BaseAgent và nhận kết nối từ runner. Mặc định dùng V Swift, chuyển V Pro sau lỗi công cụ hoặc hành động lặp, V Flash khi gần hết thời gian. Định tuyến này là lựa chọn ban đầu, chưa phải so sánh thực nghiệm ba mô hình.
- `engine.py` quản lý vòng lặp, giới hạn 575 giây và tối đa 24 bước, giữ thành cặp lời gọi và kết quả công cụ, giới hạn ảnh trong ngữ cảnh, ghi ATIF sau từng bước. Mã phản hồi nằm trong `steps[].extra.response_id`. Khi hết ngân sách, agent giữ nguyên kết quả hiện có.
- `actions.py` chạy shell và Python qua Harbor trong môi trường bài. Khi cần Excel và HTTP, agent thử cài thư viện qua pip trong container theo quyền của kit. `special.py` dùng Poppler để đọc PDF khi thiếu PyMuPDF, chụp màn hình qua X11 hoặc dịch vụ desktop của đề. `prompt.py` chọn hướng dẫn theo nội dung và giao diện người dùng được phép.
- `tools/metrics.py` đọc job, xuất CSV mới bên ngoài job, không in nội dung bài hay khóa.
- Vòng chạy thử độc lập dùng container có mạng bị tắt, bộ dữ liệu giả và API VNPT trên host. Chỉ dùng để kiểm tra phần mềm. Không dùng kết quả này trong bài thi.

## Giới hạn

Mỗi task có phạm vi dữ liệu và thao tác riêng. Mô hình có thể đọc sai ảnh, gõ sai trường hoặc thao tác nhầm ứng dụng. Bộ kiểm tra đầu ra tự động chủ yếu kiểm tra định dạng. Không dùng harness với tài liệu thật hoặc môi trường ngoài container của cuộc thi. Quyền Docker, cấu hình lọc mạng, hạn mức API và thời gian phản hồi đều có thể ảnh hưởng kết quả. Kiểm tra quy định và mẫu báo cáo mới nhất của BTC trước khi nộp.

## Chạy thử có chọn lọc với 1.3.0

Truyền tệp UTF-8 chứa đúng một mã public mỗi dòng, mỗi dạng một mã. Dùng thư mục kit mới, không có tệp .env.team, đặt PYTHONPATH tới kit. Công cụ xác nhận danh sách bằng Harbor, chỉ dùng track2 run, không nộp hoặc ghép kết quả. Thêm --dry-run để chỉ kiểm tra danh sách.

```powershell
python tools/probe_cases.py --only probe-cases.txt --id probe_bd15 --keys "$HOME/Downloads/api-keys.json"
```

Mỗi bài có tối đa 24 bước. Bản này kiểm tra đường dẫn còn thiếu, hỗ trợ điền nhiều ô bằng Tab sau khi xem ảnh và đọc trang web nội bộ từ phiên đề cung cấp. Xem reports/<mã thử>/coverage.csv để kiểm tra từng bài. Đường dẫn, số trường được lưu và kiểm tra cấu trúc không cho biết điểm chấm.

## Bản kiểm chứng 1.3.1

Với trang tải bằng JavaScript, tiện ích dùng Playwright trong môi trường bài thi. Bước xem trước chặn ghi và tài nguyên ngoài nguồn. Nếu trang là HTML tĩnh, vẫn có thể dùng tiện ích đọc liên kết và biểu mẫu. Đề thao tác desktop tiếp tục dùng ảnh và chuột phím. Mỗi ảnh có thể kèm lưới cách nhau 100 pixel. Khi ảnh giống hệt lần trước, agent được cảnh báo để tránh nhấp trùng. JSON được kiểm tra tên trường và kiểu danh sách hoặc đối tượng theo mẫu của đề. Tối đa 24 lượt.

Dùng tools/compare_probes.py với --base, --job, --only và --out để tạo báo cáo so sánh theo cùng danh sách mã. Thư mục báo cáo phải nằm ngoài job. Chỉ áp dụng với lượt thử đã kết thúc. Công cụ không tạo bài nộp. Dữ liệu trống hoặc bằng 0 cần đối chiếu với nội dung và thay đổi trong ứng dụng.

Khi đề yêu cầu bảng từ ảnh, agent có thể giữ chín ảnh gần nhất trong ngữ cảnh ban đầu. Nếu gateway báo vượt giới hạn, agent rút gọn lịch sử. Công cụ write_table nhận dữ liệu do mô hình trích xuất, kiểm tra tiêu đề, số dòng nếu đề xác định và tên sheet. Tệp chỉ được thay thế sau khi đã mở lại thành công bản ghi tạm. Giá trị ảnh do mô hình đọc vẫn cần kiểm tra.
