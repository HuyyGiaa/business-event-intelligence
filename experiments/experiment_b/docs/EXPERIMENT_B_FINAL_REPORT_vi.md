# Experiment B: báo cáo cuối (Business Event Extraction)

- **Ngày:** ma trận Dev B00–B07 chạy ngày 2026-12-27. B05-R, B08 và B09 (post-hoc), Model Selection, freeze và Final
  Test chạy ngày 2026-12-28.
- **Phạm vi:** 11 cấu hình trên Dev. Ba hệ đã freeze (B00, B03, B06 refit) được đánh giá trên Test một lần, cùng bộ
  đánh giá eval-v3. Notebook `B10_final_comparison` tổng hợp so sánh.
- **Tài liệu liên quan:**

  | Tài liệu | Nội dung |
  |---|---|
  | `EXPERIMENT_B_DESIGN_vi.md` | Thiết kế, câu hỏi nghiên cứu, quy tắc chọn đặt trước (§6.5) |
  | `EXPERIMENT_B_DEV_RESULTS_vi.md` | Kết quả Dev, sự cố, B05-R (§9), B08/B09 (§10); nay là lịch sử |
  | `EXPERIMENT_B_ADVANCED_ERROR_ANALYSIS_vi.md` | Error analysis nâng cao trên Dev, giả thuyết B08/B09 |
  | `EXPERIMENT_B_MODEL_SELECTION_REPORT_vi.md` | Model Selection, viết trước khi freeze |
  | `EXPERIMENT_B_EXTENSION_REPORT_vi.md` | *(thêm 2026-12-28, sau Final Test)* BX01, BX02: nghiên cứu mở rộng exploratory, chỉ Train/Dev |

> **Lưu ý về nhãn tham chiếu** *(đính chính 2026-12-28)*: nhãn tham chiếu của 1.150 bài **do owner gán và duyệt**
> (nhãn ban đầu có hỗ trợ của LLM, sau đó owner rà soát và sửa toàn bộ). Bản đầu của báo cáo này mô tả sai rằng
> reference là "prelabel do LLM sinh, chưa được con người kiểm định"; `record_manifest.jsonl` vẫn ghi
> `LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát và được giữ nguyên. Bộ nhãn do **một annotator**
> gán, chưa có annotator thứ hai kiểm định độc lập và chưa đo inter-annotator agreement, nên điểm số đo mức khớp với
> nhãn của một người, kèm mọi lựa chọn ranh giới của người đó.
>
> **Experiment B Extension (thêm 2026-12-28).** BX01 và BX02 chạy *sau* freeze và Final Test, chỉ trên Train/Dev.
> BX02 đạt typed F1 0,601 trên **Dev**; con số này là exploratory, không so được trực tiếp với kết quả Test 0,468 của
> B06 refit, và không thay đổi Selected Model, frozen manifest hay kết quả Final Test của báo cáo này. Xem
> `EXPERIMENT_B_EXTENSION_REPORT_vi.md`.
>
> **Mỗi cấu hình chỉ chạy một seed.** CI95 trong báo cáo chỉ phản ánh biến thiên do mẫu bài (bootstrap), không
> phản ánh biến thiên do seed huấn luyện hay giải mã.

## 1. Tóm tắt

**Mục tiêu.** Experiment B so sánh các cách trích xuất sự kiện kinh doanh (loại sự kiện, participant, evidence) từ
tin kinh tế tiếng Việt: prompting zero-shot và few-shot, prompting có hỗ trợ NER của Experiment A, phân rã
evidence-first, và fine-tune có giám sát (ViT5 full SFT, Qwen3-4B QLoRA). Mọi phương pháp dùng cùng split, cùng
reference và cùng evaluator.

**Phát hiện chính**
- **Fine-tune trong miền là yếu tố tạo khác biệt lớn nhất.** B06 (Qwen3-4B QLoRA, refit) đạt typed micro F1
  **0,496** trên Dev và **0,468** trên Test. Cùng model và cùng prompt guideline nhưng không fine-tune (B01) chỉ đạt
  0,260 trên Dev. Paired bootstrap B06 − B01 là +0,236 [0,138; 0,327].
- **Mức cải thiện chủ yếu đến từ precision.** Trên Test, precision của B06 là 0,574 so với 0,198 của baseline, và
  gần như không còn gán sự kiện cho bài không có sự kiện (zero-event FP 0,05 so với 0,40). Recall vẫn thấp (0,395):
  60% sự kiện tham chiếu bị bỏ sót.
- **Trong nhóm prompting, chỉ retrieval few-shot (B03) cải thiện so với zero-shot**, và mức cải thiện nhỏ: +0,057
  [−0,031; 0,149] so với B01 trên Dev, +0,040 [−0,019; 0,102] so với B00 trên Test. Cả hai CI đều chứa 0.
- **Ba demo cố định (B02), gợi ý COMPANY từ NER (B04) và evidence-first (B07) không cải thiện typed F1** so với
  zero-shot trên Dev. Kết luận này chỉ áp dụng cho đúng cấu hình đã thử (mục 13).
- **B08 (chunk-based) và B09 (missing-event recovery) không cải thiện B06.** B09 không thêm sự kiện nào; B08 giảm
  typed F1 0,052 [0,011; 0,098]. Đây là kết quả âm tính của hai cấu hình cụ thể, không bác bỏ cả họ phương pháp.

**Model được chọn** (chọn **trên Dev, trước khi mở Test**, theo quy tắc đặt trước)
- **Selected Model: B06 Qwen3-4B QLoRA (refit)**, adapter `20261227T151437Z-s2-0e3c11ff-full__refit`.
  - Dev: 0,496 (CI95 0,390–0,597). Test: 0,468 (CI95 0,378–0,559).
- **Prompting tốt nhất: B03 retrieval few-shot.** Dev 0,317, Test 0,246.
- **Initial Baseline: B00.** Dev 0,250, Test 0,206.
- Thứ hạng B06 > B03 > B00 giữ nguyên trên Test. B06 hơn cả hai hệ kia với CI paired không chứa 0 trên cả Dev và
  Test.

**Độ tin cậy**
- Cả ba hệ đều giảm từ Dev sang Test (B00 −0,044, B03 −0,070, B06 −0,028). F1 Test của B00 và B06 nằm trong CI95
  Dev của chính chúng; của B03 thì nằm ngay dưới cận dưới (0,246 so với 0,248). Mục 10 phân tích.
- Chi phí GPU của Final Test là **0,126 USD** (ngân sách 0,65). Toàn bộ Experiment B tốn **4,442 USD**.

## 2. Bài toán

Với mỗi bài báo, hệ thống trả về danh sách sự kiện. Mỗi sự kiện gồm:
- **loại**, thuộc 6 loại: `earnings`, `business_deal`, `legal_regulatory`, `product_operations`, `corporate_change`,
  `other`;
- **participant**: các thực thể tham gia;
- **evidence**: đoạn trích nguyên văn từ bài làm căn cứ.

Bài không có sự kiện phải trả về danh sách rỗng.

**Metric chính:** typed event micro F1. Một sự kiện dự đoán khớp một sự kiện tham chiếu khi cùng loại và evidence
token F1 ≥ 0,5. Các cặp được ghép một-một (eval-v3).

**Metric phụ:**
- typed macro F1 (trung bình 6 loại);
- detection F1 (bỏ qua loại);
- participant F1 trên cặp khớp và end-to-end;
- evidence token F1 và tỷ lệ evidence xuất hiện nguyên văn trong bài (grounding);
- MAE số sự kiện mỗi bài;
- tỷ lệ bài không sự kiện bị gán sự kiện (zero-event FP);
- tỷ lệ bài lỗi output;
- per-type P/R/F1, TP/FP/FN, độ trễ và chi phí.

## 3. Dữ liệu và annotation

| Split | Bài | Leakage group | Sự kiện tham chiếu | Bài không sự kiện |
|---|---|---|---|---|
| Train | 920 (765 dùng làm pool retrieval sau khi loại 155 bài bị flag) | — | — | — |
| Dev | 115 | 103 | 159 | 20 |
| Test | 115 | 110 | 167 | 20 |

- Split và taxonomy giữ nguyên như Experiment A và Phase 3. Không gán nhãn lại, không thêm trigger hay argument role.
- Reference do owner gán và duyệt, một annotator (xem lưu ý ở đầu báo cáo).
- Test chỉ được mở sau freeze. Nhãn Test chỉ được đọc ở máy local để chấm điểm; GPU chỉ nhận văn bản bài.

## 4. Thiết lập thực nghiệm

- **Model chung cho prompting và B06:** Qwen3-4B, revision `1cfa9a72…`, sinh bằng vLLM 0.35.0. B00 dùng lại artifact
  Phase 3.18; B01–B07 dùng temperature thấp và cùng guideline prompt.
- **Context:** 8.192 token cho B00/B01/B04/B06; 16.384 cho B02, B03, B07 (prompt dài hơn).
- **Chunking:** cấu hình chunk của Phase 3, giữ nguyên cho mọi hệ (B08 là ngoại lệ có chủ đích).
- **Retrieval B03:** `intfloat/multilingual-e5-base` (revision pin), 1 demo zero-event chung + 2 demo truy xuất từ
  pool Train; ngân sách demo 1.600 token, tổng 4.800 token. Pool không chứa bài Dev hay Test.
- **NER B04:** COMPANY candidate do A06 (Selected Model của Experiment A) dự đoán, chỉ mang tính gợi ý.
- **Đánh giá:** eval-v3, ngưỡng evidence 0,5, trọng số participant 0,1. Bootstrap 2.000 mẫu, seed 318, đơn vị
  leakage group. So sánh giữa hai hệ dùng **paired bootstrap** (cùng mẫu group cho cả hai hệ).
- **Phần cứng:** RTX 4090 24 GB thuê trên Vast.ai.

## 5. Các cấu hình

| ID | Phương pháp | Fine-tune | Vai trò |
|---|---|---|---|
| B00 | Zero-shot gốc (artifact Phase 3.18) | Không | Initial Baseline |
| B01 | Zero-shot, temperature thấp | Không | Chính thức |
| B02 | Few-shot, 3 demo cố định | Không | Chính thức |
| B03 | Few-shot retrieval (1 demo zero-event chung + 2 demo truy xuất) | Không | Chính thức |
| B04 | NER-assisted (COMPANY candidate từ A06) | Không | Chính thức |
| B07 | Evidence-first, 2 pass | Không | Chính thức |
| B05 | ViT5-base full SFT (mở rộng vocabulary) | Full SFT | Chính thức |
| B06 | Qwen3-4B QLoRA SFT, refit trên Train đầy đủ | QLoRA | Chính thức |
| B05-R | B05 sửa tokenizer | Full SFT | **Post-hoc** (repair) |
| B08 | B06 + chunk-based inference | QLoRA (adapter B06) | **Post-hoc** |
| B09 | B06 + pass 2 tìm sự kiện bị bỏ sót | QLoRA (adapter B06) | **Post-hoc** |

**Vai trò của các cấu hình post-hoc.** B05-R, B08 và B09 được thiết kế **sau khi đã xem kết quả Dev**: B05-R để
chẩn đoán lỗi của B05, B08/B09 để kiểm tra giả thuyết từ error analysis. Chúng không phải ứng viên chọn model, vì
được tạo ra dựa trên chính Dev mà quy tắc chọn dùng. Chúng được giữ trong báo cáo như thông tin chẩn đoán.

## 6. Training (B05, B06)

- Cặp SFT chính thức là **refit** (train lại trên Train đầy đủ với số epoch tốt nhất của lần inner), quyết định
  trước khi chấm Dev (`_dev_official/pair_decision.json`).
- **B06:** QLoRA trên base NF4, early stopping theo inner-val, best epoch được ghi trong frozen manifest.
- **B05:** thất bại hoàn toàn (115/115 bài không sinh được JSON, typed F1 = 0), do khởi tạo embedding cho token mới
  bằng trung bình trong model seq2seq có tied embedding (`EXPERIMENT_B_DEV_RESULTS_vi.md` §4).
- **B05-R:** sửa tokenizer, đưa typed F1 lên 0,303, nhưng 23/115 bài vẫn lỗi output (model sinh thừa sự kiện liên
  tục). Owner đã duyệt kết quả này như post-hoc.

## 7. Quy trình đánh giá và freeze

1. Chạy 8 cấu hình chính thức trên Dev; chọn theo quy tắc đặt trước (mục 12).
2. Viết Model Selection Report (`decided_on = dev`, `test_seen = false`).
3. **Freeze** (`frozen_evaluation_manifest.json`, sha256 `baf6b1c1…`, 2026-12-28 06:31:10Z). Manifest ghi: revision
   và sha256 file của model, tokenizer, adapter B06 (sha256 từng file, base, LoRA, best epoch), prompt, siêu tham
   số và giải mã, chunking, cấu hình retrieval B03, version và đường dẫn dataset/split, cấu hình evaluator, seed,
   source revision (git `c3569a3`, source tree sha256 `482117c0…`) và quy tắc chọn.
4. Dựng input Test ở local: retrieval B03 chỉ từ Train (0 demo từ Test), bundle Test chỉ có văn bản (kiểm tra
   không có trường `events`/`entities`/`annotations`).
5. GPU sinh prediction cho 115 bài Test với từng hệ; tải về, kiểm tra sha256, kiểm tra frozen manifest khớp, ID
   đúng thứ tự, `labels_loaded = false`.
6. Chấm điểm ở local bằng eval-v3. Không có bước tuning hay chọn lại nào sau khi xem Test.

## 8. Kết quả trên Dev (11 cấu hình)

Typed = typed micro F1, CI95 bootstrap theo leakage group. Part. = participant F1 end-to-end. Ground. = tỷ lệ
evidence nguyên văn. ZE-FP = zero-event FP. Fail = tỷ lệ bài lỗi output.

| ID | P | R | Typed [CI95] | Macro | Detection | Part. | Ground. | ZE-FP | MAE | Fail |
|---|---|---|---|---|---|---|---|---|---|---|
| B00 | 0,248 | 0,252 | 0,250 [0,187; 0,316] | 0,287 | 0,331 | 0,174 | 0,854 | 0,55 | 1,25 | 0 |
| B01 | 0,256 | 0,264 | 0,260 [0,190; 0,339] | 0,307 | 0,347 | 0,162 | 0,810 | 0,55 | 1,30 | 0,035 |
| B02 | 0,169 | 0,239 | 0,198 [0,143; 0,258] | 0,225 | 0,344 | 0,146 | 0,681 | 0,85 | 1,37 | 0 |
| B03 | 0,313 | 0,321 | **0,317** [0,248; 0,395] | 0,308 | 0,422 | 0,181 | 0,671 | 0,70 | 0,94 | 0,017 |
| B04 | 0,222 | 0,214 | 0,218 [0,159; 0,291] | 0,248 | 0,314 | 0,148 | 0,725 | 0,50 | 1,32 | 0,043 |
| B07 | 0,253 | 0,283 | 0,267 [0,210; 0,325] | 0,275 | 0,404 | 0,141 | 0,838 | 0,80 | 1,09 | 0,043 |
| B05 | 0 | 0 | 0 | 0 | 0 | 0 | — | 0 | 1,38 | 1,000 |
| B06 | 0,663 | 0,396 | **0,496** [0,390; 0,597] | 0,531 | 0,583 | 0,363 | 0,980 | 0,10 | 0,68 | 0 |
| *B05-R* | 0,486 | 0,220 | 0,303 [0,218; 0,393] | 0,206 | 0,372 | 0,063 | 0,765 | 0,35 | 0,88 | 0,200 |
| *B08* | 0,551 | 0,371 | 0,444 [0,352; 0,536] | 0,471 | 0,534 | 0,357 | 0,975 | 0,15 | 0,80 | 0 |
| *B09* | 0,663 | 0,396 | 0,496 [0,390; 0,597] | 0,531 | 0,583 | 0,363 | 0,980 | 0,10 | 0,68 | 0 |

Dòng in nghiêng là post-hoc. B09 trùng hệt B06 vì pass 2 không thêm sự kiện nào. Hình
`final01_dev_11_configurations`.

## 9. Kết quả trên Test (115 bài, 167 sự kiện, mở một lần sau freeze)

| Hệ | P | R | Typed [CI95] | TP/FP/FN | Macro | Detection [CI95] | Part. | Ev. F1 | Ground. | ZE-FP | MAE | Fail |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B00 | 0,198 | 0,216 | 0,206 [0,151; 0,267] | 36/146/131 | 0,249 | 0,292 [0,223; 0,366] | 0,124 | 0,743 | 0,777 | 0,40 | 1,38 | 0,017 |
| B03 | 0,236 | 0,258 | 0,246 [0,187; 0,315] | 43/139/124 | 0,283 | 0,344 [0,279; 0,415] | 0,116 | 0,602 | 0,618 | 0,85 | 1,19 | 0,009 |
| **B06** | **0,574** | **0,395** | **0,468** [0,378; 0,559] | 66/49/101 | **0,501** | **0,617** [0,543; 0,681] | **0,318** | **0,826** | **0,975** | **0,05** | **0,71** | **0** |

- Ev. F1 = evidence token F1 trên cặp khớp. Participant F1 trên cặp khớp: B00 0,413, B03 0,500, B06 0,658.
- Lỗi output: B00 1 bài lỗi và 1 bài lỗi một phần; B03 1 bài lỗi; B06 không có.
- Hình `final03_test_prf`, `final05_participant_evidence`.

**Paired bootstrap trên Test** (110 leakage group, 2.000 mẫu, seed 318):

| So sánh | Typed F1 [CI95] | Detection F1 [CI95] |
|---|---|---|
| B06 − B00 | **+0,262** [0,183; 0,348] | **+0,325** [0,236; 0,414] |
| B06 − B03 | **+0,222** [0,136; 0,312] | **+0,273** [0,188; 0,354] |
| B03 − B00 | +0,040 [−0,019; 0,102] | +0,052 [−0,021; 0,123] |

Hình `final06_improvement_vs_baseline`.

### F1 theo loại sự kiện (Test)

| Loại (n) | B00 | B03 | B06 |
|---|---|---|---|
| earnings (16) | 0,30 | 0,48 | **0,77** |
| business_deal (30) | 0,21 | 0,19 | **0,46** |
| legal_regulatory (32) | **0,50** | 0,41 | 0,48 |
| product_operations (30) | 0,14 | 0,18 | **0,28** |
| corporate_change (8) | 0,25 | 0,27 | **0,50** |
| other (51) | 0,10 | 0,18 | **0,52** |

- B06 cao nhất ở 5/6 loại. Ở `legal_regulatory`, B00 (0,50) và B06 (0,48) xấp xỉ nhau.
- `product_operations` là điểm yếu chung: B06 có 26 FP ở loại này trên Test (Dev chỉ 8).
- `corporate_change` chỉ có 8 sự kiện mỗi split, nên F1 của loại này rất bất định.
- Hình `final04_test_per_type_f1`.

### Recall theo độ khó bài (Test)

| Nhóm | B00 | B03 | B06 |
|---|---|---|---|
| Bài 1 sự kiện | 0,32 | 0,42 | 0,51 |
| Bài 2 sự kiện | 0,22 | 0,25 | 0,31 |
| Bài ≥ 3 sự kiện | 0,11 | 0,11 | 0,33 |
| Bài ngắn (< 3.021 ký tự) | 0,33 | 0,35 | 0,46 |
| Bài dài (≥ 4.736 ký tự) | 0,13 | 0,14 | 0,38 |

Recall giảm khi bài có nhiều sự kiện, ở cả ba hệ. B06 giảm ít hơn ở bài dài và bài nhiều sự kiện.

## 10. Chênh lệch Dev–Test (generalization)

| Metric | B00 Dev → Test | B03 Dev → Test | B06 Dev → Test |
|---|---|---|---|
| Typed F1 | 0,250 → 0,206 (−0,044) | 0,317 → 0,246 (−0,070) | 0,496 → 0,468 (−0,028) |
| Typed macro F1 | 0,287 → 0,249 | 0,308 → 0,283 | 0,531 → 0,501 |
| Detection F1 | 0,331 → 0,292 | 0,422 → 0,344 | 0,583 → 0,617 (+0,034) |
| Precision | 0,248 → 0,198 | 0,313 → 0,236 | 0,663 → 0,574 (−0,089) |
| Recall | 0,252 → 0,216 | 0,321 → 0,258 | 0,396 → 0,395 |
| Participant e2e | 0,174 → 0,124 | 0,181 → 0,116 | 0,363 → 0,318 |
| Grounding | 0,854 → 0,777 | 0,671 → 0,618 | 0,980 → 0,975 |
| Zero-event FP | 0,55 → 0,40 | 0,70 → **0,85** | 0,10 → 0,05 |
| MAE | 1,25 → 1,38 | 0,94 → 1,19 | 0,68 → 0,71 |

Nhận xét:
- **Thứ hạng giữ nguyên** và khoảng cách B06 với hai hệ còn lại trên Test không nhỏ hơn Dev (B06 − B03: +0,179 trên
  Dev, +0,222 trên Test).
- **B06 ổn định nhất.** F1 Test nằm trong CI95 Dev. Recall gần như không đổi; F1 giảm chủ yếu do precision giảm
  (thêm FP ở `product_operations`). Detection F1 trên Test còn tăng, nghĩa là B06 tìm đúng sự kiện nhưng gán sai
  loại nhiều hơn một chút trên Test.
- **B03 giảm nhiều nhất** và F1 Test nằm ngay dưới cận dưới CI95 Dev (0,246 so với 0,248), dù hai CI vẫn chồng
  lấn. Một phần có thể do chọn model: B03 được chọn vì cao nhất trong 5 cấu hình prompting trên Dev, nên điểm Dev
  của nó dễ bị ước lượng cao (winner's curse). B03 cũng gán sự kiện cho 85% bài không sự kiện trên Test.
- **B00** không được chọn qua Dev, nhưng vẫn giảm 0,044. Điều này cho thấy Test khó hơn Dev một chút với các hệ
  prompting (ví dụ grounding và participant của B00 đều giảm), không chỉ là hiệu ứng chọn model.
- Chênh lệch Dev–Test của Experiment B lớn hơn Experiment A (±0,01), phù hợp với việc số sự kiện ít (159 và 167) và
  CI rộng (khoảng ±0,1).

Hình `final02_dev_vs_test`.

## 11. Hiệu năng và tài nguyên (Final Test, một RTX 4090)

| Hệ | Request | Thời gian sinh (s) | Kèm khởi động engine (s) | Giây/bài |
|---|---|---|---|---|
| B00 | 116 | 54,1 | 153,3 | 0,47 |
| B03 | 116 | 77,2 | 123,6 | 0,67 |
| B06 | 116 | 35,9 | 127,4 | 0,31 |

- B06 nhanh nhất vì sinh ít sự kiện hơn (115 sự kiện so với 182 của B00 và B03) và prompt ngắn hơn B03.
- B03 chậm nhất vì prompt chứa demo (context 16.384).
- Thời gian là của một lần chạy; vLLM batch toàn bộ request, nên giây/bài là thông lượng, không phải độ trễ một bài.

## 12. Model Selection

Quy tắc đặt trước (`EXPERIMENT_B_DESIGN_vi.md` §6.5): đánh giá đúng 3 hệ trên Test.
1. **Initial Baseline** B00.
2. **Prompting tốt nhất** trong B01, B02, B03, B04, B07 theo typed micro F1 Dev; hoà thì xét macro F1.
3. **Fine-tune tốt nhất** trong B05, B06 theo typed micro F1 Dev.
4. Cấu hình post-hoc (B05-R, B08, B09) không là ứng viên.
5. Selected Model là hệ có typed micro F1 Dev cao nhất trong ba hệ.

| Nhóm | Xếp hạng Dev | Được chọn |
|---|---|---|
| Prompting | B03 0,317 > B07 0,267 > B01 0,260 > B04 0,218 > B02 0,198 | **B03** |
| Fine-tune | B06 0,496 > B05 0 | **B06 refit** |

- **Selected Model: B06 refit.** Quyết định trên Dev, trước khi freeze và trước khi mở Test.
- B09 có điểm Dev bằng B06 nhưng là post-hoc và không khác B06 về output, nên không thay đổi lựa chọn.
- Kết quả Test xác nhận thứ hạng; nếu Test cho thứ hạng khác, quy tắc vẫn giữ B06 (không chọn lại sau Test).

## 13. Trả lời các câu hỏi nghiên cứu

So sánh dùng paired bootstrap trên Dev (103 leakage group). Chỉ B03 và B06 có trên Test, nên RQ1a, RQ3 và RQ4 chỉ
được trả lời trên Dev. Bảng `research_question_comparisons_dev.csv`.

| RQ | So sánh | Typed F1 [CI95] | Detection F1 [CI95] |
|---|---|---|---|
| RQ1a | B02 − B01 | −0,062 [−0,140; 0,013] | −0,003 [−0,073; 0,063] |
| RQ1b | B03 − B02 | **+0,119** [0,055; 0,195] | **+0,079** [0,006; 0,163] |
| RQ2 (cùng model) | B06 − B01 | **+0,236** [0,138; 0,327] | **+0,236** [0,139; 0,326] |
| RQ2 (prompting tốt nhất) | B06 − B03 | **+0,179** [0,060; 0,284] | **+0,160** [0,043; 0,258] |
| RQ3 | B04 − B01 | −0,042 [−0,097; 0,011] | −0,033 [−0,098; 0,030] |
| RQ4 | B07 − B01 | +0,007 [−0,078; 0,082] | +0,057 [−0,036; 0,139] |

- **RQ1a. In-context learning với 3 demo cố định có giúp không?** Không, với 3 demo đã chọn. B02 thấp hơn B01
  (−0,062), CI chứa 0. Demo cố định làm model gán thừa `corporate_change` và `product_operations`, và gán sự kiện cho
  85% bài không sự kiện. Kết quả này phụ thuộc vào bộ demo cụ thể; không kết luận rằng few-shot nói chung vô ích.
- **RQ1b. Retrieval có hơn demo cố định không?** Có. B03 hơn B02 +0,119, CI không chứa 0. Tuy vậy B03 chỉ hơn
  zero-shot một chút (+0,057 [−0,031; 0,149] so với B01 trên Dev; +0,040 [−0,019; 0,102] so với B00 trên Test).
  Phần lớn lợi ích của retrieval là sửa tác hại của demo cố định.
- **RQ2. SFT có hơn prompting không?** Có, với QLoRA trên Qwen3-4B. B06 hơn cùng model zero-shot +0,236 và hơn
  prompting tốt nhất +0,179 trên Dev; trên Test, B06 hơn B03 +0,222 [0,136; 0,312]. ViT5 full SFT (B05) thất bại vì
  lỗi khởi tạo vocabulary; bản sửa B05-R (0,303, post-hoc) vẫn kém B06 nhiều. Vì vậy câu trả lời "SFT hơn prompting"
  dựa trên một backbone (Qwen3-4B) và một seed.
- **RQ3. NER của Experiment A có giúp, nhất là participant?** Không thấy cải thiện. B04 thấp hơn B01 −0,042 (CI chứa
  0), participant end-to-end cũng không tăng (0,148 so với 0,162). Kết luận chỉ áp dụng cho cách đưa COMPANY
  candidate vào prompt dưới dạng gợi ý; các cách tích hợp NER khác chưa được thử.
- **RQ4. Evidence-first có hơn trích xuất trực tiếp không?** Không về typed F1 (+0,007, CI chứa 0). Detection F1
  tăng nhẹ (+0,057, CI chứa 0) nhưng zero-event FP tăng lên 0,80. Kết luận chỉ áp dụng cho thiết kế 2 pass đã thử.

### Giả thuyết B08 và B09 (post-hoc, từ error analysis)

| Giả thuyết | Kết quả trên Dev | Đánh giá |
|---|---|---|
| **B09:** pass 2 hỏi lại model về sự kiện bị bỏ sót sẽ phục hồi một phần 74 FN "missing" của B06 | Pass 2 trả `{"events": []}` ở cả 117 request; 0 FN phục hồi, 0 FP mới; prediction trùng B06 | **Không được ủng hộ** |
| **B08:** chia bài dài thành chunk giúp tìm sự kiện phụ trong bài dài | Tìm thêm 2/14 sự kiện phụ; tính chung phục hồi 3 FN, mất 7 TP, thêm 27 FP; typed F1 −0,052 [−0,098; −0,011] | **Không được ủng hộ** |

Cả hai là cấu hình cụ thể, chạy một lần, dùng lại adapter B06 không train lại. Kết quả âm tính cho thấy **hai cấu
hình này** không sửa được lỗi recall của B06. Chúng không bác bỏ khả năng các thiết kế khác (ví dụ train adapter
trên chunk, hoặc prompt pass 2 khác) giải quyết vấn đề.

## 14. Kho artifact

Mọi output cuối nằm trong `experiments/outputs/experiment_b/_final/`, tách khỏi các run Dev và error analysis.

| Đường dẫn | Nội dung |
|---|---|
| `model_selection_report.json`, `official_runs.json` | Quyết định chọn và run chính thức (trước freeze) |
| `frozen_evaluation_manifest.json` | Frozen manifest (sha256 `baf6b1c1…`) |
| `test_cpu_preflight.json` | Preflight CPU trên bundle Test (độ dài prompt, `labels_loaded = false`) |
| `test/{B00,B03,B06}/metrics/` | Metric Test, metric theo bài, bản ghi chạy prediction |
| `test/{B00,B03,B06}/predictions/`, `inputs/` | Prediction, raw output, input Test (**git-ignored**) |
| `test_gpu_cost.json`, `experiment_b_cost.json` | Chi phí Final Test và toàn bộ Experiment B |
| `comparison/tables/*.csv` | 13 bảng, gồm CSV dữ liệu của mọi biểu đồ |
| `comparison/figures/` | 7 biểu đồ, mỗi biểu đồ có PNG 300 DPI, SVG và CSV; chỉ mục `FIGURE_INDEX.md` |
| `comparison/metrics/final_comparison.json` | Toàn bộ số liệu so sánh dạng máy đọc được |
| `notebooks/B10_final_comparison.ipynb` | Notebook đã chạy |
| `final_report_run.json`, `SHA256SUMS` | Kết quả chạy notebook (0 lỗi cell, quét bí mật và văn bản Test) và checksum |

Log instance và gói tải về: `experiments/outputs/experiment_b/_downloads/` (git-ignored).

## 15. Tái lập

```bash
cd experiments/experiment_b
uv run --locked --extra cpu se363-exp-b freeze          # đã chạy; không chạy lại sau khi đã mở Test
uv run --locked --extra cpu se363-exp-b test-assets     # retrieval B03 từ Train, ở local
uv run --locked --extra cpu se363-exp-b test-bundle     # bundle Test chỉ có văn bản
bash vast/local_upload_test.sh <host> <port>            # kiểm tra không có nhãn, tải lên, kiểm sha256
bash vast/04_run_test.sh                                 # trên instance: test-predict B00, B03, B06
bash vast/local_fetch_test.sh <host> <port>             # tải về, kiểm sha256, frozen manifest, thứ tự ID
uv run --locked --extra cpu se363-exp-b test-score      # chấm ở local
uv run --locked --extra cpu python scripts/build_final_notebook.py
uv run --locked --extra cpu se363-exp-b final-report    # chạy B10, quét rò rỉ, ghi SHA256SUMS
```

## 16. Chi phí GPU thực tế

**Final Test** (instance 68484063, RTX 4090, New Jersey, 0,454 USD/giờ, băng thông 0,00065 USD/GB):

| Khoản | USD |
|---|---|
| GPU (0,262 giờ) | 0,115 |
| Lưu trữ | 0,004 |
| Băng thông tải về (11,5 GB, chủ yếu vLLM và model) | 0,007 |
| **Tổng** | **0,126** (ngân sách 0,65) |

Credit: 1,1170 → 0,9905 (credit chênh 0,1265). Ngay sau khi destroy, Vast ghi 0,249 giờ GPU (credit 0,9962);
hoá đơn chốt sau đó tính 0,262 giờ, nên số ở đây theo hoá đơn chốt. Sau khi destroy: 0 instance, 0 volume (kiểm lại
lúc kết thúc).

**Toàn bộ Experiment B:**

| Giai đoạn | USD |
|---|---|
| Ma trận Dev B01–B07: GPU uptime (4 instance) | 2,896 |
| Ma trận Dev: lưu trữ, tạo máy, loading | 0,225 |
| B05-R (post-hoc repair) | 1,098 |
| B08 + B09 (post-hoc, một instance) | 0,082 |
| Final Test B00/B03/B06 (một instance) | 0,126 |
| Phí giữa các giai đoạn (lưu trữ chốt sổ) | 0,014 |
| **Tổng** | **4,442** |

Credit: 5,4324 → **0,9905 USD**. Không nạp thêm tiền. B00 dùng lại artifact Phase 3.18 nên không tốn GPU trên Dev.
Hình `final07_experiment_b_cost`.

## 17. Sai khác so với kế hoạch (ghi nhận đầy đủ)

1. **Sửa code sau freeze (chỉ đường dẫn dữ liệu).** Lần chạy B03 đầu tiên trên Test thất bại trước khi sinh, vì
   hàm dựng demo đọc Train từ đường dẫn dataset đầy đủ của repo, vốn không có trên instance. Đã sửa
   `final_test.test_method_inputs` để dùng cùng loader với các run Dev (bundle Train/Dev trên instance, digest kiểm
   theo split manifest). Đã kiểm rằng digest các demo turn của B03 **giống hệt** khi đọc từ repo hay từ bundle
   (`be6a47ec…`). Phương pháp, prompt, demo và cấu hình không đổi. File đã sửa được đưa lên instance (sha256
   `2d50e2ab…`); B03 và B06 chạy lại, B00 giữ từ lần đầu. Vì vậy source tree lúc chạy Test khác bản ghi trong frozen
   manifest ở đúng file này. Lỗi không bị CPU preflight phát hiện vì máy local có dataset đầy đủ.
   Sau Final Test, đoạn code này được viết lại để unit test chạy được với repo giả lập: trên instance (có
   `SE363_DATA_BUNDLE`) vẫn đọc bundle Train/Dev như lúc chạy, ở local đọc dataset của repo. Đã kiểm 920 bài Train
   từ hai nguồn cho cùng digest. Prediction Test không chạy lại.
2. **Script tải lên:** bản đầu xoá `test_assets` ngay sau khi giải nén. Đã sửa thứ tự lệnh và tải lại trước khi chạy
   bất kỳ hệ nào.
3. **Văn bản Test được gửi lên GPU** (không có nhãn), đúng thiết kế: model phải đọc bài để sinh prediction. Bundle
   và input đã được kiểm tra không có trường nhãn; bundle tar đã xoá sau khi chạy (có thể dựng lại).
4. **B05-R, B08, B09** là cấu hình post-hoc ngoài ma trận ban đầu, đã được owner duyệt; không tham gia chọn model.

## 18. Giới hạn

- **Reference do một annotator (owner) gán và duyệt**, chưa có kiểm định độc lập hay số đo inter-annotator
  agreement. Các ca ranh giới (ví dụ `business_deal` so với `corporate_change`) phản ánh lựa chọn của một người, nên
  không ước lượng được trần đồng thuận giữa người với người. *(Bản đầu ghi reference là prelabel LLM và cho rằng hệ có
  phong cách gần LLM tạo nhãn có thể được lợi; nhận định đó dựa trên giả định sai về nguồn nhãn và được rút lại. Vì
  nhãn ban đầu có hỗ trợ của LLM, khả năng còn sót dấu vết phong cách LLM sau rà soát chưa được đo.)*
- **Một seed mỗi cấu hình.** Không ước lượng được biến thiên do seed huấn luyện (B05, B06) hay giải mã. Các chênh
  lệch nhỏ (ví dụ B03 so với B01, B07 so với B01) có thể đổi chiều với seed khác.
- **Mẫu nhỏ:** 159 sự kiện Dev và 167 sự kiện Test; CI95 của typed F1 rộng khoảng ±0,1. F1 theo loại, nhất là
  `corporate_change` (8 sự kiện), rất bất định.
- **Một backbone cho SFT thành công** (Qwen3-4B QLoRA). Kết luận RQ2 không tổng quát hoá cho mọi model hay mọi cách
  fine-tune.
- **Winner's curse:** B03 và B06 được chọn vì cao nhất trên Dev, nên điểm Dev của chúng có xu hướng bị ước lượng
  cao; điểm Test là ước lượng không chệch hơn.
- **Recall thấp:** hệ tốt nhất vẫn bỏ sót 60% sự kiện tham chiếu, nhất là ở bài dài và bài nhiều sự kiện.
- **Sửa code sau freeze** (mục 17.1): chỉ đường dẫn dữ liệu, đã kiểm demo giống hệt, nhưng vẫn là một sai khác.

## 19. Kết luận

- Trên bộ dữ liệu và reference này, **Qwen3-4B fine-tune bằng QLoRA (B06 refit) là hệ tốt nhất**: typed micro F1
  0,468 trên Test, gấp khoảng 2,3 lần Initial Baseline (0,206) và 1,9 lần prompting tốt nhất (0,246). Thứ hạng ổn
  định từ Dev sang Test và các chênh lệch có CI paired không chứa 0.
- Lợi ích của B06 chủ yếu là **precision và kỷ luật output**: gần như không gán sự kiện cho bài không có sự kiện,
  evidence gần như luôn nguyên văn (0,975), không có bài lỗi output.
- **Điểm yếu còn lại là recall** (0,395). Hai thử nghiệm post-hoc nhằm vào recall (B08, B09) không thành công ở cấu
  hình đã thử; đây là hướng cần nghiên cứu tiếp, không phải hướng đã bị bác bỏ.
- Các kỹ thuật prompting đã thử chỉ mang lại cải thiện nhỏ, không chắc chắn về thống kê so với zero-shot.
- **B06 refit là Selected Model của Experiment B.** Báo cáo này chưa đưa model vào pipeline production; việc đó chờ
  owner review.
