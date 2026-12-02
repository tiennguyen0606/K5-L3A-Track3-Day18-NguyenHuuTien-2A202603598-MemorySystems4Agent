# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên: Nguyễn Hữu Tiến.
- MSSV: 2A202603598.
- Repo: https://github.com/tiennguyen0606/K5-L3A-Track3-Day18-NguyenHuuTien-2A202603598-MemorySystems4Agent
- Commit gốc khi thực hiện: `fab9df1fdb1654067011e421e7fe56078792d5dc`. Commit bài làm là commit mới nhất trong lịch sử Git sau khi hoàn thành lab; dùng `git log -1 --oneline` để đối chiếu khi nộp.
- Môi trường đã chạy: Windows, Python 3.14. Các lệnh: `python lab/tools/check_frozen.py`, `python lab/tools/test_lab.py lab/tests/autograder -q`, `python lab/tools/test_lab.py lab/tests/student -q`, `python lab/src/benchmark.py`. Khi chạy trong sandbox, đặt `TEMP` và `TMP` vào `.test-tmp` trong repo.

## Thiết kế CP1–CP3

Baseline giữ message theo thread trong RAM và không tạo file hồ sơ. Advanced dùng ba lớp: lịch sử recent theo thread, summary của phần cũ, và `User.md` theo user. Đường dẫn hồ sơ gồm slug và SHA-256 rút gọn của user ID, tránh thoát thư mục và tránh trùng giữa hai ID. Fact ổn định được trích từ câu khẳng định; câu hỏi, câu đùa và địa điểm đi họp bị bỏ qua. Fact mới cùng field ghi đè fact cũ. Bộ đếm token dùng `ceil(len(text.strip())/4)`, trả 0 cho chuỗi trắng. Summary giữ fact đã trích và một số câu ngắn, recent giữ nguyên thứ tự; counter tăng khi thực sự chuyển message cũ vào summary.

## Hai bảng benchmark CP4

### Standard

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2355 | 10872 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2313 | 16141 | 1.000 | 5.000 | 251 | 0 |

### Long-context stress

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2533 | 21216 | 0.000 | 0.000 | 0 | 0 |
| Advanced | 2546 | 9728 | 1.000 | 5.000 | 191 | 22 |

Nguồn: `lab/results/benchmark.txt`. Mỗi câu recall chạy trong một thread mới ngay sau conversation; cả các lượt recall đều tính token. Mỗi agent và suite dùng thư mục state tạm mới. Chạy lần thứ hai cho cùng bảng offline.

Recall: chuẩn hóa NFC rồi `casefold`; đủ chuỗi kỳ vọng = 1, một phần = 0.5, không có = 0. Quality heuristic: 0 nếu câu rỗng hoặc báo chưa có thông tin; nếu có câu trả lời thì `min(5, 1 + 4 × recall_points)`. Quality chỉ đo độ khớp chuỗi kỳ vọng và khả năng trả lời, không phải đánh giá ngữ nghĩa độc lập. Agent tokens only cộng ước lượng user + assistant một lần mỗi lượt. Prompt tokens processed cộng context dùng ở từng lượt, nên lịch sử có thể được tính lặp lại. Compactions là tổng qua các thread; memory growth là kích thước file cuối trừ đầu.

## Phân tích và test CP5

Advanced nhớ qua instance mới vì đọc lại `User.md`; Baseline quên khi đổi thread. Ở Standard, Advanced dùng 16141 prompt tokens so với 10872 của Baseline do hồ sơ được đưa vào mỗi lượt, dù chưa compact lần nào. Ở Stress, 22 lần compact giảm prompt từ 21216 xuống 9728; memory profile tăng 191 bytes. File hồ sơ và summary vẫn có thể phình hoặc giữ fact sai khi cách diễn đạt nằm ngoài heuristic. Recall 1.000 trên dataset cố định không chứng minh hiểu đúng mọi câu hỏi mới.

Bốn test cốt lõi kiểm CRUD hồ sơ, trigger compact và giữ fact cũ, recall qua instance mới so với Baseline, và prompt load trong thread dài. Test bổ sung ngoài dataset kiểm correction qua instance mới, bỏ nhiễu và ba cơ chế bonus. Log: `lab/results/pytest-core.txt` và `lab/results/pytest-student.txt`. Khi kiểm tra từng câu recall, phát hiện câu “Huế chứ không còn Đà Nẵng” bị chọn địa danh cũ và lời nhắc không nói nghề cũ ghi đè nghề hiện tại; sửa rule extraction rồi chạy lại benchmark, recall Advanced tăng từ 0.750/0.833 lên 1.000/1.000.

## Bonus và tự đánh giá

Đã triển khai và kiểm chứng B1–B3, tự đánh giá bonus 10/10 dựa trên bằng chứng dưới đây; điểm chính thức do TA quyết định.

- **B1 · confidence threshold (+3):** `extract_profile_updates_with_confidence` gán 0.6 cho câu gián tiếp “mình vẫn uống...” và 0.95 cho câu nêu rõ “đồ uống yêu thích là...”. Với ngưỡng 0.5, fact yếu được lưu; ngưỡng mặc định 0.7 loại fact yếu nhưng vẫn giữ fact rõ ràng. Có test và đối chứng trong `lab/results/bonus-offline.txt`. Đây là heuristic thủ công, không phải xác suất đã hiệu chuẩn; có thể bỏ sót cách nói mới.
- **B2 · memory decay (+3):** Advanced cho phép bật `enable_decay(half_life_days, min_score, clock)`. Metadata riêng ghi thời điểm và số lần thấy fact. Điểm truy xuất là `min(1, 0.5 + 0.1 × (mentions - 1)) × 0.5^(age_days/half_life_days)`; dưới ngưỡng thì fact không được dùng khi recall. Với half-life 10 ngày và ngưỡng 0.3: ngày 0 một lần nhắc vẫn nhớ; ngày 10 quên; nhắc lại lên ba lần thì ngày 20 vẫn nhớ. Test dùng đồng hồ cố định, không chờ thời gian thật. Cơ chế này **opt-in**, vì quên nhầm fact còn đúng là rủi ro thực tế; file hồ sơ gốc vẫn giữ để có thể phục hồi.
- **B3 · live mode (+4):** hai agent gọi model từ `LabConfig.model` qua `build_chat_model`. Baseline gửi lịch sử thread; Advanced gửi profile đang hoạt động, summary và recent messages. Demo với dữ liệu giả chạy qua OpenRouter model `openrouter/free`: Baseline recall 0.0, prompt 99 tokens; Advanced recall 1.0, prompt 168 tokens. Xem `lab/results/live-demo.txt`; không ghi key hoặc nội dung response. Live tốn prompt hơn trong demo ngắn vì profile/system; số token từ provider nếu có, nếu thiếu dùng estimator. Free router có thể chọn model khác giữa các lần nên kết quả live không bảo đảm lặp lại; không thay bảng benchmark offline chuẩn.

Để tái hiện live: tạo `.env` ở root với `LAB_FORCE_OFFLINE=0`, `LLM_PROVIDER=openrouter`, `LLM_MODEL=openrouter/free`, `OPENROUTER_API_KEY=<key cá nhân>`; cài `python -m pip install -r lab/config/requirements-live.txt` nếu môi trường chưa có SDK; chạy `python lab/src/benchmark.py --live-demo`. File `.env` bị Git ignore. Trước đó thử model trả phí `openai/gpt-4o-mini` nhận HTTP 402 do tài khoản chưa có credits; chuyển sang free router, không phát sinh chi phí model trong lần demo theo [tài liệu OpenRouter](https://openrouter.ai/collections/free-models/). Chỉ dùng dữ liệu giả; API live có rủi ro gửi prompt lên dịch vụ ngoài. Code core vẫn chạy offline khi `force_offline=True`.

Phần bắt buộc đã triển khai CP1–CP5 và chạy xanh 27 test cố định cùng 9 test cá nhân. Tự đánh giá: C1–C9 có bằng chứng chạy trong code/test/log; C10 có hai bảng và phân tích trong báo cáo này. Điểm chính thức do TA đánh giá thêm qua code và khả năng giải thích.

## AI, tài liệu tham khảo và khó khăn

Dùng Codex hỗ trợ đọc đề, viết code, chạy test và phân tích kết quả. Tham khảo tài liệu trong `docs/` của repo và test cố định; cho live mode có đối chiếu [OpenRouter Developer Platform](https://openrouter.ai/developers) và [Free Models](https://openrouter.ai/collections/free-models/). Người nộp cần đọc, tự kiểm chứng và giải thích được toàn bộ code trước khi nộp. Khó khăn chính là phân biệt correction với nhắc lại fact cũ, và tách fact ổn định khỏi câu hỏi/nhiễu bằng heuristic offline.
