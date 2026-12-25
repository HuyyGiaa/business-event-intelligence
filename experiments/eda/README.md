# Phase 3.1 — EDA bộ dữ liệu Silver

Môi trường Python riêng (pandas, NumPy, Matplotlib, Seaborn, scikit-learn, Jupyter), khóa bằng
`uv.lock`. Không tải LLM, GLiNER hay embedding model.

Đầu vào là snapshot cố định do `infra/local/local.sh snapshot` tạo ra:

```text
data/phase3/dataset/articles.jsonl   # Silver, 5 nguồn, 1 dòng = 1 bài
data/phase3/dataset/manifest.json    # số bài, khoảng thời gian, Delta version, SHA-256
```

Notebook kiểm tra SHA-256 của snapshot với manifest trước khi phân tích.

## Chạy

Từ thư mục gốc của repo:

```bash
uv sync --locked --project experiments/eda
uv run --locked --project experiments/eda jupyter nbconvert --to notebook --execute \
  --inplace experiments/notebooks/eda_error_analysis/01_silver_dataset_eda.ipynb
uv run --locked --project experiments/eda pytest -q experiments/eda/tests
```

Hoặc mở tương tác: `uv run --locked --project experiments/eda jupyter lab`.

## Đầu ra (không vào Git, nằm dưới `/data/`)

```text
data/phase3/eda/figures/*.png   # biểu đồ, 160 DPI
data/phase3/eda/tables/*.csv    # bảng thống kê
data/phase3/eda/summary.json    # các chỉ số chính
```

## Cấu trúc

- `eda_helpers.py`: logic xử lý dữ liệu (missing values, độ dài, duplicate, TF-IDF
  near-duplicate, heuristic chất lượng, từ khóa kinh tế). Không vẽ biểu đồ.
- `notebooks/01_silver_dataset_eda.ipynb`: phân tích, biểu đồ và nhận xét.

Quy ước: *số từ* = số token tách theo khoảng trắng (≈ âm tiết tiếng Việt), không phải token của
Qwen/GLiNER. Ngày tháng phân tích theo giờ Việt Nam (`Asia/Ho_Chi_Minh`). Kết quả heuristic chỉ
là candidate cần kiểm tra thủ công.

Bản notebook được commit chỉ chứa output tổng hợp: tiêu đề và đoạn trích ngắn, không chứa toàn
văn bài báo.
