# Experiment B Extension: Exploratory Study (BX01, BX02)

> Ngày: 2026-12-28. Owner duyệt mở rộng sau Final Test. **Tính chất: exploratory.** Chỉ dùng Train và Dev, mỗi
> thực nghiệm đúng một cấu hình, một seed, không tìm hyperparameter. Test không được mở, không inference, không
> tuning và không đánh giá lại trên Test. Evaluator eval-v3, taxonomy và split giữ nguyên, không gán thêm nhãn.
> **Lựa chọn mô hình chính thức (B06 refit), frozen manifest (`baf6b1c1…`) và kết quả Final Test (B06 refit typed F1
> 0,468) không thay đổi.**

## Đính chính nguồn gốc nhãn (2026-12-28)

Toàn bộ 1.150 bài đã được owner duyệt và sửa nhãn. Nhãn ban đầu có hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi
`LLM_PRELABEL_NOT_HUMAN_REVIEWED` và được giữ nguyên như artifact lịch sử. Bộ tham chiếu là **dữ liệu do một
annotator (owner) gán và duyệt**:

- không có annotator thứ hai, không có adjudication;
- **không đo inter-annotator agreement**;
- vì vậy không nên gọi đây là dữ liệu được nhiều annotator độc lập kiểm chứng.

Các tài liệu trước đó đã có banner đính chính. Những câu cũ được giữ lại để truy vết; các nhận định về nhiễu nhãn và
thiên lệch dựa trên giả định "nhãn LLM" đã được rút lại hoặc ghi chú (Final Report, Model Selection Report, Advanced
Error Analysis §8). Điểm số trong báo cáo này đo mức đồng thuận với bộ tham chiếu đó.

## 1. Tóm tắt

| Hệ (Dev, 115 bài, 159 sự kiện) | Typed P | Typed R | **Typed F1** [CI95] | Macro F1 | Detection F1 | TP/FP/FN |
|---|---|---|---|---|---|---|
| B06 refit (chính thức) | 0,663 | 0,396 | **0,496** [0,390; 0,597] | 0,531 | 0,583 | 63/32/96 |
| B06I, adapter B06 inner (chẩn đoán) | 0,586 | 0,321 | **0,415** [0,317; 0,510] | 0,448 | 0,496 | 51/36/108 |
| BX01, B06 + ứng viên B03 qua verifier | 0,551 | 0,472 | **0,509** [0,420; 0,597] | 0,535 | 0,610 | 75/61/84 |
| BX02, QLoRA theo từng loại sự kiện | 0,610 | 0,591 | **0,601** [0,528; 0,665] | 0,590 | 0,639 | 94/60/65 |

Paired bootstrap theo leakage group (103 nhóm, 2.000 lần, seed 318):

| So sánh | ΔTyped F1 [CI95] | ΔDetection F1 [CI95] | Kết luận |
|---|---|---|---|
| BX01 − B06 refit | +0,012 [−0,025; +0,057] | +0,028 [−0,013; +0,076] | chưa tách khỏi 0 |
| BX02 − B06 refit | **+0,105 [+0,012; +0,198]** | +0,056 [−0,032; +0,147] | typed F1 tăng, CI không chứa 0 |
| BX02 − B06I (cùng dữ liệu train) | **+0,186 [+0,100; +0,280]** | **+0,143 [+0,060; +0,234]** | tăng, CI không chứa 0 |
| BX02 − BX01 | +0,092 [+0,001; +0,179] | +0,029 [−0,064; +0,118] | typed F1 tăng, sát 0 |

**Giả thuyết.**

- **BX01: chưa đủ bằng chứng.**
  - Verifier thêm được 12 TP mà không làm mất TP nào, nhưng thêm 28 FP mới. ΔF1 = +0,012, CI chứa 0.
  - Verifier phân biệt kém: precision trên ứng viên 0,32, chỉ cao hơn tỉ lệ ứng viên đúng (0,23) một chút.
- **BX02: được ủng hộ trên Dev, trong phạm vi của một cấu hình và một seed.**
  - So với B06 refit, typed F1 tăng 0,105 và CI không chứa 0. So với B06 inner (cùng dữ liệu train), F1 tăng 0,186.
  - Mức tăng đến chủ yếu từ recall: 0,396 → 0,591; 39 FN của B06 được phục hồi, 8 TP bị mất.
  - Đổi lại: 47 FP mới, zero-event FP tăng từ 2/20 lên 6/20 bài, và chi phí sinh output gấp khoảng 2,5 lần.
  - Kết quả **chưa được xác nhận trên dữ liệu held-out**, vì Test đã dùng cho Final Test và không được mở lại.

## 2. Thiết kế

### 2.1 BX01, hybrid event verification

Lấy cảm hứng từ Reflective Agreement (EMNLP 2025); đây là bản điều chỉnh, không phải tái lập.

1. **Đầu vào:**
   - prediction Dev chính thức của B06 refit (`fa7224e0…`) và B03 (`36b1d8ed…`), đọc lại và kiểm tra digest;
   - không chạy lại inference của B03 hay B06.
2. Giữ nguyên mọi sự kiện của B06 refit.
3. Mỗi sự kiện B03 là một ứng viên. Bộ lọc tất định, không đọc nhãn:
   - đúng taxonomy;
   - evidence không rỗng, mọi trích dẫn được grounding `exact` hoặc `normalized`;
   - không trùng sự kiện B06 hay ứng viên trước đó (overlap evidence ≥ 0,5, mọi loại; luật của B09).
4. **Verifier:** Qwen3-4B gốc, BF16, không adapter.
   - System prompt: vai trò verifier + guideline đóng băng (nguyên văn phần guideline của prompt B0/B01).
   - User prompt: toàn văn bài báo, danh sách sự kiện B06, một ứng viên.
   - Output JSON có ràng buộc `{"reason", "decision": ACCEPT|REJECT}`, decoding greedy, context 16.384 token.
   - Output không hợp lệ được tính là REJECT (thực tế: 0 trường hợp).
5. Chỉ ứng viên ACCEPT được thêm vào sau các sự kiện B06.

**CPU audit (trước khi thuê GPU):**

| Bước | Số lượng |
|---|---|
| Ứng viên B03 | 163 |
| Bị loại: evidence không nguyên văn | 64 |
| Bị loại: trùng B06 | 35 |
| Gửi verifier | 64 (51 bài) |
| Prompt dài nhất | 4.992 / 16.112 token |
| Request vượt context | 0 |

Hai mốc chẩn đoán (có đọc nhãn Dev):

- naive union (thêm mọi ứng viên đã lọc): F1 0,484;
- oracle (chỉ thêm ứng viên đúng): F1 0,573.

### 2.2 BX02, event-type-conditioned QLoRA

Lấy cảm hứng từ instruction tuning theo annotation guideline cho event extraction (Findings ACL 2025); đây là bản
điều chỉnh, không phải tái lập.

- **Request:** một request cho mỗi cặp (chunk B0, loại sự kiện T). Nội dung: request B06 + "chỉ trích xuất sự kiện loại
  T" + dòng định nghĩa của T trong bảng 4.1 của guideline (nguyên văn, `prompts/bx02_type_instruction_v1.md`).
  - Target: mọi sự kiện tham chiếu loại T trong chunk (theo luật chunk của B06), hoặc `{"events": []}`.
  - Schema giữ nguyên. Một model duy nhất, không phải sáu model.
- **Khởi tạo:** adapter **B06 inner**, đã kiểm tra digest và kiểm tra nạp chính xác (504 tensor, chênh lệch 0).
  - Adapter này chỉ học inner-train, nên inner-val chưa từng được thấy và dùng được cho early stopping.
  - Adapter refit không được dùng, vì đã thấy inner-val.
  - Không refit (ngân sách), nên BX02 có hai mốc so sánh: B06I (so sánh có kiểm soát) và B06 refit (chính thức).
- **Cặp train:**
  - mọi cặp dương của inner-train (794);
  - cặp âm lấy mẫu tất định bằng hash sha256(article, type, seed 2), tỉ lệ 10 % (379/3.646);
  - inner-val dùng cùng luật: 204 cặp dương + 98 cặp âm.
  - Dùng mọi cặp âm sẽ tốn khoảng 0,95 USD mỗi epoch, nên không khả thi trong ngân sách.
- **Hyperparameter:** suy ra từ B06 (LoRA bắt buộc trùng để train tiếp), không tìm kiếm:
  - LoRA r16 / alpha 32 / dropout 0,05 trên mọi projection; lr 1e-4;
  - batch 1 × grad accum 16 (74 step mỗi epoch); warm-up 5 %, giảm tuyến tính; BF16; gradient checkpointing;
  - tối đa 2 epoch, patience 1;
  - loss inner-val của adapter khởi tạo được ghi ở epoch 0 nhưng không phải checkpoint được chọn.
- **Suy luận:** 115 bài Dev × 117 chunk × 6 loại = 702 request.
  - Không dùng loại sự kiện tham chiếu để giới hạn request.
  - Mỗi loại đi qua post-processing B0, sau đó merge theo luật đăng ký trước:
    - trùng cùng loại (overlap ≥ 0,5): bỏ;
    - gần trùng khác loại: giữ, có log;
    - sự kiện khác loại với prompt: giữ nguyên loại model ghi, có log `type_mismatch`.

## 3. Thực thi và chi phí

- **Máy:** một RTX 4090 (France, 0,405 USD/giờ), dùng chung cho cả hai thực nghiệm. Thuê từ 07:36 đến 09:11 UTC.
- **BX01:** 64 request verifier trong 9,3 s, nạp engine 15,2 s.
- **BX02:**
  - Lần GPU smoke đầu tiên lỗi ở bước giải phóng GPU trước khi sinh output: biến cục bộ còn giữ model. Lỗi đã được
    sửa và smoke chạy lại; lần chạy lỗi không tạo kết quả nào được dùng.
  - Run full: loss inner-val epoch 0 tốn 2,5 phút; 2 epoch × 33 phút train + 2,5 phút val; sinh output Dev 59,0 s cho
    702 request.
  - Peak GPU 16,1 GiB allocated / 20,0 GiB reserved.
- **Hoá đơn Vast** (`outputs/experiment_b/_extension_costs/bx01_bx02_gpu_cost.json`):

  | Khoản | USD |
  |---|---|
  | GPU (1,54 giờ) | 0,624 |
  | Lưu trữ 60 GB | 0,096 |
  | Download | 0,041 |
  | Upload | 0,001 |
  | **Tổng** | **0,762** |

  - Credit: 0,9905 → **0,2292 USD**.
  - Mức này nằm trong phân bổ BX01 + BX02 (0,87 USD); quỹ dự phòng không phải dùng.
  - Chi phí lưu trữ (0,096) không có trong ước tính trước khi thuê.
- **Sau khi huỷ máy:** 0 instance, 0 volume (09:11:26 UTC).
- **Kiểm tra trước khi huỷ:**
  - mọi run package và artifact đã tải về, khớp SHA256SUMS;
  - adapter BX02 nạp lại được trên CUDA (instance) và trên CPU (local);
  - `check_run` đạt cho cả hai run.

## 4. BX01: phân tích lỗi

| Chỉ số verifier (64 ứng viên) | Giá trị |
|---|---|
| ACCEPT / REJECT / INVALID | 41 / 23 / 0 (accept rate 0,64) |
| Ứng viên đúng (sẽ thành TP nếu thêm) | 15 (tỉ lệ cơ sở 0,23) |
| Đúng và được nhận / đúng nhưng bị loại | 13 / 2 |
| Sai nhưng được nhận / sai và bị loại | 28 / 21 |
| Verifier precision / recall | **0,317 / 0,867** |

- **Các mốc so sánh:**

  | Hệ | Typed P | Typed R | Typed F1 |
  |---|---|---|---|
  | B06 | 0,663 | 0,396 | 0,496 |
  | BX01 | 0,551 | 0,472 | 0,509 |
  | Naive union | 0,484 | 0,484 | 0,484 |
  | Oracle | 0,700 | 0,484 | 0,573 |

  BX01 thu được khoảng 1/6 khoảng cách từ B06 lên oracle (+0,012 trên +0,076 có thể đạt).
- **FN phục hồi:** 12 trên 96 FN của B06. Bộ lọc đã giới hạn trần ở 14: chỉ 14 FN của B06 có ứng viên B03 hợp lệ
  tương ứng.
- **Không mất TP nào**, vì sự kiện B06 được giữ nguyên.
- **28 FP được thêm** chủ yếu là `spurious` (18), tiếp đến `evidence_mismatch` (4), `wrong_type` (4) và
  `duplicate` (2). Zero-event FP tăng từ 2/20 lên 6/20 bài.
- **Theo loại:**
  - `other` và `legal_regulatory` có nhiều ứng viên đúng nhất (5 và 6);
  - `corporate_change` có 16 ứng viên nhưng chỉ 1 đúng, verifier vẫn nhận 5.
- **Vì sao không giúp nhiều:** verifier cùng họ model, không fine-tune, có xu hướng đồng ý. Nó nhận 64 % ứng viên
  trong khi chỉ 23 % là đúng. Theo đếm từ khoá trong phần `reason` của verifier: 9/23 lý do REJECT và 9/41 lý do ACCEPT
  nhắc tới kế hoạch ("plan"). Như vậy verifier xử lý không nhất quán các sự kiện dự kiến, trong khi guideline O25
  tính kế hoạch là sự kiện. Chỉ 4/23 lý do REJECT nhắc tới trùng lặp. Đây là kết quả của **một** verifier, một prompt, một model: không cho thấy họ
  phương pháp "hybrid + verification" thất bại.

## 5. BX02: phân tích lỗi

### 5.1 Theo loại sự kiện (typed F1)

| Loại (support) | B06 refit | B06I | BX02 |
|---|---|---|---|
| earnings (16) | 0,857 | 0,815 | **0,909** |
| business_deal (28) | 0,531 | 0,522 | **0,638** |
| legal_regulatory (30) | 0,556 | 0,520 | **0,667** |
| product_operations (29) | 0,458 | 0,367 | **0,594** |
| corporate_change (8) | **0,500** | 0,333 | 0,235 |
| other (48) | 0,286 | 0,129 | **0,494** |

- Mức tăng lớn nhất ở `other`: recall 0,19 → 0,46. Đây là loại có nhiều sự kiện nhất và B06 bỏ sót nhiều nhất.
- `corporate_change` giảm (P 0,22, 7 FP), nhưng support chỉ 8 nên chưa đủ để kết luận.

### 5.2 Recall theo nhóm

| Nhóm | B06 | BX02 |
|---|---|---|
| Bài 2 sự kiện | 0,25 | 0,53 |
| Bài ≥ 3 sự kiện | 0,34 | 0,51 |
| Bài dài ≥ 4.736 ký tự | 0,28 | 0,56 |
| Evidence ở giữa bài | 0,25 | 0,47 |
| Evidence ở cuối bài | 0,23 | 0,52 |
| Sự kiện thứ 2 trở đi | 0,27 | 0,41 |

- **Nhiều sự kiện cùng loại trong một bài** (52 sự kiện tham chiếu): B06 19, BX02 25 (0,37 → 0,48).
- **Sự kiện duy nhất của loại đó trong bài:** 0,41 → 0,64.
- Vậy BX02 giúp nhiều nhất khi chỉ cần "tìm sự kiện loại T", và giúp ít hơn khi phải liệt kê nhiều sự kiện cùng loại.

### 5.3 Prompt âm, merge và type mismatch

- **Prompt âm** (bài không có sự kiện loại đó): 563. Có output ở 39 prompt (6,9 %), sinh 43 sự kiện. Mọi sự kiện
  này đều là FP về loại.
  - Theo loại: `other` 15,6 %, `legal_regulatory` 11,2 %, `product_operations` 7,9 %; `earnings` và
    `business_deal` khoảng 2 %.
- **Merge:**
  - 154 sự kiện trước merge, giữ 154;
  - 0 trùng cùng loại;
  - **0 type mismatch** (model luôn ghi đúng loại của prompt);
  - 15 cặp gần trùng khác loại được giữ (`product_operations` 6, `corporate_change` 5, `other` 4), góp phần vào FP
    `wrong_type` và `duplicate`.

### 5.4 Phân rã lỗi

| | B06 | B06I | BX01 | BX02 |
|---|---|---|---|---|
| FN: missing (detection) | 74 | 85 | 58 | **46** |
| FN: wrong_type (classification) | 11 | 10 | 15 | **6** |
| FN: evidence_mismatch | 11 | 13 | 11 | 13 |
| FP: spurious | 10 | 12 | 30 | 32 |
| FP: wrong_type | 11 | 10 | 15 | 11 |
| FP: evidence_mismatch | 11 | 12 | 13 | 10 |
| FP: duplicate | 0 | 2 | 3 | 7 |

- **Detection:** BX02 giảm FN `missing` từ 74 xuống 46. Đây là nguồn cải thiện chính.
- **Classification:** FN `wrong_type` giảm từ 11 xuống 6 (matched type accuracy 0,89).
- **Evidence matching:** gần như không đổi.
- **Participant:**
  - F1 trên các cặp match: 0,667 → 0,723;
  - end-to-end: 0,363 → 0,465 (chủ yếu nhờ có thêm sự kiện được match).
- **Grounding:** tỉ lệ exact verbatim giảm nhẹ 0,980 → 0,961; evidence không grounding 2,2 %.
- **Dự đoán thừa:** zero-event FP 2/20 → 6/20 bài, FP spurious 10 → 32.
- **Số sự kiện:** MAE 0,678 → 0,548.

### 5.5 Training và chi phí

**Loss inner-val:**

| Epoch | Loss inner-val | Ghi chú |
|---|---|---|
| 0 (adapter B06 inner) | 0,0631 | |
| 1 | **0,0560** | best |
| 2 | 0,0592 | |

- Train loss: 0,047 (epoch 1) → 0,027 (epoch 2). Early stopping chọn epoch 1.
- Loss tính trên request theo loại, nên không so trực tiếp được với loss của B06.

**Chi phí:**

- Train: 4.217 s cho 1.173 cặp, cộng 150 s val ở epoch 0 (khoảng 0,49 USD theo giá GPU).
- Suy luận: 702 request, 2,42 M prompt token, 59,0 s. B06 cần 117 request và 23,9 s, tức BX02 chậm hơn khoảng 2,5 lần.
- vLLM bật prefix caching và sáu request của một chunk đứng cạnh nhau trong batch, nên thời gian đo được tăng
  khoảng 2,5 lần chứ không phải 6 lần.

### 5.6 Vì sao BX02 giúp

1. Mỗi request chỉ hỏi một loại, kèm định nghĩa của loại đó. Model không phải "nhớ" quét đủ sáu loại trong một lần
   sinh. Điều này phù hợp với việc FN `missing` giảm mạnh nhất, nhất là ở `other`, loại B06 thường bỏ qua.
2. Dữ liệu train có nhiều target rỗng hơn (cặp âm), nên model học cách nói "không có" theo từng loại. Tuy vậy, cặp âm
   chỉ lấy 10 %, nên FP trên prompt âm vẫn còn 6,9 %.
3. **Yếu tố gây nhiễu không tách được:** BX02 được train thêm hai epoch (cho thấy một epoch) từ adapter B06 inner. B06
   inner đã dừng sớm theo patience trên định dạng gốc, nên mức tăng khó chỉ do train thêm. Tuy vậy, không có thực
   nghiệm đối chứng "train thêm với định dạng gốc".

## 6. So sánh chung B06, BX01, BX02

| | So với B06 refit | Lỗi được sửa | Lỗi mới |
|---|---|---|---|
| BX01 | +0,012 (chưa tách khỏi 0) | 12 FN → TP | 28 FP (chủ yếu spurious) |
| BX02 | +0,105 (CI không chứa 0) | 39 FN → TP | 8 TP bị mất, 47 FP mới |

- **Cơ chế:** BX01 chỉ thêm sự kiện của hệ khác, nên trần recall bị giới hạn bởi B03 và bộ lọc (tối đa 14 FN). BX02
  thay đổi cách model tìm sự kiện, nên đạt recall cao hơn cả oracle của BX01 (0,591 so với 0,484).
- **Lỗi còn lại của BX02:**
  - 46 sự kiện bị bỏ sót;
  - 32 FP spurious;
  - 13 lỗi evidence lệch;
  - FP trên prompt âm ở các loại khó phân biệt (`other`, `legal_regulatory`).

## 7. Hạn chế

- **Exploratory, một cấu hình, một seed.** CI chỉ phản ánh bất định của mẫu Dev (115 bài, 103 nhóm), không phản ánh
  bất định do seed hay do lựa chọn cấu hình.
- **Dev đã được phân tích rất nhiều lần** (B00–B09, B08/B09 post-hoc, Final Report). BX01/BX02 được thiết kế sau khi
  đã thấy kết quả Dev và Test của B06, nên có rủi ro "garden of forking paths". Cấu hình được cố định trước khi chạy,
  nhưng giả thuyết không độc lập với Dev.
- **Không có held-out confirmation.** Test đã dùng một lần và không được mở lại. Mức F1 0,601 của BX02 là ước lượng
  trên Dev, không phải hiệu năng trên dữ liệu mới.
- **BX02 không refit trên toàn Train**, và có yếu tố gây nhiễu do train thêm (mục 5.6).
- **BX01 phụ thuộc vào B03 và B06 đã có.** Tổng chi phí suy luận là B03 + B06 + verifier.
- **Bộ tham chiếu do một annotator gán và duyệt**, không đo agreement.
- Các con số "would be TP", "naive union", "oracle" đều đọc nhãn Dev, chỉ dùng để chẩn đoán.

## 8. Khuyến nghị

- **Giữ B06 refit** làm mô hình chính thức cho triển khai, theo đúng lựa chọn và Final Test đã chốt. Báo cáo này không
  thay đổi lựa chọn đó.
- **BX02** cho tín hiệu dương rõ trên Dev, nhưng là kết quả exploratory, chưa được xác nhận trên dữ liệu held-out, và
  có chi phí suy luận cao hơn khoảng 2,5 lần. Không nên thay B06 bằng BX02 chỉ dựa trên bằng chứng này. Mọi quyết
  định tiếp theo thuộc về owner.
- **BX01** không cho thấy lợi ích rõ so với chi phí của việc chạy thêm B03 và verifier.

## 9. Đường dẫn

- **Code:**
  - `experiments/experiment_b/src/se363_experiment_b/{extension.py, bx02.py, extension_run.py}`;
  - `analysis/extension.py`, `analysis/systems.py` (B06I, BX01, BX02);
  - cấu hình: `configs/bx01_hybrid_event_verification.toml`, `configs/bx02_event_type_conditioned_qlora.toml`;
  - prompt: `prompts/bx01_verifier_v1.md`, `prompts/bx01_verifier_system_v1.md`, `prompts/bx02_type_instruction_v1.md`;
  - test: `tests/test_extension.py`.
- **Run:**
  - `experiments/outputs/experiment_b/BX01_hybrid_event_verification/run_20261228T074809Z-s318-922a049d-full/`;
  - `experiments/outputs/experiment_b/BX02_event_type_conditioned_qlora/run_20261228T075213Z-s2-d3dca715-full/`.
  - Mỗi run có resolved config, manifest, metrics JSON, log, SHA256SUMS. Prediction nằm trong `predictions/`
    (git-ignored).
- **Checkpoint:** `experiments/model_artifacts/experiment_b/BX02_event_type_conditioned_qlora/20261228T075213Z-s2-d3dca715-full__inner/`
  (adapter epoch 1, SHA256SUMS, báo cáo nạp lại CUDA và CPU; git-ignored). BX01 không có checkpoint.
- **CPU preflight:** `experiments/outputs/experiment_b/_extension_preflight/extension_cpu_preflight.json`.
- **Chi phí:** `experiments/outputs/experiment_b/_extension_costs/bx01_bx02_gpu_cost.json`.
- **Notebook thực nghiệm:**
  - `experiments/notebooks/experiment_b/BX01_hybrid_event_verification.ipynb`;
  - `experiments/notebooks/experiment_b/BX02_event_type_conditioned_qlora.ipynb`;
  - bản đã chạy: `experiments/outputs/experiment_b/_executed/BX0*__20261228T161421.ipynb`.
- **Notebook phân tích lỗi:** `experiments/notebooks/error_analysis/experiment_b/07_extension_bx01_bx02.ipynb`.
  - Run phân tích: `experiments/outputs/error_analysis/experiment_b/run_20261228T091413Z-nos-56d9e03e-analysis/`.
  - Gồm 25 bảng CSV trong `tables/`; hình fig23–fig30 (PNG 300 DPI + SVG + CSV) trong `figures/`;
    `metrics/extension_comparison.json`.
