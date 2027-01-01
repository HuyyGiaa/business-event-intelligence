# CHANGELOG — Guideline v0.5 (tiếng Việt)

So sánh **v0.5-draft.2** (`ANNOTATION_GUIDELINES_v0.5_vi.md`) với **bản v0.5 ban đầu** do owner cung cấp
(`ANNOTATION_GUIDELINES_v0.5-initial_vi.md`, sha256 `88e75831645912178fef1c15d598387412bc970740104b110fe997f151855312`).

Trạng thái: **DRAFT — Pending Human Pilot**, chưa freeze. Các guideline V1 (v0.2, v0.3, v0.4, v0.4-rev1, addendum) không bị
sửa.

## Không đổi

- Toàn bộ quy tắc NER §4.1–§4.5 và Core Event §5.1–§5.5: giống nguyên văn bản ban đầu (đã kiểm bằng `diff`).
- Bốn nhãn NER, sáu event type, schema core v0.4, trigger-free.
- Enum role v0.3 cộng `null`; `metrics[].period`; không tự tính, không tự tạo ngày từ tháng/quý.

## Thay đổi theo quyết định owner (01/01/2027)

| Mục | Bản ban đầu | v0.5-draft.2 |
|---|---|---|
| Tiêu đề | "v0.5-pilot", "chưa đóng băng" | "v0.5-draft.2", trạng thái **DRAFT — Pending Human Pilot** |
| §1 Phạm vi | Argument là "B mở rộng", chỉ cho bài thuộc pilot argument | Ba công việc NER, Core, Argument trên **cùng 150 bài Main** (và 15 bài Pilot), hai annotator độc lập; Argument cho **mọi** `earnings`/`business_deal` |
| §1.2 (mới) | — | Argument thuộc **Experiment B Part II**; Part I Core, Part III End-to-end; Argument lưu thành artifact riêng |
| §2 Quy trình | Bước argument "nếu bài thuộc pilot argument" | Bước argument bắt buộc cho từng sự kiện đủ điều kiện; chỉ hoàn thành khi mọi trường đã xem xét |
| §3 Định dạng | Chỉ core | Thêm quy ước span chung (§3.1), bảng phân biệt **Thực thể / Event Evidence / Argument Evidence** (§3.3), danh sách artifact (§3.4) |
| §5.6 Evidence | "Evidence" chung | Đổi tên **Event Evidence**; không kéo dài evidence để chứa argument |
| §6.2 Giao thức | **Evidence-only**; ngoài evidence chỉ đặt cờ `ARG_OUTSIDE_EVIDENCE` | **Document-level Event-conditioned**: đọc toàn bài, argument phải thuộc đúng sự kiện mục tiêu (xác định bởi loại, participant, Event Evidence), không dùng thông tin ngoài bài; bỏ cờ `ARG_OUTSIDE_EVIDENCE` |
| §6.3 (mới) | — | Quy tắc gắn argument đúng sự kiện: nhiều hợp đồng, đồng chỉ, số kỳ trước, kế hoạch, số của công ty khác, vốn điều lệ, ngày đăng |
| §6.4 (mới) | `null` cho trường thiếu | Ba trạng thái trường: **chưa xem xét** / **có giá trị** / **đã xem, không có thông tin**; không hoàn thành bài khi còn trường chưa xem xét |
| §6.5 (mới) | Span hỗ trợ "khi công cụ cho phép" | **Grounding bắt buộc**: mọi giá trị trích xuất được bôi đen từ bài, `value == text`, span có thể ngoài Event Evidence và chồng với span khác |
| §6.6–§6.7 | Bảng trường | Giữ quy tắc; thêm cột kiểu (span/danh sách/danh mục/ngày); ví dụ với argument ở tiêu đề |
| §6.8 (mới) | Quy tắc ngày trong §6.3 | Mục riêng; `event_date` kèm `basis` (`explicit`, `relative_to_published_at`) |
| §6.9 Lưu trữ | Sidecar liên kết bằng `event_index` + hash core; giá trị phẳng | `argument_annotations.jsonl` liên kết bằng **`event_uid`** ổn định; `event_index`, `core_event_sha256` để kiểm tra; trường có `status`/`value`/`evidence`; 8 quy tắc validator; ví dụ JSON có offset thật |
| §7 Ví dụ | Bảng ví dụ core | Thêm ví dụ khó: argument ngoài Event Evidence, bài nhiều sự kiện dễ nhầm argument, số kỳ trước và kế hoạch, thiếu thông tin, ngày tương đối; giữ bảng ví dụ core |
| §8 Quy trình | Pilot argument 50–100 bài từ phần phát triển; lấy mẫu 150–200 bài | Main 150 bài seed 42 đã lấy; Pilot 15 bài; ghi nhận pilot argument chưa đạt 50–100 bài là quyết định của owner; mỗi annotator dùng bản công cụ riêng |
| §8.4 Cờ | Có `ARG_OUTSIDE_EVIDENCE` | Bỏ; thêm `ARG_EVENT_ATTACHMENT_AMBIGUOUS`; tách cờ cấp bài và cấp argument |
| §9.1 IAA Argument | So theo trường | Hai mức **value match** / **grounded match**; báo Part II (sự kiện đã ghép) và Part III (end-to-end) |
| §9.3 Audit | "Claude Original / Human Reviewed" | Ghi đúng: nhãn V1 do owner gán và rà soát; nhãn tự động chỉ so khi còn bản gốc |
| §10 Checklist | 1 dòng về argument | Thêm các mục: đã xem xét hết trường, giá trị bôi đen từ bài, đúng sự kiện, `not_stated`/role `null`/ngày |
| §11 Đầu ra | Tên tệp do nhóm chốt sau | Danh sách tệp xuất thật của công cụ |
| §12 Quyết định | Danh sách đề xuất chung | 8 quyết định schema/protocol cụ thể cần owner duyệt |
| §13 (mới) | Chỉ nguồn nội bộ | 5 tài liệu khoa học đã đối chiếu ACL Anthology (tác giả, hội nghị, trang), kèm giới hạn áp dụng; nguồn nội bộ |
| Phụ lục A (mới) | — | Lịch sử phiên bản |

## Nội dung bị loại vì mâu thuẫn với quyết định mới

- Giao thức evidence-only và cờ `ARG_OUTSIDE_EVIDENCE`.
- Argument chỉ làm trên pilot argument riêng / tùy chọn trong Main.
- Liên kết argument chỉ bằng `event_index`.
- Giá trị argument gõ tự do không có span.
