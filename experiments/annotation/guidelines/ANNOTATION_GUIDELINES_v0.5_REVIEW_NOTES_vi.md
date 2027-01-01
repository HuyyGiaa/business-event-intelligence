# Ghi chú đối chiếu guideline v0.5 (dự thảo) với v0.4-rev1+add1

- **Ngày:** 2027-01-01.
- **Tệp được đối chiếu:** `ANNOTATION_GUIDELINES_v0.5_vi.md`, phiên bản **v0.5-draft.2** (sha256 ghi trong
  `DRAFT_v0.5.json`). Bản v0.5 ban đầu owner cung cấp được giữ nguyên văn ở `ANNOTATION_GUIDELINES_v0.5-initial_vi.md`
  (sha256 `88e75831645912178fef1c15d598387412bc970740104b110fe997f151855312`).
- **Trạng thái:** **DRAFT — Pending Human Pilot**, chưa freeze. Chỉ freeze sau khi hai annotator làm xong pilot và owner
  duyệt (xem `DRAFT_v0.5.json`).
- **Guideline hiệu lực cho bộ nhãn V1:** vẫn là `v0.4-rev1+add1` (`EFFECTIVE_v0.4-rev1+add1.json`). Mọi tệp
  v0.2/v0.3/v0.4, addendum, prompt, schema và manifest cũ được giữ nguyên.
- Thay đổi của draft.2 so với bản ban đầu: `ANNOTATION_GUIDELINES_v0.5_CHANGELOG_vi.md`.

Ghi chú này liệt kê điểm khác biệt và điểm cần quyết định. Các quy tắc NER và Core (§4.1–§5.5) của draft.2 giống hệt
bản ban đầu (đã kiểm bằng diff).

## 1. Tương thích với schema và validator hiện tại

| Hạng mục | Kết quả |
|---|---|
| Bản ghi core `{article_id, entities, events}` | Khớp `schemas/article_annotation_v0.4.schema.json` (object đóng). v0.5 §3.2 giữ nguyên `event_type`, `participants`, `evidence` |
| 4 nhãn NER, 6 event type | Giống hệt enum của schema v0.4 |
| Offset | v0.5 §3.1: ký tự Unicode (code point), đếm từ 0, nửa mở, `source[start:end] == text`. Khớp `annotation_tools/spans.py` và `v04.validate_record`. Công cụ gán nhãn mới tự chuyển offset UTF-16 của trình duyệt sang code point |
| Cấm chồng span, cấm trùng span | Khớp kiểm tra của `v04.validate_record` (lỗi) |
| Participant phải là chuỗi của một mention COMPANY | Khớp (lỗi nếu sai) |
| Evidence nguyên văn | Khớp (lỗi nếu không tìm thấy nguyên văn trong `title` hoặc `clean_content`) |
| Trường argument (`reporting_period`, `metrics`, `parties`, `role`, `deal_object`, `deal_value`, `time_expression`, `event_date`) | **Không** được đưa vào core. `v04.REMOVED_FIELDS` coi `role`, `event_date`, `time_expression`, `object` là trường bị loại, nên argument nằm ở artifact riêng `argument_annotations.jsonl` (v0.5 §6.9) |
| Metadata, cờ rà soát | Nằm ở manifest riêng như v0.4. Bộ cờ mới ở v0.5 §8.4 (`SOURCE_TRUNCATED`, …, `ARG_EVENT_ATTACHMENT_AMBIGUOUS`) khác bộ cờ cũ (`ambiguity`, `data_quality`), nên không so trực tiếp được với cờ V1 |

Không phát hiện tên field hay tên nhãn nào của phần core xung đột với schema.

## 2. Quy tắc core: giống v0.4-rev1+add1

Các quy tắc sau là bản dịch và hợp nhất của v0.4 §3–§4 cùng Addendum A1–A6, không đổi nghĩa:

- COMPANY theo danh tính (O29), mã cổ phiếu (rev1), thương hiệu/sản phẩm/cơ sở (O23/O30), A6;
- PERSON; LOCATION cùng tên vùng (rev1); MONEY cùng tiền tệ ngầm định (rev1);
- sự kiện so với thông tin (A1); ngân hàng trung ương (A2); báo cáo tài chính (A3); quan hệ sẵn có (A4);
  participant trực tiếp (A5);
- tách/gộp sự kiện (O5, O14, O26, O31).

## 3. Điểm khác biệt về ngữ nghĩa cần owner xác nhận

| # | Nội dung | v0.4-rev1+add1 | v0.5 | Ảnh hưởng |
|---|---|---|---|---|
| D1 | Kế hoạch vận hành (`product_operations`) | v0.4 §4.1: "concrete operating plans and targets (O25)" là sự kiện | §5.2: "kế hoạch vận hành cụ thể **đã quyết định**"; §5.4: "kế hoạch tài chính hoặc vận hành chính thức, độc lập" | Có thể hẹp hơn O25: một mục tiêu vận hành được công bố nhưng chưa rõ đã được "quyết định" có thể bị bỏ. Cần chốt "đã quyết định" nghĩa là gì |
| D2 | Mục tiêu tài chính (`earnings`) | v0.4 §4.1 (O24) gán mọi mục tiêu doanh thu/lợi nhuận; A3 thu hẹp về mục tiêu được phê duyệt/ban hành chính thức | Giống A3 | Không đổi so với bản hiệu lực; chỉ khác v0.4 gốc |
| D3 | Ba giai đoạn thương vụ mua lại | Ngầm định qua bảng loại sự kiện | §5.4: nêu rõ thỏa thuận → `business_deal`, phê duyệt → `legal_regulatory`, hoàn tất → `corporate_change`; gán ba event nếu bài báo cáo ba hành động độc lập (kế thừa v0.3 §3.3) | Làm rõ, không đổi nghĩa. Cần thống nhất khi đo IAA |
| D4 | Bài lỗi nguồn | v0.4 §1: gán phần có, đặt cờ | §2: "không biến lỗi xử lý thành nhãn rỗng hợp lệ" | Làm rõ. Công cụ yêu cầu xác nhận rõ khi bài có 0 sự kiện và cho đặt cờ `SOURCE_*` |
| D5 | Vị trí evidence | Chỉ lưu chuỗi | §5.6: công cụ lưu field/start/end của Event Evidence ở manifest | Công cụ lưu span evidence trong manifest; bản core vẫn chỉ là danh sách chuỗi |

## 4. Phần Argument (Experiment B — Part II; mới, cần duyệt trước khi freeze)

Theo quyết định owner ngày 01/01/2027, draft.2 thay các đề xuất argument của bản ban đầu như sau:

| # | Bản v0.5 ban đầu | v0.5-draft.2 |
|---|---|---|
| 1 | Argument tùy chọn, làm trên một pilot argument 50–100 bài riêng | Bắt buộc cho **mọi** `earnings`/`business_deal` trên 150 bài Main và 15 bài Pilot, cả hai annotator |
| 2 | Evidence-only; ngoài evidence chỉ đặt cờ `ARG_OUTSIDE_EVIDENCE` | Document-level, event-conditioned: đọc toàn bài; argument phải thuộc đúng sự kiện; bỏ cờ, công cụ tự tính trong/ngoài Event Evidence |
| 3 | Span hỗ trợ "khi công cụ cho phép" | Mọi giá trị trích xuất bắt buộc có Argument Evidence (field/start/end/text), `value == text` |
| 4 | `null` cho trường thiếu | Ba trạng thái: `unreviewed` (chỉ khi đang làm), `filled`, `not_stated` (đã xem, không có thông tin) |
| 5 | Liên kết bằng `event_index` + hash core | Liên kết bằng `event_uid` ổn định; `event_index` và `core_event_sha256` để kiểm tra |
| 6 | `event_date` ISO | `event_date` ISO kèm `basis` (`explicit` / `relative_to_published_at`), chỉ có khi `time_expression` có giá trị |
| 7 | — | Cờ mới `ARG_EVENT_ATTACHMENT_AMBIGUOUS`; quy tắc gắn argument đúng sự kiện (§6.3) và ví dụ khó (§7) |

Giữ nguyên từ bản ban đầu: `parties` được gồm bên không phải doanh nghiệp; enum role v0.3 cộng `null`; `metrics[].period`
riêng; không tự tính, không tự tạo ngày từ tháng/quý.

Schema nháp: `experiments/annotation/human_annotation/schemas/argument_annotation_v0.5-draft.schema.json`. Validator:
`experiments/annotation/human_annotation/validation.py`.

## 5. Điểm cần owner quyết định

1. D1: nghĩa của "kế hoạch vận hành đã quyết định".
2. Pilot 15 bài nhỏ hơn phạm vi 50–100 bài theo góp ý giảng viên: có bổ sung pilot argument riêng (ngoài Gold Test và
   ngoài leakage group của nó) không. Số liệu đủ điều kiện theo nhãn V1 chỉ lưu local (audit nội bộ).
3. Chấp nhận các quyết định schema argument ở v0.5 §12 (trạng thái trường, `value == text`, `basis`, kế hoạch trong bài
   kết quả, cờ mới), hoặc sửa sau pilot.
4. Bộ cờ rà soát v0.5 thay cho bộ cờ cũ.
5. Cách ghép sự kiện đối xứng khi đo IAA (v0.5 §9.1): giữ `eval-v3` với A làm reference, hay dùng biến thể đối xứng báo
   riêng; protocol chấm argument hai mức (value match / grounded match).
