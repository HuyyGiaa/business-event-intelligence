# Danh mục tài liệu nghiên cứu (Phase 3, Experiment A, Experiment B)

Cập nhật: 2026-12-28 (đợt Repository Cleanup).

**Trạng thái:**

- **official**: bản hiện hành, dùng để trích dẫn.
- **historical**: giữ nguyên để truy vết; đã có bản khác cập nhật hơn.
- **draft**: chưa duyệt.
- **superseded**: đã có bản thay thế.

**Nơi lưu:**

- **GitHub**: file được git theo dõi (repo public).
- **Local**: nằm trong thư mục bị git-ignore (`data/`, `local_artifacts/`); có thể chứa nội dung bài báo, không đưa
  lên GitHub. Bốn báo cáo Phase 3 chính (annotation, split, baseline, Advanced EDA) có bản công khai trong `reports/`
  của từng dự án con; bản công khai giữ nguyên nội dung và thêm đính chính.

Đường dẫn tính từ gốc repo.

**Đính chính nguồn gốc nhãn (2026-12-28):**

- Bộ nhãn 1.150 bài do owner gán và duyệt: một annotator, chưa đo inter-annotator agreement.
- Các tài liệu viết trước ngày này có banner đính chính.

## A. Dataset và Annotation

| Đường dẫn | Nội dung | Trạng thái | Nơi lưu | Thay thế / dependency |
|---|---|---|---|---|
| `experiments/annotation/README.md` | Công cụ annotation, quy trình, phiên bản guideline | official | GitHub | — |
| `experiments/annotation/guidelines/EFFECTIVE_v0.4-rev1+add1.json` | Con trỏ tới guideline hiệu lực `v0.4-rev1+add1` (sha256 từng thành phần) | official | GitHub | Chỉ định guideline v0.4 + Addendum 1 + prompt v0.4 |
| `experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.4.md` | Guideline v0.4-rev1: Business NER và multi-event extraction. Header vẫn ghi "DRAFT"; bản rev1 được đóng băng bởi `FREEZE_v0.4-rev1.json` | official (thành phần đóng băng) | GitHub | Thay v0.3; sha256 ghi trong EFFECTIVE/FREEZE; không sửa |
| `experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md` | Addendum diễn giải 1 | official | GitHub | Thành phần của `v0.4-rev1+add1` |
| `experiments/annotation/guidelines/FREEZE_v0.4-rev1.json` | Bản ghi đóng băng v0.4-rev1 | official | GitHub | — |
| `experiments/annotation/guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md` | Schema và guideline v0.3-pilot | superseded (bởi v0.4) | GitHub | Được tham chiếu bởi `ANNOTATION_DECISIONS.md`, `FULL_ANNOTATION_EXECUTION_PLAN.md` (sha256) và prompt v0.3/v0.3.1; giữ nguyên chỗ |
| `experiments/annotation/guidelines/ANNOTATION_SCHEMA_AND_GUIDELINES_v0.2.md` | Schema và guideline v0.2-pilot | superseded (bởi v0.3) | GitHub | Prompt v0.2 |
| `experiments/annotation/ANNOTATION_DECISIONS.md` | Nhật ký quyết định annotation v0.3-pilot (đóng băng 2026-12-18) | historical | GitHub | Đi kèm v0.3 |
| `experiments/annotation/FULL_ANNOTATION_EXECUTION_PLAN.md` | Kế hoạch gán nhãn 1.050 bài còn lại | historical | GitHub | — |
| `experiments/annotation/prompts/article_annotation_v0.{2,3,3.1,4}.md` | Prompt gán nhãn theo phiên bản; v0.4 là bản hiện hành | v0.4 official; còn lại superseded | GitHub | sha256 trong EFFECTIVE |
| `experiments/annotation/reports/FINAL_ANNOTATION_REPORT_1150_vi.md` | Báo cáo cuối bộ nhãn 1.150 bài: thống kê, revision, validation (bản công khai, kèm đính chính) | official | GitHub | Bản gốc local: `data/phase3/annotations/v0.4-cumulative-1150/` |
| `experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md` | Guideline v0.5-draft.2 cho Human Annotation V2: NER, Core Event và Argument (document-level, event-conditioned) trên cùng bộ bài | **draft — Pending Human Pilot** | GitHub | sha256 trong `DRAFT_v0.5.json`; CHANGELOG và REVIEW_NOTES cùng thư mục; bản ban đầu `ANNOTATION_GUIDELINES_v0.5-initial_vi.md` |
| `experiments/annotation/human_annotation/` | Lấy mẫu V2 (seed 42), công cụ gán nhãn offline, validator, schema argument, đóng gói ZIP | draft | GitHub | ZIP có dữ liệu chỉ lưu local (`local_artifacts/annotation_packages/`) |
| `experiments/outputs/annotation_v2/sampling_seed42/` | ID, cấu hình, phân phối, group mapping và audit leakage của mẫu V2 (không có văn bản hay nhãn) | official | GitHub | Dataset đầy đủ: `data/phase3/annotation_v2/sampling_seed42/` (local) |
| `data/phase3/annotations/*/FINAL_REPORT_*`, `*/reports/*`, `pilot-*/` | Báo cáo từng batch, pilot, QC, revision | historical | Local | Thay bởi báo cáo 1.150 bài |
| `experiments/dataset_split/README.md` | Công cụ chia split (Phase 3.17) | official | GitHub | — |
| `experiments/dataset_split/reports/DATASET_SPLITTING_REPORT_vi.md` | Phân tích rò rỉ và chia Train/Dev/Test v1 (920/115/115) (bản công khai) | official | GitHub | Bản gốc local: `data/phase3/splits/v1/`; digest split ghi trong frozen manifest A/B |
| `experiments/eda/README.md` | EDA bộ Silver (Phase 3.1/3.16) | official | GitHub | — |
| `experiments/eda/reports/ADVANCED_EDA_AND_ERROR_ANALYSIS_REPORT_vi.md`, `experiments/eda/reports/research_hypotheses.csv` | Advanced EDA và error analysis baseline (Phase 3.19) (bản công khai) | official | GitHub | Bản gốc local: `data/phase3/eda/advanced/`; chỉ mục `experiments/outputs/eda_error_analysis/HISTORICAL_ARTIFACTS.json` |

## B. Literature Review

**Repo chưa có tài liệu literature review hay danh sách paper riêng.** Kết quả tìm kiếm:

- `local_artifacts/handover/BUSINESS_EVENT_INTELLIGENCE_CONTEXT_HANDOVER.md` (§8.6, local) ghi rõ là *chưa có*
  literature review.
- `experiments/experiment_a/docs/EXPERIMENT_A_IMPLEMENTATION_REPORT_vi.md` có một dòng "Tham khảo" liệt kê các paper
  của các model dùng trong Experiment A: PhoBERT, XLM-R, GLiNER, Qwen3, BiLSTM-CRF, LoRA/QLoRA, VnCoreNLP.
- `experiments/experiment_b/docs/EXPERIMENT_B_EXTENSION_REPORT_vi.md` và các config `bx01_*.toml`, `bx02_*.toml`
  nêu hai paper làm nguồn cảm hứng cho BX01/BX02 (Reflective Agreement, EMNLP 2025; guideline-based instruction
  tuning, Findings ACL 2025), theo yêu cầu của owner.

## C. Initial Baseline (Phase 3.17–3.18)

| Đường dẫn | Nội dung | Trạng thái | Nơi lưu | Thay thế / dependency |
|---|---|---|---|---|
| `experiments/initial_baseline/README.md` | Baseline A0 (NER) và B0 (event) bằng Qwen3-4B | official | GitHub | — |
| `experiments/initial_baseline/EVALUATION_PROTOCOL_vi.md` | Giao thức đánh giá **eval-v3** (dùng cho A và B) | official | GitHub | Code `se363_baseline.evaluation`; không đổi |
| `experiments/initial_baseline/vast/README_vi.md` | Chạy baseline trên Vast.ai | official | GitHub | — |
| `experiments/initial_baseline/reports/INITIAL_BASELINE_REPORT_vi.md` | Kết quả A0/B0 trên Dev (bản công khai) | official | GitHub | Bản gốc local: `data/phase3/initial_baseline/` |
| `data/phase3/initial_baseline/GPU_SMOKE_REPORT_vi.md`, `SMOKE_TEST_AND_CODE_AUDIT_REPORT_vi.md`, `EVALUATION_PROTOCOL_vi.md` | Smoke, audit code; bản protocol cũ hơn | historical | Local | Bản protocol hiện hành ở `experiments/initial_baseline/` |

## D. Experiment A (Business NER)

| Đường dẫn | Nội dung | Trạng thái | Nơi lưu | Thay thế / dependency |
|---|---|---|---|---|
| `experiments/experiment_a/README.md` | Tổng quan, cấu trúc, lệnh chạy | official | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_FINAL_REPORT_vi.md` | Báo cáo cuối: Selected A06, Alternative A03, Test | **official** | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_MODEL_SELECTION_REPORT_vi.md` | Model selection (bản đọc). Bản đóng băng là `experiments/outputs/experiment_a/_final/model_selection_report.json` | official | GitHub | sha256 JSON trong `_final/frozen_evaluation_manifest.json` |
| `experiments/experiment_a/docs/EXPERIMENT_A_RESULTS_REPORT_vi.md` | Kết quả GPU trên Dev | historical | GitHub | Thay bởi Final Report |
| `experiments/experiment_a/docs/EXPERIMENT_A_EXECUTION_PLAN_vi.md` | Kế hoạch thực thi đợt hoàn thiện | historical | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md` | Kế hoạch GPU ban đầu | historical | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_PREFLIGHT_REVIEW_vi.md` | Preflight trước đợt hoàn thiện | historical | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_IMPLEMENTATION_REPORT_vi.md` | Triển khai notebook và cấu trúc | historical | GitHub | — |
| `experiments/experiment_a/docs/EXPERIMENT_A_HYPERPARAMETERS_vi.md` | Hyperparameter A01–A08 | official (tham chiếu) | GitHub | Config trong `experiments/experiment_a/configs/` |
| `experiments/experiment_a/vast/README_vi.md` | Chạy trên Vast.ai | official | GitHub | — |

## E–I. Experiment B (Business Event Extraction)

Từ Human Annotation V2, Experiment B được tổ chức thành **Part I** Core Event Extraction (các tài liệu dưới đây), **Part II**
Event Argument Extraction cho `earnings`/`business_deal` (nhãn lưu riêng trong `argument_annotations.jsonl`) và **Part III**
End-to-end Evaluation. Part II và III mới ở giai đoạn chuẩn bị guideline, schema, công cụ và dữ liệu; chưa có training,
inference hay kết quả.

| Nhóm | Đường dẫn | Nội dung | Trạng thái | Nơi lưu | Thay thế / dependency |
|---|---|---|---|---|---|
| E. Design | `experiments/experiment_b/docs/EXPERIMENT_B_DESIGN_vi.md` | Thiết kế, audit, ma trận B00–B07, kế hoạch (bản 3.1 đã duyệt) | official | GitHub | Config `experiments/experiment_b/configs/` |
| F. Dev Results | `experiments/experiment_b/docs/EXPERIMENT_B_DEV_RESULTS_vi.md` | Kết quả Dev, sự cố, B05-R (§9), B08/B09 (§10) | historical | GitHub | Final Report là bản tổng hợp hiện hành |
| G. Advanced Error Analysis | `experiments/experiment_b/docs/EXPERIMENT_B_ADVANCED_ERROR_ANALYSIS_vi.md` | Error analysis Dev, giả thuyết B08/B09 | official | GitHub | Notebook `error_analysis/experiment_b/01–06` |
| H. Model Selection | `experiments/experiment_b/docs/EXPERIMENT_B_MODEL_SELECTION_REPORT_vi.md` | Lựa chọn B06 refit, hệ đưa vào Test. Bản đóng băng là `experiments/outputs/experiment_b/_final/model_selection_report.json` (không đổi). Bản `.md` có một câu đính chính nguồn gốc nhãn ghi ngay trong dòng (2026-12-28) | official | GitHub | sha256 JSON trong `_final/frozen_evaluation_manifest.json` (`baf6b1c1…`) |
| H. Final Test | `experiments/experiment_b/docs/EXPERIMENT_B_FINAL_REPORT_vi.md` | Báo cáo cuối, Dev và Test của B00/B03/B06 refit | **official** (chờ owner review) | GitHub | `experiments/outputs/experiment_b/_final/` |
| I. Extension | `experiments/experiment_b/docs/EXPERIMENT_B_EXTENSION_REPORT_vi.md` | BX01, BX02 (exploratory, chỉ Train/Dev) | official (chờ owner review) | GitHub | Run BX01/BX02, notebook `07_extension_bx01_bx02` |

## J. Reproducibility và Deployment

| Đường dẫn | Nội dung | Trạng thái | Nơi lưu |
|---|---|---|---|
| `experiments/outputs/README.md` | Cấu trúc thư mục kết quả và run | official | GitHub |
| `experiments/notebooks/README.md`, `experiments/notebooks/experiment_b/README.md`, `experiments/notebooks/error_analysis/**/README.md` | Danh sách notebook và cách chạy | official | GitHub |
| `experiments/experiment_b/vast/README_vi.md`, `experiments/experiment_a/vast/README_vi.md` | Quy trình GPU Vast.ai (bundle, chạy, tải về, kiểm tra) | official | GitHub |
| `experiments/nlp_core/README.md` | Thư viện dùng chung (chunking, contracts) | official | GitHub |
| `experiments/outputs/experiment_{a,b}/_final/frozen_evaluation_manifest.json` (+ `.sha256`) | Frozen manifest (A `a41fb0db…`, B `baf6b1c1…`) | official, bất biến | GitHub |
| `docs/`, `infra/*/README.md`, `README.md` | Nền tảng dữ liệu P0–P3 (contracts, collector, Bronze/Silver), runbook hạ tầng | official (ngoài phạm vi nghiên cứu NLP) | GitHub |

## Handover và review bundle (local)

| Đường dẫn | Nội dung | Trạng thái |
|---|---|---|
| `local_artifacts/handover/BUSINESS_EVENT_INTELLIGENCE_CONTEXT_HANDOVER.md` | Handover ngữ cảnh dự án. Có trích dẫn evidence bài báo, nên chỉ lưu local | historical |
| `local_artifacts/handover/chatgpt_handover_reports.zip` | Bản sao handover và các báo cáo Phase 3 (kèm SHA256SUMS) | historical |
| `local_artifacts/review_bundles/{experiment_a,phase3}/*.zip` (+ `.zip.sha256`) | Gói review đã gửi owner | historical |
