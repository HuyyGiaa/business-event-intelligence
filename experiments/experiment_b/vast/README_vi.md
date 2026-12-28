# Experiment B trên Vast.ai: tối đa 4× RTX 4090, mặc định 3

**Chỉ chạy sau khi owner duyệt CPU preflight và dự toán.** Ngân sách là toàn bộ credit ngày 2026-12-27 (5,4324 USD),
không nạp thêm. Giới hạn giờ của từng máy và các khoản dự phòng nằm trong `configs/campaign.toml`. Lệnh
`se363-exp-b budget` kiểm tra kịch bản xấu nhất ≤ credit.

| Bước | Nơi chạy | Lệnh |
|---|---|---|
| Asset | local | `uv run --locked --extra cpu se363-exp-b build-assets` rồi `se363-exp-b bundle --out data/phase3/experiment_b/gpu_bundle/train_dev_v1` |
| Đóng gói | local | `uv run --locked --extra cpu python scripts/pack_gpu_bundle.py --out <bundle.tar.gz>` (kiểm tra không có Test id, không có token) |
| Thuê máy | owner | RTX 4090, `dph_total` ≤ 0,461 USD/giờ, image `vastai/base-image:cuda-13.2-mini-py312-2026-12-18`, ≥ 60 GB đĩa |
| Gửi lên | local | `vast/local_upload.sh HOST PORT <bundle.tar.gz>` |
| 0 | instance | `vast/00_check_gpu.sh` |
| 1 | instance | `vast/01_setup_env.sh --train --vllm` (GPU-1); `--train` (GPU-2); `--vllm` (GPU-3) |
| 2 | instance | `vast/02_prepare_models.sh qwen` (GPU-1, GPU-3); `vast/02_prepare_models.sh vit5` (GPU-2) |
| Đăng ký | local | `vast/scheduler.py add-instance ID HOST PORT gpu1_qwen_sft` (hoặc `gpu2_vit5`, `gpu3_prompting`): ghi deadline = giờ khởi động + cap lên máy |
| 3 | local | `vast/scheduler.py run`: giao task (`03_run_task.sh`: gpu_smoke → full), tải về, kiểm tra checksum, chỉ destroy khi đủ artifact |
| 4 | local | `se363-exp-b score-sft-pair --b05 <run> --b06 <run>`: chọn cặp refit/inner theo trạng thái hoàn thành, rồi mới chấm Dev |

**Final Test (2026-12-28, một RTX 4090, ngân sách 0,65 USD, đã chạy xong):**

| Bước | Nơi chạy | Lệnh |
|---|---|---|
| Freeze, input | local | `se363-exp-b freeze`, `test-assets`, `test-bundle` (bundle Test chỉ có văn bản) |
| Gửi lên | local | `vast/local_upload_test.sh HOST PORT`: chặn nếu có trường nhãn, kiểm sha256 |
| Chạy | instance | `vast/04_run_test.sh`: `test-predict` B00, B03, B06, đóng gói kèm `.sha256` |
| Tải về | local | `vast/local_fetch_test.sh HOST PORT`: kiểm sha256, frozen manifest, thứ tự ID, `labels_loaded = false`; chỉ destroy sau khi in `TEST FETCHED` |
| Chấm | local | `se363-exp-b test-score`, rồi `se363-exp-b final-report` |

Chi phí thực tế 0,126 USD; tổng Experiment B 4,442 USD, credit còn 0,9905 USD (`outputs/experiment_b/_final/`).

**Bảo vệ ngân sách:**
- Trên máy: trước mỗi epoch, trainer kiểm tra "giờ hiện tại + thời gian một epoch + phần đuôi (export, sinh, đóng gói,
  tải về) ≤ deadline". Kiểm tra này vẫn chạy cả khi laptop ngủ.
- Scheduler: ghi `control.json` lên mọi máy. File chặn epoch mới khi chi phí dự kiến vượt ngưỡng hoặc khi credit còn lại
  không đủ dự phòng Test. Nếu một bên SFT không thể refit thì file chặn refit cho cả hai bên.

**Không bao giờ:**
- gửi dữ liệu Test trước khi freeze, hay gửi nhãn Test bất kỳ lúc nào;
- ghi token vào file;
- destroy máy khi artifact chưa được tải về và kiểm tra.
