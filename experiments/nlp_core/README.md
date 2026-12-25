# se363-nlp-core

Thư viện lõi dùng chung cho các thí nghiệm Phase 3 (không phụ thuộc runtime, không có API phục vụ).

| Module | Nội dung |
|---|---|
| `contracts.py` | Hằng số schema đóng băng (4 nhãn thực thể, 6 loại sự kiện, 2 trường), dataclass `Article`, `EntityMention`, `Event`, `ArticleAnnotation` |
| `io.py` | Đọc/ghi JSONL/JSON UTF-8, SHA-256, nạp bài báo và annotation (từ chối id trùng) |
| `integrity.py` | Kiểm tra toàn vẹn Silver + annotation tham chiếu theo kỳ vọng cấu hình |
| `alignment.py` | Căn chỉnh tất định văn bản thực thể do mô hình trả về thành offset Unicode chính xác |
| `chunking.py` | Chia đoạn chồng lấn tất định theo số token thật, giữ offset, kiểm tra phủ toàn văn |
| `parsing.py` | Trích JSON từ đầu ra mô hình, kiểm tra từng phần tử, giữ phần tử lỗi ở danh sách `invalid` |
| `evidence.py` | Neo bằng chứng sự kiện vào văn bản (khớp chính xác → chuẩn hoá khoảng trắng/NFC → không phân biệt hoa/thường khi độ dài ký tự giữ nguyên; thêm bước cuối sau smoke Train của Phase 3.18, trước mọi lần chạy Dev) |

Quy tắc căn chỉnh (A0): mỗi chuỗi thực thể được tìm mọi lần xuất hiện có ranh giới từ trong trường đã khai
báo (nếu không có thì thử trường còn lại); chồng lấn được giải bằng ưu tiên chuỗi dài hơn rồi vị trí sớm hơn;
nhãn mâu thuẫn cho cùng chuỗi giữ nhãn xuất hiện đầu tiên; chuỗi không tìm thấy bị ghi là `unaligned`.
Không bao giờ dùng nhãn vàng để sửa dự đoán.

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
```
