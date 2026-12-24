# Experiment A: kết quả chạy GPU (Dev)

- **Ngày chạy:** 2026-12-24.
- **Phạm vi:** A01–A08 chạy full trên Dev (115 bài, eval v3). A00 lấy từ Initial Baseline và tính lại khớp. A09 so sánh cả 9.
- **Test:** vẫn khóa, không được nạp hay đánh giá ở bất kỳ run nào.
- **Kế hoạch:** đã duyệt trong `EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md`. Siêu tham số giữ nguyên như `EXPERIMENT_A_HYPERPARAMETERS_vi.md`.

## 1. Tóm tắt

- **Nhóm tốt nhất:** các mô hình encoder fine-tune trên 920 bài Train đều đạt strict micro F1 0,95–0,96.
  A03 PhoBERT-CRF (0,961), A06 GLiNER fine-tuned (0,960) và A02 PhoBERT-softmax (0,956) có khoảng tin cậy
  bootstrap chồng lên nhau, nên Dev không đủ để xếp hạng giữa ba mô hình này.
- **CRF:** so với A02 (cùng cấu hình training), A03 tăng F1 thêm 0,005. Mức tăng nằm trong khoảng tin cậy.
  Precision tăng (0,937 → 0,954), recall giảm nhẹ.
- **Phương án hiệu quả nhất:** A02 và A04 cho chất lượng gần nhất. A02 train trong 1,8 phút (0,014 USD) và suy luận
  khoảng 0,011 s/bài.
- **LLM:** A08 QLoRA tăng F1 từ 0,500 (A00) lên 0,801, chủ yếu nhờ precision (0,919). Recall vẫn thấp (0,710):
  mô hình trả về 1.561 thực thể so với 3.314 thực thể gold. Chi phí train và suy luận cao nhất nhóm.
  A07 few-shot chỉ hơn zero-shot 0,05 F1.
- **Zero-shot span model:** A05 GLiNER zero-shot (0,651) tốt hơn hai cấu hình Qwen không fine-tune. Thua kém
  chủ yếu ở PERSON (0,305).
- **Chi phí:** tổng chi Vast.ai 3,43 USD, dưới mức trần 6 USD (mục 5).

## 2. Chất lượng trên Dev (strict micro, eval v3)

| ID | Mô hình | P | R | F1 (CI 95%) | Macro F1 | Overlap F1 |
|---|---|---|---|---|---|---|
| A00 | Qwen3-4B zero-shot | 0,645 | 0,409 | **0,500** (0,437–0,557) | 0,416 | 0,546 |
| A01 | BiLSTM-CRF | 0,903 | 0,847 | **0,874** (0,850–0,896) | 0,888 | 0,904 |
| A02 | PhoBERT-softmax | 0,937 | 0,975 | **0,956** (0,944–0,966) | 0,963 | 0,968 |
| A03 | PhoBERT-CRF | 0,954 | 0,968 | **0,961** (0,949–0,971) | 0,967 | 0,972 |
| A04 | XLM-R-softmax | 0,941 | 0,960 | **0,950** (0,937–0,961) | 0,959 | 0,966 |
| A05 | GLiNER zero-shot | 0,606 | 0,703 | **0,651** (0,589–0,702) | 0,613 | 0,750 |
| A06 | GLiNER fine-tuned | 0,949 | 0,972 | **0,960** (0,949–0,970) | 0,967 | 0,964 |
| A07 | Qwen3-4B few-shot | 0,630 | 0,487 | **0,549** (0,482–0,610) | 0,461 | 0,604 |
| A08 | Qwen3-4B QLoRA | 0,919 | 0,710 | **0,801** (0,772–0,827) | 0,824 | 0,818 |

CI là khoảng tin cậy bootstrap 95% theo bài, do evaluator v3 tính.

### F1 theo nhãn

| ID | COMPANY | PERSON | LOCATION | MONEY |
|---|---|---|---|---|
| A00 | 0,692 | 0,164 | 0,406 | 0,400 |
| A01 | 0,745 | 0,899 | 0,923 | 0,984 |
| A02 | 0,921 | 0,974 | 0,970 | 0,985 |
| A03 | 0,932 | 0,974 | 0,969 | 0,993 |
| A04 | 0,903 | 0,979 | 0,967 | 0,987 |
| A05 | 0,708 | 0,305 | 0,728 | 0,712 |
| A06 | 0,925 | 0,978 | 0,973 | 0,991 |
| A07 | 0,645 | 0,187 | 0,591 | 0,421 |
| A08 | 0,740 | 0,878 | 0,798 | 0,878 |

## 3. Kích thước, thời gian và chi phí

| ID | Tham số (train được) | Thời gian train | Chi phí train* | Latency p50 / bài | Chi phí suy luận / 1.000 bài* |
|---|---|---|---|---|---|
| A00 | 4.022,5 M (không train) | — | — | 12,972 s | 0,0942 USD |
| A01 | 2,2 M (2,2 M) | 27,1 phút | 0,2085 USD | 0,068 s | 0,0098 USD |
| A02 | 134,4 M (134,4 M) | 1,8 phút | 0,0140 USD | 0,011 s | 0,0015 USD |
| A03 | 134,4 M (134,4 M) | 9,1 phút | 0,0703 USD | 0,031 s | 0,0041 USD |
| A04 | 277,5 M (277,5 M) | 3,5 phút | 0,0267 USD | 0,017 s | 0,0024 USD |
| A05 | 288,9 M (không train) | — | — | 0,073 s | 0,0116 USD |
| A06 | 288,9 M (288,9 M) | 41,9 phút | 0,3217 USD | 0,071 s | 0,0107 USD |
| A07 | 4.022,5 M (không train) | — | — | 19,015 s | 0,1616 USD |
| A08 | 2.238,8 M† (33,0 M LoRA) | 74,4 phút | 0,5715 USD | 13,562 s | 0,1559 USD |

- \* **Đơn giá:** chi phí trong bảng tính theo đơn giá cấu hình 0,461 USD/giờ (giá thuê ở Phase 3.18, dùng để
  so sánh được với A00). Giá thuê thực tế lần này là 0,422 USD/giờ, nên chi phí thực thấp hơn khoảng 8%.
- **Cách đo chi phí suy luận:**
  - Tagger (A01–A06): thời gian đo từng bài, một bài một lần.
  - A00, A07, A08: thời gian sinh toàn Dev bằng vLLM theo batch, quy về 1.000 bài.
  - Latency của LLM là tổng latency các request của một bài, gồm cả thời gian xếp hàng, nên không so trực tiếp
    với latency của tagger.
- † **Số tham số A08:** đếm trọng số NF4 4-bit theo dạng lưu (2 giá trị mỗi uint8). Base Qwen3-4B có 4,02 tỉ
  tham số.
- **Training:**

  | Exp | Kết quả training |
  |---|---|
  | A01 | Dừng sớm ở epoch 32, best 24 |
  | A02 | Dừng sớm ở epoch 8, best 4 |
  | A03 | Dừng sớm ở epoch 11, best 7 |
  | A04 | Dừng sớm ở epoch 9, best 5 |
  | A06 | Chạy hết 10 epoch, best epoch 9, không dừng sớm. Có thể chưa hội tụ hẳn (mục 7). |
  | A08 | Chạy 2 epoch, chọn epoch 1 theo Dev loss |

  VRAM đỉnh: A08 17,8 GiB, A06 9,8 GiB, các mô hình còn lại dưới 6,1 GiB.

## 4. Các run dùng để báo cáo

| Exp | Run | Loại |
|---|---|---|
| A00 | `A00_qwen3_zero_shot/run_20261224T110952Z-nos-1427acfc-full` | import, tính lại khớp baseline |
| A01 | `A01_bilstm_crf/run_20261224T134124Z-s319-81f81da7-full` | full |
| A02 | `A02_phobert_softmax/run_20261224T150654Z-s319-9f240e7e-full` | full |
| A03 | `A03_phobert_crf/run_20261224T150951Z-s319-00e2680b-full` | full |
| A04 | `A04_xlmr_softmax/run_20261224T133631Z-s319-c6318a5b-full` | full |
| A05 | `A05_gliner_zero_shot/run_20261224T150523Z-nos-e07fc212-full` | full |
| A06 | `A06_gliner_finetuned/run_20261224T150812Z-s319-587c7eb3-full` | full |
| A07 | `A07_qwen3_few_shot/run_20261224T142407Z-s318-48c84cb4-full` | full |
| A08 | `A08_qwen3_lora/run_20261224T143632Z-s319-24767fe6-full` | full |
| A09 | `A09_model_comparison/run_20261224T163839Z-nos-374a1980-full` | import, gồm cả 9 experiment |

- **Vị trí:** mọi run nằm trong `experiments/outputs/experiment_a/`. Thư mục này nằm trong gitignore.
- **Kiểm tra sau khi tải về:** sha256 của gói, `SHA256SUMS` của run, trạng thái và đủ artifact bắt buộc.
  Kết quả là `ALL RUNS VERIFIED` cho từng máy, trước khi hủy máy đó.
- **Mỗi experiment còn có một run `gpu_smoke`:** chạy với checkpoint thật trên tập con nhỏ. Các run này không
  dùng để so sánh.
- **Hai run `failed` được giữ lại làm hồ sơ:** A02 gpu_smoke đầu tiên và A08 gpu_smoke đầu tiên (mục 6).
- **Checkpoint:** theo kế hoạch, checkpoint ở lại instance và đã mất khi hủy máy. Riêng adapter LoRA được chọn của
  A08 (`checkpoints/selected_adapter.pt`, 132 MB, sha256 `bf395928…2148`) được tải về để có thể tái tạo
  trọng số merge mà không phải train lại.

## 5. Hạ tầng và chi phí thực tế

- **Máy:** 1× RTX 4090 24 GB cho mỗi instance, image `vastai/base-image:cuda-13.2-mini-py312-2026-12-18`.
- **Code trên instance:** `source_tree_sha256 = c3a0f0eb…5941` cho mọi run, trùng với cây code ở local.
  Instance không có `.git`.
- **Dữ liệu gửi lên:** bundle Train/Dev `expa_gpu_bundle_20261224.tar.gz` (sha256 `35639efd…b14d`).
  - `test_articles: 0`. Danh sách id Test chỉ có để guard chặn, không có văn bản Test nào.
  - Chuyển sau khi owner xác nhận ("Xác nhận chuyển").

| Máy (Vast id) | Việc | GPU giờ | Chi phí |
|---|---|---|---|
| GPU-3 (67744542) | A04 → A01 → A07 → A02 → A03 | 1,99 | 0,885 USD |
| GPU-2 (67750730) | A05 → A06 | 2,46 | 1,052 USD |
| GPU-1 (67750108) | A08 | 2,63 | 1,152 USD |
| Các máy bị thay (4 máy) | Không có kết quả | 0,61 | 0,341 USD |
| **Tổng** | | | **3,43 USD** |

Chi phí gồm GPU, lưu trữ và băng thông, theo hóa đơn Vast. Credit trước khi chạy là 5,66 USD, sau khi chạy là
2,25 USD. GPU-4 không được thuê: theo quyết định của owner, A02/A03 chạy trên GPU-3 sau A07.

**Phần chi không tạo ra kết quả:** khoảng 0,34 USD cho các máy bị thay, cộng khoảng 0,6 USD cho GPU-1 và GPU-2 ngồi
rảnh khoảng 40 phút. Hai máy rảnh vì A06 và A08 xong đúng lúc máy local của owner tắt, nên việc tải về bị trễ.

## 6. Sai lệch so với kế hoạch và sự cố

Không có thay đổi nào với eval v3, split, annotation hay siêu tham số.

**Thay đổi code trong lúc chạy:**
- **A08: giải phóng VRAM trước vLLM.**
  - Sự cố: gpu_smoke đầu tiên của A08 hết VRAM ở bước sinh, vì kernel notebook vẫn giữ khoảng 20 GiB của mô hình
    training khi vLLM khởi động. CPU smoke không phát hiện được vì dùng backend scripted.
  - Sửa: notebook A08 xóa mô hình, recipe và optimizer, gọi `torch.cuda.empty_cache()`, rồi kiểm tra lượng VRAM
    còn giữ.
  - Kết quả: run full ghi 0,016 GiB vào `metrics/gpu_release_before_vllm.json`.
  - Phạm vi: chỉ notebook A08 thay đổi, các notebook khác giữ nguyên byte. `source_tree_sha256` không thay đổi vì
    chỉ bao gồm `src/` và `configs/`.
- **Script trên instance (`vast/`):** những thay đổi này không ảnh hưởng tới kết quả.
  - Giới hạn OMP/MKL ở 16 luồng, vì pytest kẹt hơn 20 phút trên một host 255 nhân.
  - Thêm đường chạy PhoBERT offline.
  - Bước kiểm tra bundle báo đúng rằng `common.sh` đã thay đổi. Việc này được ghi vào `_instance_logs/env.txt`.
- **Test A00 recompute:** được skip trên instance vì instance chỉ có `a0_raw_outputs.jsonl`. Ở local test vẫn chạy.

**PhoBERT (A02/A03): không có token trên Vast.**
- Owner chấp nhận điều khoản và đăng nhập Hugging Face ở local.
- Snapshot ở revision `ce23bbd9` được tải về local, rồi gửi lên instance kèm danh sách sha256. A02/A03 chạy với
  `HF_HUB_OFFLINE=1`.
- Lần gửi đầu bỏ sót file trọng số. Nguyên nhân là cache dạng Xet lưu blob dưới dạng symlink ra ngoài thư mục mô
  hình, nên A02 gpu_smoke đầu tiên thất bại.
- Script đã được sửa:
  - chép file thật thay cho symlink;
  - đối chiếu `pytorch_model.bin` với sha256 LFS `a0b0f091…49cc`;
  - từ chối gửi nếu còn symlink hỏng.

**Máy thuê:**
- Hai máy đầu bị hủy ngay sau khi tạo, vì giá tính cả lưu trữ vượt 0,45 USD/giờ.
- Một máy tải image quá 35 phút, một máy tải gói cài đặt đứng ở 0 MB/s. Cả hai được thay bằng máy 0,422 USD/giờ.
- Kết nối SSH trực tiếp tới hai máy bị ngắt khi gửi file lớn, nên việc gửi chuyển sang proxy SSH của Vast.

**Lỗi thao tác:**
- Gõ sai tên notebook A08 một lần. Script dừng ngay sau preflight, không tạo run nào.
- Ghi đè `03_run_experiment.sh` trên GPU-3 trong lúc A07 đang chạy. Đã khôi phục ngay về đúng byte cũ (sha256
  khớp với bản trong bundle) trước khi bash đọc tiếp, nên A07 không bị ảnh hưởng.

## 7. Nhận xét và giới hạn

- **Rò rỉ Train/Dev:** đã kiểm tra.
  - Không có bài và không có nhóm trùng giữa hai tập.
  - Mức trùng 8-gram của bài Dev với Train có trung vị 0, cao nhất 0,099.
  - 65% cặp (text, nhãn) trong Dev đã xuất hiện trong Train. Theo nhãn: LOCATION 92%, COMPANY 55%, PERSON 43%,
    MONEY 33%. Điều này giải thích một phần F1 rất cao của mô hình fine-tune, nhất là ở LOCATION. Test sẽ là phép
    đo cuối.
- **Ít bài Dev:** Dev chỉ có 115 bài. Khoảng cách giữa A02, A03, A04 và A06 nhỏ hơn độ rộng CI, nên không nên
  chọn mô hình chỉ dựa vào một điểm F1.
- **COMPANY khó nhất:** đây là nhãn khó nhất với mọi mô hình (0,90–0,93 với nhóm tốt nhất). Đây là hướng phân tích
  lỗi nên làm tiếp.
- **A08 thiếu recall:**
  - Precision 0,919, nhưng 893 thực thể gold không khớp được với dự đoán nào.
  - Chọn theo Dev loss với patience 1 và chỉ 2 epoch có thể chưa tối ưu cho F1.
  - Muốn cải thiện cần một vòng tuning riêng. Vòng này nằm ngoài kế hoạch đã duyệt.
- **A06 có thể chưa hội tụ hẳn:** best ở epoch 9/10, chưa dừng sớm. Thêm epoch có thể tăng nhẹ, nhưng cần owner
  duyệt vì đây là thay đổi siêu tham số.
- **Một seed:** mỗi experiment chỉ chạy một seed. Độ biến thiên giữa các seed chưa được đo.

## 8. Việc tiếp theo đề xuất

1. Owner review báo cáo và gói review.
2. Commit code: script `vast/`, sửa notebook A08, `pack_gpu_bundle.py` và báo cáo này.
3. Nếu cần chọn một mô hình cho Test: chọn trước theo tiêu chí (chất lượng trên Dev, chi phí, độ đơn giản) rồi
   mới mở Test một lần. Việc mở Test cần owner quyết định riêng.
