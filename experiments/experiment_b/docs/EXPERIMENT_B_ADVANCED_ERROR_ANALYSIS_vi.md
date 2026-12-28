# Experiment B — Advanced Error Analysis (Dev)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

> **Cập nhật trạng thái 2026-12-28 (sau Final Test):** owner đã duyệt toàn bộ kết quả Dev (gồm B05-R, B08, B09), model đã được chọn và freeze, Final Test của B00, B03 và B06 refit đã chạy xong. Kết quả Test, chi phí cuối và trả lời các câu hỏi nghiên cứu nằm trong `EXPERIMENT_B_FINAL_REPORT_vi.md`. Các câu "chưa chạy Test", "chờ owner duyệt" và các số credit/dự phòng bên dưới là trạng thái tại thời điểm viết, giữ nguyên làm lịch sử.

**Run phân tích:** `experiments/outputs/error_analysis/experiment_b/run_20261228T060046Z-nos-56d9e03e-analysis`
(run mới, có thêm notebook 06 cho B08/B09; run cũ `run_20261227T203256Z-nos-27e8ce27-analysis` được giữ nguyên,
không ghi đè).

- Trạng thái `completed`: 6/6 notebook không có lỗi cell.
- Không tìm thấy văn bản bài báo ngoài `local/`; không có chuỗi giống credential.
- `SHA256SUMS` hợp lệ.
- Phạm vi: chỉ Dev (115 bài, 159 sự kiện tham chiếu, 103 leakage group); chỉ dùng CPU; **không truy cập Test**.
- Evaluator `phase3.18-eval-v3` giữ nguyên. Reference và prediction không bị thay đổi. Không gán nhãn lại.

> Mọi con số trong báo cáo được lấy từ các file `metrics/` và `tables/` của run trên. Các file này do notebook tính
> từ output chính thức, không có số nào được nhập tay. Reference là **prelabel do LLM tạo**, chưa được con người
> xác minh hoàn toàn: điểm số đo mức đồng thuận với reference, không phải độ chính xác tuyệt đối. Mỗi hệ thống chỉ
> có một seed; CI phản ánh bất định do mẫu Dev, không phản ánh biến động giữa các seed. **B05-R là post-hoc repair**
> sau khi đã thấy kết quả Dev của B05, và B05 gốc vẫn được giữ trong mọi bảng. **B08 và B09 là thực nghiệm khám
> phá post-hoc**, đề xuất sau phân tích Dev này (mục 7) và chạy ngày 2026-12-28 (mục 7B); chúng không thay thế
> B06 và không được dùng để chọn ngưỡng hay cấu hình.

## 1. Tóm tắt

1. **B06 (Qwen3-4B QLoRA) là hệ thống duy nhất tốt hơn B00 một cách rõ ràng.**
   - Typed F1 0,496 (CI95 [0,390; 0,597]).
   - Paired bootstrap B06 − B00 = +0,246 (CI [+0,153; +0,334]).
   - B06 − B03 = +0,179 (CI [+0,060; +0,284]).
   - Không biến thể prompting nào có CI paired so với B00 loại trừ 0. B03 gần nhất: +0,067 (CI [−0,009; +0,154]).
2. **Điểm yếu của B06 là recall, không phải precision.**
   - P 0,663 so với R 0,396; 96 FN và 32 FP.
   - Precision cao hơn recall ở cả 6 loại sự kiện.
3. **FN của B06 chủ yếu là sự kiện không được sinh ra:** 74/96 là *missing*, 11 *evidence mismatch*, 11 *wrong
   type*, 0 output lỗi. B06 sinh thiếu ở 47 bài và sinh thừa ở 6 bài.
4. **Sự kiện bị bỏ sót tập trung ở ba nhóm:**
   - Bài nhiều sự kiện. Recall theo số sự kiện: 0,53 (1 sự kiện), 0,25 (2), 0,34 (≥ 3). Ở bài ≥ 3 sự kiện, B06
     sinh thiếu ở 82% số bài, trung bình thiếu 1,94 sự kiện/bài.
   - Sự kiện thứ 2 trở đi trong bài: 47/96 FN.
   - Bài dài. Recall theo độ dài: 0,45 / 0,42 / 0,28 cho bài ngắn / vừa / dài. Với sự kiện phụ trong bài dài, B06
     chỉ tìm được 1/14 (recall 0,07).
5. **Loại `other` chiếm phần lớn các FN missing:** 33/74 sự kiện missing của B06 là `other` (diễn biến vĩ mô, thị
   trường). Đây cũng là nhóm mà quy ước A1 đã thu hẹp, nên một phần FN có thể đến từ độ chi tiết của reference
   chứ không phải lỗi model (mục 5).
6. **RQ3 (NER hỗ trợ).** B04 chọn participant tốt hơn B01: matched F1 0,58 so với 0,53; recall mức bài 0,41 → 0,59.
   Typed F1 của B04 thấp hơn (−0,042, CI paired [−0,097; +0,011], không tách được khỏi nhiễu mẫu Dev) do phát hiện
   sự kiện và phân loại kém hơn, không phải do participant.
7. **B05-R:** bản sửa tokenizer đưa typed F1 từ 0 lên 0,303. Vẫn còn 23/115 bài lỗi output; 22 bài bị cắt vì model
   sinh thừa sự kiện liên tục (trung vị 19 khối sự kiện trong khi reference có 2).
8. **Đề xuất:** cả B08 và B09 đều đạt các tiêu chí đã viết ra (mục 7). Đề xuất **B09 trước** (phạm vi 74 FN
   missing), B08 sau (31 FN ở bài dài).
9. **Kết quả B08/B09 (post-hoc, mục 7B): không giả thuyết nào được ủng hộ.**
   - B09: pass 2 trả về `{"events": []}` ở cả 117 request, nên không thêm sự kiện nào; prediction trùng hệt B06.
   - B08: typed F1 0,444, thấp hơn B06 −0,052 (CI paired [−0,098; −0,011]); phục hồi 3 FN, mất 7 TP, thêm 27 FP.
   - Pipeline đề xuất cho Final Test vẫn là **B06 refit** (chờ owner duyệt).

## 2. Phương pháp

- **Chọn run theo quy tắc cố định, không theo điểm** (`se363_experiment_b.analysis.systems`):
  - B00 là run B0 Phase 3.18, có kiểm tra lại digest.
  - B01–B04 và B07 là run `full` duy nhất đã hoàn thành.
  - B05 và B06 lấy từ `_dev_official` (variant `refit`, được chốt trước khi chấm).
  - B05R lấy từ `_dev_posthoc`.
  - Run smoke không bao giờ được đọc.
- **Kiểm tra nguồn gốc số liệu** (NB01 §0, bắt buộc phải đạt):
  - Evaluator được chạy lại nguyên trạng trên prediction đã lưu; 9/9 hệ thống cho kết quả trùng với metrics đã lưu.
  - Bảng phân tích mức sự kiện cộng lại đúng TP/FP/FN chính thức (typed và detection).
- **Nhãn lỗi chẩn đoán** dùng chính hàm matching của evaluator, với cùng ngưỡng 0,5 và cùng trọng số participant 0,1.
  - Phía tham chiếu giải thích FN: correct / wrong_type / evidence_mismatch / missing / invalid_output.
  - Phía dự đoán giải thích FP: correct / wrong_type / duplicate / evidence_mismatch / spurious.
  - Hai phía được báo cáo riêng, không cộng gộp, nên không đếm trùng.
- **Thống kê:**
  - Bootstrap theo leakage group: 2.000 lần, seed 318, giống evaluator.
  - So sánh hai hệ thống bằng **paired bootstrap** trên cùng các group được lấy mẫu lại; không suy luận từ việc hai
    CI riêng lẻ có chồng lấn hay không.
  - `share_le_0` là chỉ báo mô tả, không phải p-value đã hiệu chỉnh cho nhiều phép so sánh.
- **Phân tích định tính:**
  - 24 case được chọn theo `sha256(nhóm|article_id)`: 12 nhóm, 2 case mỗi nhóm.
  - Nhận xét được viết sau khi đọc bài và được tách rõ thành ba lớp: lỗi do evaluator xác định, nhận xét khi đọc
    bài, và giả thuyết kèm mức độ chắc chắn.

## 3. Kết quả định lượng

### 3.1 So sánh tổng thể (NB01; `tables/model_comparison_metrics.csv`, `fig01`, `fig02`, `fig05`)

| Hệ thống | Typed P | Typed R | Typed F1 [CI95] | TP/FP/FN | ΔF1 vs B00 [CI paired] |
|---|---|---|---|---|---|
| B00 | 0,248 | 0,252 | 0,250 [0,187; 0,316] | 40/121/119 | — |
| B01 | 0,256 | 0,264 | 0,260 | 42/122/117 | +0,010 [−0,022; +0,046] |
| B02 | 0,169 | 0,239 | 0,198 | 38/187/121 | −0,052 [−0,124; +0,019] |
| B03 | 0,313 | 0,321 | 0,317 [0,248; 0,395] | 51/112/108 | +0,067 [−0,009; +0,154] |
| B04 | 0,222 | 0,214 | 0,218 | 34/119/125 | −0,032 [−0,080; +0,020] |
| B07 | 0,253 | 0,283 | 0,267 | 45/133/114 | +0,017 [−0,053; +0,081] |
| B05 (gốc) | 0 | 0 | 0,000 | 0/0/159 | −0,250 |
| B05-R (post-hoc) | 0,486 | 0,220 | 0,303 [0,218; 0,393] | 35/37/124 | +0,053 [−0,059; +0,161] |
| B06 | 0,663 | 0,396 | **0,496** [0,390; 0,597] | 63/32/96 | **+0,246 [+0,153; +0,334]** |

CI riêng của từng hệ thống, macro F1, detection, participant, evidence, tỷ lệ FP ở bài 0 sự kiện, MAE số sự
kiện và tỷ lệ output lỗi nằm trong `tables/model_comparison_metrics.csv` và `tables/tp_fp_fn_and_output_validity.csv`.

### 3.2 Training và chi phí (`tables/training_summary.csv`, `efficiency_cost.csv`, `fig14`, `fig16`)

- B05 và B05-R: early stopping ở epoch 9, best epoch 5.
  - Inner-val loss best: 0,516 (B05) so với 0,161 (B05-R).
  - Phần loss không giảm của B05 nằm ở các token mới (xem DEV_RESULTS §9).
- B06: early stopping ở epoch 6, best epoch 3, inner-val loss 0,074.
  - Loss của hai tokenizer khác nhau nên không so sánh được độ lớn tuyệt đối giữa ViT5 và Qwen3.
- Chi phí đo được (thời gian đo × 0,461 USD/giờ):
  - B06: 1,50 USD, gần như toàn bộ là train (11.679 giây).
  - B03: 0,0105 USD sinh Dev.
  - B05-R: 0,094 USD train.
- Thời gian sinh Dev của B05 và B05-R không được ghi lại, nên **để trống, không ước lượng** (manifest:
  `missing_or_not_applicable`).
- Chi phí thuê thực tế (setup, băng thông) được báo cáo ở mức chiến dịch trong `EXPERIMENT_B_DEV_RESULTS_vi.md`.

### 3.3 Lỗi sự kiện (NB02)

- **Theo loại** (`fig03`, `fig04`):
  - B06 tốt nhất ở `earnings` (F1 0,86, n = 16) và kém nhất ở `other` (F1 0,29, n = 48).
  - Chênh lệch P − R của B06 lớn nhất ở `other`: P 0,60, R 0,19.
- **Theo số sự kiện** (`fig06`, `fig09`): như mục 1. Các hệ thống prompting phân tán về cả hai phía (vừa thiếu vừa
  thừa), còn B06 lệch hẳn về phía sinh thiếu.
- **Theo độ dài và vị trí** (`fig07`, `fig07b`, `tables/recall_by_*`):
  - Recall của B06 theo vị trí evidence: 0,50 ở phần ba đầu, 0,25 ở giữa, 0,23 ở cuối.
  - Vị trí và thứ tự sự kiện trùng nhau một phần, nên các bảng có tách riêng sự kiện đầu tiên của bài.
- **Theo nguồn** (`fig08`): 5 nguồn, mỗi nguồn 23 bài; F1 của B06 dao động 0,37–0,63. Không đủ dữ liệu để kết luận
  theo nguồn.
- **Phân loại lỗi** (`fig18a`, `tables/error_labels_*`):
  - Ở mọi hệ thống, nhãn *missing* chiếm phần lớn FN.
  - B07 có nhiều *wrong type* và *evidence mismatch* nhất (24 và 24).
  - B05-R có 57 FN do output lỗi.
- **Confusion matrix** (`fig10_confusion_B06`, `fig10_confusion_B03`):
  - Nhầm loại hiếm gặp; nhầm phổ biến nhất của B06 là business_deal → product_operations (3 cặp).
  - Cột MISSING chiếm áp đảo (85 sự kiện ở B06).

### 3.4 Participant và evidence (NB03)

- **Participant F1** (`fig11`):
  - Matched: B06 0,67; prompting 0,53–0,63; B05-R 0,25.
  - End-to-end: B06 0,36; các hệ thống khác ≤ 0,18. Participant end-to-end bị kéo xuống bởi lỗi phát hiện sự kiện.
- **RQ3, B01 với B04** (`fig12`, `tables/b01_b04_*`):
  - Candidate của A06 bao phủ 97,7% participant tham chiếu (chỉ 3/128 không có trong candidate), nhưng chỉ 23,1% candidate là participant thật.
  - B04 lấy 91% participant từ danh sách candidate.
  - So với B01, B04 chọn đúng nhiều hơn (75 so với 52), bỏ sót candidate đúng ít hơn (50 so với 73), nhưng cũng
    chọn nhầm candidate sai nhiều hơn (57 so với 27).
  - Tổng cộng, B04 tốt hơn B01 ở cả precision participant mức bài (0,52 so với 0,43) lẫn recall (0,59 so với 0,41).
  - Model không chọn hết candidate: chỉ khoảng 24% candidate được chọn.
- **Vì sao typed F1 của B04 vẫn thấp hơn B01** (`tables/b01_vs_b04_why.csv`):
  - Detection F1 0,314 so với 0,347.
  - Độ chính xác loại trên các cặp đã match 0,69 so với 0,75.
  - Missing nhiều hơn (84 so với 79).
  - Output lỗi nhiều hơn (5 bài so với 4).
  - Kết luận: candidate giúp phần participant, còn khả năng phát hiện và phân loại sự kiện của B04 kém hơn B01.
    Việc prompt dài hơn gây ra sự sụt giảm này **là giả thuyết, chưa được kiểm chứng**: B04 khác B01 cả độ dài prompt
    lẫn nội dung (danh sách candidate có 77% là nhiễu), và không có thực nghiệm nào tách riêng hai yếu tố.
    **Không thể kết luận NER vô ích chỉ từ typed F1.**
- **Evidence** (`fig13`):
  - Grounding exact: B06 98,0%; prompting 67–84%; B05-R 76,5%.
  - Evidence mismatch chiếm 11–21% số FN.
- **Hạn chế của evaluator:** một đoạn khác trong bài cũng có thể là bằng chứng hợp lệ cho cùng sự kiện, nhưng vẫn
  bị tính là FN + FP. Đọc trực tiếp xác nhận ít nhất 3/24 case thuộc dạng này. Evaluator **không bị sửa**.
- **B05 và B05-R:**
  - B05: 115/115 output không mở được `{`, nguyên nhân đã kiểm chứng ở DEV_RESULTS §9.
  - B05-R: 115/115 output mở bằng `{`, 92 bài hợp lệ; 23 bài lỗi, trong đó 22 bị cắt ở 1.536 token.
  - Raw output cho thấy nguyên nhân bị cắt là **sinh thừa sự kiện liên tục**: trung vị 19 khối `event_type` so với
    trung vị 2 sự kiện tham chiếu. Chỉ 6/22 bài có lặp nguyên chuỗi.
  - Vấn đề còn lại: participant end-to-end thấp (0,06), grounding thấp hơn B06.

## 4. Kết quả định tính (NB04, chỉ lưu local)

24 case chia thành 12 nhóm. Phân bố nguyên nhân khả dĩ (`tables/qualitative_cause_codes.csv`, chỉ có mã, không có
văn bản):

| Mã nguyên nhân | Số case |
|---|---|
| type_boundary | 5 |
| reference_granularity | 4 |
| evidence_different_sentence | 3 |
| secondary_event_omitted, zero_event_policy, over_generation_non_event, output_truncation | 2 mỗi mã |
| decomposition_type_drift, candidate_noise, invalid_output, long_context_omission | 1 mỗi mã |

Mức độ chắc chắn: cao 9, trung bình 14, thấp 1. Các mẫu lặp lại:

- **Bài tổng hợp thị trường:** B06 gộp nhiều diễn biến vĩ mô thành một sự kiện, hoặc chọn câu tóm tắt thay vì câu
  chi tiết, và bỏ sót sự kiện doanh nghiệp nằm cuối bài.
- **Ranh giới loại:** phát hành cổ phiếu (business_deal hay legal_regulatory), dự án bị cơ quan nhà nước chấm dứt
  (legal_regulatory hay product_operations), giao dịch cổ phiếu của người nội bộ.
- **B02:** model biến câu hỏi phỏng vấn hoặc khuyến nghị thành sự kiện. Lưu ý: bộ demo cố định của B02 **có** một
  demo 0 sự kiện (3 demo, lần lượt 0 / 3 / 1 sự kiện), và chính demo 0 sự kiện này cũng xuất hiện trong prompt của
  B03 ở 115/115 bài Dev. Nhận xét cũ "demo cố định đều có sự kiện" là sai và đã được sửa. Một demo 0 sự kiện không
  ngăn được B02 sinh thừa; nguyên nhân sinh thừa vẫn là giả thuyết.
- **B07:** tách evidence ra trước làm mất ngữ cảnh, dẫn đến lệch loại ở pass 2.
- **Reference:** 14/24 case có ghi chú rằng nhiều cách gán nhãn đều hợp lý, ví dụ bài bản tin vĩ mô, toạ đàm, sự
  kiện bối cảnh, hoặc một kế hoạch theo O25 nhưng reference để 0 sự kiện. Nhãn **không bị sửa**.

Văn bản case (`reviews/local/case_studies.json`), bản notebook đã chạy (`notebooks/local/`) và nhận xét
(`_local_reviews/qualitative_notes.json`) đều bị git-ignore. Bản không có văn bản là `reviews/case_ids.csv`.

## 5. Nguyên nhân và bằng chứng

| Nguyên nhân | Bằng chứng | Mức độ |
|---|---|---|
| B06 sinh thiếu sự kiện (dừng sớm) | 74/96 FN là missing; count bias −1,42 ở bài ≥ 2 sự kiện; sinh thiếu 47 bài, thừa 6 | đã đo |
| Sự kiện phụ, đặc biệt trong bài dài | 47/96 FN là sự kiện thứ 2+; recall sự kiện phụ 0,37 / 0,25 / 0,07 theo độ dài | đã đo, mẫu nhỏ ở bin dài (n = 14) |
| Không phải do input bị cắt | B06 đọc toàn văn trong 113/115 bài (chunk 3.000 token của B0) | đã kiểm chứng |
| Hiệu ứng độ dài không phải do số sự kiện | bin dài nhất có ít sự kiện thuộc bài ≥ 3 sự kiện hơn bin ngắn nhất (14 so với 31) | đã đo |
| Độ chi tiết của reference ở `other` | 33/74 FN missing là `other`; 4/24 case định tính là `reference_granularity` | giả thuyết có bằng chứng |
| Hạn chế của evaluator với evidence | 11 evidence mismatch ở B06; 3 case đọc trực tiếp có evidence hợp lệ | đã kiểm chứng một phần |
| B04: prompt dài làm giảm phát hiện sự kiện | detection và độ chính xác loại giảm, participant tăng; độ dài và nội dung prompt chưa được tách riêng | sụt giảm đã đo; nguyên nhân là giả thuyết, chưa kiểm chứng |
| Chunk ngắn hơn giúp tìm sự kiện phụ (B08) | B08 − B06 = −0,052 [−0,098; −0,011]; +3 FN phục hồi, 27 FP mới | đã kiểm định post-hoc: không ủng hộ |
| Pass 2 phục hồi sự kiện bị bỏ sót (B09) | 117/117 pass 2 trả về danh sách rỗng; 0 sự kiện được thêm | đã kiểm định post-hoc: không ủng hộ |
| B05-R bị cắt do sinh thừa sự kiện | raw output: trung vị 19 khối sự kiện so với 2 | đã kiểm chứng |

## 6. Trả lời câu hỏi nghiên cứu (trên Dev, so với reference là prelabel LLM)

- **RQ1 (prompting):**
  - Few-shot truy hồi (B03) tốt nhất trong nhóm prompting, nhưng chưa tách được khỏi B00 bằng paired bootstrap.
  - Few-shot cố định (B02) kém hơn do sinh thừa.
  - Evidence-first (B07) không cải thiện.
- **RQ2 (SFT):** QLoRA trên Qwen3-4B (B06) cải thiện rõ ràng so với cả baseline lẫn prompting tốt nhất. ViT5 chỉ
  có kết quả sau bản sửa post-hoc (B05-R, 0,303), và vẫn thấp hơn B06 (−0,193, CI [−0,323; −0,060]).
- **RQ3 (NER hỗ trợ):** candidate COMPANY giúp chọn participant, nhưng chưa cải thiện typed F1; đây là kết quả có
  điều kiện, không phải bằng chứng rằng NER vô ích.

## 7. Đề xuất cải thiện và quyết định B08/B09

Các tiêu chí và ngưỡng được viết *sau* khi đã xem số liệu khám phá trên Dev. Đây là quy tắc ra quyết định công
khai, **không phải pre-registration** (NB05). Mọi phân tích oracle hoặc hợp TP chỉ mang tính chẩn đoán.

**Mức bổ sung giữa các hệ thống** (`fig17`, `tables/overlap_*`):
- 47/159 sự kiện không hệ thống nào tìm thấy; 31 sự kiện chỉ một hệ thống tìm thấy.
- Hợp TP của 8 hệ thống đạt recall 0,70, so với 0,40 của B06.
- 49/96 FN của B06 được ít nhất một hệ thống khác tìm thấy: B03 tìm được 22, B07 tìm được 23.

**B08: chunking, dùng checkpoint B06, không train lại.**
- Kết quả 3/3 tiêu chí:
  - Recall bài ngắn − bài dài = 0,174.
  - Với sự kiện đầu tiên của bài, recall khi ở đầu bài − khi ở giữa/cuối = 0,351, nhưng chỉ có 16 sự kiện ở nhóm
    giữa/cuối.
  - 32% số FN nằm ở bài dài nhất.
- Lưu ý: B06 đã đọc toàn văn, nên B08 kiểm định giả thuyết "cửa sổ ngắn hơn giúp model chú ý tốt hơn". Đây là đầu
  vào ngoài phân phối train, có rủi ro mất ngữ cảnh và sinh trùng.
- **Quyết định theo quy tắc: Run, ưu tiên 2.**

**B09: multi-pass phục hồi sự kiện bị bỏ sót.**
- Kết quả 4/4 tiêu chí: count bias −1,42; 77% FN là missing; 51% FN tìm lại được bởi hệ thống khác; precision 0,66.
- Rủi ro precision đo trực tiếp: trên các bài mà hệ thống khác tìm lại được FN missing của B06, B03 tìm lại 14 TP
  kèm 4 FP, B07 tìm lại 16 TP kèm 23 FP, B01 tìm lại 6 TP kèm 3 FP. Vì vậy pass 2 phải giữ nguyên các sự kiện của
  pass 1, chỉ thêm sự kiện có evidence grounded và không trùng.
- **Quyết định theo quy tắc: Run, ưu tiên 1.**

**Khuyến nghị:**
- Chạy B09 trước, sau đó mới đến B08. Mỗi thực nghiệm là một biến thể duy nhất, so sánh paired với B06 trên Dev
  theo đúng giao thức Experiment B.
- Không gộp hai thực nghiệm, vì chúng chồng lấn ở nhóm sự kiện phụ trong bài dài.
- Trước khi chạy, nên cân nhắc mục 5: một phần FN loại `other` có thể đến từ độ chi tiết của reference. Mức cải
  thiện tối đa thực tế vì vậy thấp hơn con số 74 FN.
- *(Cập nhật 2026-12-28)* Owner đã duyệt và cả hai đã được chạy, độc lập với nhau; kết quả ở mục 7B.

Các đề xuất khác, chưa đủ ưu tiên để trở thành thực nghiệm:
- Thêm demo 0 sự kiện cho few-shot. B02 và B03 đã có một demo 0 sự kiện; điều chưa thử là tăng tỷ lệ hoặc chọn
  demo 0 sự kiện theo truy hồi.
- Lọc candidate theo câu cho B04.
- Giới hạn số sự kiện hoặc dùng constrained decoding cho ViT5.
- Chấm evidence đa phương án (thay đổi evaluator, ngoài phạm vi nhiệm vụ này).

## 7B. B08 và B09: thực nghiệm khám phá post-hoc (2026-12-28, NB06)

Hai thực nghiệm được đề xuất ở mục 7 sau khi đã xem kết quả Dev, và được owner duyệt. Cả hai dùng tại chỗ adapter
B06 refit chính thức (kiểm tra digest), không train lại và không sao chép checkpoint. Mỗi thực nghiệm có một cấu hình
duy nhất, một seed (318), không tìm hyperparameter, không kết hợp với nhau. Evaluator eval-v3 giữ nguyên. Reference
không được dùng để tạo prompt, lọc prediction hay quyết định sự kiện nào được thêm.

**Thiết kế:**
- **B09 (missing-event recovery).** Pass 1 là prediction refit đã lưu của B06 (sha256 `fa7224e0…`, 95 sự kiện), không
  chạy lại. Pass 2 đưa vào toàn văn bài và danh sách sự kiện đã trích (prompt `prompts/b09_missing_events_v1.md`), yêu
  cầu chỉ báo sự kiện còn thiếu. Mọi sự kiện pass 1 được giữ nguyên. Ứng viên chỉ được thêm khi evidence được trích
  nguyên văn từ bài (`exact` hoặc `normalized`) và không trùng (cùng loại, evidence chồng lấn ≥ 0,5) với pass 1 hay
  ứng viên đã thêm. Evidence grounded là điều kiện cần, không phải bằng chứng đủ. Kiểm tra context: 117 request, prompt
  dài nhất 5.186 token, giới hạn 6.592 (n_ctx 8.192 − 1.536 − 64); 0 request vượt, không cắt văn bản.
- **B08 (chunk-based).** Chunk 1.024 token, overlap 200 (cấu hình owner chọn; đề xuất D ban đầu là 2.048/128). Giữ
  nguyên prompt, decoding (temperature 0,2) và merge/dedup của B06. 203 request, trung bình 1,77 chunk/bài (tối đa 5),
  65 bài nhiều chunk, 0 request vượt context. Log merge: 107 giữ, 1 gộp, 0 mất khỏi merge, 11 sự kiện có evidence nằm
  trong vùng overlap, 2 sự kiện có đoạn evidence không grounded.

**Kết quả trên Dev** (`tables/posthoc_headline_metrics.csv`, `fig19`):

| Hệ thống | Typed P | Typed R | Typed F1 [CI95] | TP/FP/FN | Detection F1 | Participant matched / e2e | Grounding exact | FP ở bài 0 sự kiện | MAE số sự kiện |
|---|---|---|---|---|---|---|---|---|---|
| B06 | 0,663 | 0,396 | 0,496 [0,390; 0,597] | 63/32/96 | 0,583 | 0,667 / 0,363 | 98,0% | 0,10 | 0,68 |
| B08 | 0,551 | 0,371 | 0,444 [0,352; 0,536] | 59/48/100 | 0,534 | 0,663 / 0,357 | 97,5% | 0,15 | 0,80 |
| B09 | 0,663 | 0,396 | 0,496 [0,390; 0,597] | 63/32/96 | 0,583 | 0,667 / 0,363 | 98,0% | 0,10 | 0,68 |

**So sánh paired với B06** (bootstrap theo leakage group, 2.000 lần, seed 318, 103 group; `tables/posthoc_paired_bootstrap.csv`, `fig20`):
- B08 − B06: typed F1 −0,052 [−0,098; −0,011]; detection F1 −0,049 [−0,091; −0,006]. CI không chứa 0: B08 kém hơn B06.
- B09 − B06: chênh lệch đúng bằng 0 ở mọi lần lấy mẫu, vì prediction trùng hệt.

**FN phục hồi, TP bị mất, FP mới** (`tables/posthoc_transitions.csv`, `posthoc_new_predictions.csv`, `fig21`):

| | FN của B06 phục hồi | TP của B06 bị mất | Thay đổi TP ròng | Prediction mới so với B06 | FP mới |
|---|---|---|---|---|---|
| B08 | 3 | 7 | −4 | 30 (3 TP, 27 FP) | 27 |
| B09 | 0 | 0 | 0 | 0 | 0 |

- Precision của B08 giảm từ 0,663 xuống 0,551. FP mới chủ yếu là *spurious* (16) và *evidence mismatch* (6); tổng FP
  spurious tăng từ 10 lên 23.
- FP ở bài 0 sự kiện tăng từ 0,10 lên 0,15; số sự kiện dự đoán tăng từ 95 lên 107.

**Recall theo nhóm** (`tables/posthoc_recall_groups.csv`, `fig22`):

| Nhóm | B06 | B08 |
|---|---|---|
| Bài 1 / 2 / ≥ 3 sự kiện | 0,53 / 0,25 / 0,34 | 0,45 / 0,22 / 0,37 |
| Bài ngắn / vừa / dài | 0,45 / 0,42 / 0,28 | 0,45 / 0,35 / 0,28 |
| Evidence ở đầu / giữa / cuối bài | 0,49 / 0,25 / 0,23 | 0,45 / 0,28 / 0,19 |
| Sự kiện đầu tiên / thứ 2 trở đi | 0,48 / 0,27 | 0,44 / 0,27 |
| Sự kiện phụ trong bài dài (n = 14) | 1/14 (0,07) | 3/14 (0,21) |

- B08 tìm thêm 2 sự kiện phụ trong bài dài và nhỉnh hơn ở bài ≥ 3 sự kiện và vùng giữa bài, nhưng các nhóm này rất
  nhỏ (n = 14, 65, 32) và chênh lệch chỉ vài sự kiện. Đổi lại, B08 kém hơn ở bài 1 sự kiện, bài độ dài vừa và vùng
  cuối bài. Theo số chunk (`tables/posthoc_b08_by_n_chunks.csv`): bài 1 chunk gần như không đổi (34 TP ở cả hai); FP
  tăng ở bài 2 chunk (9 → 17) và 3 chunk (6 → 13).

**Chẩn đoán B09** (`tables/posthoc_b09_diagnostics.csv`): cả 117 output pass 2 kết thúc bình thường (`stop`) với `{"events": []}`,
tổng 702 token sinh. Model không đề xuất ứng viên nào, nên bộ lọc evidence và dedup không bị kích hoạt; log ứng viên
rỗng. Cách hiểu khả dĩ nhất (giả thuyết): adapter được fine-tune để trích toàn bộ sự kiện trong một lần và chưa từng
thấy dạng prompt "đã có danh sách, tìm phần còn thiếu", nên học được thiên lệch dừng sớm và coi danh sách pass 1 là
đầy đủ. Kết quả này không cho biết một model không fine-tune hoặc một prompt khác sẽ ra sao.

**Hiệu năng và chi phí** (`tables/posthoc_efficiency.csv`, `_posthoc_costs/b08_b09_gpu_cost.json`):
- Thời gian sinh Dev: B06 23,9 giây (117 request); B09 15,9 giây (117 request pass 2, chỉ phần thêm); B08 34,0 giây
  (203 request). Nạp engine khoảng 20 giây mỗi lần.
- Một instance RTX 4090 dùng chung (0,401 USD/giờ, băng thông tải về 0,0013 USD/GB, tải lên 0,0026 USD/GB), tổng 10
  phút. Hoá đơn: GPU 0,063 + lưu trữ 0,003 + băng thông 0,016 = **0,082 USD** (ngân sách 0,40 USD). Credit Vast còn
  khoảng 1,117 USD.

**Trả lời câu hỏi:**
- *B09 có giải quyết lỗi missing event không?* **Không.** 0 FN phục hồi, 0 FP mới; 74 FN missing của B06 vẫn còn.
- *B08 có giúp sự kiện phụ trong bài dài không?* Tìm thêm 2/14, nhưng mẫu quá nhỏ để kết luận; tính chung, B08 phục
  hồi 3 FN, mất 7 TP và thêm 27 FP, typed F1 giảm có ý nghĩa. **Giả thuyết không được ủng hộ.**
- *Precision có giảm quá nhiều không?* B08: có (−0,11). B09: không đổi.
- **Đề xuất cho Final Test: B06 refit**, không thêm B08 hay B09. Chưa freeze và chưa mở Test; chờ owner duyệt.

## 8. Hạn chế

- Reference do một annotator (owner) gán và duyệt *(đính chính 2026-12-28; bản đầu ghi là prelabel do LLM tạo)*;
  14/24 case định tính có điểm gán nhãn đáng bàn, tức là ca ranh giới của guideline, không phải bằng chứng về lỗi của LLM.
- Dev nhỏ (115 bài, 103 group); các nhóm con (bài dài với sự kiện phụ, nguồn, loại `corporate_change` n = 8) rất nhỏ.
- Một seed cho mỗi hệ thống: không ước lượng được biến động giữa các seed.
- Evaluator chỉ chấp nhận evidence chồng lấn với reference; không chấm alias của participant (ví dụ tên viết tắt
  và tên đầy đủ).
- B05-R là post-hoc và refit trên cùng 920 bài như B06, nên so sánh được về dữ liệu, nhưng không được coi là kết
  quả đã chốt trước.
- B08 và B09 là post-hoc, một cấu hình, một seed. Kết quả âm tính chỉ áp dụng cho đúng cấu hình đã chạy (chunk
  1.024/200; prompt pass 2 v1 trên adapter B06), không bác bỏ chunking hay multi-pass nói chung.

## 9. Đường dẫn

- **Notebook:** `experiments/notebooks/error_analysis/experiment_b/01_model_comparison.ipynb`,
  `02_event_error_analysis.ipynb`, `03_participant_evidence_analysis.ipynb`, `04_qualitative_error_analysis.ipynb`,
  `05_improvement_hypotheses.ipynb`, `06_posthoc_b08_b09.ipynb`.
- **Notebook báo cáo theo thực nghiệm:** `experiments/notebooks/experiment_b/B00…B09, B05R`.
- **Run:** `experiments/outputs/error_analysis/experiment_b/run_20261228T060046Z-nos-56d9e03e-analysis/`.
  - `metrics/`: `model_comparison.json`, `error_summary.json`, `participant_evidence.json`, `hypothesis_summary.json`,
    `posthoc_comparison.json`.
  - `tables/`: 62 CSV.
  - `figures/`: 25 hình, mỗi hình có PNG 300 DPI, SVG và CSV; danh mục ở `FIGURE_INDEX.md`.
  - `notebooks/`: 5 notebook đã chạy (bản 04 nằm trong `local/`).
- **Run B08/B09:** `experiments/outputs/experiment_b/B08_chunk_based_qlora/run_20261228T054236Z-s318-5c143804-full/`,
  `experiments/outputs/experiment_b/B09_missing_event_recovery/run_20261228T054122Z-s318-5daed525-full/`.
- **Run phân tích trước đó (giữ nguyên):** `experiments/outputs/error_analysis/experiment_b/run_20261227T203256Z-nos-27e8ce27-analysis/`.
- **Code:** `experiments/experiment_b/src/se363_experiment_b/analysis/`; script tạo notebook ở
  `experiments/experiment_b/scripts/build_*_notebooks.py`; CLI `se363-exp-b error-analysis` và `report-notebooks`.
- **Tái tạo:** `cd experiments/experiment_b && HF_HUB_OFFLINE=1 uv run --locked --extra cpu se363-exp-b error-analysis`.

Danh mục 18 hình theo yêu cầu (với 21 file, do hình 7 có thêm bản F1, hình 10 có 2 hệ thống, hình 18 có thêm bản
cho mọi hệ thống):

| # | File | Nội dung |
|---|---|---|
| 1 | fig01_overall_typed_prf | P/R/F1 typed + CI |
| 2 | fig02_f1_delta_vs_b00 | ΔF1 so với B00, CI paired |
| 3 | fig03_per_type_f1_heatmap | F1 theo loại |
| 4 | fig04_per_type_precision_recall | P/R theo loại |
| 5 | fig05_tp_fp_fn | TP/FP/FN |
| 6 | fig06_recall_by_event_count | recall theo số sự kiện |
| 7 | fig07_recall_by_length, fig07b_f1_by_length | recall/F1 theo độ dài |
| 8 | fig08_f1_by_source | theo nguồn |
| 9 | fig09_event_count_error_distribution | sai số số sự kiện |
| 10 | fig10_confusion_B06, fig10_confusion_B03 | confusion matrix |
| 11 | fig11_participant_comparison | participant |
| 12 | fig12_b01_vs_b04_participants | B01 với B04 |
| 13 | fig13_evidence_grounding | grounding |
| 14 | fig14_training_curves | loss train/val |
| 15 | fig15_b05_vs_b05r | B05 với B05-R với B06 |
| 16 | fig16_cost_vs_f1 | chi phí và F1 |
| 17 | fig17_cross_model_overlap | trùng lặp TP |
| 18 | fig18_b06_missing_event_breakdown, fig18a_fn_breakdown_all | phân rã FN |
| 19 | fig19_posthoc_typed_prf | B06/B08/B09: P/R/F1 + CI |
| 20 | fig20_posthoc_delta_vs_b06 | ΔF1 so với B06, CI paired |
| 21 | fig21_posthoc_transitions | FN phục hồi, TP mất, FP mới |
| 22 | fig22_posthoc_recall_groups | recall theo nhóm |
