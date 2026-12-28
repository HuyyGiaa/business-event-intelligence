# Experiment A Finalization: kế hoạch thực thi GPU

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

- **Ngày:** 2026-12-25.
- **Trạng thái:** chờ owner duyệt. Chưa thuê GPU.
- **Credit Vast lúc kiểm tra:** **7,231 USD**, 0 instance.
- **Trần chi của đợt này:** 5 USD.

## 1. Đã chuẩn bị (local, không tốn tiền)

| Việc | Kết quả |
|---|---|
| Xóa checkpoint CPU smoke A04/A06 | Đã xóa 4 file `best.pt`/`last.pt` của hai run `*-smoke`. Ổ trống từ 17 lên 25 GiB, giải phóng 8.643 MiB. `verify-run` của hai run vẫn OK. Metrics, predictions, log và manifest giữ nguyên. Adapter A08 không bị đụng tới. |
| `--seed N` | Thay đúng `training.seed`. Giá trị gốc và giá trị mới ghi vào `config._meta.seed_override`. Digest config và run id đổi theo (tag `s2`). Smoke A01–A04 và A06 xác nhận seed 2. |
| Xuất model (`export-artifact`) | Gồm safetensors của best checkpoint, config, label map, cấu hình inference, tokenizer và backbone config (A02–A04), vocabulary (A01), gliner_config và tokenizer (A06), adapter config, merge pins và generation config (A08), metrics, README, SHA256SUMS. Lưu vào `experiments/model_artifacts/` (đã gitignore). |
| `verify-artifact` | Kiểm SHA256SUMS, dựng lại model và nạp trọng số strict, dự đoán Dev từng bài một như Final Dev Evaluation, so với predictions của run. Smoke A01, A02, A03, A04, A06 (seed 2, CPU) đều khớp tuyệt đối. A08 được kiểm bằng cách merge lại adapter rồi so sha256 với `merge.json`. |
| Frozen manifest và đường Test | `freeze` → `segment-test` → `test-bundle` → `test-predict` → `test-score`. Không có frozen manifest thì không chạy được. Guard của baseline giữ nguyên. Cấu hình sinh A00/A07/A08 sau khi đổi đường dẫn cho **đúng fingerprint** mà lần sinh Dev đã ghi. |
| Script Vast | `03_run_experiment.sh --seed 2 --export` chạy: train → export → verify trên GPU → đóng gói tar. Có marker phase và marker done. `local_fetch_task.sh` tải về và kiểm sha. `scheduler.py` lo hàng đợi, theo dõi, giải phóng máy và chi phí. |
| Test | experiment_a 48 passed (thêm 8 test mới). Ruff sạch. |
| Artifact A08 local | Đã xuất adapter (132 MB). sha của checkpoint nguồn `bf395928…` khớp manifest. |

**Dung lượng local:**
- Còn 15 GiB trống.
- Các smoke chạy hôm nay để kiểm thử sinh ra 11 GB phụ phẩm: checkpoint và artifact smoke của A01–A04 và A06, trong đó A04 và A06 mỗi cái khoảng 5,3 GB. Đề xuất xóa trước khi chạy để còn khoảng 26 GiB, vì artifact thật cần khoảng 3,5 GB.

## 2. Thời gian lịch sử (đo được, 2026-12-24)

| Hạng mục | Đo được |
|---|---|
| Từ lúc thuê đến khi run đầu tiên bắt đầu | 12–20 phút (image, uv sync, bundle, gửi PhoBERT) |
| A01 full (gpu_smoke 0,2 + full) | 29,0 phút wall (train 27,1) |
| A02 | 2,4 phút (train 1,8) |
| A03 | 9,9 phút (train 9,1) |
| A04 | 4,4 phút (train 3,5) |
| A06 | 45,1 phút (train 41,9) |
| A07 sinh Dev | 2,6 phút wall |
| A08 sinh Dev và merge | khoảng 6,5 phút |
| Dự đoán Dev từng bài | 1–10 giây mỗi model |

**Ước tính (chưa đo):**
- Export: dưới 1 phút.
- Verify trên GPU: 1–2 phút.
- Tải về: 1,2 GB A06 và 1,1 GB A04 mất 3–20 phút tùy băng thông upload của host.
- Verify CPU ở local: 1–8 phút mỗi model.
- Merge A08 trên CPU: khoảng 5 phút.

## 3. Danh sách task, phụ thuộc và ưu tiên

| Task | Phụ thuộc | Ước tính | Ưu tiên |
|---|---|---|---|
| T1 A06 seed 2 | bundle và setup | 50 phút + tải | 1 (dài nhất, cache GLiNER) |
| T2 A01 seed 2 | setup | 32 phút | 2 |
| T3 A03 seed 2 | PhoBERT đã gửi | 12 phút | 3 (cache PhoBERT) |
| T4 A04 seed 2 | setup | 6 phút | 4 |
| T5 A02 seed 2 | PhoBERT | 4 phút | 5 (cache PhoBERT) |
| T6 A08 restore | Qwen 8 GB, môi trường vLLM, artifact A08 | 25 phút | ngay khi có GPU rảnh |
| T7 tải và verify từng model | T1–T5 | song song | ngay khi xong |
| T8 A09 Dev, so sánh seed, Model Selection Report | T1–T7 (local) | 15 phút | |
| T9 freeze | T8, T6 | 2 phút | |
| T10 chuyển bundle Test (chỉ văn bản) | T9 và owner đồng ý | 1 phút | |
| T11 Test A00/A07/A08 (vLLM) | T10 | 15–20 phút | |
| T12 Test A01–A06 (CPU local) | T9 | 25 phút, 0 USD | |
| T13 test-score, A09 cuối, báo cáo, ZIP, commit | T11, T12 | local | |

## 4. Bố trí GPU

**Khởi đầu với 3 RTX 4090**, không phải 4.
- **Lý do:** đường găng là A06 (setup và train khoảng 65 phút). Máy thứ 4 không làm xong sớm hơn mà chỉ thêm khoảng 15 phút setup bị tính tiền.
- **GPU-α:** A06.
- **GPU-β:** A01.
- **GPU-γ** (có gửi PhoBERT): A03 → A02 → A04, lấy dần từ hàng đợi chung.

**Chuyển việc động:** GPU nào rảnh thì nhận ngay task READY tiếp theo, ưu tiên cache phù hợp rồi tới độ dài.
- GPU-γ xong sớm nhất (khoảng phút 45) và **được chuyển sang vai máy Qwen**: setup vLLM, tải Qwen, upload artifact A08, merge lại và so sha. Nhờ vậy không phải thuê thêm máy và tốn thêm một lần setup.
- GPU-α và GPU-β bị hủy ngay khi artifact của chúng đã tải về và verify xong mà không còn task.

**Giữ GPU-γ chờ freeze:**
- **Ước tính chờ:** khoảng 20 phút × 0,42 USD/giờ ≈ 0,14 USD.
- **So với thuê lại:** khoảng 25 phút setup vLLM, Qwen và merge ≈ 0,18 USD, cộng rủi ro host lỗi như lần trước.
- **Giới hạn:** tối đa 30 phút (`scheduler.py hold`), kiểm tra lại khi hết hạn.
- **Nếu freeze chậm** (vd. đang chờ owner xác nhận chuyển Test), máy bị hủy. Sau đó chỉ thuê lại **1** máy cho T11.

**Test A01–A06 chạy trên CPU local:**
- Không phải gửi văn bản Test lên Vast cho các model này, và không tốn tiền.
- Tải 3,5 GB artifact ngược lên GPU còn tốn thời gian hơn.
- Dev được chạy trên GPU. Mức chênh CPU/GPU của từng model đã được đo khi verify Dev trên CPU, và sẽ được ghi rõ trong báo cáo.

## 5. Giám sát và trạng thái

`scheduler.py run` chạy nền trên laptop, mỗi 45 giây một vòng:
- **Mỗi vòng:** đọc `_queue/<NB>.phase` và `.done` qua ssh, theo dõi GPU util, epoch và log. Khi có marker done: tải ngay, verify ngay, giao task tiếp.
- **Mỗi 2 phút:** cập nhật chi phí.
- **Mỗi 5 phút:** cập nhật credit.
- **Trạng thái task:** READY, RUNNING, DOWNLOADING, DOWNLOADED, VERIFYING, COMPLETED, FAILED.

Một task chỉ được tính là hoàn thành khi có:
- `exit=0`;
- run `completed`;
- verify trên GPU khớp tuyệt đối;
- sha của gói tải về khớp;
- SHA256SUMS của artifact khớp;
- verify trên CPU qua (|ΔF1| ≤ 0,002, và mọi khác biệt đều được báo).

Không bao giờ dựa vào GPU util = 0 để kết luận task đã xong. Chạy quá 1,5 lần ước tính chỉ ghi cảnh báo, không tự động kill. Tôi đọc `status.txt` và log định kỳ để xử lý.

**Không giải phóng máy khi:**
- task đang chạy;
- gói chưa tải về hoặc chưa verify;
- có task FAILED (giữ máy để điều tra);
- đang trong thời gian hold.

**Hủy máy:** `vastai destroy instance -y`, rồi kiểm tra lại máy đã biến mất trên Vast, ghi thời điểm và chi phí.

## 6. Chi phí

| Máy | Thời gian thuê ước tính | Chi phí |
|---|---|---|
| GPU-α (A06) | khoảng 75 phút | 0,53 USD |
| GPU-β (A01) | khoảng 55 phút | 0,39 USD |
| GPU-γ (A03/A02/A04 → A08 → Test Qwen) | khoảng 115 phút | 0,81 USD |
| Storage và băng thông | | khoảng 0,10 USD |
| **Tổng dự kiến** | khoảng 4,1 GPU-giờ | **khoảng 1,8 USD** |
| Dự phòng: thay 1 máy hỏng, retry 1 task, thuê lại 1 máy cho Test | | +0,8 USD |
| **Kế hoạch kể cả dự phòng** | | **≤ 2,6 USD** |

- **Ngưỡng tự dừng:** scheduler không giao task mới khi chi phí dự kiến vượt **4,3 USD**, để còn chừa 0,7 USD cho việc tải artifact về và hủy máy.
- **Trần tuyệt đối:** 5 USD.
- **Tổng thời gian:** khoảng 2–2,5 giờ từ lúc thuê đến khi hủy máy cuối cùng. Sau đó khoảng 1–1,5 giờ làm local: Test CPU, A09, notebooks, báo cáo, ZIP, commit.

## 7. Bảo toàn model artifacts

1. Train → nạp best → Final Dev → export → verify trên GPU (khớp tuyệt đối) → tar và sha256.
2. Tải về local → kiểm sha của tar → giải nén (không ghi đè) → kiểm SHA256SUMS → verify trên CPU.
3. Chỉ khi cả hai bước verify đều qua thì instance mới được phép hủy.
4. Weights nằm ở `experiments/model_artifacts/` (gitignore). Không commit, không đưa lên GitHub. Gói review chỉ có inventory (đường dẫn, kích thước, sha256), không có weights.
5. Artifact A08 = adapter + pins. Merge lại phải khớp sha256 với `merge.json` từng byte. Bản merge 8 GB chỉ tồn tại tạm trên máy Qwen để chạy Test, không tải về.

## 8. Đánh giá Test

- **Thứ tự:** sau khi toàn bộ Dev xong → Model Selection Report trên Dev (`decided_on: dev`, `test_seen: false`) → `freeze`.
- **A01–A06:** `segment-test` (VnCoreNLP local) và `test-predict` trên CPU local. Chỉ dùng văn bản, không nạp nhãn.
- **A00/A07/A08:** `test-bundle` (115 bài, chỉ các trường `article_id`, `source`, `title`, `clean_content`, `published_at`; **không có annotations**) được gửi lên máy Qwen. `test-predict` chạy với generation config có fingerprint đã freeze. Predictions được tải về.
- **Chấm điểm:** `test-score` chạy ở local với eval-v3. Nhãn Test chỉ được nạp ở bước này.
- **Sau khi xong:** xóa bundle Test trên máy, rồi hủy máy.

## 9. Nếu laptop tắt hoặc mất mạng

- **Training trên Vast** chạy trong tmux trên instance nên **vẫn tiếp tục**.
- **Scheduler, tải về, verify và hủy máy đều chạy trên laptop**, nên **dừng hết** khi laptop tắt. Trong lúc đó các instance vẫn tính tiền, kể cả khi task đã xong (3 máy ≈ 1,26 USD/giờ).
- **Không đặt Vast API key lên instance** để instance tự hủy, vì như vậy làm lộ credential lên máy bên thứ ba.
- **Yêu cầu:** owner giữ laptop bật, không sleep và có mạng trong khoảng 2–2,5 giờ chạy GPU. Tôi sẽ bật chế độ giữ máy thức cho phiên này.
- **Khi laptop có lại:** scheduler đọc lại `state.json` và marker trên instance rồi tiếp tục. Không chạy trùng task, không mất checkpoint vì artifact vẫn nằm trên instance.

## 10. Phạm vi không làm

Không train lại A08, không chạy seed 3, không đổi hyperparameter hay evaluation, không làm Experiment B, không làm error analysis chuyên sâu.

Reference annotations phần lớn do LLM tạo và chưa được chuyên gia xác minh toàn bộ.
