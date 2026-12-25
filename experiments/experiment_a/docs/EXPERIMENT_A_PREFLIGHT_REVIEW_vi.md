# Experiment A: preflight review trước đợt hoàn thiện

- **Ngày:** 2026-12-25. Branch `research/experiment-a-business-ner` @ `1434c87`.
- **Phạm vi:** chỉ kiểm tra, không thuê GPU và không thay đổi code hay kết quả.
- **Test:** chỉ đọc danh sách id và nhóm của Test. Không mở văn bản hay nhãn Test.

## 1. Kết quả kiểm tra

| Hạng mục | Kết quả | Ghi chú |
|---|---|---|
| Working tree | PASS | Trùng `origin`. Chỉ có 2 file untracked: guideline v0.3 trùng byte, và lần chạy A09 cũ trên run smoke. |
| `uv lock --check` | PASS | nlp_core, initial_baseline, experiment_a. |
| pytest | PASS | experiment_a 40 passed và 1 slow passed (A00 tính lại khớp baseline). initial_baseline 51 passed. nlp_core 22 passed. |
| Hash dataset | PASS | articles `03963d46…`, annotations `d5000038…`, record manifest, owner review, leakage candidates và decisions đều khớp `split_manifest.json`. |
| Hash các file split | PASS | train, dev, test, mapping, leakage groups, statistics. |
| Split | PASS | 920/115/115, 0 id trùng giữa các cặp. 1.066 nhóm, 0 nhóm nằm ở nhiều tập. Mapping phủ đủ 1.150 bài. |
| Annotation | PASS | 1.150 bài, không trùng. Annotation trong bundle Train/Dev trùng hoàn toàn bản cumulative (0 khác biệt). |
| Tính lại metrics Dev A00–A08 | PASS | Tính bằng evaluator hiện tại từ predictions ở local. TP/FP/FN, P/R/F1, macro và overlap khớp `dev_metrics.json` và bảng A09. P = TP/(TP+FP) và R = TP/support. Support gold = 3.314 cho mọi model, 115 bài. Số dự đoán khớp số thực thể trong file predictions. |
| Lịch sử training so với Dev cuối | PASS, có ghi chú | Xem mục 1.1. |
| Chọn checkpoint | PASS | Trainer nạp lại `best.pt` trước khi đánh giá cuối (`training.py:312–314`). Best chọn theo Dev strict micro F1 (A08 theo Dev loss). Chỉ cập nhật trọng số trên Train. |
| Dev trong lúc dự đoán | PASS | Không model nào dùng đáp án Dev khi dự đoán. A05 hiệu chỉnh ngưỡng trên 200 bài Train và lấy ngưỡng mặc định 0,5 làm kết quả chính. A07 chọn ví dụ few-shot từ pool Train (`selection_seed` 319). |
| Tập tham chiếu | PASS | Mọi model dùng cùng 3.314 thực thể gold. Span không căn chỉnh được vẫn nằm trong reference và bị tính là FN (đã có test). |
| Seed lịch sử | Ghi nhận | A01–A04, A06, A08: seed **319**. A07: seed sinh 318, `selection_seed` 319. A00, A05: không có seed training. "Seed 2" = giá trị 2, chưa được run nào dùng. |
| Đường đánh giá Test | Chưa có, cần code | Guard của baseline từ chối Test vô điều kiện (`guard.py:19–23`). Bundle GPU có `test_articles: 0`. |
| Đổi seed khi chạy | Chưa có, cần code | Seed cố định là 319 trong config. |
| Xuất và nạp lại model | Chưa có, cần code | `best.pt` chỉ là state dict trong thư mục run, kèm trạng thái training. Chưa có gói tái sử dụng (config kiến trúc, vocab/label map, tokenizer, README) và chưa có lệnh nạp lại để kiểm chứng. |

### 1.1. Lệch nhỏ giữa lịch sử training và Dev cuối (không phải lỗi)

| Model | Best F1 trong lịch sử | F1 Dev cuối |
|---|---|---|
| A01 | 0,8739 | 0,8739 |
| A02 | 0,9558 | 0,9558 |
| A03 | 0,9607 | 0,9608 |
| A04 | 0,9498 | 0,9500 |
| A06 | 0,9603 | 0,9602 |

- **Nguyên nhân:** validation trong lúc training gom nhiều bài vào một batch, còn lần đánh giá cuối chạy từng bài một để đo latency. Cả hai đều dùng best checkpoint. Padding khác nhau làm vài token trên GPU đổi kết quả argmax, nên lệch khoảng ±1 thực thể.
- **Kết quả chính thức:** vẫn là lần đánh giá cuối (đúng như báo cáo).
- **Hệ quả cho đợt này:** bước kiểm chứng reload phải dự đoán theo đúng cách gom batch của lần đánh giá cuối thì mới so khớp chính xác được.

## 2. Model artifacts hiện có

| Model | Còn trên local | Ghi chú |
|---|---|---|
| A01–A04, A06 (seed 319) | Không | Checkpoint mất khi hủy instance. Kết quả, predictions và lịch sử vẫn đầy đủ. |
| A08 adapter | Có | `selected_adapter.pt`, 132.297.085 byte, sha256 `bf395928…2148`. 504 tensor, 33.030.144 tham số, 7 module đích, đúng cấu hình LoRA. |
| A00/A05/A07 | Không cần | Pretrained, khôi phục được từ revision đã ghim: Qwen3-4B `1cfa9a72`, GLiNER `443d26d6`. |

**Khả năng khôi phục A08: cao.**
- Manifest đã ghi sha256 của mọi file sau merge (`model.safetensors` = `74aee653…`), và bước merge chạy hoàn toàn trên CPU.
- Kế hoạch kiểm chứng: merge lại adapter với base Qwen3-4B đúng revision, so sha256. Nếu khớp từng byte, chạy lại Dev bằng vLLM và so predictions.
- Chưa làm được ở local: máy này không có trọng số Qwen (8 GB), và 18 GB đĩa trống không đủ cho cả trọng số lẫn bản merge. Bước này sẽ làm trên GPU instance.

**Dung lượng:**
- **Local:** còn 18 GB trống (ổ đang dùng 94%). Model artifacts dự kiến khoảng 3,5 GB: A01 khoảng 10 MB, A02 và A03 mỗi model khoảng 0,55 GB, A04 khoảng 1,1 GB, A06 khoảng 1,2 GB, A08 0,13 GB. Vẫn đủ chỗ.
- **Có thể giải phóng thêm 8,6 GB** bằng cách xóa checkpoint của hai run **smoke CPU** A04 và A06. Đây không phải kết quả, nhưng chỉ xóa khi owner đồng ý.

## 3. Thay đổi code cần thiết (không đổi phương pháp)

1. **`run-notebook --seed N`:** ghi đè `training.seed` và ghi seed vào manifest và run id. Hyperparameter khác giữ nguyên. A02 và A03 vẫn giống hệt nhau.
2. **Xuất model:** `experiments/model_artifacts/experiment_a/<ID>/<run_id>/`, đã gitignore. Gồm:
   - trọng số best (safetensors);
   - config kiến trúc, label map, vocab (BiLSTM), base model và revision;
   - cấu hình segmentation, window và decode;
   - config run, manifest, metrics Dev;
   - `SHA256SUMS` và README hướng dẫn nạp model.

   Thêm lệnh `verify-artifact`: dựng model mới từ gói đã xuất, dự đoán Dev theo đúng cách của lần đánh giá cuối, rồi so với predictions của run.
3. **Đường đánh giá Test riêng:**
   - Lệnh `freeze` ghi frozen evaluation manifest: model, checkpoint/adapter và sha256, seed, prompt, preprocessing, cấu hình suy luận, phiên bản evaluator.
   - Lệnh `test-eval` chỉ chạy khi có manifest đó và hash khớp. Kết quả ghi vào thư mục Test riêng, không chạm vào Dev.
   - Guard của baseline giữ nguyên. Đường mới có guard riêng, gắn với frozen manifest và Model Selection Report.
4. **Bundle Test:** cần cho A00, A07 và A08 vì phải sinh bằng vLLM trên GPU. Đây là lần đầu văn bản Test rời máy local, nên **owner phải xác nhận riêng**. Bundle chỉ tạo sau khi đã freeze.

Không có lỗi nào làm mất hiệu lực kết quả cũ.

## 4. Kế hoạch GPU

- **Máy:** một RTX 4090, chạy tuần tự. Hai máy song song giảm thời gian chờ nhưng nhân đôi phí setup và truyền file, mà credit thì sát.
- **Chọn offer:** offer có băng thông upload cao, vì phải tải khoảng 3,5 GB artifacts về local.
- **Truyền file:** chia file thành phần khoảng 500 MB, mỗi phần có checksum và có thể gửi lại riêng.

| Bước | Nội dung | Ước tính |
|---|---|---|
| 0 | Setup, bundle, PhoBERT offline, cache GLiNER và XLM-R | 20 phút |
| 1 | A01 → A04 → A02 → A03 seed 2: gpu_smoke → full → export → verify-artifact | 65 phút |
| 2 | A06 seed 2 (như trên) | 55 phút |
| 3 | A08: môi trường vLLM, Qwen 8 GB, merge lại, so sha, Dev qua vLLM, export adapter | 30 phút |
| 4 | Tải artifacts về, kiểm sha256, nạp lại bằng CPU ở local | 30–60 phút |
| 5 | Local (máy GPU ngừng nhận việc): tổng hợp seed 2, A09 Dev, Model Selection Report, freeze | 30 phút |
| 6 | Test A00–A08 trên cùng instance, có bundle Test (cần xác nhận) | 30 phút |
| 7 | Tải kết quả Test, kiểm tra, rồi mới hủy instance | 15 phút |

- **Tổng:** khoảng 4–4,5 giờ GPU × 0,40–0,43 USD/giờ, cộng phí lưu trữ và băng thông, tức **khoảng 1,8–2,1 USD**.
- **Credit hiện tại:** 2,231 USD. Biên dự phòng còn khoảng 0,1–0,4 USD, quá mỏng nếu phải thay máy như lần trước (tốn 0,34 USD).
- **Đề xuất:** owner nạp thêm credit, hoặc chấp nhận trần chi 2,0 USD. Khi chạm 1,7 USD, ưu tiên bảo toàn artifacts và dừng nhận việc mới.

## 5. Quy tắc bảo toàn artifacts (bắt buộc)

- **Thứ tự:** train → best checkpoint → Dev cuối → export → tải về → kiểm sha256 → kiểm chứng nạp lại → mới hủy máy.
- **Khi có trục trặc:** nếu tải về thất bại, sha256 không khớp hoặc model không nạp lại được, giữ nguyên instance.
- **Bảo mật:** model weights không lên GitHub. `experiments/model_artifacts/` được gitignore trước khi tạo.
