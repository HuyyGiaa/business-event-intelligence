# Initial Baseline Report — Phase 3.18 (A0 Business NER, B0 Multi-event Extraction)

> **Bản công khai (2026-12-28).** Bản gốc nằm ở `data/phase3/initial_baseline/INITIAL_BASELINE_REPORT_vi.md` (thư mục `data/` chỉ có ở máy local, không đưa lên GitHub), sha256 `7b13fed8adebdcf89c9de265372f1ff4bce6526b591205ee409f23f6d3055d99`. Nội dung bên dưới giữ nguyên từng chữ so với bản gốc. Bản này chỉ thêm ghi chú và đính chính, và không chứa văn bản bài báo. Các đường dẫn `data/phase3/...` nhắc tới trong báo cáo trỏ tới artifact local (dataset, annotation, prediction); các artifact này không được công khai.
>
> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

**Trạng thái: A0 và B0 đã chạy xong trên đủ 115/115 bài Dev.** Test vẫn bị khóa và chưa chạy.

> **Reference do LLM sinh, không phải human gold.** Mọi điểm số dưới đây đo mức đồng thuận với reference LLM của Phase 3.15.
> Dev chỉ có 115 bài, nên khoảng tin cậy rộng. Đây là baseline zero-shot ban đầu, chưa tinh chỉnh gì.

## 1. Thiết lập

| Hạng mục | Giá trị |
|---|---|
| Dữ liệu | Split v1 (920/115/115). Đánh giá trên **Dev 115 bài**, gồm 103 leakage group. Đầu vào là title + toàn văn `clean_content`. Annotation, split và Silver không thay đổi |
| Model | `Qwen/Qwen3-4B@1cfa9a72…`, BF16, chế độ non-thinking, vLLM 0.35.0 offline batched (64 request/batch) |
| Prompt | `a0_ner_v1.md`, `b0_events_v1.md`: giữ nguyên nội dung so với bản CPU (SHA giống nhau). Không few-shot, không retrieval, B0 không nhận NER |
| Sampling | temperature 0,7; top-p 0,8; top-k 20; min-p 0; presence penalty 1,5; seed 318. max_tokens A0 3072 / B0 1536. Constrained JSON (xgrammar) |
| Ngữ cảnh | n_ctx 8192. Chunk chồng lấn tất định (3000/200/64 token). Độ phủ toàn văn được kiểm tra, prompt lớn nhất 5.062 token |
| Evaluator | `phase3.18-eval-v3`, tham số cố định trên Train. Xem `EVALUATION_PROTOCOL_vi.md` và `evaluation_calibration_train.json` |
| Hạ tầng | Vast.ai, 1 × RTX 4090 24 GB, $0,461/giờ. Xem `GPU_SMOKE_REPORT_vi.md` |
| Fingerprint | `0fcb2d17f831…`. Run id `phase3.18-initial-baseline-v1-vllm-bf16-dev-0fcb2d17f831` |

## 2. A0 — Business NER (Dev)

| Chỉ số | Giá trị |
|---|---|
| **Strict micro F1 (chính)** | **0,500**, 95% CI [0,437; 0,557] |
| Strict P / R | 0,645 / 0,409 (TP 1.355, FP 747, FN 1.959; reference có 3.314 mention) |
| Strict macro F1 | 0,416 |
| Overlap micro F1 | 0,547 (P 0,704 / R 0,447), CI [0,491; 0,598]. Overlap macro F1 0,468 |

| Nhãn | P | R | F1 | Support |
|---|---|---|---|---|
| COMPANY | 0,684 | 0,699 | 0,692 | 1.110 |
| LOCATION | 0,614 | 0,304 | 0,407 | 1.284 |
| MONEY | 0,619 | 0,296 | 0,400 | 494 |
| PERSON | 0,443 | 0,101 | 0,164 | 426 |

**Chẩn đoán**

- **Recall thấp là vấn đề chính.** 1.746/1.959 FN (89%) là mention bị bỏ sót hoàn toàn, không phải lỗi biên hay lỗi nhãn.
- **Lỗi biên:** 125 mention khớp overlap nhưng không khớp strict.
- **Nhầm nhãn trên cùng span:** chủ yếu LOCATION bị gán thành COMPANY (23 lần).
- **Grounding:** 144 entity không ground được trong văn bản.
- **Bài thất bại:** 1/115. Một chunk của bài này chạm `max_tokens` (model lặp liệt kê "Ấn Độ"/"Việt Nam"). Chunk bị tính là thất bại và giữ nguyên trong mẫu số.
- **Theo nguồn:** cafef 0,62, vnexpress 0,55, tuoitre 0,49, baodautu 0,48, thoibaonganhang 0,19.
- **Theo độ dài:** bài ≥ 4.736 ký tự đạt 0,42, các bin ngắn hơn khoảng 0,55.
- **Theo mật độ entity:** bin thấp (< 4,8 mention/1.000 ký tự) chỉ đạt 0,31.

## 3. B0 — Multi-event Extraction (Dev)

| Chỉ số | Giá trị |
|---|---|
| **Typed event micro F1 (chính)** | **0,250**, 95% CI [0,187; 0,316] |
| Typed P / R | 0,248 / 0,252 (TP 40, FP 121, FN 119; reference có 159 sự kiện) |
| Typed macro F1 | 0,287 |
| Detection micro F1 (không xét type) | 0,331 (P 0,329 / R 0,333), CI [0,270; 0,397] |
| Độ chính xác type trên các cặp khớp | 0,736 |
| Participant F1: trên cặp detection / end-to-end | 0,559 / 0,174 |
| Participant khớp đúng cả tập | 0,396 |
| Evidence token F1 (trên cặp detection) | 0,681 (P 0,705 / R 0,657) |
| Grounding evidence: nguyên văn / sau chuẩn hóa / không ground được | 0,854 / 0,070 / 0,075 |
| Event count MAE | 1,25 |
| Zero-event FP rate | 0,55 |

| Type | P | R | F1 | Support |
|---|---|---|---|---|
| business_deal | 0,533 | 0,286 | 0,372 | 28 |
| corporate_change | 0,167 | 0,250 | 0,200 | 8 |
| earnings | 0,833 | 0,313 | 0,455 | 16 |
| legal_regulatory | 0,355 | 0,367 | 0,361 | 30 |
| other | 0,087 | 0,083 | 0,085 | 48 |
| product_operations | 0,196 | 0,345 | 0,250 | 29 |

**Chẩn đoán**

- **Lỗi chủ yếu nằm ở khâu phát hiện, không ở phân loại type.** Có 106 sự kiện bị bỏ sót và 108 sự kiện thừa. Khi đã phát hiện đúng sự kiện, 74% có type đúng.
- **Sự kiện thừa** tập trung ở `product_operations` (37), `other` (38) và `legal_regulatory` (21).
- **Type `other`** gần như không khớp được (F1 0,085): 40/48 sự kiện reference bị bỏ sót.
- **Bài không có sự kiện trong reference:** model vẫn sinh ít nhất một sự kiện ở 55% số bài này.
- **Participant:** chất lượng khá trên các cặp đã khớp (F1 0,56). Điểm end-to-end thấp chủ yếu vì lỗi phát hiện sự kiện kéo theo.
- **Theo nguồn:** baodautu 0,34, cafef 0,29, tuoitre 0,21, vnexpress 0,21, thoibaonganhang 0,16.

## 4. Runtime và tài nguyên (Dev)

| | A0 | B0 |
|---|---|---|
| Chunk / bài được chia chunk | 134 / 18 | 117 / 2 |
| Success / JSON hợp lệ / đúng schema | 99,1% / 99,25% / 99,25% | 100% / 100% / 100% |
| Bị cắt cụt / độ phủ đầu vào | 0,75% (1 chunk) / 99,46% | 0% / 100% |
| Lỗi / OOM | 0 / 0 | 0 / 0 |
| Tổng thời gian sinh (tổng các batch) | 84,6 s (3 batch) | 30,3 s (2 batch) |
| Throughput | 1,36 bài/s; 392 token ra/s; 6.863 token vào/s | 3,80 bài/s; 467 token ra/s; 12.684 token vào/s |
| Token vào / ra | 580.655 / 33.155 | 383.755 / 14.125 |
| Latency mỗi request P50 / P95 / mean | 12,30 / 18,72 / 12,13 s | 7,65 / 12,13 / 7,53 s |
| TTFT P50 / P95 | 3,42 / 8,70 s | 3,14 / 6,40 s |
| Thời gian từng batch P50 / max | 26,4 / 51,8 s | 15,1 / 15,3 s |
| Chi phí trên 1.000 bài (chỉ tính thời gian sinh) | $0,094 | $0,034 |

- **Tài nguyên:** load model mất 18 s. Peak VRAM 20.754 MiB, chủ yếu do vLLM giữ trước 90% bộ nhớ. GPU utilization trung bình 62% (lấy mẫu toàn thiết bị, tính cả lúc load).
- **Cách đo latency:** latency mỗi request đo trong engine, từ lúc request vào hàng đợi đến token cuối. Request chạy song song nên latency này **không** cộng dồn thành thời gian tổng. P50/P95 không được suy ra từ thời gian của batch.
- **Peak RAM** (1,6 GB) chỉ tính tiến trình điều khiển, chưa tính tiến trình engine của vLLM, nên thấp hơn thực tế.
- **Toàn bộ phiên GPU**, gồm cài đặt, tải model, smoke, Dev và một lần khởi động lỗi: khoảng 28 phút, tốn khoảng **$0,25** credit Vast.ai. Instance đã bị destroy.

## 5. Tái lập và toàn vẹn

- Raw outputs (`*_raw_outputs.jsonl`) được tải về và kiểm tra SHA-256 hai lớp: tarball và `SHA256SUMS` bên trong.
  Gói gốc nằm ở `downloads/vast_results_20261223T180143/`, sha `a2a66681…`.
- Predictions, metrics và error records được dựng lại một cách tất định trên máy local từ raw outputs.
  Chạy `finalize` lần hai cho kết quả giống hệt (strict writer không báo khác biệt).
- `run_manifest.json` ghi SHA của mọi input: split, bài, annotation, group mapping, Silver `03963d46…`.
  Manifest cũng ghi fingerprint, phiên bản dependency của máy GPU và máy local, cùng chính sách khóa Test.
- **Sửa lỗi đo lường sau khi chạy Dev:**
  - `json_validity_rate` từng đếm cả chunk bị cắt cụt là hợp lệ, vì helper trả về object JSON lồng bên trong đầu tiên tìm thấy.
  - Đã sửa (`is_whole_json_object`) và thêm regression test. Các file derived được tạo lại từ raw outputs.
  - Predictions và điểm chất lượng không đổi, vì runner đã loại chunk cắt cụt từ trước.
- Không chạy lại inference, không tinh chỉnh evaluator trên Dev, không chạm vào Test.

## 6. File cho Advanced EDA / Error Analysis (không cần chạy lại inference)

`dev_vllm_bf16/` gồm:

- `a0/b0_raw_outputs.jsonl`: phản hồi thô, token, latency, timing và batch của từng chunk;
- `a0/b0_predictions.jsonl`: predictions đã parse và căn chỉnh offset;
- `a0/b0_metrics.json`: metrics tổng thể, theo nhãn/type, theo lát cắt, bootstrap;
- `a0/b0_article_metrics.jsonl`: metrics theo bài, kèm nguồn, độ dài, mật độ và leakage group;
- `a0_error_records.jsonl` (2.850 dòng), `b0_error_records.jsonl` (261 dòng): bản ghi lỗi;
- `inference_failures.jsonl`, `runtime_metrics.json`, `hardware_report.json`, `sessions.jsonl`;
- `model_config.json`, `context_preflight_dev.json`, `run_manifest.json`, `SHA256SUMS`.

## 7. Hạn chế và gợi ý cho bước tiếp theo

- Reference do LLM sinh. Dev chỉ có 115 bài, khoảng tin cậy rộng (A0 ±0,06, B0 ±0,065).
- Recall NER thấp ở LOCATION, MONEY và PERSON. B0 bỏ sót và sinh thừa nhiều sự kiện, đặc biệt type `other`.
  Đây là các mục nên ưu tiên khi làm Error Analysis.
- Ngưỡng ghép cặp B0 chưa được dữ liệu Train xác định rõ (mọi ngưỡng 0,3–0,8 cho kết quả gần như nhau), xem protocol.
- Dùng sampler PyTorch thay cho FlashInfer. Hai sampler tương đương về tham số nhưng có thể khác về luồng số ngẫu nhiên.
