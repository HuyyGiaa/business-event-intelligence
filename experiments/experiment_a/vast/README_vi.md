# Experiment A trên Vast.ai: mỗi instance 1× RTX 4090

Đây là các script chạy theo kế hoạch đã duyệt trong `docs/EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md`.

| Bước | Nơi chạy | Lệnh |
|---|---|---|
| Đóng gói | local | `uv run --extra cpu python scripts/pack_gpu_bundle.py --out <bundle.tar.gz>` (code + split id + bundle Train/Dev, `test_articles: 0`) |
| Gửi lên | local | `vast/local_upload.sh HOST PORT <bundle.tar.gz>` (dùng `ssh cat` và kiểm tra lại sha256 ở đầu nhận) |
| 0 | instance | `cd /workspace/bei/experiments/experiment_a && vast/00_check_gpu.sh` (1 GPU, CUDA ≥ 13.0, BF16, ≥ 24 GB, đủ đĩa) |
| 1 | instance | `vast/01_setup_env.sh` (thêm `--vllm` cho A07/A08): môi trường cu126, unit test, đối chiếu hash từng file của bundle |
| 2 | instance | `vast/02_prepare_qwen.sh` (chỉ A07/A08): tải Qwen3-4B đúng revision và kiểm tra hash của 10 file |
| 3 | instance | `tmux new -s expa` rồi `vast/03_run_experiment.sh <NB>`: preflight → `gpu_smoke` (checkpoint thật) → `full`; mỗi bước tự đóng gói |
| 4 | local | `vast/local_fetch_verify.sh HOST PORT`: tải gói về, kiểm tra sha256 của gói và `SHA256SUMS` của từng run, kiểm tra đủ artifact. **Chỉ destroy instance khi lệnh này in ra `ALL RUNS VERIFIED`** |

Ghi chú:
- **A02/A03:** trước bước 3, owner tự nhập token trong shell của instance bằng `read -rs HF_TOKEN && export HF_TOKEN`.
  Token không được ghi vào file, lệnh hay log.
- **Resume:** nếu bị ngắt, chạy `vast/03_run_experiment.sh <NB> --resume <run_id>`.
- **Cache dùng chung:** `HF_HOME=/workspace/hf_home`, nên các experiment liên tiếp trên cùng instance dùng lại mô hình
  đã tải.
