# {{PACKAGE}}

Gói công cụ gán nhãn thủ công cho vòng **Human Annotation V2** của dự án SE363 (Nhóm 30). Dữ liệu kèm theo: {{DATASETS}}.

> **Bảo mật dữ liệu:** nếu gói có `datasets/pilot_articles.jsonl` và `datasets/main_articles.jsonl`, đó là nội dung bài báo đầy
> đủ, chỉ dùng cho môn học. Không đăng lại, không đưa lên GitHub, Google Drive công khai hay mạng xã hội. Không gửi kết quả
> gán nhãn cho người gán còn lại trước khi nhóm đo độ đồng thuận.

## Nội dung gói

| Đường dẫn | Nội dung |
|---|---|
| `ANNOTATION_GUIDELINES_v0.5_vi.md` | Guideline v0.5-draft.2 (DRAFT — Pending Human Pilot). **Đọc trước khi gán.** |
| `QUICK_START_vi.md` | Hướng dẫn cài đặt và sử dụng từng bước, có ảnh màn hình (dữ liệu giả định) |
| `start_windows.bat`, `start_linux.sh` | Khởi động công cụ |
| `tool/` | Mã nguồn công cụ (Python + giao diện web), `pyproject.toml`, `uv.lock`, `requirements.txt` |
| `datasets/` | `pilot_articles.jsonl`, `main_articles.jsonl` (nếu có), `demo_articles.jsonl` (bài giả định để luyện tập), `dataset_manifest.json` |
| `schemas/` | Schema core v0.4 và schema argument v0.5-draft.2 |
| `examples/synthetic_examples.jsonl` | Ví dụ nhãn đầy đủ trên bài giả định (không phải bài thật) |
| `annotations/` | Nơi công cụ lưu kết quả của bạn (ban đầu trống) |
| `screenshots/` | Ảnh màn hình dùng trong QUICK_START |
| `SHA256SUMS` | Checksum của mọi tệp trong gói |

## Yêu cầu

- Windows 10/11 hoặc Linux (macOS cũng chạy được bằng `start_linux.sh`).
- Không cần GPU, API key, tài khoản đám mây hay cơ sở dữ liệu.
- Khuyến nghị cài **uv** (https://docs.astral.sh/uv/). Nếu không có uv, script dùng Python 3.11+ có sẵn và tạo môi trường
  ảo `.venv` trong thư mục gói (lần đầu cần Internet để tải `jsonschema`). Sau lần đầu, công cụ chạy hoàn toàn offline.
- Trình duyệt Chrome, Edge hoặc Firefox bản mới.

## Nguyên tắc làm việc

1. Mỗi người dùng **một bản gói riêng** trên máy của mình, với một mã annotator cố định (`annotator_a` hoặc `annotator_b`).
2. Gán **độc lập**: không trao đổi đáp án, không xem kết quả của người kia, không dùng AI gợi ý nhãn.
3. Gán đủ ba phần cho mỗi bài: NER, sự kiện (Core) và Argument cho mọi sự kiện `earnings`/`business_deal`.
4. Làm bài giả định (`Bài mẫu giả định`) để làm quen, sau đó làm **Pilot**; chỉ làm **Main** khi nhóm đã chốt guideline sau
   Pilot.
5. Nộp thư mục `annotations/<mã annotator>/<pilot|main>/exports/<thời điểm>/` mới nhất (bấm **Xuất kết quả** trước).

## Kiểm tra tính toàn vẹn của gói

Linux/macOS:

```bash
sha256sum -c SHA256SUMS
```

Windows (PowerShell), ví dụ cho một tệp:

```powershell
Get-FileHash ANNOTATION_GUIDELINES_v0.5_vi.md -Algorithm SHA256
```

So sánh với dòng tương ứng trong `SHA256SUMS`.
