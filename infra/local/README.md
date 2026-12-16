# Dựng lại Phase 2 trên máy mới (không cần Kubernetes)

Cần có: Linux hoặc WSL2, `git`, Docker kèm Compose, [`uv`](https://docs.astral.sh/uv/), `jq`,
`openssl`. Nên còn trống ít nhất 15 GB ổ đĩa. Chạy từ thư mục gốc của repo:

```bash
infra/local/local.sh up                                        # SeaweedFS + bucket
infra/local/local.sh crawl infra/local/tasks/pilot-001.json    # thử 30 bài/nguồn
infra/local/local.sh crawl infra/local/tasks/batch-002.json
infra/local/local.sh crawl infra/local/tasks/batch-003.json
infra/local/local.sh merge batch-001
infra/local/local.sh spark batch-001                           # Bronze + Silver
infra/local/local.sh check                                     # số bài, xuất Silver ra JSON
```

Lần đầu, `spark` tự build image khoảng 3 GB. `down` dừng SeaweedFS nhưng giữ nguyên dữ liệu
(nằm trong Docker volume `se363-local_seaweedfs-data`). Log và file xuất ra nằm ở
`data/phase2/local/`, không vào Git. Mật khẩu S3 được sinh ngẫu nhiên vào `infra/local/.env`,
cũng không vào Git.

## Crawl lại sẽ không ra đúng bộ bài cũ

`tasks/*.json` là cấu hình đã dùng ngày 2026-12-14 (1.170 bài). Crawler đi theo số trang
(`start_page`), còn các báo đăng bài mới mỗi ngày nên bài bị đẩy dần sang trang sau. Bài đăng từ
`historical_cutoff` (2026-12-13) trở đi bị loại với lý do `out_of_range`. Thử lại ngày
2026-12-16, chỉ sau 2 ngày, Tuổi Trẻ đã phải bỏ qua 131 bài mới trước khi gặp bài hợp lệ. Vì vậy
`pilot-001` (tối đa 8 trang, từ trang 1) sẽ sớm không còn ra bài nào.

Nếu thiếu bài, tạo file task mới với `run_id` mới rồi:

- tăng `start_page` để lùi về bài cũ hơn, hoặc
- dời `historical_cutoff` và `date_to` về sau để nhận bài mới. Khi đó dùng cùng một cutoff cho mọi
  task sẽ merge chung, và chạy `PUBLISHED_TO=<date_to> infra/local/local.sh spark <batch>`.

Mỗi lần merge dùng một `batch_id` mới. Chạy lại một `run_id` đã xong sẽ không tải lại bài.
Không tăng tốc độ crawl; khi nguồn trả 401/403/429, task tự dừng.

## Campaign Phase 3 (2026-12-16)

Dataset cho các experiment Phase 3 được crawl lại trên laptop với cutoff chung
`2026-12-16T00:00:00+07:00` (`date_to` = 2026-12-15):

```bash
infra/local/local.sh crawl infra/local/tasks/p3-001.json   # bài mới nhất, từ trang 1
infra/local/local.sh crawl infra/local/tasks/p3-002.json   # lùi về trang sâu hơn
infra/local/local.sh merge p3-batch-001
PUBLISHED_TO=2026-12-15 infra/local/local.sh spark p3-batch-001
infra/local/local.sh check
infra/local/local.sh snapshot      # data/phase3/dataset/{articles.jsonl,manifest.json}
```

`snapshot` chỉ giữ năm nguồn báo, ghi số bài theo nguồn, khoảng thời gian, Delta version của
Silver/Bronze, các run và batch đã dùng, commit Git và SHA-256 của file JSONL. EDA nằm ở
`experiments/eda/`.

32 bài World Bank không nằm trong các task này. Toàn văn bài báo chỉ dùng cho đồ án: không commit
và không phân phối lại.
