# Evaluation protocol — Phase 3.18 Initial Baseline (eval v3)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

Phiên bản: `phase3.18-eval-v3`. Mã nguồn: `src/se363_baseline/evaluation.py`, `src/se363_baseline/system_metrics.py`.
Tham số nằm trong bảng `[evaluation]` của cả ba config, giá trị giống hệt nhau. Bảng này **không** thuộc inference
fingerprint, nên sửa evaluator không làm mất hiệu lực các raw output đã sinh.

> **Reference không phải human gold.** Reference của 1.150 bài do LLM sinh ra ở Phase 3.15, chỉ một phần nhỏ được owner
> rà soát. Mọi con số ở đây đo **mức đồng thuận với reference LLM**, không đo độ chính xác tuyệt đối.
> Grounding (trích dẫn có trong văn bản) cũng không đồng nghĩa với đúng.

## 1. Phạm vi dữ liệu

- Smoke test chỉ dùng 5 bài Train. Báo cáo kết quả trên 115 bài Dev. **Test bị khóa**: guard từ chối split `test`
  và từ chối mọi bài có id thuộc Test, kiểm tra cả trước khi load bất cứ thứ gì.
- Toàn bộ tham số evaluator được cố định trên **Train** (`scripts/calibrate_matching.py`) trước bất kỳ lần chạy Dev nào.
  Dev và Test không được dùng để tinh chỉnh evaluator.
- Một bài thất bại (lỗi inference, JSON hỏng, bị cắt) hoặc thiếu prediction vẫn giữ toàn bộ reference trong mẫu số,
  tức là tính hết thành FN. Không có bài nào bị loại khỏi phép tính.

## 2. Audit evaluator v2: các vấn đề có bằng chứng

Bản v2 cũ được lưu lại để đối chiếu. Mỗi mục đều có unit test tương ứng trong `tests/test_evaluation.py`.

| # | Vấn đề ở v2 | Bằng chứng | Sửa ở v3 |
|---|---|---|---|
| 1 | Ghép cặp B0 và A0-overlap dùng **greedy** theo điểm, không tối ưu | Ma trận `[[1.0, 0.9], [0.6, –]]`: greedy chỉ ghép 1 cặp, phép gán tối ưu ghép 2 (`test_optimal_assignment_finds_more_pairs_than_greedy`) | Gán một-một tối ưu (`scipy.optimize.linear_sum_assignment`). Ưu tiên số cặp nhiều nhất trước, rồi đến tổng điểm cao nhất |
| 2 | Evidence chỉ được định vị ở **lần xuất hiện đầu tiên** | Một excerpt ngắn lặp lại trong bài có thể bị đặt sai câu (`test_b0_repeated_excerpt_matches_at_any_occurrence`). Trên Train, 0/1.753 excerpt reference xuất hiện nhiều lần, nên rủi ro chủ yếu nằm ở phía prediction | Ground mọi lần xuất hiện (`ground_excerpt_all` trong nlp_core) |
| 3 | "Detection" của v2 thực ra đòi hỏi cùng type, nên không có detection độc lập với type | Một sự kiện đúng evidence nhưng sai type bị tính 0 ở mọi chỉ số | Tách `event_detection_micro` (bỏ qua type) khỏi `typed_event_micro`, thêm `matched_event_type_accuracy` |
| 4 | Grounding rate gộp exact với normalized | Không biết bao nhiêu trích dẫn là nguyên văn | Tách `exact_verbatim_grounding_rate` và `normalized_grounding_rate` (kèm breakdown). Normalized **không** được tính là exact |
| 5 | Macro F1 của A0 tính cả nhãn có support = 0 và không có prediction | Macro bị kéo xuống bởi lớp rỗng | Macro chỉ lấy trung bình trên các lớp có support hoặc có prediction. Danh sách lớp được ghi lại |
| 6 | Định nghĩa "duplicate prediction" phụ thuộc vào thứ tự greedy | Kết quả thay đổi theo thứ tự prediction | `redundant_predictions` = spurious có evidence ≥ ngưỡng với một reference đã được ghép. Kết quả không phụ thuộc thứ tự |
| 7 | A0 relaxed matching dùng greedy | Giống mục 1 | Overlap matching tối ưu, điểm cặp là IoU ký tự |
| 8 | Runtime chỉ có latency theo bài | P50/P95 dễ bị suy ra từ batch wall time | Latency theo request (đo trong engine) tách khỏi latency theo batch. Không có số đo thì ghi N/A |

Chạy lại CPU smoke (5 bài Train) với v3: A0 strict micro F1 vẫn là 0,332 (TP 41, FP 65, FN 100), giống v2.
B0 typed F1 vẫn là 0. Chỉ số detection mới cho thấy 1/4 sự kiện được phát hiện nhưng bị gán sai type.
Kết quả v2 được giữ trong `smoke_train5/eval_v2_superseded/`.

## 3. A0 — Business NER

- **Chính: Strict Micro F1.** Khóa so khớp là (article, field, start, end, label), với field ∈ {title, clean_content}.
- Strict P/R/F1 micro, macro F1, per-label (kèm support). TP/FP/FN.
- **Overlap**: cùng field và cùng label, giao nhau ít nhất một ký tự, ghép một-một tối ưu theo IoU. Báo cáo micro, macro và per-label.
- Chẩn đoán:
  - `boundary_errors`: mention lệch biên (khớp overlap nhưng không khớp strict), phân loại label / boundary / label_and_boundary / no_overlap;
  - `label_confusion_exact_span`: cùng span nhưng khác nhãn;
  - số mention không ground được (`ungrounded_entities`), trùng lặp đã loại, item không hợp lệ, xung đột;
  - tỷ lệ bài và chunk thất bại;
  - lát cắt theo nguồn, độ dài và mật độ thực thể.
- Bootstrap 95% CI cho strict micro F1 và overlap micro F1.

## 4. B0 — Multi-event Extraction

**Biểu diễn.** Mỗi sự kiện gồm `event_type`, tập participant đã chuẩn hóa (NFC, casefold, gộp khoảng trắng,
bỏ dấu câu ở đầu và cuối) và các evidence excerpt được ground ở mọi lần xuất hiện. Thứ tự ground: exact,
rồi NFC/khoảng trắng, rồi lowercase.

**Ghép cặp.**

- `evidence_score` = overlap coefficient lớn nhất (phần giao chia cho span ngắn hơn) giữa các span cùng field.
- `participant_similarity` = Jaccard của hai tập tên. Hai tập rỗng cho giá trị 1.
- `pair_score = (1 − w)·evidence + w·participant`, với **w = 0,1**.
- Một cặp hợp lệ khi `evidence_score ≥ 0,5`. Typed matching đòi thêm cùng type, detection matching thì không.
- Phép gán một-một tối ưu được thực hiện riêng cho từng loại matching.
- Evidence không ground được thì không thể khớp. Evidence diễn giải lại không được coi là bằng chứng.

**Chỉ số.**

- **Chính: Typed Event Micro F1.** Kèm typed macro F1 và per-type P/R/F1.
- Detection P/R/F1 (không xét type). `matched_event_type_accuracy` tính trên các cặp detection.
- Participant P/R/F1 theo hai cách:
  - *trên các cặp detection*, để tách lỗi participant khỏi lỗi phát hiện;
  - *end-to-end*, theo typed matching; participant của sự kiện bị bỏ sót hoặc thừa tính thành FN/FP.
- `participant_exact_set_match` trên các cặp detection.
- Evidence token P/R/F1 trên các cặp detection, đếm theo token từ. Excerpt không ground được thì toàn bộ token của nó là FP.
- Grounding:
  - `exact_verbatim_grounding_rate`;
  - `normalized_grounding_rate` (kèm breakdown, tính riêng, không gộp vào exact);
  - `ungrounded_evidence_rate`;
  - grounding của chính reference.
- `event_count_mae` theo bài. `zero_event_false_positive_rate`: tỷ lệ bài không có sự kiện reference nhưng có ít nhất một prediction.
- Chẩn đoán:
  - type confusion (có thêm hàng/cột MISSING và SPURIOUS);
  - sự kiện thiếu, thừa và redundant;
  - participant thiếu hoặc thừa trên các cặp khớp;
  - participant không xuất hiện trong văn bản;
  - lát cắt theo nguồn, độ dài và số sự kiện.
- Bootstrap 95% CI cho typed micro F1 và detection micro F1.

## 5. Hiệu chỉnh trên Train (`evaluation_calibration_train.json`)

- **Bins.** Tam phân vị Train của độ dài `clean_content` là [3.021, 4.736] ký tự. Tam phân vị mật độ thực thể reference là
  [4,803; 9,605] trên 1.000 ký tự. Số sự kiện chia thành 0 / 1 / 2 / ≥3. Phân phối trên Train: 0 sự kiện có 158 bài,
  1 sự kiện có 512 bài, 2 sự kiện có 137 bài, ≥3 sự kiện có 113 bài.
- **Độ nhập nhằng.** 0,23% số cặp sự kiện reference *khác nhau* trong cùng một bài có evidence overlap ≥ 0,3.
  Tỷ lệ này giữ nguyên trên toàn dải 0,3–0,8.
- **Lưới nhiễu.** Ngưỡng {0,3; 0,4; 0,5; 0,6; 0,7; 0,8} × w {0; 0,1; 0,2; 0,3; 0,5}.
  Positive là sự kiện reference có evidence bị cắt ngắn hoặc mở rộng (1.271 trường hợp).
  Negative là sự kiện khác trong cùng bài (762 trường hợp).
- **Quy tắc chọn, cố định trước khi chạy:** tối đa hóa `identity_accuracy − false_match_rate`. Khi hòa, chọn ngưỡng gần 0,5 nhất,
  rồi chọn w nhỏ hơn.
- **Kết quả:** ngưỡng 0,5 và w 0,1 (accuracy 0,9992, false match 0,0026).
  **Lưu ý trung thực:** mọi ngưỡng trong 0,3–0,8 cho kết quả như nhau, và mọi w > 0 cũng vậy (w = 0 kém hơn một chút).
  Nghĩa là trên reference Train, ngưỡng **không được dữ liệu xác định rõ**. Giá trị 0,5 đến từ quy tắc hòa đã định trước.
  Kết luận là kết quả ít nhạy với tham số này. Sai khác của prediction thật có thể lớn hơn mức nhiễu mô phỏng.

## 6. System metrics (`runtime_metrics.json`)

- **Chất lượng đầu ra:** success rate, JSON validity, schema compliance, truncation (`finish_reason = length`),
  input coverage (tỷ lệ ký tự nằm trong các chunk dùng được), số lỗi, số OOM.
- **Latency:**
  - `request_latency_s` đo trong vLLM, từ lúc request vào hàng đợi đến token cuối, cùng TTFT;
  - `batch_latency_s` là wall time của từng lần gọi `generate`;
  - hai loại không bao giờ được suy ra lẫn nhau.
  - Với llama.cpp chạy tuần tự, request latency là thời gian của từng lời gọi.
- **Throughput:** articles/s và token/s, tính trên tổng batch wall time. Ghi kèm token vào và ra.
- **Tài nguyên:** thời gian load model, peak RSS, peak VRAM (nvidia-smi toàn thiết bị; vLLM cấp phát trước
  `gpu_memory_utilization`), GPU utilization trung bình.
- **Chi phí trên 1.000 bài:** chỉ tính khi owner cung cấp đơn giá thực tế (`--gpu-hourly-usd`), nếu không thì N/A.
- Không đo được thì ghi `null`/N/A, không ước lượng.

## 7. Thống kê

- Một seed cố định (318) cho cả sinh và bootstrap.
- Bootstrap percentile 95% CI với 2.000 lần lấy mẫu lại theo **leakage group** (`article_group_mapping.jsonl`),
  để các bài gần trùng không làm hẹp CI một cách giả tạo.
- Dev chỉ có 115 bài, nên CI sẽ rộng. Chênh lệch nhỏ giữa các cấu hình không có ý nghĩa thống kê.

## 8. Tái lập

- Predictions được dựng lại một cách tất định từ `*_raw_outputs.jsonl` bằng `finalize --rebuild-predictions`,
  không cần chạy lại inference.
- Mỗi raw record gắn inference fingerprint (model, revision và hash file, runtime, sampling, prompt SHA, chunking).
- Checkpoint có fingerprint khác sẽ bị từ chối.
- Lần chạy sau dùng lại các chunk đã có. Chunk lỗi được giữ lại, không tự sinh lại.
- Mọi file đầu ra được ghi ở chế độ strict: không ghi đè nội dung khác.
- `run_manifest.json` ghi SHA của mọi input: split, bài, reference, group mapping, Silver.
