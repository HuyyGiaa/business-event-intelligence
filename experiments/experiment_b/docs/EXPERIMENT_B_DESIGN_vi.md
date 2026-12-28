# Experiment B: thiết kế, audit và kế hoạch thực thi (bản 3.1: owner đã duyệt, kiểm tra trước GPU đã xong)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

- **Ngày:** 2026-12-27
- **Branch:** `research/experiment-b-event-extraction`, tách từ `main` tại `c3569a3`
- **Trạng thái:** DESIGN v3. *(Cập nhật 2026-12-28: thiết kế đã được thực hiện đầy đủ; Final Test đã chạy. Kết quả trong
  `EXPERIMENT_B_FINAL_REPORT_vi.md`. Các dòng "chưa thuê GPU / chưa chạy" bên dưới là trạng thái lúc viết thiết kế.)*
  - Owner đã duyệt ma trận B00–B07 và D1–D11 (kèm 8 điều chỉnh bắt buộc).
  - Code đã triển khai, unit test và CPU preflight đã chạy (§13).
  - **Chưa thuê GPU. Chưa chạy experiment thật. Chưa truy cập Test.**
- **Phạm vi Test:** không đọc, không đóng gói, không suy luận trên Test.
  - Audit và preflight chỉ dùng **Train** (920 bài) và **văn bản Dev** khi được ghi rõ.
  - Audit evaluator chỉ đọc artifact B0 Dev đã có từ Phase 3.18.

**Thay đổi so với bản 2 (theo các điều chỉnh bắt buộc của owner):**

1. Ma trận, nhãn, evaluator và hyperparameter giữ nguyên:
   - B05: 30 epoch, patience 4, lr 1e-4.
   - B06: 12 epoch, patience 3, lr 1e-4.
   - Một seed training là 2; seed inference Qwen là 318.
   - Code từ chối mọi config khác các giá trị này.
2. **Ngân sách worst-case thật** (§8):
   - Mỗi máy có trần giờ; worst-case = trần × giá tối đa + các khoản dự phòng ≤ credit.
   - Trước **mỗi epoch** có kiểm tra deadline trên máy.
   - Scheduler có control file và tính lại sau GPU smoke.
3. ViT5:
   - Full-document 4.096, fallback 2.048/128.
   - Tokenizer mở rộng đã audit round-trip trên toàn bộ Train.
   - Khi fallback, quy tắc target theo chunk không đưa evidence ngoài chunk vào target.
   - Không sửa evidence bằng bài gốc.
4. Qwen:
   - B06 sinh với đúng prompt, decoding và chunk plan của B01 (có test).
   - Context của cả hai pass B07 đã được audit.
5. **Quy tắc cặp refit** (§6.4b): cả B05 và B06 cùng refit trên 920 bài, hoặc cùng dùng checkpoint inner-train.
6. GPU: mặc định 3 máy, tối đa 4. Máy thứ 4 chỉ thuê khi rút ngắn thời gian mà không vượt ngân sách.
7. Tái sử dụng cấu trúc, code, quản lý artifact, `uv.lock` và scheduler của Experiment A.

> **Giới hạn của reference.** Nhãn tham chiếu của cả 1.150 bài là **prelabel do LLM sinh**, chưa được con người kiểm định độc lập. Chỉ 10 bài pilot (thuộc Train) được owner chấp nhận dạng mẫu.
> Mọi điểm số của Experiment B đo **mức đồng thuận với reference LLM**, không đo độ chính xác tuyệt đối. Mọi báo cáo phải ghi rõ giới hạn này.

Quy ước nhãn trong tài liệu:
- **[OWNER]** là quyết định của owner.
- **[ĐO]** là số đo từ file hoặc artifact.
- **[SUY RA]** là phép tính từ số đo, chưa đo trực tiếp trên B.
- **[ƯỚC LƯỢNG]** là giả định, sẽ thay bằng số đo của GPU smoke.

---

## 1. Bài toán và dữ liệu (đã freeze, không đổi)

| Hạng mục | Giá trị |
|---|---|
| Tác vụ | Document-level business event extraction tiếng Việt, multi-event, trigger-free, không có argument role |
| Input | `title` + `clean_content` |
| Output | `{"events": [{"event_type", "participants": [...], "evidence": [...]}]}` |
| Event types | earnings, business_deal, legal_regulatory, product_operations, corporate_change, other |
| Guideline | `v0.4-rev1+add1` (`experiments/annotation/guidelines/EFFECTIVE_v0.4-rev1+add1.json`) |
| Reference | `data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl`, sha `d5000038…` |
| Split | v1: 920 / 115 / 115, không chồng leakage group (`data/phase3/splits/v1/`) |
| Evaluator | `phase3.18-eval-v3`. Ngưỡng 0,5 và w 0,1 giữ nguyên; thuật toán ghép giữ nguyên |

Giữ nguyên:
- bài không có sự kiện;
- danh sách participant rỗng.

Không làm:
- gán nhãn lại;
- thêm trigger hay role;
- đổi taxonomy;
- đổi split.

---

## 2. Research questions và experimental matrix

### 2.1. Ánh xạ RQ → so sánh

| RQ | Câu hỏi | So sánh chính | Biến thay đổi |
|---|---|---|---|
| — | (Cấu hình cha, không phải RQ) | B01 vs B00 | Decoding gộp: temperature 0,7 → 0,2; presence penalty 1,5 → 0. **Không** phải ablation riêng temperature |
| RQ1a | In-context learning có giúp không? | B02 vs B01 | Thêm 3 demo cố định |
| RQ1b | Retrieval có hơn demo cố định không? | B03 vs B02 | 2 demo truy xuất thay 2 demo cố định; giữ chung demo zero-event và ngân sách token |
| RQ2 | SFT có hơn prompting không? | B06 vs B01 (cùng model, cùng prompt guideline); B05/B06 vs phương pháp prompting tốt nhất | Có fine-tune |
| RQ3 | NER của Exp A có giúp, nhất là participant? | B04 vs B01 | Thêm COMPANY candidate do A06 dự đoán (chỉ mang tính gợi ý) |
| RQ4 | Evidence-first decomposition có hơn trích xuất trực tiếp không? | B07 vs B01 | Hai pass |

### 2.2. Ma trận (không thêm biến thể)

| ID | Phương pháp | Model | Training | Cha |
|---|---|---|---|---|
| B00 | Zero-shot gốc | Qwen3-4B `1cfa9a72…` BF16, vLLM 0.35.0 | Không. **Dùng lại artifact Phase 3.18** | — |
| B01 | Zero-shot, temperature thấp | Như B00 | Không | B00 |
| B02 | Few-shot cố định, 3 demo | Như B01 | Không | B01 |
| B03 | Few-shot retrieval (1 demo zero-event chung + 2 demo truy xuất) | Như B01 + `intfloat/multilingual-e5-base` | Không | B02 |
| B04 | NER-assisted | Như B01 + prediction A06 | Không | B01 |
| B05 | ViT5 full SFT | `VietAI/vit5-base@2209a38d…` | Full SFT | — |
| B06 | Qwen3-4B QLoRA SFT | Qwen3-4B `1cfa9a72…`, base NF4 | QLoRA | B01 |
| B07 | Evidence-first, 2 pass | Như B01 | Không | B01 |

### 2.3. Seed [OWNER]

- **Một seed chính thức, một run cho mỗi cấu hình.** Không có seed thứ hai, không chọn seed theo điểm.
- Seed **2** cho training B05/B06 (giống seed chính thức của Exp A): khởi tạo LoRA, thứ tự batch, dropout.
- Seed **318** cho sampling khi sinh của mọi run Qwen, giữ đúng seed của B00 để B01–B07 so sánh được với B00.
- Seed 318 cũng dùng cho bootstrap (eval-v3).
- Hai con số đóng hai vai trò khác nhau, cố định từ trước, không phải hai seed thực nghiệm.
- Hệ quả: không ước lượng được phương sai giữa các seed. Báo cáo ghi rõ điều này.

---

## 3. Kế hoạch triển khai (file và module cụ thể)

Nguyên tắc: **tái sử dụng, không viết lại.** Danh sách code tái sử dụng đã kiểm tra trên repo (§4.3).

### 3.1. Package `experiments/experiment_b/` (uv project riêng, có `uv.lock`)

| File | Nội dung | Tái sử dụng / thay đổi |
|---|---|---|
| `pyproject.toml`, `uv.lock` | Path dependency `se363-nlp-core`, `se363-initial-baseline`, `se363-experiment-a`. Extras `cpu` / `cu126` / `vllm`, conflicts như Exp A. Thêm `sentence-transformers` (B03, chỉ local CPU) | Mẫu pyproject của Exp A |
| `configs/b00_reuse.toml` … `b07_evidence_first.toml` | Model, revision, prompt, decoding, chunking, budget, seed, `gpu_hourly_usd` | `se363_baseline.config` |
| `prompts/b01_events_v1.md` | **Byte-identical với `b0_events_v1.md`** (test kiểm SHA) | — |
| `prompts/b02_b03_fewshot_v1.md`, `b04_ner_candidates_v1.md`, `b07_pass1_v1.md`, `b07_pass2_v1.md` | Prompt mới; trích nguyên văn guideline như B0 | — |
| `src/se363_experiment_b/data.py` | Nạp dữ liệu; inner split của Train theo leakage group | `se363_experiment_a.data.load_repo`, `guard` |
| `src/se363_experiment_b/demos.py` | Chọn demo B02; retrieval B03 (cache embedding, loại cùng leakage group, giới hạn ngân sách) | — |
| `src/se363_experiment_b/ner_candidates.py` | Đọc prediction A06, kiểm `SHA256SUMS` của run, lấy COMPANY | — |
| `src/se363_experiment_b/prompting.py` | Render chat Qwen3 non-thinking, demo, candidate, Pass 1/2 | `se363_baseline.prompting.render`, `user_message`, `B0_SCHEMA` |
| `src/se363_experiment_b/runner_prompting.py` | B01–B04, B07: chunk plan, checkpoint theo chunk, resume | `se363_baseline.runner` (`plan_article`, `CheckpointStore`, `postprocess_b0`, `merge_chunk_events`) |
| `src/se363_experiment_b/decompose.py` | B07: ground evidence ở Pass 1, ghép kết quả Pass 2, log lỗi từng pass | `se363_nlp_core.evidence` |
| `src/se363_experiment_b/sft_data.py` | Cặp document → JSON cho B05/B06; audit độ dài; báo cáo độ phủ | Theo mẫu `se363_experiment_a.qwen.sft_examples` (hàm này gắn với A0, phải viết bản cho B) |
| `src/se363_experiment_b/recipes/vit5_sft.py` | B05: full SFT, dynamic padding, length-grouped batching, fallback chunk | Interface Recipe của `se363_experiment_a.training` |
| `src/se363_experiment_b/recipes/qwen_qlora_b.py` | B06: chỉ tính loss trên token assistant, val loss trên **inner-val** | `se363_experiment_a.recipes.qwen_lora` (`load_base`, `add_lora`, `merge_adapter`) |
| `src/se363_experiment_b/generate_sft.py` | B05 `generate` greedy; B06 vLLM `enable_lora` trên base BF16 | `se363_baseline.backend.VllmBackend` |
| `src/se363_experiment_b/evaluate.py` | Gọi `evaluate_b0` **không sửa**; thêm báo cáo phụ (multi-event recall từ `by_event_count`, cost) | eval-v3 |
| `src/se363_experiment_b/finalize.py`, `cli.py` | Selection, freeze, test-bundle, test-predict, test-score | Mẫu `se363_experiment_a.final_test`, `artifacts` |
| `scripts/pack_gpu_bundle.py` | Bundle chỉ Train/Dev (`test_articles: 0`), có embedding e5 và prediction A06 Dev | Mẫu Exp A |
| `vast/00–03`, `local_fetch_verify.sh`, `scheduler.py` | Chép từ Exp A, chỉnh các giá trị đang hardcode (TASKS, BUDGET, GUARD) thành config | Exp A |

Artifact:
- Output chạy: `experiments/outputs/experiment_b/<ID>/run_<ts>-<seed>-<hash>-<mode>/`.
- Weights: `experiments/model_artifacts/experiment_b/<ID>/…` (gitignored).

### 3.2. Unit test bắt buộc trước khi thuê GPU

1. Prompt B01 byte-identical với B0. Template non-thinking khớp `render()`.
2. Chunk plan của B01–B04 và B07 giống hệt plan của B00 trên mọi bài Train/Dev.
3. Không có Test id trong bất kỳ input hay bundle nào; guard khóa Test hoạt động.
4. Demo pool của B03 không có Dev/Test. Khi chạy inner-val, pool loại bài inner-val và bài cùng leakage group.
5. Ngân sách demo của B02 và B03 nằm trong cùng giới hạn. Bài mục tiêu không bao giờ bị cắt.
6. Cặp SFT: target parse được; evidence ground được trong input; bài zero-event có target `{"events": []}`.
7. Mask loss của B06 và B05: chỉ token target có loss (label −100 ở mọi chỗ khác).
8. `evaluate_b0` trên prediction B00 tái tạo **đúng** `b0_metrics.json` (regression).
9. JSON hỏng hoặc bị cắt được ghi vào `inference_failures.jsonl`, giữ toàn bộ reference trong mẫu số.
10. Tokenizer ViT5 sau khi mở rộng (D2) round-trip đúng các target JSON của Train; số excerpt còn `<unk>` được báo cáo.
11. Inner-val của B06/B05 **không phải Dev** (test kiểm danh sách id). Đây là chỗ khác A08.
12. Trước khi khởi động vLLM, VRAM giải phóng còn ≤ 0,1 GiB (bài học A08).

---

## 4. Audit dữ liệu và artifact

### 4.1. B00 (artifact Phase 3.18) [ĐO]

| Kiểm tra | Kết quả |
|---|---|
| Config `experiments/initial_baseline/configs/baseline_v1_vllm.toml` | sha `77b51023…`, khớp `run_manifest.json` |
| Prompt `b0_events_v1.md` | sha `70c576ee…`, khớp `model_config.json` |
| Model | `Qwen/Qwen3-4B@1cfa9a7208912126459214e8b04321603b3df60c`, BF16, 10 file pin theo hash |
| Decoding | temperature 0,7; top-p 0,8; top-k 20; min-p 0; presence 1,5; repetition 1,0; seed 318; max_tokens 1536; constrained JSON |
| Context / chunk | n_ctx 8192; 3000/200/64 token |
| Fingerprint | `0fcb2d17f831…` |
| `SHA256SUMS` của `data/phase3/initial_baseline/dev_vllm_bf16/` | 17/17 OK |
| Kết quả | Typed micro F1 Dev **0,250** |

**Kết luận:** dùng lại, không chạy lại trên Dev.

### 4.2. Prediction A06 cho B04 [ĐO]

| Kiểm tra | Kết quả |
|---|---|
| Artifact | `experiments/model_artifacts/experiment_a/A06_gliner_finetuned/20261225T091335Z-s2-7a45f4f5-full/` (1,1 GB, `SHA256SUMS` OK, `verification/` có reload CPU và CUDA) |
| Dev | `experiments/outputs/experiment_a/A06_gliner_finetuned/run_20261225T091335Z-s2-7a45f4f5-full/predictions/dev_predictions.jsonl`, sha `ae78006b…`, 115 bài, 1.120 COMPANY |
| Test | `experiments/outputs/experiment_a/_final/test/A06/predictions/test_predictions.jsonl` (`SHA256SUMS` OK), sinh sau freeze của Exp A |
| Train | **Không có.** A06 train trên toàn bộ Train, nên dự đoán trên Train là in-sample |

Hệ quả (D3, §10):
- B04 không có Train-only validation. B04 cũng không có tham số nào cần chọn.
- Dev của A06 đã được dùng ở Exp A để chọn epoch và chọn model, nên candidate trên Dev có thể hơi lạc quan.

### 4.3. Bài học từ Experiment A áp dụng cho B [ĐO]

Nguồn: `EXPERIMENT_A_RESULTS_REPORT_vi.md`, `EXPERIMENT_A_FINAL_REPORT_vi.md`, `data/phase3/experiment_a/campaign/`, artifact A08.

**A08 QLoRA** (`run_20261224T143632Z-s319-24767fe6-full`):
- 1.026 mẫu (chunk A0) từ 920 bài; batch 1 × accum 16; **65 step mỗi epoch**, 130 tổng; lr 2e-4.
- Train 2.232 s và 2.230 s mỗi epoch (74,4 phút tổng). Toàn run khoảng 81 phút, gồm merge và sinh Dev 140 s.
- Token mỗi mẫu: prompt p50 4.280 / max 5.062; answer p50 287 / max 1.606; tổng p50 4.620 / max 6.525.
- **Thông lượng suy ra: khoảng 2.140 token/giây** (4.776.420 token mỗi epoch / 2.231 s).
- Peak VRAM: preflight 16,75 / 18,90 GiB (allocated / reserved); lúc train **17,84 / 22,37 GiB** trên card 23,6 GiB.
- Loss: epoch 1 train 0,0796 / val 0,0360 (best); epoch 2 train 0,0188 / val 0,0368. Có dấu hiệu overfit sau epoch 1 với lr 2e-4.
- **A08 dùng Dev làm val loss.** Experiment B phải dùng inner-val của Train.
- Sự cố: gpu_smoke đầu tiên OOM ở vLLM vì kernel còn giữ khoảng 20 GiB của model train; đã sửa bằng cách giải phóng rồi kiểm VRAM. Ngoài ra `eval_seconds` = 0,0 dù có tính val loss: lỗ hổng log, chưa xác minh nguyên nhân.

**Quy trình và sự cố:**
1. Checkpoint seed 319 (A01–A04, A06) **mất khi destroy** ở đợt 1. Đợt 2 dùng cổng: export → tải → `sha256sum -c` → `SHA256SUMS` → verify reload trên CPU → mới destroy.
2. Host lỗi: kéo image > 35 phút, tải 0 MB/s, kẹt "loading" 14 phút, giá tính cả lưu trữ > 0,45 USD/giờ. Tổng khoảng 0,44 USD không ra kết quả.
3. Laptop tắt nên 2 máy ngồi rảnh khoảng 40 phút (khoảng 0,6 USD).
4. SSH trực tiếp bị ngắt khi gửi file lớn, phải dùng proxy Vast.
5. Pytest kẹt trên host nhiều nhân, phải giới hạn OMP/MKL 16 luồng.
6. Reload GPU của GLiNER không khớp tuyệt đối. Ngưỡng chấp nhận phải định nghĩa trước.
7. Ước lượng thời gian thấp hơn thực tế (A03 19 phút so với ước 12; A04 9 so với 6).

**Thời gian đo được:**
- Setup (tạo máy → task đầu): khoảng 14,5 phút mỗi máy (đợt 2).
- Tải artifact: A06 1,1 GB mất khoảng 26 phút; A04 khoảng 9,5 phút.
- Thời gian tải Qwen và cấu hình CPU/RAM của host **chưa xác minh** (không có log).

**Môi trường:**
- Image `vastai/base-image:cuda-13.2-mini-py312-2026-12-18`.
- `00_check_gpu.sh` yêu cầu ≥ 60 GB đĩa trống.
- Train: torch 2.14.1+cu126; vLLM: torch 2.14.0+cu130 + vllm 0.35.0.

### 4.4. Demo few-shot

- Pool chỉ là Train. Khi chạy inner-val, chỉ dùng inner-train.
- Loại bản ghi có cờ `ambiguity`/`data_quality` trong `record_manifest.jsonl`.
- Quy tắc tất định, viết trước:
  - demo 1: bài zero-event không có cờ, độ dài gần p50;
  - demo 2: bài ≥ 2 sự kiện, có ít nhất 2 loại khác nhau;
  - demo 3: một sự kiện có participant rỗng, hoặc có COMPANY trong evidence nhưng không phải participant (add1 A5).
- Ràng buộc chung: mỗi demo ≤ 1.600 token (bài + target), tổng ≤ 4.800 token.
- 3 article_id được trình owner trước khi thuê GPU. Văn bản và nhãn giữ nguyên.

---

## 5. Audit độ dài token (chỉ Train, 920 bài) [ĐO]

**Script và kết quả** (`experiments/experiment_b/docs/design_audit/`):
- `length_audit.py` / `length_audit_train.json`;
- `audit_a08_and_chunking.py` / `audit_a08_and_chunking_train.json`. Script này dùng chính `plan_article`, `render` và `sft_examples` của code hiện có; A08 tính lại khớp với `sft_examples.json` đã lưu.

**Tokenizer đã ghim revision:**
- Qwen3-4B `1cfa9a72…`.
- ViT5-base `2209a38d…`. Nạp bằng `tokenizers.Tokenizer`, vì `AutoTokenizer` của transformers 5.22 báo lỗi với tokenizer này.

### 5.1. Phân phối

| Token | min | mean | p50 | p90 | p95 | p99 | max |
|---|---|---|---|---|---|---|---|
| Qwen: input (title + content) | 230 | 1.222 | 1.134 | 1.905 | 2.168 | 2.847 | 4.087 |
| Qwen: target JSON | 5 | 126 | 94 | 257 | 374 | 662 | 1.044 |
| Qwen: prompt B0 sau render, mỗi request (926 request) | 2.240 | 3.225 | 3.144 | 3.908 | 4.177 | 4.857 | 5.052 |
| Qwen: chuỗi SFT B06 (prompt B0 cả bài + target) | 2.287 | 3.358 | 3.276 | 4.055 | 4.357 | 5.015 | 6.226 |
| ViT5: input (title + content + `</s>`) | 198 | 1.101 | 1.022 | 1.724 | 1.968 | 2.553 | 3.681 |
| ViT5: target JSON (+ `</s>`) | 11 | 154 | 115 | 309 | 462 | 775 | 1.280 |

**Số bài vượt từng mốc:**

| Mốc | > 512 | > 1.024 | > 2.048 | > 4.096 |
|---|---|---|---|---|
| Qwen input | 887 | 540 | 69 | 0 |
| ViT5 input | 862 | 458 | 38 | 0 |
| Prompt B0 mỗi request | 926 | 926 | 926 | 60 |

**Prompt B0:** phần cố định (system + template) là **2.002 token**. Chunk B0 (3000/200) cho **926 mẫu**; 6 bài bị chia 2 chunk.

### 5.2. Chunking ViT5

Cách đo:
- `plan_chunks` chia theo đoạn/câu bằng tokenizer ViT5.
- Tiêu đề được lặp lại ở mỗi chunk.
- "Trải nhiều chunk" nghĩa là không có chunk nào chứa trọn mọi evidence của sự kiện.

| Cửa sổ / overlap | Số mẫu | Chunk không chứa trọn sự kiện nào | Sự kiện trải nhiều chunk (trên 1.301) | Excerpt không nằm trọn trong chunk nào |
|---|---|---|---|---|
| 512 / 64 | 2.639 | 1.717 | 75 | 0 |
| 1.024 / 128 | 1.440 | 628 | 19 | 0 |
| **2.048 / 128 (fallback)** | **958** | **193** | **1** | 0 |
| **4.096 (full-document)** | **920** | — | **0** | 0 |

### 5.3. Vocabulary ViT5 (BLOCKER đã có phương án, D2)

- Không có token cho `{` `}` `<` `|` `#` `=` `$` `“` `”` `–` `—` `€` `₫` (tất cả thành `<unk>`).
- Xuống dòng bị chuẩn hóa thành khoảng trắng; `…` thành `...`.
- Văn bản Train có 1.970 `<unk>` trên khoảng 1,01 triệu token. Nhiều nhất: `“` 712, `”` 709, `–` 352, `{` 56, `’` 43, `‘` 22.
- 88/1.753 excerpt evidence của Train (5,0%) chứa ký tự `<unk>`.

### 5.4. Hệ quả cho cấu hình

**Qwen:**
- Target dài nhất 1.044 < max_tokens 1.536, nên giữ 1.536.
- B06 có chuỗi dài nhất 6.226 ≤ 8.192, nên không cắt và không cần chunk.

**B02 và B03:**
- Prompt dài nhất khoảng 2.002 + 4.800 (demo) + 3.100 (chunk) + 1.536 (output) ≈ 11.400 token, nên dùng max_model_len 16.384.
- Chunk plan không đổi, vì budget = min(3.000, phần còn trống) vẫn là 3.000.

---

## 6. Cấu hình training và inference

### 6.1. Validation chỉ trên Train (grouped)

- **Inner split:** chia Train theo leakage group thành inner-train khoảng 80% (khoảng 736 bài) và inner-val khoảng 20% (khoảng 184 bài).
  - Dùng thuật toán và hàm chi phí của `experiments/dataset_split`, seed 2, có manifest.
  - Số chính xác chỉ có sau khi chạy.
- **Dùng inner-val cho:** early stopping và chọn epoch của B05/B06; preflight JSON, độ phủ và ngân sách của B02/B03/B07.
  - Không có hyperparameter search.
  - Inner-val **không** dùng để chọn biến thể prompt.
- **Refit lên 920 bài:** có điều kiện ngân sách (D7, §10).
- **Dev** chỉ dùng để so sánh chính thức và chọn hệ cho Test.

### 6.2. Qwen prompting (B01–B04, B07)

| Tham số | B00 | B01, B04, B07 | B02, B03 |
|---|---|---|---|
| Model / revision / dtype | Qwen3-4B `1cfa9a72…` BF16 | Giống | Giống |
| temperature / top-p / top-k / min-p | 0,7 / 0,8 / 20 / 0 | **0,2** / 0,8 / 20 / 0 | Giống B01 |
| presence / repetition penalty | 1,5 / 1,0 | **0** / 1,0 | Giống B01 |
| seed / max_tokens / constrained JSON | 318 / 1.536 / có | Giống | Giống |
| max_model_len | 8.192 | 8.192 | **16.384** (sai khác được ghi lại) |
| Chunk | 3000/200/64 | Plan giống hệt | Plan giống hệt |

**B03 retrieval:**
- Model `intfloat/multilingual-e5-base`, snapshot `d128750597153bb5987e10b1c3493a34e5a4502a` (đã có trong cache local).
- Input embedding = `"query: " + title + "\n" + clean_content`, cắt ở 512 token của e5. Chỉ khóa truy xuất bị cắt.
- Cosine trên embedding đã chuẩn hóa L2. Tính trên CPU local, có cache kèm SHA. Không dùng vector database.
- Loại: bài cùng leakage group, demo zero-event chung, và (khi chạy inner-val) mọi bài inner-val.
- Chọn 2 ứng viên có cosine cao nhất **trong số các ứng viên thỏa giới hạn token**.

**B04:**
- COMPANY candidate duy nhất theo thứ tự xuất hiện.
- Prompt nói rõ danh sách chỉ để gợi ý, có thể thiếu hoặc sai. Danh sách participant rỗng vẫn hợp lệ.

**B07:**
- Pass 1: `{"candidates": [{"evidence": [...]}]}`.
- Pass 2: nhận toàn bài cùng candidate đánh số, trả schema B0, được loại candidate.
- max_tokens 1.536 mỗi pass.
- Log: recall evidence của Pass 1 (detection matching với type giả, chỉ để chẩn đoán), số candidate bị loại, lỗi grounding, token và thời gian của từng pass.

### 6.3. B05: ViT5-base full SFT [OWNER: full-document 4.096, dynamic padding, fallback 2.048/128]

| Tham số | Giá trị |
|---|---|
| Revision | `VietAI/vit5-base@2209a38d735ede63e88f5aa52bcdc11a05a37b85` (MIT). Chỉ có `pytorch_model.bin`; nạp bằng `weights_only=True` |
| Tokenizer | Mở rộng theo D2: thêm `{`, `}` và các ký tự `<unk>` thường gặp ở Train (`“ ” – ’ ‘`). Resize embedding; token mới khởi tạo bằng trung bình embedding |
| Input (chính) | **Full-document, tối đa 4.096 token.** Train max 3.681, nên không bài nào bị cắt |
| Padding / batching | **Dynamic padding** theo batch. Gom batch theo độ dài với ngân sách token mỗi batch, xác định bằng GPU preflight. Không pad cố định lên 4.096 |
| Target | Tối đa 1.536 token (Train max 1.280) |
| Precision / gradient checkpointing | BF16 / có |
| Optimizer / LR | AdamW, 1e-4, warmup 5%, linear decay, max_grad_norm 1,0 |
| Epoch / early stopping | **Tối đa 30, patience 4** [OWNER]. Chọn theo **val loss trên inner-val** (D8); log typed F1 trên inner-val ở checkpoint được chọn |
| Decoding | Greedy, `num_beams` 1, `max_new_tokens` 1.536 |
| Seed | 2 |
| JSON hỏng | Ghi vào `inference_failures.jsonl`; bài vẫn nằm trong mẫu số |

**GPU preflight của B05** (trên batch dài nhất, input 3.681 token):
- đạt nếu reserved VRAM ≤ 22 GiB, không có NaN/inf, và có ≥ 1 optimizer step với gradient khác 0;
- và thời gian mỗi epoch dự kiến ≤ 15 phút (để nằm trong ngân sách, §8).

**Fallback** (khi preflight không đạt):
- Chunk **2.048 / 128**: 958 mẫu, 193 chunk có target rỗng, 1 sự kiện trải 2 chunk.
- Target của mỗi chunk = các sự kiện có toàn bộ evidence nằm trong chunk.
- Sự kiện trải nhiều chunk được gán cho chunk chứa nhiều evidence nhất; trường hợp này được log.
- Suy luận theo chunk, rồi gộp bằng `merge_chunk_events` của B0.
- Việc chuyển sang fallback được ghi trong run manifest và báo cáo, không cần owner duyệt lại.

**Rủi ro:** checkpoint có `n_positions` 512; relative attention dùng `max_distance` 128 bucket. Chạy 4.096 token là hợp lệ về kỹ thuật, nhưng chất lượng ở độ dài này chưa được kiểm chứng.

### 6.4. B06: Qwen3-4B QLoRA

| Tham số | Giá trị |
|---|---|
| Base / quantization | `1cfa9a72…`, NF4 double quant, compute BF16 |
| LoRA | r 16, alpha 32, dropout 0,05; target `q/k/v/o/gate/up/down_proj` (giống A08) |
| LR / optimizer | 1e-4 (A08 dùng 2e-4); AdamW; warmup 5%; linear decay; max_grad_norm 1,0 |
| Epoch / early stopping | **Tối đa 12, patience 3** [OWNER]. Chọn theo val loss trên **inner-val**; log typed F1 trên inner-val ở epoch tốt nhất |
| Batch / max_seq_len | 1 × grad_accum 16 / 8.192 (không cắt; max 6.226) |
| Prompt | System = prompt B0, user = bài, assistant = JSON reference; non-thinking |
| Loss | Chỉ trên token assistant (JSON + `<|im_end|>`) |
| Inference chính thức | vLLM BF16 base + LoRA adapter (`enable_lora`, `max_lora_rank` 16), decoding giống B01. Fallback: merge vào BF16 như A08, có ghi lại |
| VRAM tham chiếu | A08: 22,37 GiB reserved ở 6.525 token. B06 dài nhất 6.226, nên dư địa rất ít; preflight trên chuỗi dài nhất |
| Checkpoint | `last.pt` mỗi epoch, `best.pt` khi cải thiện; **adapter export và tải về trước khi destroy** |

### 6.4b. Refit và quy tắc cặp B05/B06 [OWNER, chốt trước khi chạy]

- **Mỗi máy SFT**, sau inner run:
  - Refit chỉ khi inner run hoàn thành (không bị guard dừng) và có best epoch.
  - Phải vừa deadline: `best_epoch × epoch dài nhất đã đo × (920 / số example inner) + tail`.
  - Quyết định này dựa **chỉ trên ngân sách và best epoch**, ghi vào `metrics/refit_decision.json` **trước** khi sinh Dev.
- **Refit:** train lại từ base trên 920 bài, đúng `best_epoch` epoch, lấy epoch cuối. Guard vẫn kiểm tra trước mỗi epoch refit.
- **Phối hợp:** khi một bên không refit được, scheduler ghi `allow_refit=false` cho cả hai bên.
- **Dev predictions:** mỗi run sinh Dev cho model inner-train, và cho model refit nếu refit hoàn thành. Run **không chấm** Dev của B05/B06 trên máy; chỉ chấm inner-val để chẩn đoán.
- **Chọn cặp chính thức** (`se363-exp-b score-sft-pair`):
  - Chạy local, chỉ đọc `sft_pair_status.json` của hai run.
  - Cả hai refit hoàn thành thì dùng cặp **refit**; nếu không thì dùng cặp **inner-train**.
  - Quyết định ghi một lần (`_dev_official/pair_decision.json`), **sau đó** mới chấm Dev, và chỉ chấm cặp chính thức.
  - Prediction Dev của variant còn lại vẫn nằm trong run package, không được chấm hay báo cáo.

### 6.5. Test (sau freeze)

- Quy tắc chọn, chốt trước khi chạy: typed micro F1 trên Dev.
  - hệ không fine-tune tốt nhất trong B01–B04, B07;
  - hệ fine-tune tốt nhất trong B05, B06.
- Trình tự: freeze manifest → Test bundle (chỉ văn bản) → predict → score local.
- Đúng 3 hệ:
  - B00 (chạy B0 trên Test một lần, cùng fingerprint);
  - hệ không fine-tune tốt nhất;
  - hệ fine-tune tốt nhất.
- B04 trên Test dùng prediction A06 trên Test, đã có sẵn.

---

## 7. Kế hoạch Vast.ai [OWNER: mặc định 3, tối đa 4 RTX 4090 song song]

**Quy trình:** theo `experiments/experiment_b/vast/README_vi.md`, chép từ Exp A và điều chỉnh:
1. Build asset và bundle (chỉ Train/Dev). `pack_gpu_bundle.py` từ chối đóng gói nếu thấy Test id hoặc chuỗi giống token.
2. Upload và kiểm sha256.
3. `00_check_gpu`, `01_setup_env --train/--vllm`, `02_prepare_models qwen|vit5` (kiểm sha256 hoặc git-blob của từng file đã pin).
4. `scheduler.py add-instance ... ROLE`: ghi **deadline = giờ khởi động máy + trần giờ của role** lên máy.
5. `scheduler.py run`: giao task. Mỗi task chạy `03_run_task.sh`: gpu_smoke → full, đóng gói run và artifact.
6. Tải về và kiểm checksum (`local_fetch_task.sh`).
7. Chỉ destroy khi mọi task của role đã COMPLETED, rồi xác nhận trên Vast.

| Máy (role) | Việc | Trần giờ |
|---|---|---|
| GPU-1 `gpu1_qwen_sft` | B06: inner run → refit (nếu đủ điều kiện) → export adapter → giải phóng GPU → sinh inner-val/Dev bằng vLLM LoRA | 4,40 |
| GPU-2 `gpu2_vit5` | B05: preflight 4.096 (hoặc 2.048/128) → inner run → refit (nếu đủ điều kiện) → export → sinh inner-val/Dev | 4,10 |
| GPU-3 `gpu3_prompting` | B01 → B04 → B02 → B03 → B07 (inner-val + Dev; B04 chỉ Dev) | 1,50 |
| GPU-4 `gpu4_spare` | Mặc định không thuê. Chỉ thuê để thay máy lỗi (từ khoản dự phòng), hoặc khi owner thấy rút ngắn được thời gian mà worst-case vẫn ≤ credit | 0 |

**Không destroy** khi còn artifact chưa tải hoặc chưa kiểm checksum. Máy vượt trần quá 15 phút chỉ tạo ALERT; owner quyết định sau khi đã có artifact.

---

## 8. Dự toán chi phí (bản 3: worst-case thật)

**Nguyên tắc** [OWNER]:
- Worst-case phải là worst-case thật: mọi máy chạy **tới trần giờ** với **giá tối đa** 0,461 USD/giờ, cộng các khoản dự phòng.
- Tổng ≤ credit 5,4324 USD. Không nạp thêm tiền.
- Trần giờ đã gồm setup, GPU smoke, validation, inference, export, đóng gói và download (phần "tail" trong config từng run).
- Phép kiểm tra là `se363-exp-b budget`, kèm unit test `test_worst_case_plan_within_credit`.

| Khoản | Giờ | USD (× 0,461) |
|---|---|---|
| GPU-1 B06 (trần) | 4,40 | 2,0284 |
| GPU-2 B05 (trần) | 4,10 | 1,8901 |
| GPU-3 prompting (trần) | 1,50 | 0,6915 |
| **Dev campaign, worst-case** | **10,00** | **4,6100** |
| Dự phòng Test (1 máy sau freeze) | | 0,4000 |
| Dự phòng thay máy lỗi | | 0,2500 |
| **Tổng worst-case** | | **5,2600** |
| Credit | | 5,4324 |
| **Dư** | | **0,1724** |

**Ba lớp bảo vệ:**
1. **Trên máy, trước mỗi epoch** (`EpochGuard`, cả inner run lẫn refit): chỉ chạy epoch mới khi `giờ hiện tại + thời gian epoch dự kiến + tail ≤ deadline`.
   - Thời gian epoch dự kiến lấy bằng epoch dài nhất đã đo × 1,05.
   - Trước epoch đầu tiên dùng worst-case trong config: B05 15 phút (bằng ngưỡng preflight, **không** dùng 8 phút như bản 2); B06 25 phút.
   - Lớp này vẫn chạy khi laptop ngủ hoặc mất kết nối.
   - Mỗi quyết định được ghi vào `logs/budget_guard.jsonl` và `training_summary_*.json`.
2. **Scheduler, mỗi 2 phút:** tính chi đã tiêu, cộng mọi máy đang sống chạy tới deadline, rồi ghi `control.json` lên máy.
   - `allow_new_epoch=false` khi dự kiến vượt guard 4,40 USD, hoặc khi credit còn lại không đủ dự phòng Test.
   - `allow_refit=false` cho cả hai máy SFT khi một bên không refit được.
   - Control file cũ quá 15 phút thì bị bỏ qua; khi đó guard deadline vẫn áp dụng.
3. **Tính lại bằng throughput thật sau GPU smoke:**
   - B05: preflight đo giây/batch trên dữ liệu inner-train thật (8 batch) → số phút/epoch ước tính → số epoch còn vừa trước deadline, ghi vào `metrics/budget_recheck.json`. Fallback 2.048/128 nếu > 15 phút/epoch.
   - B06: epoch 1 đo thật; guard dùng số đo đó từ epoch 2 trở đi.
   - Báo cáo cuối ghi chi phí thật theo `dph_total` × uptime.

**Hệ quả** [SUY RA]: trần giờ giới hạn số epoch tối đa thực tế.
- B06: khoảng 3,3 giờ cho training trong trần → khoảng 9 epoch inner nếu 21 phút/epoch.
- B05: khoảng 3,0 giờ → khoảng 11 epoch nếu 15 phút/epoch, hoặc khoảng 22 epoch nếu 8 phút/epoch.
- max_epochs 30/12 vẫn giữ nguyên làm trần. Early stopping (patience 4/3) kỳ vọng dừng trước giới hạn ngân sách.
- Nếu guard dừng trước, run ghi `stopped_by_budget`, dùng checkpoint có val loss tốt nhất tính tới lúc đó, và **không refit** (cả hai bên dùng inner-train, §6.4b).
- **Không thể** đồng thời bảo đảm 12 epoch B06 + 30 epoch B05 + refit cả hai trong credit hiện có.

**Kỳ vọng** [ƯỚC LƯỢNG, thay bằng số đo sau GPU smoke]:
- B06 dừng khoảng epoch 6 (2,1 giờ).
- B05 dừng khoảng epoch 15 (2–3,75 giờ).
- Prompting khoảng 0,75 giờ.
- Tổng Dev khoảng 7–9 giờ GPU, tức **3,2–4,1 USD**, chưa tính refit. Refit chỉ chạy khi vừa trần của cả hai máy.

---

## 9. Audit tương thích evaluator

| Kiểm tra | Kết quả |
|---|---|
| API | `evaluate_b0(predictions, references, articles, article_ids, ev, groups)` nhận output dạng `postprocess_b0` |
| Áp dụng B01–B07 | Cùng định dạng output, nên evaluator dùng nguyên bản |
| Inner-val | Chạy được (`article_ids` tùy ý; guard chỉ khóa Test) |
| Metric có sẵn | Typed P/R/F1 micro/macro/per-type; detection; matched type accuracy; participant (matched và end-to-end); evidence token; grounding exact/normalized/ungrounded; zero-event FP; event count MAE; bootstrap theo leakage group; `by_event_count` |
| Multi-event recall | Lấy từ `by_event_count` (bin 2 và ≥ 3); báo cáo phụ |
| Runtime, cost | `system_metrics` (inference); `training_summary.json` theo mẫu Exp A (training) |
| Hạn chế | Chỉ ghép theo evidence (EDA: 9/20 ứng viên cùng sự kiện nhưng evidence khác). Không sửa |

---

## 10. Quyết định D1–D11 (đề xuất chốt, owner xác nhận khi review)

| ID | Vấn đề | Quyết định | Cơ sở |
|---|---|---|---|
| D1 | Độ dài input B05 | **[OWNER]** Full-document 4.096 + dynamic padding. Fallback 2.048/128 nếu không qua GPU preflight (tiêu chí §6.3) | §5.2: 4.096 phủ 920/920 bài; 2.048/128 chỉ tách 1/1.301 sự kiện |
| D2 | Vocabulary ViT5 | Thêm `{ } “ ” – ’ ‘` vào tokenizer và resize embedding; giữ target JSON. **Không** khôi phục evidence sau khi sinh; excerpt còn `<unk>` tính là ungrounded như mọi excerpt khác | Giữ đúng JSON contract; không tạo định dạng output riêng (ngoài phạm vi); không làm đẹp điểm grounding |
| D3 | B04 không có Train-only validation; Dev của A06 đã dùng ở Exp A | Chấp nhận, ghi rõ trong báo cáo | B04 không có tham số cần chọn |
| D4 | max_model_len 16.384 cho B02/B03 | Chấp nhận, ghi là sai khác | Chunk plan không đổi (test §3.2 mục 2) |
| D5 | Ngân sách demo | Mỗi demo ≤ 1.600 token, tổng ≤ 4.800, áp dụng cho cả B02 và B03 | §5.1: ứng viên zero-event p50 khoảng 1.286; multi-event (bài + target) p50 khoảng 1.446 |
| D6 | Model embedding B03 | `intfloat/multilingual-e5-base` @ `d1287505…`, chạy CPU local | Nhẹ, đa ngôn ngữ, đã có trong cache |
| D7 | Refit lên 920 bài | **Có điều kiện, refit cả hai hoặc không refit cả hai.** Sau khi cả hai inner run xong, refit B05 và B06 chỉ khi đã chi + dự toán refit (theo thời gian epoch đo được) + 0,55 dự phòng ≤ 5,4324 USD. Nếu không đạt: dùng model inner-train, báo cáo số bài train thực tế | Giữ so sánh B05/B06 công bằng; kỳ vọng có refit 4,85 USD ≤ trần |
| D8 | Tiêu chí early stopping | **[OWNER]** max epoch 30/12, patience 4/3. Cả hai chọn theo **val loss trên inner-val**; typed F1 trên inner-val được log ở checkpoint được chọn | Sinh mỗi epoch cho tới 30 epoch tốn kém và không dự toán được; thống nhất với A08 |
| D9 | Trần ngân sách | **[OWNER]** Tổng ≤ 5,4324 USD. Dev campaign 4,88; guard 3,90; Test và thay máy 0,55 | §8 |
| D10 | 3 demo B02 | Chọn bằng quy tắc tất định (§4.4). Owner duyệt 3 article_id trước khi thuê GPU | Cổng duyệt, không phải quyết định mở |
| D11 | B00 trên Test | Chạy B0 trên Test một lần sau freeze, cùng fingerprint | B00 là mốc bắt buộc trên Test |

**Trạng thái bản 3:** owner đã duyệt D1–D11 ngày 2026-12-27 với các điều chỉnh sau:
- **D7** thay bằng quy tắc cặp §6.4b.
- **D9** thay bằng worst-case theo trần giờ §8: Dev 4,61 + Test 0,40 + thay máy 0,25 = 5,26 USD ≤ 5,4324; guard 4,40.
- **D10:** 3 demo B02 nằm ở §13.3, chờ owner duyệt cùng CPU preflight.

---

## 11. Rủi ro và giả định

**Rủi ro:**
- **Chi phí của B05 là giả định**, chưa có số đo ViT5 trên GPU. Bản 3 kiểm soát bằng:
  - guard dùng 15 phút/epoch (hoặc số đo preflight × 1,2) trước epoch đầu;
  - cổng preflight ≤ 15 phút/epoch;
  - `budget_recheck.json` sau khi đo trên GPU.
- **Trần giờ có thể cắt số epoch** trước max_epochs 30/12 (§8). Khi đó không refit, cả hai dùng inner-train.
- **Trọng số ViT5 chưa được tải và chưa load thử** (khoảng 900 MB, chưa xin phép tải). Smoke B05 dùng T5 tí hon khởi tạo ngẫu nhiên từ `config.json` thật. Bước `02_prepare_models.sh vit5` kiểm sha256 đã pin.
- **Normalizer NFKC của ViT5** đổi một số ký tự (`²→2`, `³→3`, `₃→3`, `…→...`) và xóa ký tự zero-width; khoảng 1 % target Train bị ảnh hưởng (§13.4). Không sửa; excerpt nào vì vậy không ground được sẽ tính là ungrounded.
- **VRAM của B06 sát giới hạn**, theo tham chiếu A08 (22,37 GiB reserved).
- **ViT5 ở 4.096 token** có thể kém do checkpoint pretrain ở 512.
- **Presence penalty 0** có thể làm tăng lặp hoặc truncation ở B01. Truncation được log, không che.
- **vLLM LoRA** có thể không tương thích. Fallback: merge vào BF16.
- **Thống kê:** Dev chỉ 115 bài (B0 có CI ±0,065), một seed, không có paired test. Báo cáo không tuyên bố khác biệt có ý nghĩa thống kê.
- **Máy chủ Vast có thể lỗi.** Đã có máy GPU-4 dự phòng và khoản 0,55 USD.

**Giả định:**
- Giá RTX 4090 ≤ 0,461 USD/giờ (đã gồm lưu trữ).
- vLLM 0.35.0 và bitsandbytes 0.51.0 giữ như Exp A.
- Credit không đổi cho tới lúc chạy. Kiểm tra ngày 2026-12-27: 5,4324 USD, 0 instance.

---

## 12. Việc tiếp theo (sau khi owner duyệt CPU preflight)

1. Owner duyệt:
   - kết quả CPU preflight §13;
   - 3 demo B02;
   - inner split;
   - dự toán §8.
2. Đóng gói bundle Train/Dev và thuê **3** RTX 4090 (≤ 0,461 USD/giờ). Đăng ký từng máy với role của nó.
3. Chạy theo §7. Sau GPU smoke, đọc `budget_recheck.json` và epoch 1 của B06. Nếu dự toán vượt trần thì dừng và báo owner.
4. Tải về, kiểm checksum, destroy. Chạy `score-sft-pair` và bảng so sánh Dev. Owner chọn hệ thống; freeze.
5. Viết lệnh Test (freeze, bundle Test, predict, score), trình owner, rồi chạy Test một lần trên 1 máy (§6.5).

---

## 13. Triển khai và CPU preflight (bản 3) [ĐO, 2026-12-27]

Báo cáo đầy đủ: `data/phase3/experiment_b/preflight/cpu_preflight_v1.json` (local, không version).
- `test_opened: false`.
- Chỉ đọc Train, văn bản Dev và prediction A06 trên Dev.

### 13.1. Code

- Package `experiments/experiment_b`: `uv.lock` dựng từ lock của Exp A. Phiên bản giữ nguyên; chỉ thêm scikit-learn, joblib, threadpoolctl, narwhals (dependency của `se363-dataset-split`).
- Tái sử dụng từ Exp A:
  - `Run` (manifest, SHA256SUMS, package);
  - `config.load` (profile smoke / gpu_smoke / full);
  - loader dữ liệu, bundle Train/Dev;
  - `LoraRecipe`, `load_base`, `add_lora`;
  - `gpu.memory_probe`;
  - `write_sums` / `check_sums`;
  - script Vast và mẫu scheduler.
- Lệnh `se363-exp-b`:
  - `build-assets`, `preflight-cpu`, `budget`;
  - `run <ID> --profile`;
  - `bundle`, `import-b00`, `score-sft-pair`, `check-artifact`.
- Không có lệnh nào đọc Test.
- **Sai khác so với Exp A:** chạy bằng CLI thay vì notebook (Exp A thực thi notebook trên máy). Lý do: một task gồm nhiều giai đoạn (preflight, inner, refit, sinh) và cần resume.

### 13.2. Unit test

- `uv run --locked --extra cpu pytest`: **35/35 đạt**. Ruff: đạt.
- Các nội dung được kiểm tra:
  - prompt B01 trùng byte với B0;
  - B07 pass 1 giữ nguyên phần guideline B0;
  - hyperparameter cố định (config khác bị từ chối);
  - cấm `SE363_SEED`;
  - B06 sinh với đúng request của B01 (cùng prompt, cùng schema, cùng chunk plan);
  - chunk plan của 115 bài Dev trùng B00 (115/115);
  - evaluator tái tạo đúng `b0_metrics.json` từ prediction B00;
  - bài lỗi vẫn ở trong mẫu số;
  - Test bị khóa;
  - inner split là phân hoạch của Train, không group nào nằm ở cả hai phía, không giao với Dev;
  - asset không chứa Test id và không bị ghi đè;
  - demo B02 và retrieval B03: nguồn đúng pool, không cùng group, không tự làm demo cho chính mình, đúng ngân sách token;
  - target chunk không chứa evidence ngoài chunk;
  - loss mask chỉ phủ phần trả lời;
  - round-trip tokenizer ViT5 trên toàn bộ Train;
  - giải phóng GPU trước khi sinh;
  - worst-case ngân sách ≤ credit;
  - guard: deadline, control file, control file cũ, chặn refit.

### 13.3. Inner split và demo B02

**Inner split** (seed 2, hill climb grouped theo hàm mục tiêu Phase 3.17, 20.000 vòng, cost 0,1211):

| | Bài | Sự kiện | Bài 0 sự kiện | Bài nhiều sự kiện | Sự kiện thiếu participant |
|---|---|---|---|---|---|
| inner-train | 736 | 1.044 | 127 | 199 | 310 |
| inner-val | 184 | 257 | 31 | 51 | 87 |

- Mỗi nguồn báo đóng góp 147/148 bài vào inner-train và 36/37 vào inner-val.
- Tỉ lệ từng loại sự kiện gần 80/20.
- 853 group, không group nào nằm ở cả hai phía.
- SHA-256 danh sách id: inner-train `70fbee7c…`, inner-val `9cc2824d…`, Train `fad287a3…`.

**3 demo B02** (từ inner-train, bỏ bài bị cờ review; pool 614 bài; median 1.268 token):

| # | Vai trò | article_id | Sự kiện | Token (bài + target) |
|---|---|---|---|---|
| 1 | Không có sự kiện | `889d347fac1d…` | 0 | 1.274 |
| 2 | Nhiều loại sự kiện | `6952d121775b…` | 3 (business_deal, corporate_change, product_operations) | 1.270 |
| 3 | Sự kiện không có participant | `69068cafd64f…` | 1 (other, 0 participant) | 1.266 |

- Tổng 3.810 token ≤ 4.800.
- Ba demo thuộc ba group khác nhau.

**B03:**
- Retrieval tính sẵn trên CPU (e5-base, tokenizer XLM-R).
- Demo theo bài: Dev p50 3.578 / max 4.375 token; inner-val p50 3.620 / max 4.323.
- Cosine của demo gần nhất: p50 khoảng 0,92.
- 0 vi phạm group, 0 bài tự làm demo cho chính mình, 0 demo lấy từ inner-val khi chạy trên inner-val.

**B04:** 1.120 mention COMPANY của A06 trên 115 bài Dev; 25 bài không có ứng viên. SHA-256 file nguồn `ae78006b…` đã kiểm.

### 13.4. Tokenizer ViT5 (mở rộng) trên 920 bài Train

| Chỉ số | Kết quả |
|---|---|
| Ký tự thêm vào | 22 (gồm `{ } “ ” – ’ ‘ \ @ #`…); vocab 36.096 → 36.118 |
| `<unk>` trong input | 1.970 (bản gốc) → **0** |
| `<unk>` trong target | **0** |
| Target là JSON hợp lệ sau decode | **920/920** |
| Số sự kiện, event_type, participant giữ nguyên | 920/920; 1.301/1.301; **1.334/1.334** participant |
| Target trùng khớp từng ký tự | 911/920; 9 bài còn lại chỉ khác do normalizer NFKC của ViT5 (`²→2` ×4, `³→3` ×3, `₃→3`, xóa U+200B và U+200F) |
| Excerpt giữ nguyên | 1.743/1.753; 10 excerpt ở 9 bài trên |
| Excerpt còn ground được sau round-trip | 1.743/1.753 (99,4 %) |
| Đoạn văn không có ký tự thêm: tokenize giống hệt bản gốc | 14.057/14.057 |
| Input khớp nếu bỏ qua khoảng trắng | 770/920. Normalizer đổi xuống dòng thành dấu cách, `…→...` và NFKC; input chỉ đi vào encoder |

- Không sửa evidence sau decode, không khôi phục từ bài gốc [OWNER].
- 10 excerpt bị NFKC đổi sẽ tính là ungrounded nếu model sinh đúng như target.

**Độ dài:**
- Full-document 4.096 phủ 920/920 bài Train (source max 3.681, target max 1.279) và 115/115 bài Dev (max 3.520).
- Khi dùng 4.096: không mất sự kiện hay excerpt nào.
- Fallback 2.048/128:
  - 958 example;
  - 2 sự kiện bị tách qua hai chunk;
  - 38 chunk có target rỗng;
  - 0 sự kiện hoặc excerpt bị bỏ.
- Dynamic padding: số batch inner-train mỗi epoch là 146 / 74 / 40 với batch 8k / 16k / 32k token. Padding ở 16k chỉ +1,5 %.

### 13.5. Context Qwen (prompt + 1.536 token output)

| Phương pháp | n_ctx | Max inner-val | Max Dev | Vừa n_ctx? |
|---|---|---|---|---|
| B01 / B06 | 8.192 | 6.540 | 6.570 | có |
| B02 | 16.384 | 10.380 | 10.410 | có (không vừa 8.192) |
| B03 | 16.384 | 9.993 | 10.703 | có (không vừa 8.192) |
| B04 | 8.192 | — | 6.732 | có |
| B07 pass 1 | 16.384 | 6.511 | 6.541 | có |
| B07 pass 2 (worst-case: khối ứng viên 1.536 token) | 16.384 | 8.128 | 8.158 | có. Vừa 8.192 nhưng chỉ dư 34 token, nên giữ 16.384 |

- **Chunk plan:** mọi phương pháp dùng chunk plan B0. Trên Dev, 115/115 bài trùng B00; có 2 bài được chia chunk.
- **SFT B06:**
  - 740 example inner-train và 186 inner-val, mỗi chunk B0 một example. Độ dài max 5.520 ≤ 8.192, không cắt.
  - 0 sự kiện bị bỏ; 6 + 2 chunk có target rỗng.
  - Ước tính từ throughput A08 (2.140 token/s): 19,3 phút/epoch inner-train (+1,6 phút val), 24,2 phút/epoch khi refit.

### 13.6. Smoke CPU (không phải kết quả)

- **B01, B02, B03, B04, B07:** backend scripted, tokenizer Qwen thật, 3 bài. Chạy hết pipeline: dựng prompt, chunk plan, sinh, hậu xử lý, chấm, đóng gói.
- **B05:** T5 tí hon khởi tạo ngẫu nhiên, tokenizer mở rộng thật. Đi qua: preflight 4.096, `budget_recheck`, inner, quyết định refit, refit, export, sinh inner-val và Dev, trạng thái cặp, package.
  - Artifact đạt `check-artifact` và load lại được (vocab 36.118).
  - Package không chứa checkpoint.
- **B06:** Qwen tí hon, không quantization. Đi qua: inner, quyết định refit, giải phóng GPU, refit, export adapter, sinh bằng backend scripted.

### 13.7. Vấn đề còn tồn tại

1. **Trọng số ViT5 chưa tải** (`pytorch_model.bin`, sha256 đã pin). Chưa load thử model thật và chưa đo throughput, nên B05 dựa hoàn toàn vào GPU preflight.
2. **Tokenizer cho e5:** snapshot e5 trong cache không có file tokenizer, nên đang dùng tokenizer XLM-R base (vocab 250.002, khớp). Đây là giả định có cơ sở (e5-base được fine-tune từ XLM-R), nhưng chưa đối chiếu với tokenizer chính thức của e5.
3. **vLLM + LoRA và bitsandbytes chưa chạy thật** (chỉ chạy được trên GPU). GPU smoke sẽ kiểm tra. Fallback: merge adapter vào BF16.
4. **Trần giờ có thể cắt max_epochs** (§8).
5. **Lệnh giai đoạn Test chưa viết** (freeze, bundle Test, predict, score), theo đúng nguyên tắc chỉ viết sau khi chọn hệ thống trên Dev.
6. **B04 không có validation trên Train** (D3).
7. **Normalizer NFKC của ViT5** (§13.4).
8. **Lỗi `eval_seconds=0` ở A08** do Exp A tính val loss ngoài bộ đếm giờ. Trainer của B đo `val_seconds` riêng cho từng epoch và đưa vào thời gian epoch của guard.

## 14. Kiểm tra trước khi thuê GPU (bản 3.1) [ĐO, 2026-12-27]

Owner đã duyệt bản 3, hyperparameter, inner split, 3 demo B02 và ma trận B00–B07. Bảng dưới là 5 kiểm tra owner yêu cầu trước khi thuê GPU.

| # | Kiểm tra | Kết quả |
|---|---|---|
| 1 | Trọng số ViT5 `VietAI/vit5-base@2209a38d…` | Tải `pytorch_model.bin`, SHA-256 khớp pin. Load trên CPU: 225,97 triệu tham số, 36.096 hàng embedding gốc giữ nguyên sau khi resize lên 36.118. Forward và backward trên 2 bài Train cho loss hữu hạn, `generate` chạy. **Đạt.** |
| 2 | Tokenizer e5 chính thức (`intfloat/multilingual-e5-base@d1287505…`) | 4 file khớp digest. So với XLM-R: vocab 250.002 bằng nhau, ids trùng trên 1.035/1.035 bài (cả khi cắt 512 lẫn khi không cắt). Embedding tính lại bằng tokenizer chính thức lệch so với cache **0,0**, nên không tính lại cache. **Đạt.** |
| 3 | Article ID trong cache và bundle | Cache embedding có **1.035** hàng (Train 920 + Dev 115). Báo cáo trước ghi "khoảng 1.150" là **sai** và đã sửa. Tất cả pool retrieval, asset và GPU bundle (1.035 bài) có 0 Test ID. Các lần đọc chạm tới Test được liệt kê chính xác trong `preflight.TEST_READS`; lệnh `test-access-audit` ghi lại kết quả kiểm. **Đạt.** |
| 4 | `score-sft-pair` | `tests/test_sft_pair.py`, 9 test trên fixture trong `tmp_path` (không tạo artifact thực nghiệm giả): cả 4 tổ hợp hoàn thành refit, quyết định chỉ một lần, từ chối run smoke/failed/checksum sai, chỉ chấm variant chính thức. **Đạt.** |
| 5 | Luồng freeze → chọn model → Test | `tests/test_final_test.py`, 4 test trên repo giả lập (1.150 bài tổng hợp, chia 920/115/115). Luồng kiểm: freeze rồi từ chối freeze lại; selection report sai bị từ chối; artifact hoặc manifest bị sửa sau freeze thì bị từ chối; asset Test của B03/B04; bundle Test chỉ có văn bản; predict B00/B02 (backend giả lập) và B05 (artifact T5 nhỏ ngẫu nhiên, đường code thật) mà không nạp nhãn; score; từ chối predict hoặc score lần hai, và hệ thống chưa freeze. **Đạt.** Lệnh Test thật vẫn bị khóa vì chưa có frozen manifest. |

Bổ sung về lưu trữ và VRAM, theo quy ước của Experiment A:

- **Artifact.** Đường dẫn: `experiments/model_artifacts/experiment_b/<ID>_<name>/<run_id>__{inner|refit}/`.
  - Mỗi artifact có `artifact_manifest.json`, `config.json`, `README.md` (hướng dẫn reload), `metrics/`, `SHA256SUMS` (`write_sums` của A) và `verification/` (nằm ngoài SHA256SUMS).
  - B05 có thêm `model/` (safetensors, config, generation_config) và `tokenizer.json` mở rộng.
  - B06 có thêm `adapter/` và `base/` (config, generation_config, tokenizer của revision đã pin). Base weights **không** được copy, vì khôi phục được chính xác từ revision đã pin.
  - Khi resume, export không ghi đè: chỉ dùng lại nếu đầy đủ, cùng run và cùng variant.
- **Xác minh reload.**
  - Trên instance, trước khi đóng gói: load strict, so sánh tensor với `checkpoints/<variant>/best.pt`. B06 còn reload PEFT trên base thật. B05 còn sinh lại vài bài Dev; kết quả này chỉ để báo cáo, vì giải mã GPU không tất định bit (A06 từng lệch 2/115 bài).
  - Ở local sau khi tải về: kiểm checksum, kiểm đủ file (`check-run`), B05 reload trên CPU, B06 kiểm cấu trúc (base weights không có ở local).
  - Chỉ destroy instance sau khi các bước trên đạt.
- **Đồng bộ checkpoint.** Cứ khoảng 30 phút, scheduler chép checkpoint về `data/phase3/experiment_b/campaign/checkpoint_sync/` và kiểm sha256 ở cả hai đầu: `best.pt` cho B05/B06, thêm `last.pt` cho B06 (nhỏ).
- **VRAM B05.** Đo trên các batch nặng nhất (nhiều token nhất sau padding, nguồn dài nhất, đích dài nhất), gồm forward, backward và bước AdamW, dùng BF16.
  - Khi thiếu VRAM: giữ window 4.096 và giảm batch token budget, đồng thời tăng `grad_accum` để giữ số token mỗi optimizer step.
  - Chỉ chuyển sang fallback 2.048/128 khi budget đã giảm tới bài dài nhất mà vẫn không đủ VRAM.
