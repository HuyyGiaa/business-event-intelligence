# Experiment B — notebook báo cáo theo thực nghiệm

Mỗi notebook ứng với một thực nghiệm và giữ bố cục các mục như notebook của Experiment A: mục tiêu, cấu hình, dữ
liệu, training, đánh giá Dev, trực quan hoá, artifact, tóm tắt, Test.

| Notebook | Thực nghiệm |
|---|---|
| `B00_zero_shot_reuse.ipynb` | Qwen3-4B zero-shot: run B0 của Phase 3.18, dùng lại |
| `B01_zero_shot_low_temp.ipynb` | zero-shot, temperature 0,2 |
| `B02_fewshot_fixed.ipynb` | few-shot, 3 demo cố định |
| `B03_fewshot_retrieval.ipynb` | few-shot, 3 demo truy hồi |
| `B04_ner_assisted.ipynb` | zero-shot + candidate COMPANY của A06 |
| `B05_vit5_sft.ipynb` | ViT5-base SFT (D2): kết quả gốc, F1 = 0, giữ nguyên |
| `B05R_vit5_sft_repair.ipynb` | ViT5-base SFT repair (D2-R): **post-hoc** sau khi đã thấy Dev |
| `B06_qwen3_qlora.ipynb` | Qwen3-4B QLoRA SFT |
| `B07_evidence_first.ipynb` | evidence-first, 2 pass |
| `B08_chunk_based_qlora.ipynb` | adapter B06 refit trên chunk 1.024/200 token: **post-hoc** khám phá |
| `B09_missing_event_recovery.ipynb` | B06 refit + pass 2 phục hồi sự kiện bị bỏ sót: **post-hoc** khám phá |
| `BX01_hybrid_event_verification.ipynb` | **Extension** (sau Final Test, chỉ Train/Dev): B06 refit + ứng viên B03 được Qwen3-4B kiểm chứng |
| `BX02_event_type_conditioned_qlora.ipynb` | **Extension** (sau Final Test, chỉ Train/Dev): QLoRA theo từng loại sự kiện, tiếp tục từ adapter B06 inner |
| `B10_final_comparison.ipynb` | **So sánh cuối:** 11 cấu hình trên Dev, Dev và Test của 3 hệ đã freeze (B00, B03, B06 refit), paired bootstrap, generalization, chi phí |

**Khác với Experiment A:** các run của Experiment B được chạy bằng `se363-exp-b run <ID> --profile full` trên GPU
thuê (Vast.ai, `experiments/experiment_b/vast/`), không chạy từ notebook. Vì vậy các notebook này **chỉ đọc** run
chính thức, được chọn theo quy tắc cố định trong `se363_experiment_b.analysis.systems` (không chọn theo điểm, không
đọc run smoke). Notebook không train, không inference và không ghi vào thư mục run. Lệnh đã tạo ra run được ghi ở
đầu mỗi notebook.

Notebook được tạo bằng `experiments/experiment_b/scripts/build_report_notebooks.py` và lưu không kèm output. Bản
đã chạy được ghi vào `experiments/outputs/experiment_b/_executed/` (git-ignore, như `experiment_a/_executed`):

```bash
cd experiments/experiment_b && HF_HUB_OFFLINE=1 uv run --locked --extra cpu se363-exp-b report-notebooks
```

`B10_final_comparison.ipynb` được tạo bằng `scripts/build_final_notebook.py` và chạy riêng, sau `test-score`;
bản đã chạy, bảng, biểu đồ (PNG 300 DPI + SVG + CSV) và `SHA256SUMS` nằm trong `experiments/outputs/experiment_b/_final/`.
Lệnh `report-notebooks` bỏ qua B10.

```bash
cd experiments/experiment_b && HF_HUB_OFFLINE=1 uv run --locked --extra cpu se363-exp-b final-report
```

Báo cáo cuối: `experiments/experiment_b/docs/EXPERIMENT_B_FINAL_REPORT_vi.md`.

So sánh giữa các hệ thống và phân tích lỗi: `../error_analysis/experiment_b/`.
