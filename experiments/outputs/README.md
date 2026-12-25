# Experimental outputs

```
experiments/outputs/
├── experiment_a/<ID>_<name>/run_<run_id>/   # một thư mục cho mỗi run, không bao giờ ghi đè
├── experiment_a/HISTORICAL_ARTIFACTS.json  # chỉ mục Initial Baseline Dev (data/phase3/initial_baseline)
├── experiment_b/                           # placeholder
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
