# Experiment A — Báo cáo triển khai notebook & cấu trúc nghiên cứu

Ngày: 2026-12-24. Phạm vi: Business NER (`COMPANY`, `PERSON`, `LOCATION`, `MONEY`) trên `title` + `clean_content`,
output canonical `{field, start, end, text, label}` (offset ký tự zero-based, half-open). Schema annotation, dữ liệu,
split v1 (Train 920 / Dev 115 / Test 115) và kết quả Initial Baseline **không bị thay đổi**. Test **không được đọc**.
**Không thuê GPU, không phát sinh chi phí, không commit/push.**

## 1. Trạng thái (phân biệt rõ 4 mức)

| Exp | Notebook | Implementation ready | Smoke-tested (CPU) | Training completed | Dev evaluation completed |
|---|---|---|---|---|---|
| A00 Qwen3-4B zero-shot | `A00_qwen3_zero_shot_baseline.ipynb` | ✔ | n/a (import) | n/a (zero-shot) | ✔ **import** Initial Baseline (khớp tuyệt đối) |
| A01 BiLSTM-CRF | `A01_bilstm_crf.ipynb` | ✔ | ✔ | ✘ (chờ GPU) | ✘ |
| A02 PhoBERT-softmax | `A02_phobert_softmax.ipynb` | ✔ | ✔ (tokenizer thật, encoder ngẫu nhiên nhỏ — weights gated) | ✘ | ✘ |
| A03 PhoBERT-CRF | `A03_phobert_crf.ipynb` | ✔ | ✔ (như A02) | ✘ | ✘ |
| A04 XLM-R-softmax | `A04_xlmr_softmax.ipynb` | ✔ | ✔ (weights thật, 8/3 bài, 2 bước) | ✘ | ✘ |
| A05 GLiNER zero-shot | `A05_gliner_zero_shot.ipynb` | ✔ | ✔ (weights thật, vài bài) | n/a | ✘ (Dev đầy đủ chưa chạy) |
| A06 GLiNER fine-tuned | `A06_gliner_finetuned.ipynb` | ✔ | ✔ (weights thật, vài bước) | ✘ | ✘ |
| A07 Qwen3-4B few-shot | `A07_qwen3_few_shot.ipynb` | ✔ | ✔ (backend giả, không LLM; chunk plan = A00) | n/a | ✘ |
| A08 Qwen3 QLoRA (tùy chọn) | `A08_qwen3_lora.ipynb` | ✔ | ✔ (Qwen3 2 lớp ngẫu nhiên, LoRA, merge, backend giả) | ✘ | ✘ |
| A09 so sánh | `A09_model_comparison.ipynb` | ✔ | ✔ chạy trên kết quả thật hiện có (chỉ A00) | n/a | n/a |

Smoke run có `kind=smoke`, `comparable=false`, tiêu đề hình gắn "[SMOKE TEST: not a result]", ô tổng kết có cảnh báo;
A09 chỉ liệt kê trạng thái của chúng, không đưa vào bảng/hình so sánh. **Không có con số smoke nào là kết quả thực nghiệm.**

## 2. Audit & tái sử dụng

- **Tái sử dụng nguyên vẹn:** `se363_nlp_core` (contracts `Article`/`EntityMention`/`ArticleAnnotation`, `merge_mentions`,
  I/O, hash), `se363_baseline` (evaluator eval-v3 `evaluate_a0`, `load_config`, guard Test, prompt/chunk planner
  `plan_article`, runner có checkpoint `run_task`/`CheckpointStore`, post-processing `build_predictions`, backend vLLM,
  hardware report). Không sao chép evaluator.
- **Không phát hiện lỗi evaluator.** A00 tính lại bằng evaluator hiện tại khớp tuyệt đối 25 khóa metrics, mọi dòng
  per-article và error records với `a0_metrics.json` (test `-m slow` và notebook A00 đều kiểm tra; khác biệt sẽ dừng run).
- **Sửa nhỏ trong code tôi viết, phát hiện khi test:** `figures.strict_vs_overlap` (`df.aggregate` là method pandas),
  vị trí nhãn giá trị đè lên error bar, trục epoch thập phân; `load_config` của baseline yêu cầu đường dẫn prompt b0
  tuyệt đối khi config nằm ngoài thư mục baseline (xử lý trong `baseline_config_for_run`, không sửa baseline).

## 3. Cấu trúc

```
experiments/
  notebooks/{experiment_a (A00–A09), experiment_b (README placeholder), eda_error_analysis (đã chuyển, xem NOTEBOOK_MOVES.json)}
  outputs/{experiment_a/<ID>_<name>/run_<id>/, experiment_b (placeholder), eda_error_analysis/HISTORICAL_ARTIFACTS.json}
  experiment_a/{src/se363_experiment_a, configs, tests, scripts, docs, pyproject.toml, uv.lock, README.md}
```

- Notebook EDA chuyển từ `experiments/eda/notebooks/` sang `experiments/notebooks/eda_error_analysis/` (nội dung giữ
  nguyên, không chạy lại; 02–04 chỉ đổi chuỗi đường dẫn `reviews/`; old/new path + sha256 trong `NOTEBOOK_MOVES.json`).
  `finalize.py`, `advanced_eda/__init__.py`, `experiments/eda/README.md` cập nhật đường dẫn; test EDA 20/20 pass.
- Artifact lịch sử trong `data/phase3` vẫn là bản canonical, chỉ được liệt kê kèm sha256 trong `HISTORICAL_ARTIFACTS.json`
  (không sao chép).

## 4. Mô hình (kiểm tra trên Hugging Face API / config / tokenizer tại đúng revision)

| Exp | Identifier @ revision | Kiến trúc | Tham số | Context | Tokenizer | License | Ghi chú |
|---|---|---|---|---|---|---|---|
| A01 | — | Embedding 200 → BiLSTM 256×2 → Linear → CRF | 1,21M (smoke vocab; full phụ thuộc vocab Train) | cả trường | regex GLiNER | — | vocab chỉ từ Train |
| A02/A03 | `vinai/phobert-base` @ `ce23bbd954438fd5299906435183a8f9c93d009a` | RoBERTa-base 12L/768 | ≈135M (model card; weights gated nên chưa đo) | 256 token (max_position 258) | BPE slow, vocab 64.001, cần tách từ | MIT (theo HF API) — repo **gated** | VnCoreNLP RDRSegmenter (GPL-3.0, chỉ dùng như công cụ tiền xử lý) |
| A04 | `FacebookAI/xlm-roberta-base` @ `e73636d4f797dec63c3081bb6ed5c7b0bb3f2089` | XLM-R base 12L/768 | 277.459.977 (đo, gồm head) | 512 | SentencePiece 250.002 | MIT | |
| A05/A06 | `urchade/gliner_multi-v2.1` @ `443d26d654e0324125a96bebd8e796c14ff2efe6` | GLiNER (mDeBERTa-v3-base + span/prompt layers) | 288.949.504 (đo) | 384 từ, span ≤ 12 từ | mDeBERTa-v3 SentencePiece | Apache-2.0 | |
| A00/A07/A08 | `Qwen/Qwen3-4B` @ `1cfa9a7208912126459214e8b04321603b3df60c` | decoder 36L, GQA 32/8, hidden 2560 | 4.022.468.096 (safetensors index ÷ 2 byte) | 32k native; dùng 8192 (A00/A08), 10403 (A07) | BPE 151k | Apache-2.0 | A08: NF4 + LoRA r16 |

Không thay danh sách mô hình; không chọn bản lớn nhất (PhoBERT-base thay vì large; XLM-R base; GLiNER multi v2.1;
Qwen3-4B như A00). PhoBERT-base-v2 (AGPL-3.0) không dùng.

Tham khảo: Nguyen & Nguyen 2020 (PhoBERT, Findings EMNLP); Conneau et al. 2020 (XLM-R, ACL); Zaratiana et al. 2024
(GLiNER, NAACL); Qwen3 Technical Report 2025; Lample et al. 2016 / Huang et al. 2015 (BiLSTM-CRF); Dettmers et al. 2023
(QLoRA); Hu et al. 2022 (LoRA); Vu et al. 2018 (VnCoreNLP, NAACL Demo).

## 5. Adapter và kiểm tra round-trip (Train + Dev, `se363-exp-a alignment-check`, tất cả invariant pass)

| Adapter | Dev | Train | Thất thoát (báo cáo theo nguyên nhân, không bỏ âm thầm) |
|---|---|---|---|
| Regex words → BIO → span (A01, A04, GLiNER words) | 1,000000 | 0,999736 | 7 span Train không nằm trên ranh giới từ ("QĐ-BIDV", "Made-by-FPT", "Việt Nam-Canada") |
| VnCoreNLP + tách dấu câu mép → BIO (A02/A03) | 0,990646 (31 mất) | 0,986620 (355 mất) | segmenter gộp từ qua ranh giới entity (`bà_Kiều`, …): `start/end_inside_word`, `overlaps_other_span` |
| PhoBERT subword windows (256, overlap 32 từ) | 573 window, merge mismatch 0, unk 1,1e-5 | 4.395, mismatch 0 | — |
| XLM-R subword windows (512, overlap 64 từ) | 472, mismatch 0 | 3.657, mismatch 0 | 1 / 4 từ không sinh subword → `<unk>` (đếm) |
| GLiNER spans (≤ 12 từ, 384 từ/window) | 0,997284 | 0,998342 | dài hơn 12 từ (9 / 37), không trên ranh giới từ (0 / 7) |
| Qwen JSON (text, label, field) → mọi vị trí | 1,000000 (+8 span thừa từ lần xuất hiện không gán nhãn) | 0,999962 (+196) | giới hạn của định dạng A0 (trần của A07/A08) |
| Qwen chunk plan | 134 chunk, 18 bài nhiều chunk (= A00) | 1.026 chunk | 1 span Train không trọn trong chunk nào |

Quy tắc: span không biểu diễn được vẫn được báo cáo (`metrics/alignment_*.json`, `predictions/alignment_lost_spans_*`);
khi train, span lệch ranh giới được mở rộng ra các từ nó chạm (đếm trong conflicts). Toàn bộ bài được xử lý bằng
sliding window (không cắt); mỗi từ lấy dự đoán từ window có nhiều ngữ cảnh nhất; GLiNER biến cảnh báo truncation
thành lỗi.

## 6. Kiến trúc, objective, đánh giá

Mỗi notebook có đủ 13 mục (objective, research question, architecture, methodology, configuration, dataset loading,
preprocessing/alignment, model init, training/inference, Dev evaluation, visualization, artifact export, summary), mô
tả input/output, loss và siêu tham số trong Markdown; logic nằm trong module.

| Exp | Objective / loss | Chọn checkpoint |
|---|---|---|
| A01 | CRF NLL (token mean), AdamW, clip 5, word dropout | Dev strict micro F1 / epoch, patience 8 |
| A02 | cross-entropy trên subword đầu mỗi từ | như trên, patience 4 |
| A03 | CRF NLL (token mean) — chỉ khác A02 ở head/objective | như A02 |
| A04 | cross-entropy | như A02 |
| A05 | không train; ngưỡng 0,5 mặc định; calibration chỉ trên Train (phụ) | — |
| A06 | loss span của GLiNER, lr encoder 1e-5 / head 5e-5 (theo config checkpoint) | Dev strict micro F1, patience 3 |
| A07 | không train; k=3 ví dụ Train cố định trước | — |
| A08 | CE next-token trên câu trả lời; QLoRA NF4 | Dev loss (sinh Dev một lần sau merge) |

Metric chính: strict entity-level micro F1 (eval-v3), kèm 95% bootstrap CI; token-level chỉ chẩn đoán
(`dev_word_tag_diagnostics.json`). Training log: train/val loss, val P/R/F1, lr theo nhóm, epoch, step, thời gian,
peak GPU memory (N/A trên CPU), tham số trainable/total, best epoch/checkpoint, early stopping, chi phí (thời gian đo ×
giá GPU; N/A khi không đo trên GPU có giá). Seed cố định 319, hỗ trợ seed khác qua config.

## 7. Kiểm chứng đã chạy

- `pytest` experiment_a: **35 passed** + **1 passed** (`-m slow`: A00 = Initial Baseline). Bao gồm: segmentation
  (căn token VnCoreNLP chuẩn hóa dấu thanh, dấu câu mép), BIO round trip và xung đột, window, subword encoder (special
  token, padding, merge = gold), GLiNER windows (dịch offset, khử trùng lặp), Qwen JSON policy và chọn ví dụ tất định,
  TransformerTagger softmax/CRF, trainer (history, checkpoint, **resume tái lập đúng train loss và F1 của lần chạy
  liền mạch**, từ chối resume khi config đổi), không fallback CPU, config profile/guard Test, bundle không có
  chứng nhận 0 bài Test bị từ chối, run không ghi đè/checksum/gói không chứa checkpoint, A09 chỉ dùng run comparable,
  export hình PNG 300 dpi + SVG + CSV, pipeline Qwen end-to-end với backend giả và resume.
- Ruff: `All checks passed` (src + tests).
- Các suite hiện có: nlp_core 22, initial_baseline 51, dataset_split 10, eda 20 — đều pass.
- Smoke run CPU của A01–A08 qua `se363-exp-a run-notebook` (kernel mới, notebook thực thi được lưu, checksum, gói
  `.tar.gz` + `.sha256`, `verify-run` OK). A08 smoke kiểm tra merge: |Δlogit| tối đa ≈ 7e-3 (BF16).
- A00 (import): Dev strict micro P/R/F1 = 0,6446 / 0,4089 / **0,5004**, macro F1 0,4156, overlap micro F1 0,5465;
  chi phí sinh 0,0942 USD / 1.000 bài (= runtime_metrics của baseline).
- A09 chạy trên kết quả thật: chỉ A00 có kết quả comparable; A01–A08 "implementation ready, smoke-tested (no result)";
  hình ghi rõ "1 of 9 experiments with results"; không điền số giả.

## 8. Giới hạn và rủi ro đã biết

- PhoBERT-base gated: smoke A02/A03 không kiểm tra trọng số thật; cần token trên GPU.
- VnCoreNLP làm mất 1,3% span Train / 0,9% span Dev do gộp từ qua ranh giới entity — đây là trần của A02/A03 và được
  báo cáo, không sửa nhãn.
- Latency: A00/A07/A08 dùng tổng latency request vLLM có batching (gồm xếp hàng); A01–A06 dùng wall time từng bài —
  cột `latency_definition` tách bạch, không nên so sánh trực tiếp giữa hai nhóm.
- Ước tính GPU trong kế hoạch có thể lệch ±50%.

## 9. Kết luận

Đạt mức **implementation ready + smoke-tested** cho A01–A08, **A00 imported (evaluation khớp Initial Baseline)**,
**A09 chạy được trên kết quả thật**. Chưa có training hay Dev evaluation đầy đủ cho mô hình mới — chờ owner duyệt
`EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md`.
