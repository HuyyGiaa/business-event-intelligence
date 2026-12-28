# Experiment B: Model Selection Report

- **Bản gốc máy đọc được:** `experiments/outputs/experiment_b/_final/model_selection_report.json`. File markdown
  này diễn giải lại nội dung file đó.
- **Quyết định:** trên **Dev**, với `decided_on = "dev"` và `test_seen = false`. Ngày 2026-12-28, owner đã duyệt
  toàn bộ kết quả Dev cuối cùng (gồm B05-R, B08, B09) và yêu cầu chạy Final Test với B00, B03 và B06 refit.
- **Thứ tự thời gian:** report này được ghi trước khi freeze. Frozen manifest ghi lại sha256 của report. Test chỉ
  được mở sau khi freeze (xem mục "Freeze" bên dưới).

## Mục đích

Report này chốt ba hệ thống được đánh giá trên Test, theo quy tắc đã đặt trước. Nó không khẳng định rằng một họ
phương pháp vượt trội nói chung. Mỗi cấu hình chỉ có một seed, và reference do một annotator (owner) gán và duyệt,
chưa đo inter-annotator agreement. *(Đính chính 2026-12-28: bản đầu ghi reference là prelabel do LLM sinh.)*

## Quy tắc chọn (đặt trước, `EXPERIMENT_B_DESIGN_vi.md` §6.5)

- **Đúng ba hệ thống trên Test:**
  - **B00:** Initial Baseline. Chạy B0 trên Test một lần, cùng fingerprint.
  - **Hệ không fine-tune tốt nhất** trong B01–B04 và B07.
  - **Hệ fine-tune tốt nhất** trong B05 và B06.
- **Tiêu chí:** typed event micro F1 trên Dev (eval-v3, 115 bài). Nếu hòa ở 4 chữ số thập phân, chọn hệ có typed
  macro F1 cao hơn.
- **Variant SFT:** dùng variant chính thức của cặp B05/B06. Variant này là `refit`, chốt trong
  `_dev_official/pair_decision.json` trước khi chấm Dev.
- **Hệ post-hoc** (B05R, B08, B09) **không phải ứng viên**. Chúng được đề xuất sau khi đã xem Dev.
- **Test** không được dùng để chọn, và lựa chọn không được xem lại sau khi có kết quả Test.

## Xếp hạng trên Dev

**Nhóm không fine-tune (B01–B04, B07):**

| Hạng | ID | Phương pháp | Run | Typed F1 | CI 95% | Macro F1 |
|---|---|---|---|---|---|---|
| 1 | **B03** | few-shot truy hồi | `20261227T150646Z-s318-e23f4362-full` | **0,3168** | 0,248–0,395 | 0,308 |
| 2 | B07 | evidence-first, 2 pass | `20261227T151226Z-s318-1ea4feaa-full` | 0,2671 | 0,210–0,325 | 0,275 |
| 3 | B01 | zero-shot, temperature 0,2 | `20261227T145005Z-s318-9a95dac7-full` | 0,2601 | 0,190–0,339 | 0,307 |
| 4 | B04 | zero-shot + candidate A06 | `20261227T145437Z-s318-4f78fc09-full` | 0,2179 | 0,159–0,291 | 0,248 |
| 5 | B02 | few-shot cố định | `20261227T150308Z-s318-e68f1d6e-full` | 0,1979 | 0,143–0,258 | 0,225 |

**Nhóm fine-tune (B05, B06; variant refit):**

| Hạng | ID | Phương pháp | Run | Typed F1 | CI 95% | Macro F1 |
|---|---|---|---|---|---|---|
| 1 | **B06** | Qwen3-4B QLoRA | `20261227T151437Z-s2-0e3c11ff-full` | **0,4961** | 0,390–0,597 | 0,531 |
| 2 | B05 | ViT5-base SFT (D2) | `20261227T145123Z-s2-717a32c1-full` | 0,0000 | — | 0,000 |

**Baseline và các hệ post-hoc (không phải ứng viên):**

| ID | Vai trò | Typed F1 | CI 95% |
|---|---|---|---|
| B00 | Initial Baseline (run B0 của Phase 3.18) | 0,2500 | 0,187–0,316 |
| B05R | sửa tokenizer của B05 (post-hoc) | 0,3030 | 0,218–0,393 |
| B08 | B06 trên chunk 1.024/200 (post-hoc) | 0,4436 | 0,352–0,536 |
| B09 | B06 + pass phục hồi sự kiện (post-hoc) | 0,4961 | 0,390–0,597 |

Nếu tính cả các hệ post-hoc, B06 vẫn có typed F1 cao nhất (bằng B09, vì B09 trùng hệt B06).

## Kết quả

- **Model được chọn: B06 refit** (Qwen3-4B QLoRA). Adapter:
  `experiments/model_artifacts/experiment_b/B06_qwen3_qlora/20261227T151437Z-s2-0e3c11ff-full__refit`.
  - Paired bootstrap trên Dev (theo leakage group, 2.000 mẫu, seed 318):
    - B06 − B00 = +0,246 (CI [+0,153; +0,334]);
    - B06 − B03 = +0,179 (CI [+0,060; +0,284]).
  - Cả hai CI đều không chứa 0. Nguồn: `tables/paired_bootstrap_typed_f1.csv` của run phân tích
    `run_20261228T060046Z-nos-56d9e03e-analysis`.
- **Hệ prompting tốt nhất: B03.** B03 được chọn theo quy tắc, nhưng Dev **không tách được** B03 khỏi các hệ
  prompting khác:
  - B03 − B01 = +0,057 (CI [−0,031; +0,149]);
  - B03 − B00 = +0,067 (CI [−0,009; +0,154]).
- **Baseline: B00.** Cấu hình Initial Baseline giữ nguyên (prompt B0, temperature theo B0).

## Freeze

Frozen manifest `experiments/outputs/experiment_b/_final/frozen_evaluation_manifest.json` (kèm `.sha256`) được ghi
một lần, sau report này. Với mỗi hệ, manifest ghi:

- **Run Dev:** checksum của run, cấu hình đã resolve, seed.
- **Prompt:** sha256 từng file prompt.
- **Inference fingerprint**, kèm bản đọc được (`pinned`):
  - model và tokenizer revision, sha256 từng file;
  - runtime và vLLM;
  - decoding;
  - chunking.
- **B06:** sha256 của `adapter_model.safetensors` và `adapter_config.json`, cấu hình LoRA, hyperparameter training,
  best epoch, cùng các lần verify reload đã đạt.
- **B03:** cấu hình retrieval: encoder e5 có pin revision, k = 2, demo 0 sự kiện dùng chung, pool chỉ gồm Train
  không bị flag, loại trừ cùng leakage group, giới hạn token.
- **Chung cho mọi hệ:**
  - digest của dataset và split Test;
  - phiên bản và tham số của evaluator;
  - quy tắc chọn;
  - git HEAD và `source_tree_sha256` của mã nguồn.

Sau freeze, `test-predict` từ chối chạy nếu prompt, fingerprint hoặc artifact khác với manifest.
