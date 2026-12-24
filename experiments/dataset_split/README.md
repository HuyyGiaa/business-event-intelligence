# se363-dataset-split (Phase 3.17)

Phân tích rò rỉ và chia tập Train/Dev/Test nhận biết nhóm cho 1.150 bài báo Phase 3.

Quy trình (chỉ đọc dữ liệu đầu vào đóng băng):

```bash
uv sync --locked
uv run --locked se363-split preflight  --config configs/split_v1.toml   # toàn vẹn dữ liệu + SHA
uv run --locked se363-split candidates --config configs/split_v1.toml   # leakage_candidates.jsonl
uv run --locked python review/review_decisions_v1.py                    # leakage_review_decisions.jsonl
uv run --locked se363-split build      --config configs/split_v1.toml   # các tệp split
uv run --locked se363-split verify     --config configs/split_v1.toml   # tái lập byte-identical + bất biến
uv run --locked pytest -q && uv run --locked ruff check .
```

- Ứng viên: trùng `content_hash`, trùng tiêu đề chuẩn hoá, cosine TF-IDF tiêu đề (char 3–5) và nội dung
  (word 1–2), nội dung gần ngày đăng, và tín hiệu phụ từ annotation (cùng loại sự kiện + cùng bên tham gia
  trong 72 giờ). Ngưỡng nằm trong `configs/split_v1.toml`.
- Quyết định: `review/review_decisions_v1.py` ghi lý do từng cặp; chỉ `exact_duplicate`, `near_duplicate`,
  `same_event` mới nối nhóm (union-find tất định). Quyết định do tác tử LLM rà soát, chưa được người kiểm.
- Chia tập: `splitter.py` gán nguyên nhóm, seed cố định, khởi tạo tham lam rồi leo đồi; ưu tiên cô lập nhóm,
  phủ đủ, kích thước 920/115/115, cân bằng nguồn, phủ nhãn, độ dài, tháng, bài 0/nhiều sự kiện.
  10 bài pilot đã được chủ dự án duyệt luôn ở Train.
- `build` từ chối ghi đè tệp khác nội dung nếu không có `--force`.
- Test bị khoá: không suy luận/đánh giá trên Test trong các phase phát triển.
