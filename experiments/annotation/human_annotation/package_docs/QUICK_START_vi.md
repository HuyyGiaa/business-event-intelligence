# Hướng dẫn nhanh — Công cụ gán nhãn SE363 (guideline v0.5-draft.2)

Ảnh minh họa dùng **bài giả định** (Alpha, Beta, Delta…), không phải bài trong tập đánh giá.

## 1. Khởi động

1. Giải nén gói vào một thư mục **của riêng bạn** (ví dụ `D:\SE363_annotation\` hoặc `~/SE363_annotation/`). Không đặt
   trong thư mục đồng bộ chung với người gán còn lại.
2. Chạy:
   - Windows: nhấp đúp `start_windows.bat`.
   - Linux/macOS: mở terminal trong thư mục gói và chạy `./start_linux.sh`.
3. Trình duyệt tự mở địa chỉ `http://127.0.0.1:8765` (hoặc cổng kế tiếp nếu 8765 đang bận; địa chỉ thật được in trong cửa
   sổ dòng lệnh). Công cụ chỉ nghe trên máy của bạn, không mở ra mạng.
4. Nhập mã annotator (`annotator_a` hoặc `annotator_b`). Mã này được khóa cho bản cài đặt để tránh ghi nhầm vào kết quả của
   người khác.
5. Giữ cửa sổ dòng lệnh mở trong lúc làm. Đóng nó (hoặc Ctrl+C) khi kết thúc; mọi thay đổi đã được lưu tự động.

## 2. Màn hình làm việc

- **Bên trái:** chọn dataset (Bài mẫu giả định / Pilot / Main), thanh tiến độ, lọc theo trạng thái, tìm theo article ID,
  danh sách bài. Công cụ mở lại bài bạn làm gần nhất.
- **Giữa:** tiêu đề và nội dung bài. Cuộn đến dòng `— Hết bài —` để công cụ ghi nhận đã đọc hết.
- **Bên phải:** các tab **NER**, **Sự kiện** (có Argument bên trong), **Kiểm tra & hoàn thành**, **Guideline**.
- **Thanh trên:** bài trước/tiếp (Alt+← / Alt+→), Hoàn tác/Làm lại (Ctrl+Z / Ctrl+Y), trạng thái lưu, Sao lưu, Xuất kết quả.

## 3. Gán thực thể (NER)

![Gán thực thể bằng thanh công cụ nổi](screenshots/01_ner_label_toolbar.jpg)

1. Bôi đen đúng tên/số tiền trong bài.
2. Chọn nhãn trên thanh công cụ nổi, hoặc nhấn `1` COMPANY, `2` PERSON, `3` LOCATION, `4` MONEY.
3. Gán **mọi lần xuất hiện**. Công cụ chặn span chồng lấn hoặc trùng và tự bỏ khoảng trắng ở hai đầu.
4. Bấm vào một thực thể trong bài để đổi nhãn hoặc xóa.

## 4. Gán sự kiện

1. Tab **Sự kiện** → **＋ Thêm sự kiện** → chọn loại.
2. Tick participant (chỉ từ các COMPANY bạn đã gán; để trống nếu không có doanh nghiệp trực tiếp tham gia).
3. Thêm **Event Evidence**: chọn sự kiện (nút tròn), bôi đen câu trong bài, nhấn `E` hoặc bấm **Evidence**. Có thể thêm nhiều
   đoạn.
4. Bài không có sự kiện: tick **"Tôi đã đọc hết bài và xác nhận bài không có sự kiện"**.

## 5. Gán Argument (earnings và business_deal)

Khi sự kiện có loại `earnings` hoặc `business_deal`, khung **Argument** xuất hiện ngay trong thẻ sự kiện.

![Argument của sự kiện earnings](screenshots/02_argument_earnings.jpg)

- Đọc **toàn bài**; giá trị có thể ở tiêu đề hoặc câu khác ngoài Event Evidence, nhưng phải thuộc **đúng sự kiện này**.
- Với mỗi trường: bôi đen giá trị trong bài → **⤓ vùng chọn**. Giá trị luôn là chữ nguyên văn của đoạn đã chọn (không gõ tay).
- Bài không có thông tin cho trường đó: **∅ không có**. **↺** đưa trường về "chưa xem xét".
- Màu viền: cam = chưa xem xét, xanh = có giá trị, xám = đã xem, không có thông tin.
- `earnings`: nhiều cặp **chỉ tiêu – giá trị – kỳ** (**＋ Thêm cặp…**).
- `business_deal`: nhiều **bên** (bôi đen tên rồi **＋ Thêm bên**) và **vai trò** (`actor`, `counterparty`, `affected`,
  `other`, hoặc `null` khi không đủ căn cứ); đối tượng, giá trị, thời gian; ngày ISO kèm cơ sở (ghi rõ trong bài / tính từ ngày
  đăng).

![Argument của sự kiện business_deal](screenshots/03_argument_business_deal.jpg)

## 6. Kiểm tra và hoàn thành

![Tab kiểm tra và hoàn thành](screenshots/04_check_complete_progress.jpg)

- Tab **Kiểm tra & hoàn thành** hiện lỗi, cảnh báo và lý do chưa thể hoàn thành.
- Chỉ đánh dấu **Hoàn thành** được khi: không còn lỗi; đã xác nhận các cảnh báo; đã cuộn hết bài; đã xác nhận bài không có
  thực thể/sự kiện (nếu đúng như vậy); **mọi trường Argument đã được xem xét**.
- Dùng cờ rà soát, **⚑ Cần review** và ô ghi chú cho điểm chưa chắc chắn hoặc câu hỏi về guideline.
- Bài đã hoàn thành có thể **Mở lại để sửa**.

## 7. Lưu, sao lưu và xuất kết quả

- Công cụ **tự lưu** sau mỗi thay đổi (ghi nguyên tử, không hỏng tệp khi mất điện giữa chừng). Trạng thái hiện ở thanh trên.
- Bản sao lưu ZIP được tạo tự động định kỳ trong `annotations/<mã>/<dataset>/backups/`; bấm **Sao lưu** để tạo ngay.
- Khi nộp: chọn đúng dataset → **Xuất kết quả**. Thư mục mới `annotations/<mã>/<dataset>/exports/<thời điểm>/` gồm
  `annotations.jsonl`, `argument_annotations.jsonl`, `annotation_manifest.jsonl`, `annotation_progress.json`,
  `review_notes.jsonl`, `validation_report.json`, `SHA256SUMS`. Nén thư mục này và gửi cho người tổng hợp.
- Không sửa tay các tệp trong `annotations/`.

## 8. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Cửa sổ dòng lệnh báo không tìm thấy `uv` hoặc Python | Cài uv (khuyến nghị) hoặc Python 3.11+, rồi chạy lại |
| Trình duyệt không tự mở | Mở thủ công địa chỉ được in trong cửa sổ dòng lệnh |
| "Bản lưu trên đĩa mới hơn" | Bài đang mở ở tab khác. Đóng tab thừa và tải lại trang |
| Không đổi được mã annotator | Có chủ đích: mỗi bản cài đặt thuộc một người. Dùng một bản giải nén khác nếu cần |
| Không bôi đen được qua hai đoạn | Một span chỉ nằm trong tiêu đề **hoặc** nội dung và phải liền mạch |
