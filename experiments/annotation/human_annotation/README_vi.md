# human_annotation — Human Annotation V2 (guideline v0.5-draft.2)

Công cụ và script cho vòng gán nhãn độc lập của hai annotator: lấy mẫu, công cụ gán nhãn offline, đóng gói bàn giao.
Argument Extraction thuộc **Experiment B Part II** và được lưu thành artifact riêng (`argument_annotations.jsonl`); core giữ
schema v0.4.

| Tệp | Vai trò |
|---|---|
| `sampling.py` | Lấy mẫu 150 bài Main (phân tầng theo nguồn và leakage group, seed 42) và 15 bài Pilot |
| `server.py`, `store.py`, `static/` | Công cụ gán nhãn: server HTTP chỉ nghe `127.0.0.1` (thư viện chuẩn) + giao diện HTML/JS thuần |
| `validation.py` | Validator core v0.4 + kiểm tra span, argument, điều kiện hoàn thành |
| `schemas/argument_annotation_v0.5-draft.schema.json` | Schema bản ghi argument (trạng thái trường, Argument Evidence, `event_uid`) |
| `examples.py`, `examples/` | Bài và nhãn **giả định** cho luyện tập, test và ảnh màn hình |
| `package.py`, `package_docs/` | Tạo ZIP bàn giao (README, QUICK_START, ảnh màn hình) |

Guideline: `../guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md` (DRAFT — Pending Human Pilot, chưa freeze); thay đổi:
`../guidelines/ANNOTATION_GUIDELINES_v0.5_CHANGELOG_vi.md`.

## Lệnh (chạy trong `experiments/annotation`)

```bash
uv run --locked python -m human_annotation.sampling --repo-root ../.. --out-dir ../../data/phase3/annotation_v2/sampling_seed42 --public-dir ../outputs/annotation_v2/sampling_seed42
```

```bash
uv run --locked python -m human_annotation.examples
```

```bash
uv run --locked python -m human_annotation.server --data-root <thư mục có datasets/ và guideline>
```

```bash
uv run --locked python -m human_annotation.package --repo-root ../.. --sample-dir ../../data/phase3/annotation_v2/sampling_seed42 --out-dir ../../local_artifacts/annotation_packages
```

```bash
uv run --locked pytest -q tests/test_human_annotation.py
```

## Dữ liệu và quyền

- `data/` và `local_artifacts/` bị git-ignore. Văn bản bài báo, ZIP có dữ liệu, nhãn người gán và workspace của annotator
  không được commit.
- Repository chỉ chứa ID, cấu hình, phân phối và audit leakage của mẫu (`experiments/outputs/annotation_v2/`), không chứa văn
  bản hay nhãn.
- Các thống kê dùng nhãn V1 (`internal_audit_old_labels.json`) chỉ lưu local, không đưa vào công cụ hay ZIP.

## Thiết kế chính

- Offset là code point Unicode (như Python); giao diện chuyển offset UTF-16 của trình duyệt bằng `Array.from`.
- Mỗi bài là một tệp JSON trong `annotations/<annotator>/<dataset>/work/`, ghi nguyên tử (tệp tạm, `fsync`, `os.replace`),
  kiểm soát đồng thời theo `revision` (409 khi xung đột). Mã annotator được khóa theo bản cài đặt.
- Sự kiện có `event_uid` ổn định (`ev_` + 12 hex). Argument lưu theo `event_uid`, nên thêm, xóa hay đổi thứ tự sự kiện không
  làm lệch liên kết; đổi loại sự kiện xóa argument cũ.
- Trường argument có ba trạng thái `unreviewed` / `filled` / `not_stated`; giá trị `filled` luôn bằng văn bản của span nguồn.
  Bài không thể `completed` khi còn trường `unreviewed`.
- Không có AI, không gọi mạng, không có cơ sở dữ liệu dùng chung.
