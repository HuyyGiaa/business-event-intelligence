# Experiment B — Advanced Error Analysis (Dev)

| Notebook | Nội dung |
|---|---|
| `01_model_comparison.ipynb` | Phương pháp, hyperparameter, metric chính/phụ kèm CI, TP/FP/FN, JSON validity, training, chi phí, ΔF1 so với B00, paired bootstrap |
| `02_event_error_analysis.ipynb` | Theo loại sự kiện, số sự kiện, độ dài, vị trí, nguồn; phân loại lỗi; confusion matrix |
| `03_participant_evidence_analysis.ipynb` | Participant matched/end-to-end, B01 với B04 (RQ3), evidence grounding, B05 với B05-R |
| `04_qualitative_error_analysis.ipynb` | 24 case chọn theo quy tắc hash, **chỉ lưu local** (in văn bản bài báo) |
| `05_improvement_hypotheses.ipynb` | Mức trùng lặp TP giữa các hệ thống, tiêu chí và quyết định cho B08/B09; kết quả kiểm định giả thuyết (mục E) |
| `06_posthoc_b08_b09.ipynb` | B08/B09 (post-hoc) so với B06: paired bootstrap, FN phục hồi, TP mất, FP mới, recall theo nhóm, chẩn đoán merge/pass 2, chi phí |
| `07_extension_bx01_bx02.ipynb` | **Experiment B Extension** (exploratory, sau Final Test, chỉ Dev): BX01/BX02 so với B06 refit và B06 inner; verifier precision/recall, naive union, oracle, prompt âm, merge, phân rã lỗi, loss BX02, chi phí |

Notebook được tạo bằng `experiments/experiment_b/scripts/build_error_analysis_notebooks.py` (lưu không kèm output).
Logic dùng lại được nằm trong package `se363_experiment_b.analysis`. Chạy cả 7 notebook trong một run phân tích (hoặc một notebook với `--notebooks 07_extension_bx01_bx02`):

```bash
cd experiments/experiment_b && HF_HUB_OFFLINE=1 uv run --locked --extra cpu se363-exp-b error-analysis
```

Output: `experiments/outputs/error_analysis/experiment_b/run_<run_id>/`, gồm manifest, config, `metrics/`,
`tables/`, `figures/` (PNG 300 DPI + SVG + CSV, `FIGURE_INDEX.md`), `notebooks/` và `SHA256SUMS`. Các phần chứa văn
bản bài báo (`notebooks/local/`, `reviews/local/`) và nhận xét định tính
(`experiments/outputs/error_analysis/experiment_b/_local_reviews/`) bị git-ignore. Runner quét mọi file ngoài
`local/` để tìm câu của bài báo Dev và chuỗi giống credential; nếu tìm thấy, run bị đánh dấu `failed`.

Run hiện hành: `run_20261228T060046Z-nos-56d9e03e-analysis` (6 notebook); run trước `run_20261227T203256Z-nos-27e8ce27-analysis`
được giữ nguyên. Chỉ dùng Dev và CPU, không truy cập Test. Evaluator, reference và prediction không bị thay đổi.
Báo cáo: `experiments/experiment_b/docs/EXPERIMENT_B_ADVANCED_ERROR_ANALYSIS_vi.md`.
