# Experimental outputs

```
experiments/outputs/
├── experiment_a/<ID>_<name>/run_<run_id>/   # một thư mục cho mỗi run, không bao giờ ghi đè
├── experiment_a/HISTORICAL_ARTIFACTS.json  # chỉ mục Initial Baseline Dev (data/phase3/initial_baseline)
├── experiment_b/<ID>_<name>/run_<run_id>/   # Experiment B (cùng quy ước); _dev_official/, _dev_posthoc/ (B05R), _posthoc_costs/ và _posthoc_preflight/ (B08/B09), _extension_costs/ và _extension_preflight/ (BX01/BX02, Experiment B Extension), _executed/ (git-ignore)
├── experiment_b/_final/                      # Model Selection, frozen manifest, Final Test (B00/B03/B06), so sánh cuối B10, SHA256SUMS
├── error_analysis/experiment_b/run_<run_id>-analysis/  # Advanced Error Analysis của Experiment B (CPU, Dev)
└── eda_error_analysis/HISTORICAL_ARTIFACTS.json  # chỉ mục data/phase3/eda (không sao chép)
```

Cấu trúc một run (Experiment A):

```
run_<run_id>/
├── config.json          # cấu hình đã resolve (profile smoke|full)
├── run_manifest.json    # experiment/run id, git, dataset hashes, model revision, seed, env, hardware, thời gian, status
├── metrics/             # dev_metrics.json (eval-v3), summary.json (A09 đọc), training_history.jsonl, alignment_*.json, ...
├── predictions/         # dự đoán và error records: CÓ trích đoạn bài báo, không đưa vào git
├── figures/             # PNG 300 DPI + SVG + CSV dữ liệu vẽ
├── checkpoints/         # last.pt / best.pt: không đưa vào git
├── logs/
├── executed_notebook.ipynb
└── SHA256SUMS           # mọi file trừ checkpoints/ (digest checkpoint nằm trong run_manifest.json)
```

`kind`: `full` (GPU, so sánh được), `smoke` (CPU/tập nhỏ, **không phải kết quả**), `import` (A00, kết quả
Initial Baseline nhập lại không chạy inference). Artifact không áp dụng được ghi trong `not_applicable`
của manifest; không có số liệu điền thay.

## Error analysis (Experiment B)

```
error_analysis/experiment_b/run_<run_id>-analysis/
├── run_manifest.json    # thời gian, dataset hash, run chính thức + digest file input, evaluator, git, test_access, mục thiếu/không áp dụng
├── config.json
├── metrics/             # model_comparison.json, error_summary.json, participant_evidence.json, hypothesis_summary.json
├── tables/              # CSV (không có văn bản bài báo)
├── figures/             # PNG 300 DPI + SVG + CSV, FIGURE_INDEX.md / figure_index.csv
├── notebooks/           # 01, 02, 03, 05 đã chạy; notebooks/local/04 (git-ignore: in văn bản bài báo)
├── reviews/             # case_ids.csv (id + nhãn); reviews/local/ (git-ignore)
├── logs/                # git-ignore
└── SHA256SUMS
```

Run phân tích chỉ đọc các run của `experiment_b/`, không ghi vào đó, và không trộn với `experiment_a/` hay
`eda_error_analysis/`.

## Final Test (Experiment B)

```
experiment_b/_final/
├── model_selection_report.json, official_runs.json   # chọn trên Dev, trước freeze
├── frozen_evaluation_manifest.json                   # freeze trước khi mở Test
├── test_cpu_preflight.json, test_gpu_cost.json, experiment_b_cost.json
├── test/<B00|B03|B06>/metrics/                       # metric Test (eval-v3), metric theo bài, bản ghi chạy
├── test/<ID>/predictions/, test/<ID>/inputs/         # prediction, raw output, input Test: git-ignore
├── comparison/{tables,figures,metrics}/              # bảng CSV, biểu đồ PNG 300 DPI + SVG + CSV, FIGURE_INDEX.md
├── notebooks/B10_final_comparison.ipynb              # notebook so sánh cuối đã chạy
└── final_report_run.json, SHA256SUMS
```

Thư mục này tách khỏi các run Dev (`<ID>_<name>/`, `_dev_official/`, `_dev_posthoc/`) và run error analysis; các
run đó không bị ghi lại.

