# Experiment B: kết quả trên Dev, error analysis, chi phí và đề xuất cho Test (2026-12-27, cập nhật 2026-12-28)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

> **Cập nhật trạng thái 2026-12-28 (sau Final Test):** owner đã duyệt toàn bộ kết quả Dev (gồm B05-R, B08, B09), model đã được chọn và freeze, Final Test của B00, B03 và B06 refit đã chạy xong. Kết quả Test, chi phí cuối và trả lời các câu hỏi nghiên cứu nằm trong `EXPERIMENT_B_FINAL_REPORT_vi.md`. Các câu "chưa chạy Test", "chờ owner duyệt" và các số credit/dự phòng bên dưới là trạng thái tại thời điểm viết, giữ nguyên làm lịch sử. Chi phí toàn bộ Experiment B: 4,442 USD; credit còn 0,9905 USD.

> **Phạm vi.** Đây là kết quả trên **Dev** (115 bài), mỗi cấu hình chạy với một seed chính thức. Nhãn tham chiếu là
> **prelabel do LLM sinh**, chưa được con người kiểm định độc lập. Vì vậy mọi điểm số dưới đây đo mức đồng thuận với
> reference đó, không phải độ chính xác so với human gold. **Chưa chạy Test** và chưa freeze; cả hai việc đều chờ
> owner duyệt.

## 1. Tóm tắt

- Đã chạy xong toàn bộ ma trận B00–B07 trên Dev. Mọi run và artifact đã được tải về, checksum khớp và kiểm tra
  reload đạt. **Không còn GPU instance nào, chi phí đã dừng.**
- Cặp SFT chính thức là **refit**, vì cả B05 và B06 đều refit xong. Quyết định này được ghi một lần trong
  `_dev_official/pair_decision.json`, trước khi chấm Dev.
- Hệ tốt nhất trên Dev là **B06 (Qwen3-4B QLoRA, refit)**: typed micro F1 **0,496**, CI95 [0,390; 0,597].
- Hệ không fine-tune tốt nhất là **B03 (few-shot retrieval)**: typed micro F1 0,317, CI95 [0,248; 0,395].
- **B05 (ViT5) thất bại hoàn toàn:** 115/115 bài không sinh được JSON, typed F1 = 0. Nguyên nhân gốc nằm ở §4. Đây
  là hệ quả của phương án D2 đã duyệt, không phải do code chạy sai thiết kế. **Cần owner quyết định** (§8).
- Chi phí GPU thực tế là **3,121 USD**: credit giảm từ 5,4324 còn 2,3111. Không nạp thêm tiền và còn đủ dự phòng
  cho Test.
- *(2026-12-28)* B05-R (§9, typed F1 0,303) đã được owner duyệt. Hai thực nghiệm post-hoc B08 và B09 (§10) không cải
  thiện so với B06 (B09 trùng hệt; B08 −0,052, CI paired loại trừ 0). Credit hiện còn 1,1170 USD.

## 2. Bảng tổng hợp (Dev, chính thức)

Typed = typed event micro F1 (metric chính). CI95 tính bằng bootstrap theo leakage group, 2.000 mẫu, seed 318.
Cột "fail" là tỷ lệ bài có ít nhất một chunk không parse được.

| ID | Run ID | Typed F1 [CI95] | P | R | Detect F1 | Macro F1 | Part. e2e F1 | Type acc | MAE | fail |
|---|---|---|---|---|---|---|---|---|---|---|
| B00 | Phase 3.18 (import) | 0,250 [0,187; 0,316] | 0,248 | 0,252 | 0,331 | 0,287 | 0,174 | 0,736 | 1,25 | 0,000 |
| B01 | 20261227T145005Z-s318-9a95dac7-full | 0,260 [0,190; 0,339] | 0,256 | 0,264 | 0,347 | 0,307 | 0,162 | 0,750 | 1,30 | 0,035 |
| B02 | 20261227T150308Z-s318-e68f1d6e-full | 0,198 [0,143; 0,258] | 0,169 | 0,239 | 0,344 | 0,225 | 0,146 | 0,576 | 1,37 | 0,000 |
| B03 | 20261227T150646Z-s318-e23f4362-full | **0,317** [0,248; 0,395] | 0,313 | 0,321 | 0,422 | 0,308 | 0,181 | 0,750 | 0,94 | 0,017 |
| B04 | 20261227T145437Z-s318-4f78fc09-full | 0,218 [0,159; 0,291] | 0,222 | 0,214 | 0,314 | 0,248 | 0,148 | 0,694 | 1,32 | 0,043 |
| B07 | 20261227T151226Z-s318-1ea4feaa-full | 0,267 [0,210; 0,325] | 0,253 | 0,283 | 0,404 | 0,275 | 0,141 | 0,647 | 1,09 | 0,043 |
| B05 | 20261227T145123Z-s2-717a32c1-full (refit) | 0,000 [0; 0] | 0 | 0 | 0 | 0 | 0 | – | 1,38 | **1,000** |
| B06 | 20261227T151437Z-s2-0e3c11ff-full (refit) | **0,496** [0,390; 0,597] | 0,663 | 0,396 | 0,583 | 0,531 | 0,363 | 0,851 | 0,68 | 0,000 |

### 2.1. Đường dẫn, checksum, reload, chi phí

Tất cả đường dẫn tính từ gốc repo. Không đường dẫn nào được versioned trong git: output được theo dõi giống
Experiment A (metrics và manifest), còn predictions, logs, inputs, packages, weights và checkpoints đều bị ignore.

| ID | Output local | Model artifact local | Checksum / reload | Chi phí |
|---|---|---|---|---|
| B00 | `experiments/outputs/experiment_b/B00_zero_shot_reuse/` | – | `SHA256SUMS` OK | 0 (reuse) |
| B01 | `experiments/outputs/experiment_b/B01_zero_shot_low_temp/run_…9a95dac7-full/` | – | run `SHA256SUMS` OK, đủ 184 + 115 bài | 0,079 |
| B02 | `…/B02_fewshot_fixed/run_…e68f1d6e-full/` | – | OK, 184 + 115 | 0,059 |
| B03 | `…/B03_fewshot_retrieval/run_…e23f4362-full/` | – | OK, 184 + 115 | 0,070 |
| B04 | `…/B04_ner_assisted/run_…4f78fc09-full/` | – | OK, 115 (chỉ Dev, theo thiết kế) | 0,104 |
| B07 | `…/B07_evidence_first/run_…1ea4feaa-full/` | – | OK, 184 + 115 | 0,099 |
| B05 | `…/B05_vit5_sft/run_…717a32c1-full/` | `experiments/model_artifacts/experiment_b/B05_vit5_sft/20261227T145123Z-s2-717a32c1-full__{inner,refit}/` (867 MB mỗi variant) | `SHA256SUMS` OK. Reload strict trên CUDA (tensor bằng `best.pt`) và CPU: đạt | 0,623 |
| B06 | `…/B06_qwen3_qlora/run_…0e3c11ff-full/` | `…/B06_qwen3_qlora/20261227T151437Z-s2-0e3c11ff-full__{inner,refit}/` (142 MB mỗi variant) và `…/B06_qwen3_qlora/_checkpoints/20261227T151437Z-s2-0e3c11ff-full/` | `SHA256SUMS` OK. Reload PEFT trên base thật (CUDA): 504/504 tensor bằng file và `best.pt`, logits hữu hạn. Local: kiểm cấu trúc đạt | 1,558 |
| – | máy gpu1 đầu tiên (bị thay) | – | – | 0,304 |

Chi phí của từng run prompting được chia từ chi phí máy gpu3 (0,411 USD) theo thời gian chạy của từng task.

Digest của `SHA256SUMS` cho từng artifact:

| Artifact | Digest |
|---|---|
| B05 inner | `0802e50fb0df3a4b…` |
| B05 refit | `90a0ec3d4882f44d…` |
| B06 inner | `76a7923b36c08530…` |
| B06 refit | `0fc51d4b4f1c1c56…` |

Mỗi artifact có các file:
- `model/` hoặc `adapter/`, cùng tokenizer;
- `base/` (B06: config và tokenizer của revision đã pin; không copy base weights);
- `config.json`, `artifact_manifest.json`, `README.md` (hướng dẫn reload), `metrics/`;
- `verification/reload_{cuda,cpu}_*.json`.

### 2.2. Training, runtime, VRAM

| | B05 ViT5-base full SFT | B06 Qwen3-4B QLoRA |
|---|---|---|
| Input | full-document 4.096, batch 16.384 token, grad_accum 4, **không dùng fallback** | không cắt (chuỗi dài nhất 5.520 ≤ 8.192) |
| VRAM preflight | các batch nặng nhất (forward + backward + AdamW, bf16): đạt ngay ở budget đã cấu hình | chuỗi dài nhất: peak 14,7 GiB / 22 GiB |
| Inner | 9 epoch, early stop (patience 4), best epoch 5, inner-val loss 0,516; 448 s | 6 epoch, early stop (patience 3), best epoch 3, inner-val loss 0,074; 7.359 s |
| Refit (920 bài) | 5 epoch, 289 s, hoàn thành | 3 epoch, 4.320 s, hoàn thành |
| Peak VRAM (allocated / reserved) | 11,0 / 21,9 GiB | 15,8 / 19,4 GiB |
| Inner-val typed F1 (chẩn đoán) | 0,000 (thất bại 100%) | 0,447 |
| Thời gian task trên máy | 30 phút | 203 phút (gồm lần smoke đầu bị lỗi parse, xem §6) |

Với prompting (vLLM BF16), mỗi task mất 4–8 phút, nạp engine 33–48 s. VRAM của prompting không có ý nghĩa so sánh,
vì vLLM cấp phát trước theo `gpu_memory_utilization`.

## 3. Error analysis (Dev)

**Typed F1 theo loại sự kiện.** Support lần lượt: earnings 16, business_deal 28, legal_regulatory 30,
product_operations 29, corporate_change 8, other 48.

| | earnings | business_deal | legal_reg. | product_ops | corp._change | other |
|---|---|---|---|---|---|---|
| B01 | 0,50 | 0,37 | 0,34 | 0,24 | 0,30 | 0,09 |
| B02 | 0,32 | 0,36 | 0,23 | 0,11 | 0,12 | 0,21 |
| B03 | 0,20 | 0,44 | 0,44 | 0,34 | 0,18 | 0,24 |
| B04 | 0,38 | 0,37 | 0,26 | 0,17 | 0,17 | 0,13 |
| B07 | 0,50 | 0,28 | 0,32 | 0,24 | 0,09 | 0,23 |
| B06 | **0,86** | **0,53** | **0,56** | **0,46** | **0,50** | 0,29 |

**Loại lỗi.** "Spurious" là sự kiện dự đoán thừa, "missing" là sự kiện bị bỏ sót.

| | spurious | missing | FP trên 20 bài không có sự kiện | tỷ lệ bài 0-event bị gán sự kiện |
|---|---|---|---|---|
| B01 | 108 | 103 | 31 | 0,55 |
| B02 | 159 | 93 | 43 | 0,85 |
| B03 | 95 | 91 | 18 | 0,70 |
| B04 | 104 | 110 | 22 | 0,50 |
| B07 | 110 | 91 | 23 | 0,80 |
| B06 | **21** | 85 | **3** | **0,10** |

Nhận xét:

1. **SFT trên Qwen (B06) vượt hẳn prompting.**
   - B06 tăng +0,18 typed F1 so với B03 và +0,24 so với B01.
   - Phần lớn mức tăng đến từ precision: 0,66 so với 0,25–0,31. Số sự kiện spurious giảm từ khoảng 100 xuống 21,
     và gần như hết gán nhầm sự kiện cho bài không có sự kiện.
   - Type accuracy trên các cặp khớp đạt 0,85, so với 0,58–0,75 của prompting.
   - Điểm yếu còn lại của B06 là **recall** (0,40): còn 85 sự kiện bị bỏ sót, nhất là ở bài có nhiều sự kiện
     (recall 0,25 với bài có 2 sự kiện) và ở loại `other` (F1 0,29).
   - CI95 của B06 và B03 chồng nhau rất ít (0,390 so với 0,395). Vì chỉ có một seed và bootstrap không ghép cặp,
     chênh lệch này nên được diễn giải thận trọng.
     *(Cập nhật 2026-12-28: paired bootstrap B06 − B03 trên Dev là +0,179 [0,060; 0,284], CI không chứa 0; xem
     Final Report §13. Chồng lấn CI không ghép cặp không phải là kiểm định so sánh.)*
2. **Prompting.**
   - Retrieval few-shot (B03) là biến thể duy nhất cải thiện rõ so với zero-shot (0,317 so với 0,260), tuy CI vẫn
     chồng nhau. Mức cải thiện đến từ ít spurious hơn và MAE số sự kiện thấp nhất (0,94).
   - Ba demo cố định (B02) làm **giảm** điểm (0,198): type accuracy rơi xuống 0,58, model gán thừa
     `corporate_change` (33) và `product_operations` (61), và gán sự kiện cho 85% bài 0-event. Demo cố định có vẻ
     làm lệch phân phối nhãn.
   - Gợi ý từ NER (B04, dùng candidate của A06) không giúp được (0,218).
   - Evidence-first (B07) tăng detection F1 (0,404) nhưng typed F1 không tăng (0,267). Evidence F1 thấp nhất
     (0,57), và 4,3% bài thất bại ở bước sinh.
   - Giảm temperature (B01 so với B00) gần như không đổi kết quả (0,260 so với 0,250).
3. **Nhóm loại phổ biến của prompting:** spurious `product_operations`, `other` và `legal_regulatory`. Prompting
   có xu hướng gán sự kiện cho các mô tả hoạt động thường ngày.
4. **Độ dài bài:** mọi hệ đều giảm điểm trên bài dài nhất (≥ 4.736 ký tự). Ví dụ B06 đạt 0,54 ở bài ngắn nhưng
   chỉ 0,38 ở bài dài; B02 chỉ 0,12 ở bài dài.
5. **Nguồn:** `thoibaonganhang` khó nhất với mọi hệ (B06 0,37, prompting 0,09–0,21). `cafef` dễ nhất với B06
   (0,63).
6. **Lỗi sinh:**
   - Prompting thất bại 0–4,3% số bài; các lỗi này đều được tính là bỏ sót.
   - B06 không có bài nào thất bại.
   - B05 thất bại 100% (xem §4).

## 4. B05: chẩn đoán thất bại

- **Triệu chứng.** Trên cả 115 bài Dev và 184 bài inner-val, ViT5 sinh đủ 1.536 token (`finish_reason=length`),
  và tất cả đều là token PAD. Văn bản giải mã vì thế rỗng và không có JSON. Inner-val chẩn đoán cũng thất bại
  100%.
- **Training không có vấn đề.** Loss hội tụ: val loss 0,516, train loss 0,44. Khi teacher-forcing, accuracy token
  đạt 95,6% (kiểm trên một bài inner-val thuộc Train).
- **Nguyên nhân gốc** (kiểm trên artifact đã tải về, CPU):
  - Phương án D2 thêm 22 ký tự (`{ } “ ” – ’ ‘ …`) vào tokenizer. Hàng embedding của chúng được khởi tạo bằng
    **cùng một** vector trung bình, đúng như thiết kế.
  - Embedding tied với lm_head. Với lr 1e-4 trong khoảng 290 bước, các hàng embedding gần như không đổi: hàng gốc
    dịch trung bình 0,04 về chuẩn.
  - Sau training, 22 hàng mới **vẫn gần như trùng nhau** (khoảng cách trung bình 0,05–0,07, so với 57,7 giữa các
    hàng gốc) và có chuẩn nhỏ (26 so với 60).
  - Vì vậy logit của `{` (token đầu tiên của mọi target) luôn thua PAD: −4,66 so với −0,89 ở bước đầu. Model chọn
    PAD, mà PAD cũng là decoder start, nên model lặp PAD mãi. Khi teacher-forcing, model chỉ sai đúng ở các vị
    trí của token mở rộng.
- **Vì sao kiểm tra trước GPU không phát hiện:**
  - Smoke CPU dùng T5 nhỏ khởi tạo ngẫu nhiên, vốn đã sinh rỗng.
  - Khi xác minh reload, việc so khớp sinh lại cũng "khớp" một cách tầm thường vì cả hai đầu đều rỗng.
  - Không có kiểm tra nào đánh giá chất lượng output của model SFT trước khi chạy full. Đây là thiếu sót của quy
    trình kiểm tra.
- **Chưa sửa gì.** Mọi cách sửa đều thay đổi phương pháp sau khi đã thấy kết quả Dev (§8).

## 5. Chi phí và ngân sách

| Instance | Vai trò | Giá (USD/h) | Chi phí | Ghi chú |
|---|---|---|---|---|
| 68339794 | gpu1 (đầu tiên) | 0,432 | 0,304 | host chỉ tải được ~0,23 MB/s nên không cài xong. Đã destroy và thay; trên máy không có artifact |
| 68339806 | gpu3 prompting | 0,422 | 0,411 | B01, B04, B02, B03, B07 |
| 68339798 | gpu2 ViT5 | 0,449 | 0,623 | B05 (gồm ~22 phút tải 1,7 GB artifact) |
| 68345686 | gpu1 thay thế | 0,422 | 1,558 | B06 |
| **Tổng theo uptime × giá** | | | **2,896** | |
| **Credit thực giảm** | | | **3,121** | 5,4324 → 2,3111. Phần chênh 0,225 là phí Vast ngoài giờ chạy (lưu trữ, giai đoạn tạo và loading máy) |

- Không lúc nào chi phí dự kiến vượt guard. Guard được nâng từ 4,40 lên 4,65 khi thay host, đúng bằng khoản dự
  phòng thay máy 0,25 đã duyệt.
- Credit còn 2,31 USD, nhiều hơn khoản dự phòng Test 0,40 USD.
- Không nạp thêm tiền. Cả 4 instance đều đã destroy và Vast xác nhận không còn instance nào.

## 6. Sự cố và sai khác so với kế hoạch (ghi nhận đầy đủ)

1. **Thay host gpu1:** host đầu tiên không cài được môi trường vì băng thông quá thấp; mất 0,30 USD, không mất
   dữ liệu. Host thay thế là `175.142.211.73`, cùng host với gpu3 và đã chứng minh tốt.
2. **Lỗi parse kết quả vLLM** của B06:
   - vLLM ghi log shutdown ra stdout *sau* dòng JSON kết quả, nên lần GPU smoke đầu thất bại ở bước parse, dù
     train và sinh đều đã xong.
   - Đã sửa `pipeline.generate_qwen` (dòng kết quả mang tiền tố `SE363_RESULT `) và đưa lên gpu1 trước khi chạy
     smoke lại và chạy full.
   - Vì vậy `source_tree_sha256` của run B06 khác với các run khác. Bản sửa không đổi phương pháp hay output.
   - Scheduler đã được dừng trước khi kịp tắt refit vì lần FAILED này; cờ refit không bị tắt.
3. **Test isolation:** `tests/conftest.py` được thay trên instance để test không đọc deadline thật của campaign.
   Chỉ file test thay đổi, không thuộc source tree được băm.
4. **GPU bundle** không còn chứa `test.jsonl` và các file leakage. Chỉ gửi `split_manifest.json` (digest),
   `train.jsonl` và `dev.jsonl`, nên bundle có **0 Test ID**. Đã kiểm bằng cách chạy smoke từ bundle đã giải nén.
5. **Cảnh báo OOM của B05** lúc dựng model refit: allocator tự giải phóng cache và cấp phát lại thành công; các
   epoch refit chạy bình thường.
6. **Checkpoint:**
   - B06: `best.pt` và `last.pt` của inner (bản cuối) và refit (ảnh chụp sau epoch 2/3) đã được đồng bộ trong lúc
     train và chuyển vào `model_artifacts/…/_checkpoints/`.
   - **B05: không có checkpoint nào ở local.** Run chỉ dài 29 phút, ngắn hơn chu kỳ sync 30 phút, và bộ đếm bị
     reset khi scheduler khởi động lại. Trọng số best vẫn còn đầy đủ trong model export (đã kiểm tensor bằng
     `best.pt` trên máy), nhưng **checkpoint resume (có optimizer) đã mất** cùng instance. Đây là thiếu sót so
     với yêu cầu 3 của owner.
7. **`campaign.toml`** (guard 4,65) nằm trong `configs/`, nên mã băm source ở local khác bản trên instance. Các run
   trên GPU không đọc giá trị này.
8. **Xác minh reload B05:** điều kiện đạt là load strict cộng tensor bằng checkpoint. So khớp sinh lại chỉ để báo
   cáo (giải mã GPU không tất định bit), và với B05 nó khớp tầm thường vì output rỗng.

## 7. Đề xuất cho Test (chưa chạy, chờ owner duyệt)

Quy tắc đã chốt trước khi chạy (§6.5 của thiết kế): chọn theo typed micro F1 trên Dev, đúng 3 hệ.

| Vai trò | Hệ | Typed F1 Dev |
|---|---|---|
| Baseline | **B00** (chạy B0 trên Test một lần, cùng fingerprint) | 0,250 |
| Không fine-tune tốt nhất | **B03** (retrieval few-shot; pool retrieval chỉ gồm Train không bị flag) | 0,317 |
| Fine-tune tốt nhất | **B06 refit** (adapter `…0e3c11ff-full__refit`) | 0,496 |

**Model được đề xuất chọn: B06 (Qwen3-4B QLoRA, refit).** Lựa chọn này không phụ thuộc vào cách xử lý B05.

Để chạy Test cần: một instance (vLLM và base Qwen tải theo revision đã pin), dự phòng 0,40 USD và credit còn đủ.
Trình tự sẽ là `freeze` → `test-assets` (B03 retrieval) → `test-bundle` → `test-predict` B00/B03/B06 →
`test-score`, chỉ sau khi owner duyệt.

## 8. Quyết định cần owner

**B05.** Có hai lựa chọn:

- **(A) Đề xuất:** giữ B05 = 0 làm kết quả chính thức của phương án D2, kèm chẩn đoán ở §4. B05 sẽ được báo cáo
  như một phát hiện về rủi ro khi mở rộng vocabulary bằng khởi tạo trung bình cho model seq2seq có tied
  embedding.
- **(B)** Duyệt một lần chạy lại có sửa, ví dụ khởi tạo mỗi token mới từ embedding của token tương đương, hoặc
  dùng learning rate riêng cho các hàng embedding mới.
  - Đây là **thay đổi phương pháp sau khi đã thấy Dev** và là cấu hình ngoài ma trận B00–B07.
  - Ước tính khoảng 0,6 USD trong số 1,9 USD còn dùng được sau dự phòng Test.

Cả hai lựa chọn đều không đổi đề xuất Test ở §7.

## 9. B05-R: post-hoc repair của B05 (2026-12-28)

> **Post-hoc.** Phương án sửa được quyết định **sau khi đã thấy kết quả B05 trên Dev**. B05-R không thuộc ma trận
> B00–B07 đăng ký trước. B05 gốc vẫn giữ nguyên kết quả (F1 = 0) và mọi artifact trong `_dev_official/`.
> Chỉ có một lần chạy, seed 2, với toàn bộ hyperparameter của B05. Test chưa được mở.

### 9.1. Root cause (đã kiểm chứng trên artifact B05)

Script và số liệu nằm trong `experiments/outputs/experiment_b/B05R_vit5_sft_repair/_diagnostics_20261228/`.
Toàn bộ chẩn đoán chỉ dùng bài Train/inner-val.

| Kiểm tra | Kết quả | Kết luận |
|---|---|---|
| Khởi tạo 22 token mới | 22 hàng **giống hệt nhau**, bằng embedding trung bình; norm 26,4 so với 60,1 của hàng gốc | Nguyên nhân gốc |
| Weight tying | `shared` = `lm_head` (cùng tensor, `tie_word_embeddings=true`) | Hàng mới đồng thời là vector output: logit của `{` `}` `–`… luôn bằng nhau |
| Gradient tại init (1 batch thật) | Hàng `{`: 0,11; `}`: 0,08; trung bình hàng thường: 0,007 | Gradient không bị chặn và không bị mask |
| Mức dịch chuyển của AdamW | lr 1e-4 × 116 bước ≤ 0,0116 mỗi phần tử, tức < 0,7% độ lớn embedding | Hàng mới không thể tách ra. Sau train, khoảng cách giữa chúng chỉ 0,05, so với 57,7 giữa các hàng gốc |
| Loss masking, PAD, EOS | Nhãn không có PAD, padding = −100, mọi target kết thúc bằng EOS; 20/20 vị trí token mới được tính loss | Đúng |
| Decoder start, generation config | `decoder_start=0`, pad 0, eos 1, greedy | Đúng |
| Teacher forcing (16 bài inner-val) | Đúng 97,3% ở token thường, **0%** ở token mới; token đúng đầu tiên `{` xếp hạng khoảng 18.000 | Model đã học cả bài toán, trừ các ký tự mới |
| Generation có ép prefix | Ép `{` làm token đầu → model sinh tiếp chuỗi JSON hợp lý và dừng bằng EOS | Decoder và EOS hoạt động |
| Generation tự do | Toàn PAD cho đến `max_new_tokens` | Hệ quả: token đầu không bao giờ là `{` |

Kết luận: nguyên nhân là **khởi tạo trùng nhau của các hàng mới, cộng với weight tying**, khiến các ký tự JSON không
phân biệt được ở cả input lẫn output. Phần còn lại của pipeline đã được kiểm tra và không có lỗi. CPU smoke và
verification của chiến dịch đầu không bắt được lỗi này: model tiny ngẫu nhiên cũng sinh rỗng, và phép so sánh
regeneration khớp một cách tầm thường.

### 9.2. Bản sửa tối thiểu (D2-R)

`SentinelTokenizer` trong `vit5_tokenizer.py`, cấu hình `configs/b05r_vit5_sft_repair.toml`
(`tokenizer.added_token_ids = "sentinel"`):
- Giữ nguyên văn bản và cách tách token của tokenizer mở rộng D2. Riêng 22 ký tự thêm được ánh xạ **song ánh ở mức id**
  sang 22 token sentinel `<extra_id_0..21>` đã được pretrain sẵn và phân biệt rõ (khoảng cách trung bình 29).
- Không resize: vocab vẫn là 36.096. Chuỗi literal `<extra_id_k>` trong văn bản không bao giờ encode thành sentinel.
- Artifact lưu thêm `token_id_map.json`; `vt.load_saved()` đọc lại đúng ánh xạ này.

Không đổi: JSON contract, model ViT5, dataset, inner split, evaluator, mọi hyperparameter (30/4, lr 1e-4, seed 2,
batch_tokens 16384, grad_accum 4, greedy, max_new_tokens 1536). Có thêm 1 unit test (49 test pass).

### 9.3. CPU smoke A/B với model thật (trước khi thuê GPU)

Cùng 16 bài inner-train ngắn nhất, cùng optimizer; hai nhánh chỉ khác cách đưa ký tự thêm vào model. Sinh tự do,
không teacher forcing:

| Nhánh | Epoch 5 (20 bước) | Epoch 10 | Epoch 15 | 8 bài inner-val giữ riêng |
|---|---|---|---|---|
| D2 (như B05) | 0/16 JSON | 0/16 JSON, 0/16 bắt đầu bằng `{` | 0/16 | 0/8 JSON |
| **D2-R (B05-R)** | 0/16 | **14/16 JSON, 16/16 `{`**, F1 0,54 | 13/16, F1 0,55 | 5/8 JSON (F1 0: chỉ 16 bài train) |

### 9.4. Chạy B05-R (1 RTX 4090)

- Run `B05R_vit5_sft_repair/run_20261227T192308Z-s2-f2dfcea8-full`. Artifact
  `model_artifacts/experiment_b/B05R_vit5_sft_repair/20261227T192308Z-s2-f2dfcea8-full__{inner,refit}`.
- Checkpoint `…/B05R_vit5_sft_repair/_checkpoints/20261227T192308Z-s2-f2dfcea8-full/{inner,refit}/{best,last}.pt`
  (8,6 GB).
- **Inner:** dừng sớm ở epoch 9, best epoch 5, inner-val loss **0,161** (B05: 0,516). Mỗi epoch khoảng 50 giây,
  peak 10,8 GiB reserved.
- **Refit:** 920 bài, 5 epoch (= best epoch), hoàn thành.
- **Đã kiểm tra trước khi destroy:**
  - checksum của run và artifact;
  - `check_run`;
  - reload CUDA trên máy và reload CPU ở local;
  - sha256 của cả 4 checkpoint;
  - `best.pt` của mỗi phase **bằng tensor** với artifact cùng phase;
  - `last.pt` reload được dưới dạng resume state (model, optimizer, scheduler, epoch 9 / 5).

  Kết quả nằm trong `_checkpoints/…/checkpoint_verification.json`.
- Instance được destroy lúc 20:04Z; không còn instance nào đang chạy.

### 9.5. Dev (variant refit, theo pair decision đã chốt; chấm ở `outputs/experiment_b/_dev_posthoc/B05R/`)

| Chỉ số (Dev, 115 bài) | B05 gốc | **B05-R refit (chính thức)** | B05-R inner (tham khảo) | B06 refit |
|---|---|---|---|---|
| Typed P / R | 0 / 0 | 0,486 / 0,220 | 0,436 / 0,277 | 0,663 / 0,396 |
| **Typed micro F1 [CI95]** | 0,000 | **0,303** [0,218; 0,393] | 0,339 [0,243; 0,439] | 0,496 [0,390; 0,597] |
| Typed macro F1 | 0 | 0,206 | 0,233 | 0,531 |
| Detection F1 | 0 | 0,372 | 0,423 | 0,583 |
| Participants (matched / end-to-end) | 0 / 0 | 0,246 / 0,063 | 0,257 / 0,057 | 0,667 / 0,363 |
| Evidence token F1 (matched) | 0 | 0,764 | 0,792 | 0,752 |
| Exact grounding | – | 0,765 | 0,802 | 0,980 |
| Zero-event FP rate | 0 | 0,35 | 0,60 | 0,10 |
| Event count MAE | 1,383 | 0,878 | 0,713 | 0,678 |
| Bài có output lỗi | 115/115 | **23/115** | 6/115 | 0/115 |

Đọc kết quả:
- Bản sửa khôi phục được khả năng sinh JSON: F1 tăng từ 0 lên 0,303. Như vậy B05 thất bại vì lỗi kỹ thuật, không
  phải vì ViT5 không làm được bài toán.
- B05-R vẫn kém xa B06 (0,303 so với 0,496; hai CI chỉ chồng lấn ít). B05-R cũng ngang B03 prompting (0,317).
- Hai hệ thống train trên cùng dữ liệu: refit 920 bài, cùng inner split.
- **Lỗi còn tồn tại.** 22/23 bài lỗi của refit là do chạm `max_new_tokens` = 1536, nên JSON bị cắt, một phần có dấu
  hiệu lặp. Bản inner chỉ có 4/115 bài như vậy. Participant end-to-end rất thấp (0,06), và grounding thấp hơn B06
  do normaliser của tokenizer gốc.
- Theo quy tắc đã chốt, variant chính thức là **refit**, dù inner có F1 Dev cao hơn. Không đổi variant theo điểm Dev.
- Chỉ có một seed, nên CI ở đây chỉ phản ánh bất định do mẫu Dev, không phản ánh biến động giữa các seed.

### 9.6. Chi phí B05-R

| Khoản (hóa đơn Vast, instance 68382773) | USD |
|---|---|
| GPU 0,368 USD/giờ × 46 phút (19:17Z–20:04Z) | 0,243 |
| Storage | 0,029 |
| Băng thông host download (pip, HF) | 0,239 |
| Băng thông host upload (tải run, artifact và 8,6 GB checkpoint về local) | 0,589 |
| **Tổng** | **1,100** (trần 1,20) |

Credit: 2,3012 → **1,2028 USD**, vẫn đủ dự phòng Test 0,40.

**Sai sót:** host này tính phí băng thông, khoản này không nằm trong `dph_total`, và tôi đã không lọc theo
`inet_up_cost` / `inet_down_cost`. Băng thông chiếm 0,83/1,10 USD. Từ nay khi chọn host phải lọc chi phí băng thông.

### 9.7. Thay đổi code (chưa commit)

- `vit5_tokenizer.py`: thêm `SentinelTokenizer`, `for_model` và `load_saved`.
- Wiring vào `pipeline`, `artifacts` và `final_test`.
- `config.py`: thêm `REPAIRS = ("B05R",)` và hyperparameter cố định cho B05R.
- `configs/b05r_vit5_sft_repair.toml`.
- `cli`: lệnh `run B05R` và `score-posthoc`.
- `sft_pair.score_posthoc`: chấm điểm, không ghi vào `_dev_official`.
- Script Vast:
  - `vast/pfetch.sh`: tải song song theo khúc, ghi thẳng vào file đích, kiểm tra sha256;
  - `local_fetch_task.sh` và `local_sync_checkpoints.sh` dùng `pfetch`;
  - `local_sync_checkpoints.sh` tải cả `last.pt` cho B05R;
  - `03_run_task.sh` nhận B05R.
- `scripts/verify_checkpoints.py`.

*(Cập nhật 2026-12-28)* Owner đã duyệt kết quả B05-R; không sửa hay train lại ViT5 thêm.

## 10. B08 và B09: thực nghiệm khám phá post-hoc (2026-12-28)

> **Post-hoc, khám phá.** Hai thực nghiệm được đề xuất **sau** phân tích lỗi trên Dev
> (`EXPERIMENT_B_ADVANCED_ERROR_ANALYSIS_vi.md` §7) và được owner duyệt. Mỗi thực nghiệm một cấu hình, seed 318,
> không tìm hyperparameter, không thêm seed, không kết hợp với nhau. Cả hai dùng tại chỗ adapter B06 refit chính
> thức (`…0e3c11ff-full__refit`, kiểm tra sha256 trước khi nạp), không train lại, không sao chép checkpoint.
> Reference không được dùng để tạo prompt, lọc prediction hay chọn sự kiện. Chưa freeze, chưa mở Test.

**Cấu hình:**
- **B09 (missing-event recovery):** pass 1 = prediction refit đã lưu của B06 (95 sự kiện, sha256 `fa7224e0…`), không
  chạy lại. Pass 2 = toàn văn bài + danh sách sự kiện đã trích, hỏi sự kiện còn thiếu
  (`prompts/b09_missing_events_v1.md`). Giữ mọi sự kiện pass 1; chỉ thêm ứng viên có evidence trích nguyên văn
  (`exact`/`normalized`) và không trùng (cùng loại, evidence chồng lấn ≥ 0,5). Ngân sách context: prompt dài nhất 5.186
  token, giới hạn 6.592; 0/117 request vượt, không cắt văn bản (request vượt sẽ bị bỏ qua và ghi log, không cắt).
- **B08 (chunk-based):** chunk 1.024 token, overlap 200; prompt, decoding và merge/dedup giữ nguyên như B06.
  203 request, 1,77 chunk/bài (tối đa 5); 0 request vượt context. Log merge cho từng sự kiện của từng chunk:
  107 giữ, 1 gộp, 0 mất khỏi merge.

**Kết quả trên Dev (eval-v3):**

| ID | Run ID | Typed F1 [CI95] | P | R | TP/FP/FN | Detect F1 | Part. e2e F1 | Grounding | FP bài 0 sự kiện | MAE |
|---|---|---|---|---|---|---|---|---|---|---|
| B06 | 20261227T151437Z-s2-0e3c11ff-full (refit) | 0,496 [0,390; 0,597] | 0,663 | 0,396 | 63/32/96 | 0,583 | 0,363 | 98,0% | 0,10 | 0,68 |
| B08 | 20261228T054236Z-s318-5c143804-full | 0,444 [0,352; 0,536] | 0,551 | 0,371 | 59/48/100 | 0,534 | 0,357 | 97,5% | 0,15 | 0,80 |
| B09 | 20261228T054122Z-s318-5daed525-full | 0,496 [0,390; 0,597] | 0,663 | 0,396 | 63/32/96 | 0,583 | 0,363 | 98,0% | 0,10 | 0,68 |

- **B09 trùng hệt B06.** Cả 117 output pass 2 là `{"events": []}` (kết thúc bình thường, 702 token sinh tổng cộng),
  nên 0 ứng viên, 0 sự kiện được thêm; paired bootstrap B09 − B06 = 0 ở mọi mẫu.
- **B08 kém hơn B06:** paired bootstrap typed F1 −0,052 [−0,098; −0,011], detection F1 −0,049 [−0,091; −0,006]. So
  với B06: phục hồi 3 FN, mất 7 TP, thêm 27 FP mới (16 spurious). Sự kiện phụ trong bài dài: 3/14 so với 1/14 của
  B06, mẫu quá nhỏ để kết luận.
- **Không giả thuyết nào được ủng hộ.** Phân tích chi tiết, bảng và hình 19–22:
  `EXPERIMENT_B_ADVANCED_ERROR_ANALYSIS_vi.md` §7B và notebook `06_posthoc_b08_b09.ipynb`.

**Chi phí (hóa đơn Vast, instance 68475985, RTX 4090, 0,401 USD/giờ, dùng chung cho cả hai):**

| Khoản | USD |
|---|---|
| GPU (05:34:50Z–05:44:50Z, 10 phút) | 0,063 |
| Storage (50 GB) | 0,003 |
| Băng thông download (11,8 GB × 0,0013 USD/GB: wheel, model Qwen3-4B) | 0,015 |
| Băng thông upload (tải run về local) | 0,001 |
| **Tổng** | **0,082** (trần 0,40) |

- Credit: 1,1986 → **1,1170 USD** (số 1,1986 được đọc ngay trước khi thuê; chênh 0,004 so với 1,2028 ở §9 là phí Vast phát sinh giữa hai lần đọc, không thuộc B08/B09). Vẫn giữ đủ 0,65 USD cho Final Test; không nạp thêm tiền.
- Host được lọc theo `inet_down_cost`/`inet_up_cost` trước khi thuê, rút kinh nghiệm từ B05-R.
- Trình tự: CPU preflight (`se363-exp-b posthoc-preflight`) → GPU smoke (4 bài) → full B09 → full B08. Mọi run được tải
  về, `SHA256SUMS` và `run_check` đạt trước khi destroy; Vast xác nhận 0 instance và 0 volume.

**Đề xuất cho Final Test không đổi:** B00, B03, **B06 refit** (§7). Không thêm B08 hay B09 vào Test.

**Thay đổi code (chưa commit):** `posthoc.py` (pipeline B08/B09, log merge và log ứng viên, kiểm tra context),
`configs/b08_chunk_based_qlora.toml`, `configs/b09_missing_event_recovery.toml`, prompt B09, `config.py`
(`POSTHOC`), `pipeline.py`, `cli.py` (`run B08/B09`, `posthoc-preflight`), `checks.py`, `scripts/pack_gpu_bundle.py`
(`--include`), `tests/test_posthoc.py`, `analysis/posthoc.py`, notebook phân tích 06 và notebook báo cáo B08/B09.

**Chờ owner duyệt kết quả Dev cuối cùng** trước khi freeze và chạy Test.
