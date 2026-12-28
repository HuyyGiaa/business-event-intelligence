# se363-initial-baseline (Phase 3.18)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

Baseline zero-shot cho A0 (NER 4 nhãn) và B0 (trích xuất sự kiện) với Qwen3-4B ở chế độ non-thinking. Có hai backend,
mỗi backend dùng môi trường uv riêng (hai extra xung đột nhau trong `uv.lock`):

| Backend | Config | Model | Dùng cho |
|---|---|---|---|
| **vLLM** (chính) | `configs/baseline_v1_vllm.toml` | `Qwen/Qwen3-4B@1cfa9a72…`, BF16, batch offline | Dev trên GPU 24 GB (Vast.ai), xem `vast/README_vi.md` |
| llama.cpp (local/dự phòng) | `configs/baseline_v1.toml`, `baseline_v1_rtx4060.toml` | `Qwen/Qwen3-4B-GGUF@bc640142…`, Q4_K_M | Smoke test CPU, máy local |

Không có fallback tự động giữa hai backend. Backend vLLM từ chối chạy nếu không có CUDA.

```bash
# môi trường local: llama.cpp + tokenizer HF (để preflight và test chat template)
uv sync --locked --extra llamacpp --extra tokenizer
uv run --locked --extra llamacpp --extra tokenizer pytest -q && uv run --locked ruff check .
uv run --locked --extra tokenizer se363-baseline preflight --config configs/baseline_v1_vllm.toml --split dev
uv run --locked --extra tokenizer se363-baseline export-bundle --config configs/baseline_v1_vllm.toml --out <file.tar.gz>
uv run --locked --extra tokenizer se363-baseline finalize --config configs/baseline_v1_vllm.toml --split dev  # chấm điểm, không cần model
# máy GPU: uv sync --locked --extra vllm, sau đó chạy vast/00…07 theo thứ tự
```

**Các lệnh CLI**

| Lệnh | Việc làm |
|---|---|
| `preflight` | Kiểm tra prompt ↔ chat template HF, context budget và độ phủ toàn văn |
| `smoke` | Chạy smoke test trên 5 bài Train |
| `run` | Chạy inference (`--task a0\|b0\|all`, `--inference-only`) |
| `finalize` | Dựng predictions, metrics, bootstrap, error records, runtime và manifest |
| `inspect` | Tóm tắt raw outputs, không dùng annotation |
| `verify-model` | Kiểm tra các file model theo hash đã khóa |
| `export-bundle` | Đóng gói tối thiểu để gửi lên máy GPU |
| `checksums` | Tạo hoặc kiểm tra SHA256SUMS |

**Tổ chức mã nguồn**

- `src/se363_baseline/`:
  - `config.py`: đọc TOML, có kiểm tra hợp lệ và inference fingerprint;
  - `guard.py`: khóa Test;
  - `prompting.py`: chat Qwen3 với khối `<think></think>` rỗng, JSON schema đầu ra;
  - `backend.py`: vLLM và llama.cpp;
  - `runner.py`: batching, checkpoint và resume;
  - `evaluation.py`: độc lập với phần inference, xem `EVALUATION_PROTOCOL_vi.md`;
  - `system_metrics.py`, `hardware.py`, `cli.py`.

**Bảo đảm**

- **Test bị khóa**: `--split test` và mọi id thuộc Test đều bị từ chối. Không có cờ nào để mở khóa.
- **Checkpoint**: `*_raw_outputs.jsonl` được ghi sau mỗi batch và gắn inference fingerprint.
  Config khác thì từ chối dùng tiếp. Chunk lỗi (OOM, vượt context, lỗi engine) được giữ lại và tính vào quality metrics.
- **Tái lập**: predictions được dựng lại một cách tất định từ raw outputs. File đầu ra không bao giờ bị ghi đè âm thầm.
- **Văn bản dài**: đếm token bằng tokenizer thật, chia chunk chồng lấn theo quy tắc cố định, kiểm tra độ phủ toàn văn.
  Không cắt cụt, không tóm tắt.
- Điểm số là **sơ bộ, so với reference do LLM sinh**, không phải gold do người kiểm định.
- Marker pytest: `gpu` cần model thật (mặc định bị loại); `tokenizer` cần các file tokenizer đã pin (tự skip nếu thiếu).
