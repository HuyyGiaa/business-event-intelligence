# Chạy baseline A0/B0 trên Vast.ai (vLLM, Qwen3-4B BF16)

> **Cổng phê duyệt.** Không thuê GPU và không tải dữ liệu lên trước khi owner xác nhận hai việc:
> (1) đồng ý chi phí, (2) đồng ý cho xử lý dữ liệu trên hạ tầng bên ngoài. Mọi bước dưới đây
> chỉ được thực hiện sau khi có xác nhận đó.

## 1. Thuê máy (owner tự thực hiện)

| Hạng mục | Yêu cầu |
|---|---|
| GPU | 1 × RTX 4090 24 GB (ưu tiên) hoặc RTX 3090 24 GB. Compute capability ≥ 8.0 để chạy BF16 |
| Driver | Phải hỗ trợ **CUDA ≥ 13.0** (driver ≥ 580). `uv.lock` khóa torch 2.14.0, bản wheel dùng CUDA runtime 13.0. Trên Vast, lọc theo cột *Max CUDA* ≥ 13.0 |
| Ổ đĩa | ≥ 60 GB (trọng số model ~8 GB, môi trường vLLM/torch/CUDA ~15–20 GB, phần còn lại để dự phòng) |
| RAM / CPU | ≥ 32 GB RAM, ≥ 8 vCPU |
| Image | `vastai/base-image:cuda-13.2-mini-py312-2026-12-18` (đã dùng) hoặc Ubuntu có `python3` + `pip`. `uv` tự tải Python 3.12 nếu thiếu |
| Loại thuê | On-demand, không chọn interruptible. Pipeline vẫn resume được, nhưng nên tránh bị ngắt giữa chừng |
| Mạng | Cần truy cập `huggingface.co` và `pypi.org` |

Giá thay đổi theo thời điểm, nên tài liệu này không ghi số cụ thể. Owner xem giá trên marketplace
và ghi lại đơn giá USD/giờ thực tế để tính `cost per 1,000 articles` (`--gpu-hourly-usd`).
Khối lượng Dev là 115 bài: 134 chunk A0 và 117 chunk B0, chạy theo batch tối đa 64 request/lần.
Thời gian dự kiến ở mức hàng chục phút cho cả hai task, chưa tính cài đặt và tải model.
Đây là ước lượng, chưa đo trên GPU.

## 2. Dữ liệu được chuyển lên máy GPU

Chỉ chuyển một file: `data/phase3/initial_baseline/gpu_inputs/inference_bundle.tar.gz`, do
`se363-baseline export-bundle` tạo ra. Nội dung:

- mã nguồn `experiments/nlp_core` và `experiments/initial_baseline` (gồm configs, prompts, tests, `uv.lock`);
- `articles_train5_dev115.jsonl`: **văn bản của 120 bài** (5 bài Train dùng cho smoke test và 115 bài Dev) kèm manifest SHA-256;
- `split_manifest.json`, `train/dev/test.jsonl`: chỉ có id, nguồn, ngày đăng và nhóm. **Không có văn bản Test.**
  Danh sách id Test cần có để guard từ chối mọi bài Test.

Bundle **không chứa** annotation/reference, toàn bộ Silver hay văn bản Test. Việc chấm điểm
chạy trên máy local sau khi tải kết quả về.

## 3. Các bước trên máy GPU

```bash
# trên máy local: tải bundle lên (thay HOST/PORT)
# image Vast không có sftp-server nên scp lỗi; dùng ssh + cat
ssh -p PORT root@HOST "mkdir -p /workspace && cat > /workspace/inference_bundle.tar.gz" < data/phase3/initial_baseline/gpu_inputs/inference_bundle.tar.gz
# trên máy GPU
mkdir -p /workspace/bei && tar -xzf /workspace/inference_bundle.tar.gz -C /workspace/bei
cd /workspace/bei/experiments/initial_baseline
```

| Script | Việc làm | Điều kiện để đi tiếp |
|---|---|---|
| `vast/00_check_gpu.sh` | GPU, VRAM, CUDA của driver, BF16, dung lượng đĩa | In ra `GPU CHECK OK` |
| `vast/01_setup_env.sh` | Cài `uv==0.13.13`, chạy `uv sync --locked --extra vllm`, kiểm tra CUDA từ torch, chạy unit tests | torch thấy CUDA, test pass |
| `vast/02_prepare_model.sh` | Tải Qwen/Qwen3-4B tại revision `1cfa9a72…`, xác minh 10 file theo hash đã khóa, kiểm tra SHA của tập bài | `model snapshot OK`, `article subset OK` |
| `vast/03_smoke.sh` | Preflight context, sau đó smoke test GPU trên 5 bài Train (A0 rồi B0) | Không lỗi |
| `vast/04_check_smoke.sh` | Kiểm tra JSON validity, schema, truncation, coverage, lỗi, OOM; chạy lại để xác nhận checkpoint được dùng lại (0 chunk mới) | `RESUME OK`. **Gửi `inspect_smoke.txt` cho owner và chờ duyệt** |
| `vast/05_run_a0_dev.sh` | Preflight Dev, rồi chạy A0 trên 115 bài Dev | Gián đoạn thì chạy lại đúng lệnh này để resume |
| `vast/06_run_b0_dev.sh` | Chạy B0 trên Dev, sau đó in tóm tắt cho cả hai task (không dùng annotation) | `articles = 115` cho cả A0 và B0 |
| `vast/07_pack_results.sh` | Đóng gói raw outputs, sessions, config, `uv.lock`, log kèm SHA256SUMS | Có file `.tar.gz` và `.sha256` |

Không có lệnh nào tự chuyển sang CPU hay llama.cpp. Nếu không có CUDA, backend vLLM dừng lại và báo lỗi.
Chunk lỗi (OOM, vượt context, lỗi engine) được ghi vào checkpoint và tính vào quality metrics,
không được tự sinh lại. Muốn chạy lại các chunk đó phải có quyết định của owner và dùng một
output directory mới.

## 4. Tải về, kiểm tra toàn vẹn và chấm điểm (máy local)

```bash
experiments/initial_baseline/vast/local_fetch_and_finalize.sh HOST PORT /workspace/bei/data/phase3/initial_baseline/vast_results_<stamp>.tar.gz <USD_per_hour>
```

Script này lần lượt:

1. kiểm tra SHA-256 của tarball và SHA256SUMS bên trong;
2. chép vào `data/phase3/initial_baseline/{smoke_train5_vllm_bf16,dev_vllm_bf16}/`, và từ chối ghi đè nếu file đã có với nội dung khác;
3. chạy `finalize` để dựng lại predictions từ raw outputs, rồi tính metrics, bootstrap CI, error records, runtime/cost và run manifest.

Sau đó tạo checksum cho thư mục kết quả:

```bash
cd experiments/initial_baseline && uv run --locked --extra tokenizer se363-baseline checksums --dir ../../data/phase3/initial_baseline/dev_vllm_bf16
```

Sau khi tải về và kiểm tra xong, **hủy (destroy) instance** để dừng tính phí và xóa dữ liệu trên máy thuê.
