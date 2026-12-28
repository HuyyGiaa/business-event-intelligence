# Experiment A: báo cáo cuối (Business NER)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

- **Ngày:** đợt chạy Dev đầu tiên ngày 2026-12-24. Đợt train lại với seed 2, Model Selection, freeze và Test ngày 2026-12-25.
- **Phạm vi:** A00–A08 trên Dev và Test, cùng bộ đánh giá eval-v3. A09 tổng hợp so sánh.
- **Tài liệu liên quan:**

  | Tài liệu | Nội dung |
  |---|---|
  | `EXPERIMENT_A_RESULTS_REPORT_vi.md` | Đợt Dev đầu tiên, nay là lịch sử |
  | `EXPERIMENT_A_PREFLIGHT_REVIEW_vi.md` | Rà soát trước khi chạy |
  | `EXPERIMENT_A_EXECUTION_PLAN_vi.md` | Kế hoạch chạy đã duyệt |
  | `EXPERIMENT_A_HYPERPARAMETERS_vi.md` | Siêu tham số |
  | `EXPERIMENT_A_MODEL_SELECTION_REPORT_vi.md` | Model Selection |

> **Lưu ý về nhãn tham chiếu:** phần lớn reference annotations do LLM tạo (prelabel), có rà soát theo guideline,
> nhưng **chưa được chuyên gia con người xác minh toàn bộ**. Mọi điểm số trong báo cáo đo mức khớp với bộ tham chiếu
> này, không phải với gold do con người gán.

## 1. Tóm tắt

**Mục tiêu.** Experiment A thực nghiệm, đánh giá và so sánh các phương pháp Business NER thuộc năm họ khác nhau:
BiLSTM-CRF (DL truyền thống), PhoBERT và XLM-R (encoder Transformer), GLiNER (span-based) và Qwen3-4B (LLM sinh).
Mọi phương pháp dùng cùng split, cùng bộ tham chiếu và cùng evaluator. Giá trị chính của thực nghiệm nằm ở các phát
hiện từ so sánh; việc chọn một mô hình cho giai đoạn sau là hệ quả của quy tắc chọn đặt trước.

**Phát hiện chính**
- **Fine-tune trên dữ liệu trong miền là yếu tố quyết định.** Bốn mô hình encoder/span fine-tune (A02, A03, A04, A06)
  đạt 0,952–0,964 strict micro F1 trên cả Dev lẫn Test. Cùng một kiến trúc nhưng không fine-tune thì thấp hơn nhiều:
  GLiNER zero-shot 0,65 so với fine-tuned 0,96.
- **Trong nhóm fine-tune, các kiến trúc cho kết quả xấp xỉ nhau.** Chênh lệch giữa A02, A03, A04 và A06 không vượt
  quá 0,012 F1, CI bootstrap chồng lấn, và thứ tự đổi giữa Dev với Test. Báo cáo **không** khẳng định kiến trúc nào
  trong nhóm này vượt trội; chưa có kiểm định thống kê ghép cặp.
- **BiLSTM-CRF** thấp hơn nhóm fine-tune khoảng 0,09 F1, chủ yếu ở COMPANY.
- **Qwen3-4B:** zero-shot và few-shot ở mức 0,50–0,55; QLoRA tăng lên khoảng 0,80 nhờ precision cao, nhưng recall
  vẫn khoảng 0,70 và chi phí suy luận cao hơn nhiều bậc.

**Mô hình cho các giai đoạn tiếp theo** (chọn **trên Dev, trước khi mở Test**, theo quy tắc đã chốt từ trước)
- **Selected Model: A06 GLiNER fine-tuned**, vì đạt Dev strict micro F1 cao nhất theo tiêu chí đã thống nhất.
  - Dev: 0,9637 (CI 95% 0,953–0,973). Test: 0,9638 (CI 0,952–0,974).
- **Alternative Model: A03 PhoBERT-CRF**, hiệu năng tương đương về mặt thực tiễn trong phạm vi thực nghiệm này.
  - Dev: 0,9630 (CI 0,951–0,973). Test: 0,9539.
  - Chênh lệch với A06 trên Dev là 0,0007, nhỏ hơn nhiều so với độ rộng CI. Việc A06 được chọn không có nghĩa A06
    tốt hơn A03.

**Độ tin cậy của kết quả**
- **Early stopping và Dev–Test:** mọi mô hình có train đều dùng early stopping và khôi phục best checkpoint theo Dev
  (mục 6). Chênh lệch Dev–Test của các mô hình này nằm trong khoảng ±0,01, tức tương đối nhất quán; chưa quan sát
  thấy suy giảm lớn trên Test.
- **Seed 2 so với seed 319:** F1 Dev của năm mô hình train lại thay đổi tối đa 0,0035. Các phát hiện ở trên không đổi.
- **Chi phí GPU thực tế của đợt cuối là 1,80 USD**, dưới mức trần 5 USD. Tính cả đợt Dev đầu, toàn bộ Experiment A
  tốn 5,23 USD.

## 2. Bài toán

Bài toán là nhận dạng thực thể có tên ở mức thực thể (span, nhãn) trong tin kinh tế tiếng Việt, với bốn nhãn:
**COMPANY, PERSON, LOCATION, MONEY**.

**Metric chính:** strict entity-level micro F1. Một thực thể chỉ được tính đúng khi khớp chính xác cả biên lẫn nhãn.

**Metric phụ:**
- strict macro F1;
- overlap micro F1;
- F1 theo nhãn.

COMPANY được theo dõi riêng vì Experiment B dùng trực tiếp nhãn này.

## 3. Dữ liệu và annotation

- **Split v1:** 920 bài Train, 115 bài Dev, 115 bài Test. Split chia theo nhóm, đã kiểm tra rò rỉ: không có bài hay
  nhóm nào trùng giữa các tập.
- **Số thực thể tham chiếu:** Dev có 3.314, Test có 3.294.
- **Schema:** `ANNOTATION_SCHEMA_AND_GUIDELINES` v0.3, kèm các quy ước annotation ghi ngày 2026-12-21 và 2026-12-22.
- **Nhãn tham chiếu:** phần lớn là prelabel do LLM tạo, chưa có xác minh đầy đủ bởi chuyên gia (xem lưu ý ở đầu).
- **Trùng lặp Dev với Train:** 65% cặp (text, nhãn) trong Dev đã xuất hiện trong Train. Riêng LOCATION là 92%.
  Điều này giải thích một phần F1 rất cao của nhóm fine-tune.
- **Test được khóa đến khi freeze.**
  - Văn bản và nhãn Test không được dùng cho training, chọn prompt, chọn siêu tham số hay chọn mô hình.
  - Sau freeze, chỉ văn bản Test (id, nguồn, tiêu đề, nội dung, ngày) được gửi lên instance để Qwen sinh dự đoán,
    không kèm annotation nào.
  - Việc chấm điểm Test làm hoàn toàn ở local.

## 4. Thiết lập thực nghiệm

**Code**
- Package `se363_experiment_a`, quản lý bằng uv project `experiments/experiment_a`.
- Mỗi thực nghiệm có một notebook: `experiments/notebooks/experiment_a/A0x_*.ipynb`.

**Đánh giá:** eval-v3, dùng chung một evaluator cho mọi phương pháp. CI 95% tính bằng bootstrap theo bài.

**Phần cứng**
- Train và sinh: 1× RTX 4090 24 GB trên Vast.ai, image `vastai/base-image:cuda-13.2-mini-py312-2026-12-18`.
- Dự đoán Test cho A01–A06: CPU local (mục 8).

**Seed**
- Các run seed 2 là run chính thức của năm mô hình được train lại: A01, A02, A03, A04, A06.
- Seed chính thức được cố định trước khi chạy, **không chọn seed theo điểm**, và không có seed 3.
- Các run trước với seed 319 được giữ làm lịch sử.

**Siêu tham số:** giữ nguyên như `EXPERIMENT_A_HYPERPARAMETERS_vi.md`. Không có tuning nào trong đợt cuối.

## 5. Kiến trúc

| ID | Mô hình | Cách tiếp cận | Tham số (train được) |
|---|---|---|---|
| A00 | Qwen3-4B zero-shot | LLM sinh JSON, prompt A0 | 4.022,5 M (0) |
| A01 | BiLSTM-CRF | DL truyền thống, embedding từ train từ đầu | 2,2 M (2,2 M) |
| A02 | PhoBERT-softmax | Encoder tiếng Việt + softmax theo token | 134,4 M (134,4 M) |
| A03 | PhoBERT-CRF | Encoder tiếng Việt + CRF | 134,4 M (134,4 M) |
| A04 | XLM-R-softmax | Encoder đa ngôn ngữ + softmax | 277,5 M (277,5 M) |
| A05 | GLiNER zero-shot | Span-based, không train | 288,9 M (0) |
| A06 | GLiNER fine-tuned | Span-based, fine-tune toàn bộ | 288,9 M (288,9 M) |
| A07 | Qwen3-4B few-shot | LLM + ví dụ lấy từ Train | 4.022,5 M (0) |
| A08 | Qwen3-4B QLoRA | LoRA trên base NF4 4-bit, merge để sinh | 2.238,8 M† (33,0 M) |

- **Model gốc:**
  - Qwen3-4B, revision `1cfa9a72…`.
  - GLiNER `urchade/gliner_multi-v2.1` @ `443d26d6…`.
  - PhoBERT `vinai/phobert-base` @ `ce23bbd9`. Repo này gated, nên được tải ở local rồi gửi offline lên instance.
- **Tách từ:** A02 và A03 dùng VnCoreNLP word segmentation, có ánh xạ span về văn bản gốc.
- † A08 đếm trọng số NF4 theo dạng lưu.

### Lý do lựa chọn các kiến trúc

Các phương pháp được chọn để mỗi cặp so sánh trả lời một câu hỏi cụ thể, với càng ít biến thay đổi càng tốt.

| Phương pháp | Vai trò trong thiết kế | So sánh liên quan |
|---|---|---|
| A01 BiLSTM-CRF | Mốc DL truyền thống (Lample et al. 2016), không dùng pretrained, train từ đầu trên 920 bài | A01 vs A02–A04: giá trị của pretraining |
| A02 PhoBERT-softmax | Encoder đơn ngữ tiếng Việt, head đơn giản nhất | Mốc chung cho hai ablation dưới |
| A03 PhoBERT-CRF | Cùng config với A02, chỉ đổi head sang CRF (kiểm bằng test tự động) | A03 vs A02: tác động của CRF head |
| A04 XLM-R-softmax | Encoder đa ngôn ngữ, cùng head và cùng siêu tham số chính như A02 | A04 vs A02: đơn ngữ vs đa ngôn ngữ |
| A05 GLiNER zero-shot | Span-based NER với nhãn dạng prompt, không train | Mốc cho A06 |
| A06 GLiNER fine-tuned | Cùng checkpoint, prompt và ngưỡng như A05, chỉ thêm fine-tune | A06 vs A05: tác động của fine-tune; A06 vs A02–A04: span vs token |
| A00 Qwen3-4B zero-shot | LLM sinh JSON chỉ với hướng dẫn | Mốc cho họ LLM |
| A07 Qwen3-4B few-shot | Thêm ví dụ lấy từ Train vào prompt | A07 vs A00: tác động của in-context examples |
| A08 Qwen3-4B QLoRA | Fine-tune tham số hiệu quả trên cùng prompt và chunking như A00 | A08 vs A00/A07: fine-tune LLM; A08 vs encoder: LLM so với encoder nhỏ |

Siêu tham số của từng mô hình lấy theo thực hành chuẩn của kiến trúc đó, không tuning trên Dev ngoài early stopping
(cơ sở chi tiết trong `EXPERIMENT_A_HYPERPARAMETERS_vi.md`).

## 6. Training

| ID | Epoch chạy | Best epoch | Train (đo được) | VRAM đỉnh |
|---|---|---|---|---|
| A01 | 29 (dừng sớm) | 21 | 28,2 phút | 1,1 GiB |
| A02 | 8 (dừng sớm) | 4 | 2,3 phút | 3,3 GiB |
| A03 | 15 (dừng sớm) | 11 | 16,2 phút | 3,3 GiB |
| A04 | 12 (dừng sớm) | 8 | 5,5 phút | 6,0 GiB |
| A06 | 9 (dừng sớm) | 6 | 30,1 phút | 9,8 GiB |
| A08 (seed 319, không train lại) | 2 | 1 (theo Dev loss) | 74,4 phút | 17,8 GiB |

**Early stopping và chọn checkpoint**

Mọi mô hình có train đều áp dụng early stopping theo cấu hình huấn luyện. Best checkpoint được chọn theo kết quả
trên Dev với tiêu chí tương ứng của từng mô hình:

| ID | Epoch tối đa | Patience | Tiêu chí chọn best checkpoint |
|---|---|---|---|
| A01 | 50 | 8 | Dev strict micro F1 |
| A02, A03, A04 | 20 | 4 | Dev strict micro F1 |
| A06 | 10 | 3 | Dev strict micro F1 (ngưỡng 0,5) |
| A08 | 2 | 1 | Dev loss (sinh trên Dev mỗi epoch quá tốn kém) |

- Mỗi epoch đánh giá trên Dev. Khi tiêu chí không cải thiện trong số epoch bằng patience, quá trình train dừng.
- Cuối run, best checkpoint được khôi phục. Kết quả Dev cuối cùng được tính lại từ checkpoint này, dự đoán từng bài
  một.
- Early stopping giúp hạn chế nguy cơ overfitting: mô hình được báo cáo là checkpoint tốt nhất trên Dev, không phải
  checkpoint ở epoch cuối. Early stopping không loại bỏ hoàn toàn nguy cơ overfitting, và vì Dev được dùng để chọn
  checkpoint, điểm Dev có thể hơi lạc quan. Test (mục 9) là phép đo độc lập cho điểm này.
- Batched validation trong lúc train có thể lệch ±1 thực thể so với cách tính này. Đây là sai khác đã biết, không
  phải lỗi.

**Đường cong training** (hình `training_loss_dev_f1_curves`): mọi mô hình encoder hội tụ trong vài epoch.
- BiLSTM-CRF mất ổn định sau epoch 22: loss tăng trở lại và F1 Dev sụt.
  - Early stopping dừng run ở epoch 29.
  - Best checkpoint (epoch 21) được khôi phục, nên kết quả báo cáo không bị ảnh hưởng.
  - Hiện tượng này đáng xem lại nếu dùng tiếp A01.
- A06 dừng sớm ở epoch 9, best ở epoch 6. Ở seed 319, A06 chạy hết 10 epoch và chưa dừng sớm. Mối lo "chưa hội tụ"
  của báo cáo trước không lặp lại.

## 7. Quy trình đánh giá

Thứ tự thực hiện được ràng buộc bằng code, không chỉ bằng quy ước.

1. **Train và verify artifact.** Sau mỗi run seed 2, model được export thành artifact (`model.safetensors`,
   tokenizer, config, `SHA256SUMS`), rồi nạp lại trên GPU để so sánh dự đoán Dev với run gốc.
   - Artifact được tải về local, kiểm tra checksum, rồi verify lần nữa trên CPU.
   - Chỉ sau các bước đó mới hủy instance.
2. **A09 tính bảng Dev và Model Selection Report.**
   - Report ghi vào `_final/model_selection_report.json` lúc 10:30:26Z, với `decided_on = "dev"` và
     `test_seen = false`.
   - Quy tắc chọn được chốt trước khi có kết quả seed 2: Selected Model là run có strict micro F1 trên Dev cao nhất;
     hòa thì xét macro F1.
3. **Freeze** lúc 10:30:53Z: `frozen_evaluation_manifest.json` (sha256 `a41fb0db…`). Manifest khóa:
   - run, sha256 của `SHA256SUMS` của run và artifact của cả 9 thực nghiệm;
   - các báo cáo reload đã đạt;
   - fingerprint cấu hình sinh của Qwen: A00 `0fcb2d17…`, A07 `3218ae77…`, A08 `f735f68d…`.
4. **Test.** `test-predict` kiểm tra lại manifest và artifact trước khi chạy và không nạp nhãn tham chiếu. Sau đó
   `test-score` chấm ở local.
   - Mỗi thực nghiệm có các file sau trong `_final/test/<ID>/`:
     - predictions, error records;
     - metrics tổng và theo bài;
     - latency, run info, manifest, `SHA256SUMS`.

## 8. Kết quả trên Dev (run chính thức)

| ID | Mô hình | P | R | F1 (CI 95%) | Macro F1 | Overlap F1 | TP / FP / FN |
|---|---|---|---|---|---|---|---|
| A00 | Qwen3-4B zero-shot | 0,645 | 0,409 | **0,500** (0,437–0,557) | 0,416 | 0,547 | 1.355 / 747 / 1.959 |
| A01 | BiLSTM-CRF | 0,901 | 0,843 | **0,871** (0,846–0,892) | 0,885 | 0,904 | 2.792 / 306 / 522 |
| A02 | PhoBERT-softmax | 0,950 | 0,961 | **0,955** (0,944–0,965) | 0,961 | 0,965 | 3.184 / 167 / 130 |
| A03 | PhoBERT-CRF | 0,953 | 0,973 | **0,963** (0,951–0,973) | 0,968 | 0,972 | 3.226 / 160 / 88 |
| A04 | XLM-R-softmax | 0,937 | 0,968 | **0,952** (0,939–0,964) | 0,963 | 0,964 | 3.207 / 215 / 107 |
| A05 | GLiNER zero-shot | 0,606 | 0,703 | **0,651** (0,589–0,702) | 0,613 | 0,750 | 2.329 / 1.513 / 985 |
| A06 | GLiNER fine-tuned | 0,959 | 0,969 | **0,964** (0,953–0,973) | 0,970 | 0,968 | 3.210 / 138 / 104 |
| A07 | Qwen3-4B few-shot | 0,630 | 0,487 | **0,549** (0,482–0,610) | 0,461 | 0,604 | 1.613 / 947 / 1.701 |
| A08 | Qwen3-4B QLoRA | 0,920 | 0,710 | **0,801** (0,772–0,827) | 0,824 | 0,818 | 2.353 / 206 / 961 |

## 9. Kết quả trên Test (115 bài, 3.294 thực thể, mở một lần sau freeze)

| ID | P | R | F1 (CI 95%) | Macro F1 | Overlap F1 | TP / FP / FN | Thiết bị, thời gian |
|---|---|---|---|---|---|---|---|
| A00 | 0,635 | 0,452 | **0,528** (0,480–0,573) | 0,486 | 0,568 | 1.490 / 858 / 1.804 | GPU (vLLM), 234 s |
| A01 | 0,904 | 0,831 | **0,866** (0,838–0,893) | 0,880 | 0,896 | 2.738 / 291 / 556 | CPU, 13 s |
| A02 | 0,955 | 0,950 | **0,952** (0,942–0,962) | 0,956 | 0,972 | 3.129 / 148 / 165 | CPU, 143 s |
| A03 | 0,950 | 0,958 | **0,954** (0,943–0,964) | 0,958 | 0,974 | 3.157 / 168 / 137 | CPU, 193 s |
| A04 | 0,953 | 0,960 | **0,957** (0,943–0,969) | 0,964 | 0,969 | 3.162 / 155 / 132 | CPU, 283 s |
| A05 | 0,617 | 0,693 | **0,652** (0,617–0,685) | 0,631 | 0,734 | 2.281 / 1.418 / 1.013 | CPU, 996 s |
| A06 | 0,961 | 0,966 | **0,964** (0,952–0,974) | 0,972 | 0,971 | 3.183 / 128 / 111 | CPU, 961 s |
| A07 | 0,592 | 0,481 | **0,531** (0,481–0,576) | 0,470 | 0,575 | 1.584 / 1.090 / 1.710 | GPU (vLLM), 192 s |
| A08 | 0,923 | 0,696 | **0,793** (0,764–0,822) | 0,806 | 0,813 | 2.292 / 192 / 1.002 | GPU (vLLM), 154 s |

**Ghi chú về thiết bị chạy Test**
- A01–A06 dự đoán Test trên CPU local để không phải thuê GPU thêm.
- Mức chênh CPU so với GPU đã được đo trên Dev khi verify từng artifact:
  - A02, A03, A04: khớp tuyệt đối.
  - A01: 1 bài khác, |ΔF1| = 0,0001.
  - A06: 2 bài khác, mỗi bài đổi 1 thực thể, F1 không đổi.

### Chênh lệch Dev–Test và F1 theo nhãn

| ID | Dev F1 | Test F1 | Test − Dev | COMPANY Dev / Test | PERSON | LOCATION | MONEY |
|---|---|---|---|---|---|---|---|
| A00 | 0,500 | 0,528 | +0,028 | 0,692 / 0,677 | 0,164 / 0,425 | 0,407 / 0,472 | 0,400 / 0,371 |
| A01 | 0,871 | 0,866 | −0,005 | 0,738 / 0,779 | 0,896 / 0,871 | 0,924 / 0,888 | 0,981 / 0,983 |
| A02 | 0,955 | 0,952 | −0,003 | 0,918 / 0,935 | 0,969 / 0,976 | 0,973 / 0,958 | 0,983 / 0,956 |
| A03 | 0,963 | 0,954 | −0,009 | 0,935 / 0,941 | 0,973 / 0,981 | 0,974 / 0,956 | 0,992 / 0,954 |
| A04 | 0,952 | 0,957 | +0,004 | 0,910 / 0,930 | 0,986 / 0,983 | 0,965 / 0,960 | 0,990 / 0,983 |
| A05 | 0,651 | 0,652 | +0,002 | 0,708 / 0,716 | 0,305 / 0,453 | 0,728 / 0,637 | 0,712 / 0,719 |
| A06 | 0,964 | 0,964 | +0,000 | 0,928 / 0,947 | 0,980 / 0,992 | 0,978 / 0,957 | 0,992 / 0,992 |
| A07 | 0,549 | 0,531 | −0,018 | 0,645 / 0,657 | 0,187 / 0,328 | 0,591 / 0,543 | 0,421 / 0,352 |
| A08 | 0,801 | 0,793 | −0,008 | 0,740 / 0,760 | 0,878 / 0,797 | 0,798 / 0,780 | 0,878 / 0,889 |

**Nhận xét**
- **Dev và Test tương đối nhất quán.** Các mô hình có train (đều đã dùng early stopping) có chênh lệch Dev–Test trong
  khoảng ±0,01, nhỏ hơn độ rộng CI. Chưa quan sát thấy suy giảm lớn về hiệu năng trên Test. Điều này phù hợp với việc
  early stopping đã hạn chế overfitting, nhưng không chứng minh mô hình hoàn toàn không overfit; không có thí nghiệm
  bổ sung nào được làm cho câu hỏi này.
- Thứ hạng của nhóm đầu thay đổi nhẹ trên Test: A04 vượt A03 và A02. Các khoảng cách đều nhỏ hơn độ rộng CI, nên
  không nên đọc thành thứ hạng ổn định.
- COMPANY vẫn là nhãn khó nhất với nhóm fine-tune: 0,93–0,95 trên Test, trong khi các nhãn khác đạt khoảng 0,96–0,99.
- PERSON của các mô hình không train (A00, A05, A07) tăng rõ trên Test. Ngược lại, LOCATION giảm ở hầu hết mô hình,
  kể cả nhóm fine-tune (0,97 → 0,96). Điều này khớp với việc LOCATION trùng Train nhiều nhất (92% trên Dev).

## 10. Hiệu năng và tài nguyên

| ID | Train (đo được) | Chi phí train* | Latency p50 / bài | Thông lượng | Chi phí suy luận / 1.000 bài* |
|---|---|---|---|---|---|
| A00 | — | — | 12,97 s | 0,07 bài/s | 0,094 USD |
| A01 | 28,2 phút | 0,217 USD | 0,081 s | 11,1 bài/s | 0,012 USD |
| A02 | 2,3 phút | 0,017 USD | 0,013 s | 70,1 bài/s | 0,002 USD |
| A03 | 16,2 phút | 0,125 USD | 0,039 s | 24,2 bài/s | 0,005 USD |
| A04 | 5,5 phút | 0,042 USD | 0,019 s | 48,3 bài/s | 0,003 USD |
| A05 | — | — | 0,073 s | 11,0 bài/s | 0,012 USD |
| A06 | 30,1 phút | 0,231 USD | 0,066 s | 13,9 bài/s | 0,009 USD |
| A07 | — | — | 19,01 s | 0,05 bài/s | 0,162 USD |
| A08 | 74,4 phút | 0,572 USD | 13,56 s | 0,07 bài/s | 0,156 USD |

**Cách tính chi phí:** \* chi phí trong bảng bằng thời gian đo được nhân với đơn giá cấu hình 0,461 USD/giờ, để các
mô hình so sánh được với nhau. Chi phí thuê thật ở mục 14.

**Hai cách đo latency, không so sánh trực tiếp với nhau:**
- Encoder và GLiNER: đo từng bài một trên GPU.
- Qwen: latency request trong batch vLLM, gồm cả thời gian xếp hàng.

**Hiệu quả chất lượng trên chi phí:**
- **A02** có chất lượng xấp xỉ Selected Model (Test 0,952 so với 0,964): train 2,3 phút, suy luận nhanh nhất nhóm.
- **A06** chậm hơn A02 khoảng 5 lần khi suy luận và train lâu hơn khoảng 13 lần.
- **A08** đắt nhất cả khi train lẫn khi suy luận, nhưng chất lượng thấp hơn nhóm encoder khoảng 0,16 F1.

Thời gian train của A03 và A04 ở seed 2 dài hơn ở seed 319, vì early stopping dừng muộn hơn (best epoch 11 so với 7,
và 8 so với 5). Thời gian thay đổi theo seed, không phải do thay đổi cấu hình.

## 11. Run trước (seed 319) so với seed 2

| ID | Seed 319 F1 | Seed 2 F1 | Δ | Best epoch (319 → 2) | Train (319 → 2) |
|---|---|---|---|---|---|
| A01 | 0,8739 | 0,8709 | −0,0030 | 24 → 21 | 27,1 → 28,2 phút |
| A02 | 0,9558 | 0,9554 | −0,0004 | 4 → 4 | 1,8 → 2,3 phút |
| A03 | 0,9608 | 0,9630 | +0,0022 | 7 → 11 | 9,1 → 16,2 phút |
| A04 | 0,9500 | 0,9522 | +0,0022 | 5 → 8 | 3,5 → 5,5 phút |
| A06 | 0,9602 | 0,9637 | +0,0035 | 9 → 6 | 41,9 → 30,1 phút |

**Cách đọc bảng**
- Đây là so sánh mô tả giữa **hai lần chạy**. Hai lần chạy không đủ để ước lượng phương sai hay kiểm định thống kê.
- Run chính thức là seed 2 theo chính sách đặt trước, không phải run có điểm cao hơn. Với A01 và A02, run seed 2
  thực ra thấp hơn seed 319.
- Mọi chênh lệch đều nhỏ hơn độ rộng CI bootstrap (khoảng ±0,01). Kết luận về nhóm và thứ hạng nhóm không phụ thuộc
  seed.

**Checkpoint:** checkpoint của các run seed 319 đã mất khi hủy instance ở đợt trước. Chỉ adapter A08 được giữ lại.
Toàn bộ artifact seed 2 được lưu (mục 13).

## 12. Model Selection

Chi tiết trong `EXPERIMENT_A_MODEL_SELECTION_REPORT_vi.md`. Report được quyết định trên Dev, ghi trước freeze và
trước khi tạo Test bundle. Test không thay đổi lựa chọn.

| | Mô hình | Run | Dev F1 (CI) | Test F1 |
|---|---|---|---|---|
| **Selected Model** | A06 GLiNER fine-tuned | `20261225T091335Z-s2-7a45f4f5-full` | 0,9637 (0,953–0,973) | 0,9638 |
| **Alternative Model** | A03 PhoBERT-CRF | `20261225T091332Z-s2-0767f0e9-full` | 0,9630 (0,951–0,973) | 0,9539 |

Trong code và JSON, hai vai trò này vẫn mang key `champion` và `runner_up`; tên key không đổi để giữ nguyên các file
đã freeze.

**Diễn giải**
- A06 được chọn để dùng trong các giai đoạn tiếp theo vì đạt Dev strict micro F1 cao nhất theo tiêu chí đã thống nhất.
- A03 là phương án thay thế có hiệu năng tương đương về mặt thực tiễn. Khoảng cách 0,0007 trên Dev nhỏ hơn nhiều so
  với độ rộng CI (`separable_on_dev_by_bootstrap_ci = false`). Đây là chỉ báo mô tả; chưa làm kiểm định thống kê ghép
  cặp, nên không kết luận A06 tốt hơn A03.
- Nếu ưu tiên chi phí suy luận, A02 hoặc A04 là lựa chọn hợp lý với mức mất khoảng 0,01 F1. Đây là nhận xét,
  không phải lựa chọn chính thức.

## 13. Trả lời các câu hỏi nghiên cứu

Các câu trả lời dưới đây là so sánh mô tả trên 115 bài mỗi tập. CI bootstrap được dùng làm chỉ báo độ bất định;
chưa có kiểm định thống kê ghép cặp, nên báo cáo không tuyên bố khác biệt nào là có ý nghĩa thống kê.

1. **Transformer encoder so với DL truyền thống:** khoảng cách lớn nhất và nhất quán nhất trong thực nghiệm.
   - Dev: A02–A04 đạt 0,952–0,963, A01 đạt 0,871. Test: 0,952–0,957 so với 0,866.
   - Khoảng cách khoảng 0,09 F1 ở cả hai tập, CI không chồng lấn.
   - Phần lớn khoảng cách đến từ COMPANY (Test 0,78 so với 0,93–0,94). Pretraining giúp nhận ra tên công ty mà
     BiLSTM học từ đầu trên 920 bài khó bao quát.
2. **CRF head so với softmax (A03 vs A02):** CRF cao hơn một chút ở cả hai tập (Dev +0,008, chủ yếu nhờ recall;
   Test +0,002), nhưng chênh lệch nằm trong CI. Không đủ để kết luận CRF tốt hơn.
3. **PhoBERT so với XLM-R (A02 vs A04):** xấp xỉ nhau, thứ tự đảo giữa hai tập (Dev 0,955 so với 0,952; Test 0,952
   so với 0,957). XLM-R lớn gấp đôi và suy luận chậm hơn khoảng 1,5 lần.
4. **Span-based GLiNER:** fine-tune là yếu tố quyết định. Zero-shot (A05) chỉ đạt 0,65; fine-tune (A06) lên 0,964 trên
   cả hai tập, cùng mức với nhóm encoder token-classification.
5. **LLM: zero-shot → few-shot → QLoRA:**
   - Dev: 0,500 → 0,549 → 0,801. Test: 0,528 → 0,531 → 0,793.
   - Few-shot gần như không giúp trên Test (+0,003).
   - QLoRA tăng mạnh nhờ precision (0,92), nhưng recall chỉ khoảng 0,70: mô hình bỏ sót khoảng 1.000 thực thể ở
     mỗi tập.
   - Với cấu hình đã duyệt, LLM 4B đạt điểm thấp hơn các encoder fine-tune nhỏ hơn 15–30 lần về tham số, và đắt
     hơn nhiều bậc ở khâu suy luận.

## 14. Kho artifact

Model weights **không** nằm trong git. `experiments/model_artifacts/` và `experiments/outputs/` đều nằm trong
gitignore.

| ID | Artifact (`experiments/model_artifacts/experiment_a/…`) | Dung lượng | SHA256 của `SHA256SUMS` | Reload verification |
|---|---|---|---|---|
| A01 | `A01_bilstm_crf/20261225T091654Z-s2-8074e52c-full` | 8,6 MB | `03b395e8…` | GPU khớp; CPU 1 bài khác, ΔF1 0,0001 |
| A02 | `A02_phobert_softmax/20261225T093246Z-s2-bcee54f3-full` | 515 MB | `591955f6…` | GPU và CPU khớp tuyệt đối |
| A03 | `A03_phobert_crf/20261225T091332Z-s2-0767f0e9-full` | 515 MB | `d8d97a1b…` | GPU và CPU khớp tuyệt đối |
| A04 | `A04_xlmr_softmax/20261225T093735Z-s2-5e167ff9-full` | 1,1 GB | `110a8d49…` | GPU và CPU khớp tuyệt đối |
| A06 | `A06_gliner_finetuned/20261225T091335Z-s2-7a45f4f5-full` | 1,1 GB | `101f9e6e…` | 2/115 bài khác 1 thực thể, ΔF1 0 (xem dưới) |
| A08 | `A08_qwen3_lora/20261224T143632Z-s319-24767fe6-full` | 142 MB | `c1c23657…` | Merge lại: 7/7 file trùng sha256 |

- **Nội dung mỗi artifact:** trọng số (`model.safetensors`, hoặc với A08 là `adapter_model.safetensors`),
  `label_map.json`, tokenizer, config, `run_manifest.json`, metrics, `artifact_manifest.json`, `README.md`,
  `SHA256SUMS` và thư mục `verification/`.
- **A00, A05, A07** không train nên không có artifact. Model gốc được ghim bằng revision.
- **A06:** khi nạp lại trên GPU, 2 bài Dev mỗi bài đổi đúng 1 thực thể. TP/FP/FN không đổi (3.210 / 138 / 104).
  - Kết quả lặp lại y hệt ở lần chạy thứ hai, nên đây là sai khác số học ổn định của GLiNER khi chạy BF16, không
    phải lỗi nạp model.
  - Bước kiểm tra trên instance yêu cầu khớp tuyệt đối nên báo không đạt. Artifact được nhận theo ngưỡng
    |ΔF1| ≤ 0,002 mà verify CPU vẫn dùng.
  - Quyết định này được ghi trong `scheduler.log` và trong marker của task.
  - Instance chỉ bị hủy sau khi tải về, kiểm tra checksum và verify CPU ở local đều đạt.
- **Kết quả Test:** `experiments/outputs/experiment_a/_final/test/<ID>/`.
- **Frozen manifest và Model Selection Report:** `experiments/outputs/experiment_a/_final/`.

## 15. Tái lập

```bash
cd experiments/experiment_a
uv run --locked --extra cpu se363-exp-a run-notebook A03_phobert_crf --profile full --seed 2   # train lại (GPU)
uv run --locked --extra cpu se363-exp-a verify-artifact ../model_artifacts/experiment_a/<ID>/<run> --device cpu --run-dir ../outputs/experiment_a/<ID>_<name>/run_<run>
uv run --locked --extra cpu se363-exp-a test-predict A03 --device cpu
uv run --locked --extra cpu se363-exp-a test-score A03
uv run --locked --extra cpu se363-exp-a run-notebook A09_model_comparison --profile full
```

**Ghi nhận theo run**
- Mỗi run ghi `config_resolved_sha256`, seed (kèm `_meta.seed_override`), `source_tree_sha256`, môi trường và
  `SHA256SUMS`.
- Lệnh `freeze` từ chối ghi đè. Các lệnh Test từ chối chạy khi manifest hoặc artifact bị thay đổi.

**Qwen (A00, A07, A08)**
- Cần môi trường `.venv-vllm` và GPU.
- A08 cần trọng số merge lại từ adapter. Lệnh `verify-artifact --keep-merged` kiểm tra digest của bản merge trước.
- Cấu hình sinh phải tái tạo đúng fingerprint đã freeze.

## 16. Chi phí GPU thực tế

| Máy (Vast id) | Việc | Giá | Chi phí |
|---|---|---|---|
| gamma (67900041) | A03 → A02 → A04, verify merge A08, Test Qwen (A00, A07, A08) | 0,449 USD/giờ | ≈0,80 USD |
| beta (67900035) | A06 | 0,422 USD/giờ | 0,635 USD |
| alpha2 (67901825) | A01 | 0,422 USD/giờ | 0,261 USD |
| alpha (67900030) | Kẹt ở trạng thái "loading" khoảng 14 phút, đã thay | — | ≈0,10 USD |
| **Tổng đợt cuối** | Credit 7,231 → 5,432 USD | | **1,80 USD** |

**Diễn biến thời gian**
- Đợt cuối chạy từ khoảng 08:58Z đến 10:44Z. Lúc 10:44Z Vast xác nhận không còn instance nào.
- Mỗi instance được hủy ngay khi việc của nó đã an toàn.
- Gamma được giữ khoảng 40 phút sau A04 để làm Test Qwen. Quyết định này được ghi kèm phép tính: giữ máy
  (≈0,21 USD) so với thuê lại (≈0,19 USD, cộng khoảng 25 phút setup và rủi ro gặp host lỗi).

**Tổng chi**
- Tính cả đợt Dev đầu (3,43 USD), toàn bộ Experiment A tốn **5,23 USD** trên Vast.ai.
- Chi phí local (CPU dự đoán Test khoảng 43 phút) không được tính.

## 17. Giới hạn

- **Nhãn tham chiếu:** phần lớn do LLM tạo, chưa có xác minh toàn bộ bởi chuyên gia. Một phần sai số đo được có thể
  đến từ chính bộ tham chiếu.
- **Dev và Test nhỏ** (mỗi tập 115 bài). Khác biệt giữa A02, A03, A04 và A06 nằm trong CI trên cả hai tập.
- **Chưa có kiểm định thống kê ghép cặp** (ví dụ paired bootstrap hoặc approximate randomization). CI chồng lấn hay
  không chỉ được dùng như chỉ báo mô tả.
- **Overfitting:** early stopping hạn chế nhưng không loại bỏ hoàn toàn nguy cơ overfitting. Dev đã được dùng để
  chọn checkpoint và chọn mô hình, nên Test là phép đo độc lập duy nhất.
- **Seed:** chỉ năm mô hình có hai lần chạy, các mô hình còn lại chỉ có một. Không có ước lượng phương sai.
- **A08 dùng seed 319,** không train lại. Lý do: adapter đã có và tái tạo được chính xác.
- **Trùng lặp với Train cao,** nhất là LOCATION. Điểm số cao của nhóm fine-tune có thể lạc quan hơn so với tin tức
  ngoài phân phối.
- **Test của A01–A06 chạy trên CPU,** còn Dev chạy GPU. Mức chênh được đo, rất nhỏ (mục 9).
- **Latency** giữa encoder và vLLM đo theo hai cách khác nhau, nên không so sánh trực tiếp.
- **A01:** quá trình train mất ổn định sau epoch 22. Kết quả lấy từ epoch 21, nhưng nên kiểm tra lại learning rate
  và gradient clipping nếu dùng tiếp.
- **Chưa làm error analysis chuyên sâu.** Comparative Error Analysis được hoãn đến sau Experiment B; toàn bộ
  predictions, error records và artifacts cần thiết được giữ ở local.

## 18. Kết luận

- **Phát hiện từ so sánh:**
  - Fine-tune trên dữ liệu trong miền quan trọng hơn lựa chọn kiến trúc cụ thể: PhoBERT, XLM-R và GLiNER sau
    fine-tune cho chất lượng tương đương nhau trong giới hạn của dữ liệu này.
  - Pretraining tạo khoảng cách rõ so với BiLSTM-CRF, nhất là ở COMPANY.
  - CRF head và encoder đơn ngữ hay đa ngôn ngữ chỉ tạo khác biệt nhỏ, không nhất quán giữa Dev và Test.
  - Dưới cấu hình đã duyệt, LLM 4B (zero-shot, few-shot, QLoRA) không đạt mức của encoder fine-tune cho NER bốn
    nhãn; QLoRA cải thiện lớn nhưng vẫn thiếu recall và đắt hơn nhiều khi suy luận.
- **Mô hình cho các giai đoạn tiếp theo:**
  - **Selected Model: A06 GLiNER fine-tuned**, vì đạt Dev strict micro F1 cao nhất theo tiêu chí đã thống nhất.
    Test 0,9638.
  - **Alternative Model: A03 PhoBERT-CRF**, hiệu năng tương đương về mặt thực tiễn trong phạm vi thực nghiệm này.
  - Nếu ưu tiên chi phí, A02 PhoBERT-softmax rẻ nhất cả khi train lẫn khi suy luận, với chất lượng xấp xỉ.
- **Về độ tin cậy:** kết quả ổn định giữa hai seed (|Δ| ≤ 0,0035). Nhờ early stopping và chọn checkpoint theo Dev,
  Dev và Test tương đối nhất quán (±0,01 với mô hình có train).
- **Việc để sau:**
  - Comparative Error Analysis, sau khi hoàn thành Experiment B;
  - xác minh một phần nhãn Test bởi người;
  - xem lại độ ổn định khi train A01.

  Các việc này nằm ngoài phạm vi Experiment A.
