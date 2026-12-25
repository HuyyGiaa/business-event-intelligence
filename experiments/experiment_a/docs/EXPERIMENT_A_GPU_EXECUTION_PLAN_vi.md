# Experiment A: Kế hoạch chạy GPU (bản cuối, chờ owner duyệt)

Phạm vi owner đã đồng ý:
- 4× RTX 4090 chạy song song;
- chạy đầy đủ A01–A08, kể cả A08 QLoRA;
- ngân sách GPU tối đa **6 USD**.

Hyperparameter chi tiết nằm trong `EXPERIMENT_A_HYPERPARAMETERS_vi.md`.

> **Chưa thuê GPU, chưa phát sinh chi phí.** Mọi thời gian, VRAM và chi phí dưới đây đều là **ƯỚC TÍNH**. Số đo thật
> chỉ có sau khi chạy, trong các file `metrics/gpu_preflight.json`, `metrics/training_summary.json` và
> `metrics/summary.json` của từng run.

## 0. Điều kiện trước khi thuê GPU

| # | Điều kiện | Trạng thái |
|---|---|---|
| 1 | Owner duyệt bảng hyperparameter và kế hoạch này | **chờ** |
| 2 | Owner xác nhận **riêng** việc chuyển bundle Train/Dev lên Vast.ai | **chờ** |
| 3 | Quyền truy cập PhoBERT-base (gated) với token sẽ dùng trên instance | **chưa đạt**: tài khoản trong login cache local hiện vẫn bị chặn (gated) ở cả 4 file |
| 4 | Token cũ đã được gửi qua chat bị thu hồi, và một token read-only mới được tạo | **chờ owner** |

Cách kiểm tra điều kiện 3. Token chỉ nằm trong biến môi trường của terminal, không bao giờ nằm trong file:

```bash
cd experiments/experiment_a && read -rs HF_TOKEN && export HF_TOKEN && uv run --extra cpu python -m se363_experiment_a.hf_access
```

Script in `"passed": true` khi tài khoản đã được chấp nhận điều khoản trên trang `vinai/phobert-base` và đọc được
`config.json`, `pytorch_model.bin`, `vocab.txt`, `bpe.codes` ở revision `ce23bbd9…`.

## 1. Quy tắc chung

- **Dữ liệu và bí mật:**
  - Chỉ chuyển lên instance bundle Train/Dev do `se363-exp-a bundle` tạo (`test_articles: 0`, kèm hash từng file).
    Không chuyển Test, toàn bộ Silver hay toàn bộ file annotation.
  - `HF_TOKEN` chỉ được nhập trên instance qua biến môi trường của shell (`read -rs`). Không ghi vào code, config,
    notebook hay log.
  - Run manifest chỉ ghi các biến môi trường nằm trong whitelist.
  - Bước đóng gói từ chối mọi file chứa chuỗi giống HF token.
- **Phương pháp đánh giá giữ nguyên:** không đổi Evaluation Protocol v3, split v1 hay annotation gốc. Test vẫn bị
  khóa (guard trong code; config có `eval_split = "test"` sẽ bị từ chối).
- **Cấu trúc giữ nguyên:** notebook ở `experiments/notebooks/experiment_a/`, output ở
  `experiments/outputs/experiment_a/<ID>_<name>/run_<id>/`.
- **Không chồng chéo:** mỗi run là một thư mục mới, không bao giờ ghi đè. Run lỗi giữ trạng thái `failed`.
- **Tài nguyên:** mỗi instance là 1× RTX 4090 24 GB. Không DDP/FSDP/DeepSpeed.

## 2. Quy trình bắt buộc cho mỗi experiment trên mỗi instance

1. **Khởi tạo:**
   - clone repo đúng commit/working tree đã review;
   - `uv sync --locked --extra cu126`; thêm `UV_PROJECT_ENVIRONMENT=.venv-vllm uv sync --locked --extra vllm` cho
     A07 và A08;
   - `HF_HOME` trỏ tới một thư mục bền vững trên instance;
   - `SE363_DATA_BUNDLE` trỏ tới bundle đã giải nén;
   - cập nhật `gpu_hourly_usd` theo giá thuê thực tế.
2. **Preflight:** `se363-exp-a preflight`, thêm `--require-phobert` cho A02 và A03. Lệnh kiểm tra CUDA, BF16, VRAM,
   đĩa, bundle và quyền PhoBERT. Nếu lỗi thì dừng lại và báo cáo.
3. **GPU smoke test với checkpoint thật** (`--profile gpu_smoke`):
   - dùng trọng số thật trên CUDA, 8–32 bài Train, 4–8 bài Dev, 4–10 bước;
   - đo bộ nhớ trên batch dài nhất;
   - A07 và A08 gọi vLLM thật trên 4 bài Dev;
   - A08 chạy thêm bước merge adapter.

   Run này là `kind=smoke`, không bao giờ vào bảng so sánh. Chỉ chạy tiếp khi status là `smoke_completed` và
   `gpu_preflight.json` cho thấy bộ nhớ nằm dưới 22 GiB.
4. **Full run** (`--profile full`): run tự đo bộ nhớ lần nữa trên batch dài nhất của toàn bộ Train. Nếu bị ngắt,
   chạy lại với `--resume <run_id>` để tiếp tục từ `last.pt`; resume bị từ chối nếu config đã đổi.
5. **Đóng gói:** tự động thành `_packages/<run>.tar.gz` kèm `.sha256`, cho cả run gpu_smoke lẫn run full.
6. **Tải về máy local và kiểm tra trước khi destroy instance:**
   1. `sha256sum -c <run>.tar.gz.sha256`, rồi giải nén vào `experiments/outputs/experiment_a/<ID>_<name>/`.
   2. `se363-exp-a verify-run <run_dir>`: mọi file trong `SHA256SUMS` đều phải khớp.
   3. Kiểm tra đủ artifact:
      - `config.json`, `run_manifest.json` có status `completed`;
      - `metrics/dev_metrics.json`, `summary.json`, `training_history.jsonl`, `training_summary.json`,
        `gpu_preflight.json`;
      - `figures/*.png|svg|csv`, `executed_notebook.ipynb`;
      - `predictions/dev_predictions.jsonl` và `dev_error_records.jsonl` (gitignored).

      Không có artifact huấn luyện cho A05 và A07; manifest ghi N/A.
   4. Chỉ destroy instance, hoặc giao experiment kế tiếp, sau khi bước 1–3 đạt.
   5. Checkpoint chỉ tải về khi cần (`--with-checkpoints`); merged weights của A08 khoảng 8 GB nên mặc định
      không tải.

## 3. Bảng experiment (ƯỚC TÍNH)

| Exp | Checkpoint | Batch × accum | Max seq | VRAM | Thời gian gpu_smoke + full | Chi phí* |
|---|---|---|---|---|---|---|
| A01 | — | 16 × 1 | cả trường | < 2 GB | 2 + 10–20 phút | 0,10–0,20 USD |
| A02 | PhoBERT-base `ce23bbd9` | 16 × 1 | 256 | 6–9 GB | 3 + 15–25 phút | 0,15–0,25 USD |
| A03 | như A02 | 16 × 1 | 256 | 6–9 GB | 3 + 20–35 phút | 0,20–0,30 USD |
| A04 | XLM-R base `e73636d4` | 8 × 2 | 512 | 10–14 GB | 3 + 25–45 phút | 0,25–0,40 USD |
| A05 | GLiNER multi v2.1 `443d26d6` (checkpoint gốc, kiểm sha256) | eval 8 | 384 từ | 3–5 GB | 2 + 5–10 phút | 0,05–0,10 USD |
| A06 | như A05 | 8 × 1 | 384 từ | 10–16 GB | 3 + 35–60 phút | 0,30–0,50 USD |
| A07 | Qwen3-4B `1cfa9a72` (vLLM BF16) | vLLM 64 | 10403 | ~21 GB (vLLM giữ trước 90%) | 5 + 5–10 phút (cộng tải 8 GB) | 0,10–0,20 USD |
| A08 | Qwen3-4B NF4 + LoRA | 1 × 16 | 8192 | 9–14 GB khi train | 10 + 90–180 phút + 15 phút merge/sinh | 0,90–1,60 USD |

\* Thời gian × 0,461 USD/giờ, cộng khoảng 15 phút mỗi instance cho khởi tạo, uv sync, tải mô hình và tải output về.

**Tổng ước tính:** khoảng 3–4 USD cho A01–A08. Sai số có thể tới ±50%, chủ yếu do A08.

## 4. Lịch 4 instance với hàng đợi linh hoạt

| Instance | Thứ tự | Lý do |
|---|---|---|
| GPU-1 | **A08** | Dài nhất nên khởi động đầu tiên. Cần cả hai môi trường (cu126 và vllm) và Qwen3-4B. |
| GPU-2 | **A05 → A06** | Dùng chung cache GLiNER. A05 (checkpoint gốc) chạy **trước** A06. |
| GPU-3 | **A04 → A01** | A01 nhẹ, chạy sau. |
| GPU-4 | **A02 → A03** | Dùng chung cache PhoBERT và `HF_TOKEN`. A03 chạy ngay sau A02 với cùng môi trường để ablation công bằng. |
| Hàng đợi | **A07** | Instance nào xong trước thì nhận (dự kiến GPU-2 hoặc GPU-3). Cần dựng `.venv-vllm` và tải Qwen3-4B. |

- **Thời gian thực tế ước tính:** khoảng 3 giờ, do A08 quyết định. Các instance khác dự kiến xong trong khoảng
  1–1,5 giờ.
- **Một instance chỉ nhận experiment kế tiếp khi** experiment trước đã qua bước 6 (tải về, khớp checksum, đủ
  artifact) và môi trường phù hợp: A07 cần vLLM; A02/A03 cần token.
- **Sau khi đủ 8 experiment:** chạy A09 trên máy local (CPU).

## 5. Kiểm soát ngân sách (trần 6 USD)

- Ghi giờ bắt đầu và kết thúc của mỗi instance; theo dõi số dư trên Vast.ai sau mỗi experiment.
- **Khi chạm 4,8 USD (80%):** dừng nhận experiment mới, hoàn tất và tải về các run đang chạy, rồi báo cáo owner.
- **Trước khi chạm 6 USD:** destroy mọi instance, kể cả khi còn experiment chưa chạy. Experiment dở dang được báo cáo
  là "incomplete", không có số liệu.
- Nếu một experiment vượt gấp 2 thời gian ước tính, dừng lại để chẩn đoán thay vì để chạy tiếp.

## 6. Owner cần quyết định

1. Duyệt bảng hyperparameter và kế hoạch này.
2. Xác nhận riêng việc chuyển bundle Train/Dev lên Vast.ai.
3. Cấp quyền PhoBERT:
   - chấp nhận điều khoản trên trang model bằng tài khoản sẽ dùng;
   - thu hồi token đã gửi qua chat và tạo token read-only mới;
   - chạy script kiểm tra ở mục 0.
