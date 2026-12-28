# Báo cáo cuối: gán nhãn toàn bộ 1.150 bài (Phase 3.15)

> **Bản công khai (2026-12-28).** Bản gốc nằm ở `data/phase3/annotations/v0.4-cumulative-1150/FINAL_ANNOTATION_REPORT_1150_vi.md` (thư mục `data/` chỉ có ở máy local, không đưa lên GitHub), sha256 `f66a5251e067ecbc1d158fa0a212f3aa3fef31534a43f067cdc4b9d778802091`. Nội dung bên dưới giữ nguyên từng chữ so với bản gốc. Bản này chỉ thêm ghi chú và đính chính, và không chứa văn bản bài báo. Các đường dẫn `data/phase3/...` nhắc tới trong báo cáo trỏ tới artifact local (dataset, annotation, prediction); các artifact này không được công khai.
>
> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.
>
> Các phần mô tả theo giả định cũ: khung *Trạng thái nhãn*, câu về lịch sử review ở §2, §8 mục 1–2 và bảng §9 ("0 bài gán mù; 10 bài pilot"). Ở các chỗ này, "annotator" nên đọc là owner (có LLM hỗ trợ tạo nhãn ban đầu).

Ngày: 2026-12-23
Tập kết quả: `data/phase3/annotations/v0.4-cumulative-1150/`
Điểm xuất phát: `v0.4-cumulative-800-rev1` (Phase 3.14), giữ nguyên.

> **Trạng thái nhãn.** Cả 1.150 bản ghi là **prelabel do LLM hỗ trợ tạo** (`review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED`). Đây không phải gold do người gán độc lập. Báo cáo không đưa ra accuracy, F1 hay agreement. Các kiểm tra trong báo cáo đều tất định: chúng chứng minh bản ghi đúng định dạng, đúng offset và bám nguồn, không chứng minh nhãn đúng về ngữ nghĩa.

## 1. Tóm tắt

| Hạng mục | Kết quả |
|---|---|
| Bản ghi / id duy nhất | 1.150 / 1.150 |
| Mỗi nguồn (baodautu, cafef, thoibaonganhang, tuoitre, vnexpress) | 230 |
| Tập id trùng khớp Silver `articles.jsonl` | Có |
| Lỗi validation | 0 (215 cảnh báo, đều đã giải thích theo batch) |
| Offset lệch / span chồng lấn | 0 / 0 |
| Participant không phải mention COMPANY / evidence không nguyên văn | 0 / 0 |
| Gộp tích lũy tất định (gộp hai lần cho kết quả byte-identical) | Có |
| Thống kê tính lại byte-identical | Có |
| pytest (`experiments/annotation`) | 96 passed |
| Silver sha256 | `03963d46b7372684fea52c6ec0e569a9dbb505d42a9ff67283b5deb793993b4b` (không đổi) |
| `source_registry.json` | Không đổi so với git |
| `git status` | Chỉ `?? ANNOTATION_SCHEMA_AND_GUIDELINES_v0.3.md`, `?? experiments/annotation/` |
| Commit / push | Không |

`annotations.jsonl` sha256: `d5000038e546995f6700395f84d24e59daedef8d6576c0b0b9145cb1bc16eff8`.

## 2. Lịch sử gán nhãn

| Giai đoạn | Nội dung | Kết quả |
|---|---|---|
| pilot-v0.1 → v0.3 | Thử schema, prompt và guideline v0.1–v0.3; log quyết định O1–O12 được chủ dự án đóng băng ngày 2026-12-18, sau đó bổ sung đến O34 | Giữ nguyên, không dùng trong tập cuối |
| pilot-v0.4 | 100 bài đầu theo guideline v0.4 | 100 bản ghi |
| pilot-v0.4-rev1 | Sửa có mục tiêu sau review | 100 bản ghi (`pilot-v0.4-rev1-targeted`) |
| Batch 101–800 | 7 batch × 100 bài, mỗi nguồn 20 bài/batch | cumulative-200 … cumulative-800 |
| Bản sửa tích lũy | cumulative-300-rev1 (68 bản ghi đổi), 400-rev1 (2), 600-rev1 (6), 700-rev1 (4) | Diff có trong `revision_diff.jsonl` từng thư mục |
| Phase 3.14 | QC độ phủ toàn văn batch 701–800 (24 bài bị cắt khi hiển thị) | cumulative-800-rev1 (8 bản ghi đổi) |
| Phase 3.15 | Batch 801–900, 901–1000, 1001–1100, 1101–1150 | cumulative-900 → cumulative-1150 |

Lịch sử review của chủ dự án: chỉ **10 bài** của `pilot-v0.4-rev1` được chủ dự án xem xét ngày 2026-12-20, kết luận **ACCEPTED_WITHOUT_CORRECTIONS**. Không có bài nào khác được người duyệt. Trường `review_status` của cả 10 bài đó vẫn là `LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì lần review là chấp nhận mẫu pilot, không phải gán nhãn mù độc lập.

## 3. Phiên bản schema, guideline và prompt

Mọi bản ghi trong tập cuối dùng cùng một bộ (theo `record_manifest.jsonl`):

| Tài liệu | Phiên bản | sha256 |
|---|---|---|
| `guidelines/ANNOTATION_GUIDELINES_v0.4.md` | v0.4-pilot | `6a083f04…0bd0fb` |
| `guidelines/ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md` | Addendum A1–A6 | `92396826…f390` |
| `guidelines/EFFECTIVE_v0.4-rev1+add1.json` | Bộ quy tắc hiệu lực | `8cef7130…a2631a` |
| `guidelines/FREEZE_v0.4-rev1.json` | Đóng băng | `4743e28a…e3fc` |
| `prompts/article_annotation_v0.4.md` | article-annotation-prompt-v0.4.1 | `e1847fce…e745` |
| `schemas/article_annotation_v0.4.schema.json` | v0.4 | `3c4ff7a6…c49d` |
| `ANNOTATION_DECISIONS.md` | Log quyết định | `08caa2bf…ed7a` |

Không thay đổi schema, taxonomy, 4 nhãn thực thể (COMPANY, PERSON, LOCATION, MONEY) hay 6 loại sự kiện (earnings, business_deal, legal_regulatory, product_operations, corporate_change, other) trong Phase 3.15. Experiments C và D không được khôi phục.

## 4. Thống kê

### 4.1 Tổng

| | 1.100 (trước) | Batch 1101–1150 | **1.150 (cuối)** |
|---|---|---|---|
| COMPANY | 10.420 | 511 | **10.931** |
| PERSON | 4.117 | 199 | **4.316** |
| LOCATION | 12.207 | 632 | **12.839** |
| MONEY | 4.830 | 225 | **5.055** |
| **Thực thể** | 31.574 | 1.567 | **33.141** |
| earnings | 155 | 6 | **161** |
| business_deal | 273 | 15 | **288** |
| legal_regulatory | 300 | 8 | **308** |
| product_operations | 285 | 13 | **298** |
| corporate_change | 79 | 1 | **80** |
| other | 475 | 17 | **492** |
| **Sự kiện** | 1.567 | 60 | **1.627** |

### 4.2 Các batch của Phase 3.15

| Batch | Bài | Thực thể | Sự kiện | Cảnh báo | Bài có cờ review |
|---|---|---|---|---|---|
| 801–900 | 100 | 3.030 | 143 | 9 | 9 |
| 901–1000 | 100 | 3.087 | 142 | 2 | 12 |
| 1001–1100 | 100 | 3.158 | 143 | 1 | 10 |
| 1101–1150 | 50 | 1.567 | 60 | 11 | 8 |

### 4.3 Theo nguồn

| Nguồn | COMPANY | PERSON | LOCATION | MONEY | Sự kiện | Bài 0 sự kiện |
|---|---|---|---|---|---|---|
| baodautu | 2.239 | 687 | 3.094 | 708 | 288 | 31 |
| cafef | 3.577 | 849 | 2.575 | 1.468 | 474 | 14 |
| thoibaonganhang | 1.255 | 789 | 2.169 | 755 | 244 | 69 |
| tuoitre | 1.514 | 809 | 2.589 | 991 | 307 | 48 |
| vnexpress | 2.346 | 1.182 | 2.412 | 1.133 | 314 | 36 |

- Số sự kiện mỗi bài: 0 → 198 bài; 1 → 639; 2 → 169; 3 → 63; 4 → 31; ≥5 → 50.
- Sự kiện có danh sách participant rỗng: 502 (other 240, legal_regulatory 229, business_deal 18, product_operations 14, corporate_change 1). Đây là các sự kiện thống kê/thị trường/văn bản pháp lý không có COMPANY tham gia, được guideline cho phép.
- Cờ review: ambiguity 80, data_quality 69, cảnh báo tự động 212, rev1 1; 205 bài có ít nhất một cờ.
- Phân phối không được điều chỉnh nhân tạo. Chênh lệch giữa các nguồn (ví dụ thoibaonganhang nhiều bài 0 sự kiện, cafef nhiều earnings) phản ánh nội dung nguồn: báo ngân hàng có nhiều bài bình luận/chính sách, cafef có nhiều tin kết quả kinh doanh.

Chi tiết đầy đủ: `reports/final_statistics_1150.json`.

## 5. Bản sửa (revision)

| Bản sửa | Bản ghi đổi | Nội dung chính |
|---|---|---|
| cumulative-300-rev1 | 68 | Bỏ 61 sự kiện (thống kê mô tả, mục tiêu, bối cảnh), gộp 7 sự kiện tách thừa, sửa 13 participant, đổi loại 2, thêm 2 |
| cumulative-400-rev1 | 2 | Thêm 1 sự kiện cụ thể, đổi loại 1 |
| cumulative-600-rev1 | 6 | Bỏ 6 sự kiện thống kê mô tả |
| cumulative-700-rev1 | 4 | Bỏ 3 mục tiêu tài chính mô tả, đổi loại 1 quyết định chính sách tiền tệ |
| cumulative-800-rev1 | 8 | QC toàn văn: +7/−5 thực thể, +2 sự kiện |

Bản ghi không đổi đều byte-identical với bản gốc. Phase 3.15 không sửa bản ghi nào của 800 bài trước; các batch 801–1150 được gộp lên trên `cumulative-800-rev1`. Báo cáo cũ được giữ nguyên.

## 6. Độ phủ toàn văn

- **Batch 801–1150 (350 bài).** Mỗi bài được hiển thị bằng trình xem in đủ tiêu đề và mọi đoạn `clean_content`, kết thúc bằng dòng `END … printed_content_chars=… verified=True`. Các dòng END được trích từ kết quả công cụ và đối chiếu với số ký tự Silver: 350/350 bài đọc đủ, 0 bài thiếu. Tổng 1.512.716 ký tự nội dung (424.117 + 427.254 + 440.234 + 221.111). Không dùng `cut`/`head`/`tail` trên văn bản bài viết. Đầu ra dài được ghi ra tệp rồi đọc trọn. Bằng chứng: `reports/full_text_coverage.json` của từng batch.
- **Batch 701–800.** Phase 3.14 phát hiện 24 bài bị cắt khi hiển thị (do `cut -c` đếm theo byte). Cả 24 bài đã được đọc lại toàn văn và 8 bản ghi đã được sửa.
- **Bài 1–700.** Chưa được kiểm lại bằng phương pháp END/đối chiếu ký tự (xem §8).

## 7. Validation và tái lập

- `validate-v04` cho từng batch: 0 lỗi, 0 vấn đề manifest, 0 vấn đề với artifact được bảo toàn (danh sách sha256 tích lũy, 5.304 mục ở batch cuối). Artifact được bảo toàn gồm mọi batch, mọi tập tích lũy và review ZIP trước đó.
- Gộp `cumulative-1150`: 1.150 bản ghi, 215 cảnh báo, passed; gộp hai lần cho kết quả giống hệt.
- Thống kê cuối tính lại cho kết quả byte-identical.
- Kiểm tra độc lập trên toàn bộ 1.150 bản ghi: 0 offset lệch, 0 span chồng lấn, 0 participant ngoài mention COMPANY, 0 evidence không nguyên văn.
- pytest: 96 passed.

## 8. Hạn chế

1. Tất cả là prelabel của LLM. Không có gán nhãn mù độc lập, không có adjudication, không có số đo chất lượng. Agreement giữa các lần chạy Claude không phải bằng chứng chất lượng (O12).
2. Một annotator (Claude, cùng mô hình) gán toàn bộ tập. Lỗi hệ thống có thể lặp lại nhất quán.
3. Độ phủ toàn văn bài 1–700 chưa được chứng minh bằng dòng END. Phase 3.14 chỉ kiểm batch 701–800. Nếu cần, có thể chạy QC độ phủ tương tự cho bài 1–700.
4. Các ranh giới khó vẫn mang tính phán đoán: thống kê chính thức trung tâm (A1), cổ phần/giao dịch nhỏ, chương trình hợp tác do tổ chức không phải doanh nghiệp điều hành, khoản nợ BHXH do cơ quan nhà nước công bố. Các trường hợp này có cờ `ambiguity`.
5. Quy ước COMPANY cho ngân hàng chính sách/phát triển, tổ chức xếp hạng tín nhiệm và thương hiệu trong tên dự án/sản phẩm là quy ước dự án, có thể khác với chuẩn bên ngoài.
6. 69 cờ `data_quality` (ví dụ JavaScript sót trong `clean_content`) được để nguyên vì Silver không được sửa.
7. Quyền nguồn: báo cáo này không khẳng định quyền xử lý của bất kỳ nguồn nào đã được xác minh. Quyết định trong registry (bao gồm P1_1_BLOCKED) giữ nguyên.

## 9. Prelabel và dữ liệu do người kiểm

| | Prelabel LLM (tập này) | Dữ liệu do người kiểm |
|---|---|---|
| Cách tạo | Claude đọc toàn văn và gán theo guideline v0.4 + A1–A6 | Người gán mù, độc lập, rồi adjudication |
| Số bài | 1.150 | 0 bài gán mù; 10 bài pilot được chủ dự án chấp nhận |
| Dùng được cho | Khởi tạo, phân tích sơ bộ, chọn mẫu review, huấn luyện yếu (weak supervision) có ghi chú rõ | Đánh giá mô hình, báo cáo chỉ số, gold test |
| Không được dùng làm | Gold test/dev để báo cáo F1 | |

Trước khi chia Train/Dev/Test hoặc đánh giá, cần ít nhất một tập dev/test do người gán mù và adjudication.

## 10. Phạm vi không làm

Không chia Train/Dev/Test, không làm Advanced EDA, không huấn luyện hay đánh giá mô hình, không đổi schema/taxonomy, không sửa Silver, không crawl thêm, không khôi phục C/D, không thêm hạ tầng/phụ thuộc, không đổi quyết định registry, không commit/push.

## 11. Gói review

`data/phase3/annotations/v0.4-cumulative-1150-review.zip` gồm: annotations cuối, cumulative/record manifest, các manifest batch và remaining pool, thống kê, báo cáo validation, báo cáo cảnh báo/ambiguity, revision diff/manifest, tham chiếu guideline/prompt/schema/decision log, báo cáo này và `SHA256SUMS`. Gói không có credential và không có toàn văn bài viết (chỉ evidence nguyên văn ngắn trong bản ghi).
