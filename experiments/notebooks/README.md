# Notebooks

| Thư mục | Nội dung | Môi trường uv |
|---|---|---|
| `eda_error_analysis/` | Phase 3.16 Silver EDA (`01_…`) và Phase 3.19 Advanced EDA & Error Analysis (`advanced/02–05`, `advanced/reviews/`) | `experiments/eda` |
| `experiment_a/` | Experiment A — Business NER, `A00`–`A09`. **COMPLETE** (2026-12-25): xem `experiments/experiment_a/README.md` | `experiments/experiment_a` |
| `experiment_b/` | Experiment B — Business Event Extraction, `B00`–`B07`, `B05R` (post-hoc repair) và `B08`/`B09` (post-hoc khám phá). Notebook **chỉ đọc** run chính thức (run được tạo bằng CLI trên GPU thuê). `B10_final_comparison` tổng hợp Dev và Final Test. **Experiment B hoàn tất** (Final Test 2026-12-28; Selected Model B06 refit). `BX01`/`BX02`: Experiment B Extension (exploratory, chỉ Train/Dev) | `experiments/experiment_b` (`--extra cpu`) |
| `error_analysis/` | Error analysis theo thực nghiệm: `experiment_b/01–05` (Advanced Error Analysis của Experiment B, CPU), `06` (B08/B09 post-hoc), `07` (Extension BX01/BX02); `experiment_a/` giữ chỗ | `experiments/experiment_b` (`--extra cpu`) |

Notebook tìm thư mục gốc repo bằng cách đi ngược lên tới `.git` (hoặc biến `SE363_REPO_ROOT`), nên mọi
đường dẫn dữ liệu đều tính từ gốc repo, không phụ thuộc thư mục làm việc.

## Di chuyển notebook EDA (Experiment A, 2026-12-24)

Các notebook EDA được chuyển từ `experiments/eda/notebooks/` sang `eda_error_analysis/`. Danh sách đường dẫn
cũ → mới cùng SHA-256 trước/sau nằm trong `eda_error_analysis/NOTEBOOK_MOVES.json` và
`experiments/outputs/eda_error_analysis/HISTORICAL_ARTIFACTS.json`.

- `01_silver_dataset_eda.ipynb`, `advanced/05_…`, các CSV trong `advanced/reviews/`: không đổi một byte.
- `advanced/02_…`, `03_…`, `04_…`: chỉ đổi một chuỗi đường dẫn tới CSV trong `reviews/`
  (`experiments/eda/notebooks/advanced/reviews/…` → `experiments/notebooks/eda_error_analysis/advanced/reviews/…`).
- Không chạy lại notebook nào. Bản đã chạy và mọi output vẫn ở `data/phase3/eda/` (không sao chép); các
  lệnh được ghi trong manifest lịch sử của Phase 3.19 vẫn mang đường dẫn cũ.
- `experiments/eda/advanced_eda/finalize.py` và `experiments/eda/README.md` được cập nhật đường dẫn tương ứng.

Chạy lại một notebook EDA (khi cần):

```bash
uv run --project experiments/eda --locked jupyter nbconvert --to notebook --execute \
  --output-dir data/phase3/eda/advanced/notebooks experiments/notebooks/eda_error_analysis/advanced/02_annotated_dataset_eda.ipynb
```
