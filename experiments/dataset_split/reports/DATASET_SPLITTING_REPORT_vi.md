# BÁO CÁO PHÂN TÍCH RÒ RỈ VÀ CHIA TẬP DỮ LIỆU — Phase 3.17 (split v1)

> **Bản công khai (2026-12-28).** Bản gốc nằm ở `data/phase3/splits/v1/DATASET_SPLITTING_REPORT_vi.md` (thư mục `data/` chỉ có ở máy local, không đưa lên GitHub), sha256 `85dedbbf2c2af04d89a9082592a599135926e547bbecc04f9b60c3bf90879482`. Nội dung bên dưới giữ nguyên từng chữ so với bản gốc. Bản này chỉ thêm ghi chú và đính chính, và không chứa văn bản bài báo. Các đường dẫn `data/phase3/...` nhắc tới trong báo cáo trỏ tới artifact local (dataset, annotation, prediction); các artifact này không được công khai.
>
> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.
>
> Đính chính chỉ áp dụng cho **nhãn annotation**. Mô tả về rà soát cặp rò rỉ (§3, do tác tử LLM rà soát) không thuộc phạm vi đính chính và giữ nguyên.

Ngày: 2026-12-23. Phạm vi: 1.150 bài báo (230 bài/nguồn × 5 nguồn) và bản annotation tham chiếu `v0.4-cumulative-1150`. Nhãn tham chiếu là **nhãn do LLM sinh (prelabel), chưa được con người kiểm định độc lập**.

## 1. Đầu vào (không bị sửa đổi)

| Tệp | SHA-256 |
|---|---|
| data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl | `d5000038e546995f6700395f84d24e59daedef8d6576c0b0b9145cb1bc16eff8` |
| data/phase3/dataset/articles.jsonl | `03963d46b7372684fea52c6ec0e569a9dbb505d42a9ff67283b5deb793993b4b` |
| leakage_candidates | `5a6405a28272b24053a295beebc1aa98010610422f660afce27ad6e03f30fb8c` |
| leakage_review_decisions | `2058ed80819de23f97011b3d77217bacdde53d93843fa53caf0680a4add33efc` |
| data/phase3/annotations/v0.4-batch-101-200/owner_approval_record.json | `7da55367cf6ae5839af77241207c466be4d094eca0d7617a3da4fdcb736db796` |
| data/phase3/annotations/v0.4-cumulative-1150/record_manifest.jsonl | `9c4fbed9d1237106822c283439f635d345aedf82817a9641239df4c4b9f42283` |

Preflight `se363-split preflight`: đạt — 1.150 bài, 230/nguồn, 33.141 thực thể, 1.627 sự kiện, SHA Silver và annotation khớp kỳ vọng.

## 2. Truy xuất cặp ứng viên rò rỉ

Các tín hiệu (ngưỡng trong `experiments/dataset_split/configs/split_v1.toml`):

- `content_hash` trùng; tiêu đề chuẩn hoá trùng;
- cosine TF-IDF tiêu đề (char_wb 3–5) ≥ 0,55;
- cosine TF-IDF nội dung (word 1–2, min_df=2) ≥ 0,45, hoặc ≥ 0,25 nếu đăng cách nhau ≤ 168 giờ;
- tín hiệu phụ từ annotation: cùng `event_type` và cùng bên tham gia, đăng cách ≤ 72 giờ, cosine nội dung ≥ 0,12.

Không dùng embedding (TF-IDF đã đủ phủ các cặp trùng mà EDA trước đó phát hiện). Không dùng mô hình so khớp sự kiện, không khôi phục Experiment D.

Kết quả: **485 cặp ứng viên** (`leakage_candidates.jsonl`).

## 3. Rà soát thủ công và quyết định

Quyết định nằm trong `leakage_review_decisions.jsonl`, được sinh tái lập từ `experiments/dataset_split/review/review_decisions_v1.py` (ghi lý do cho từng cặp liên kết hoặc không chắc chắn).

| Quan hệ | Số cặp | Nối nhóm? |
|---|---|---|
| exact_duplicate | 1 | có |
| near_duplicate | 4 | có |
| related_distinct | 331 | không |
| same_event | 111 | có |
| uncertain | 5 | không |
| unrelated | 33 | không |

Quy tắc: `same_event` chỉ khi **cùng một sự việc trung tâm** (cùng thương vụ, thông báo, cuộc họp, phiên toạ đàm, buổi lễ, kỳ điều chỉnh giá) là chủ đề chính của cả hai bài. Bài về những người tham gia khác nhau trong cùng lễ trao giải/triển lãm, các phiên giao dịch khác ngày, các giai đoạn chính sách khác nhau (dự thảo so với ban hành) hoặc hệ quả về sau được xếp `related_distinct`. Không nhóm bài chỉ vì cùng công ty hay ngành.

**Giới hạn trung thực của rà soát:** người rà soát là tác tử Claude (LLM), không phải người. Các cặp liên kết và không chắc chắn được đọc tiêu đề, thời điểm đăng và các đoạn mở đầu của cả hai bài, kèm kiểm tra từ khoá trên toàn văn khi phần mở đầu chưa đủ để kết luận (ví dụ cụm toạ đàm ngân hàng 15/12). Phần lớn 364 cặp `related_distinct`/`unrelated` được kết luận từ tiêu đề và đoạn mở đầu, chưa đọc hết toàn văn từng bài. Vì vậy có thể còn sót một số cặp cùng sự kiện; khuyến nghị chủ dự án kiểm tra mẫu.

Các cặp `uncertain` (không nối, được ghi lại): T&T Savan (2 cặp: bài phân tích 3 ngày sau lễ ký), bổ nhiệm NHNN Khu vực 15 so với lễ bổ nhiệm miền Tây Nam bộ cùng ngày (2 cặp), lễ ký cam kết nhà thầu Sun Group so với phóng sự công trường APEC (1 cặp).

## 4. Nhóm rò rỉ

- 60 nhóm có ≥ 2 bài, gồm 144 bài; nhóm lớn nhất 9 bài.
- 1.150 bài thuộc 1066 nhóm (kể cả nhóm một bài).
- Ngưỡng an toàn kích thước thành phần được nâng từ 6 lên 10 sau khi rà soát cụm lớn nhất (9 bài cùng đưa tin toạ đàm “Ngân hàng Việt Nam trong kỷ nguyên mới” ngày 15/12 do Thời báo Ngân hàng tổ chức).
- Các cụm lớn đã kiểm tra: toạ đàm ngân hàng 15/12 (9); lễ trao thoả thuận hàng không tại Miami 13/12 — Vietnam Airlines và Sun PhuQuoc Airways, nối qua một bài tổng hợp cả hai (7); Hội nghị quy hoạch Đà Nẵng 15/12 (4); thoả thuận biocarbon T&T (4); Hội nghị khách hàng Sun Group 2026–2027 (4); đề xuất thuế đất bỏ hoang 0,2% (4).

| Kích thước nhóm | Train | Dev | Test |
|---|---|---|---|
| 2 | 41 | 4 | 5 |
| 3 | 4 | 0 | 0 |
| 4 | 4 | 0 | 0 |
| 7 | 1 | 0 | 0 |
| 9 | 0 | 1 | 0 |

## 5. Phương pháp chia

Seed `3170317`, 20000 vòng leo đồi; gán nguyên nhóm (không bao giờ tách nhóm). Hàm chi phí: độ lệch kích thước so với mục tiêu (trọng số cao nhất), phạt rất lớn nếu một split thiếu nhãn thực thể/loại sự kiện, cộng độ lệch tương đối có trọng số của nguồn, số thực thể theo nhãn, số sự kiện theo loại, bài 0 sự kiện/nhiều sự kiện, tam phân vị độ dài và tháng đăng. 10 bài pilot đã được chủ dự án duyệt được ghim vào Train.

## 6. Thống kê theo split

| Chỉ số | Train | Dev | Test | Tổng |
|---|---|---|---|---|
| Số bài | 920 | 115 | 115 | 1150 |
| — baodautu | 184 | 23 | 23 | 230 |
| — cafef | 184 | 23 | 23 | 230 |
| — thoibaonganhang | 184 | 23 | 23 | 230 |
| — tuoitre | 184 | 23 | 23 | 230 |
| — vnexpress | 184 | 23 | 23 | 230 |
| Thực thể COMPANY | 8731 | 1110 | 1090 | 10931 |
| Thực thể PERSON | 3460 | 426 | 430 | 4316 |
| Thực thể LOCATION | 10295 | 1284 | 1260 | 12839 |
| Thực thể MONEY | 4047 | 494 | 514 | 5055 |
| Tổng thực thể | 26533 | 3314 | 3294 | 33141 |
| Sự kiện business_deal | 230 | 28 | 30 | 288 |
| Sự kiện corporate_change | 64 | 8 | 8 | 80 |
| Sự kiện earnings | 129 | 16 | 16 | 161 |
| Sự kiện legal_regulatory | 246 | 30 | 32 | 308 |
| Sự kiện product_operations | 239 | 29 | 30 | 298 |
| Sự kiện other | 393 | 48 | 51 | 492 |
| Tổng sự kiện | 1301 | 159 | 167 | 1627 |
| Bài 0 sự kiện | 158 | 20 | 20 | 198 |
| Bài ≥ 2 sự kiện | 250 | 33 | 30 | 313 |
| Độ dài nội dung trung vị (ký tự) | 3786 | 3925 | 3657 | 3791 |
| Độ dài min–max | 608–12435 | 848–14266 | 1396–20397 | 608–20397 |
| Ngắn/vừa/dài | 305/308/307 | 38/38/39 | 39/38/38 | 382/384/384 |
| Khoảng ngày đăng | 2026-04-24 → 2026-12-15 | 2026-07-29 → 2026-12-15 | 2026-10-04 → 2026-12-15 | 2026-04-24 → 2026-12-15 |

Ngưỡng tam phân vị độ dài: 3021 và 4736 ký tự. Mọi split có đủ 4 nhãn thực thể và 6 loại sự kiện (missing_coverage = []).

## 7. Kiểm chứng

`se363-split verify` (dựng lại toàn bộ trong bộ nhớ và so byte): **đạt**.

- Không có id trùng giữa các split; mỗi bài được gán đúng một lần (1.150).
- Không nhóm rò rỉ nào vượt qua ranh giới split.
- 10 bài pilot nằm trong Train.
- Tái lập byte-identical với cùng đầu vào và seed.
- SHA Silver và annotation không đổi so với trước khi chạy.
- Test của dataset_split: 10 passed; nlp_core: 21 passed; Ruff sạch.

SHA-256 các tệp đầu ra (cũng có trong `split_manifest.json`):

| Tệp | SHA-256 |
|---|---|
| article_group_mapping.jsonl | `fbf683bedad9d45211872ee9bac192e3098efabd4bfe93726dfc29c5a44cccc2` |
| dev.jsonl | `7b38b4465a8b90f03e9796f3c161538f2d28c71e3622ca18cf5025d3e7375fe9` |
| leakage_groups.jsonl | `34f54ea4fe655be3fcaee8dab31663507b72b8bdba6c36c38954ef4974f62906` |
| split_statistics.json | `029f70d35dded875dee66282024695f191266921decb8ee1fd11240535b5e5a9` |
| test.jsonl | `67b463b802333d6cefecfdd21b3d79361a7f3da55abb450c4dbffea8e4d270d3` |
| train.jsonl | `d0c5354fdb9f690fd53fd9925e93209776a60fbc5b9681b41b4bd7d5daf2ec8d` |
| split_manifest.json | xem SHA256SUMS trong gói ZIP |

## 8. Hạn chế và lưu ý

- Nhãn tham chiếu do LLM sinh; mọi thống kê nhãn ở đây là của nhãn tham chiếu, không phải gold do người kiểm định.
- Độ phủ toàn văn của bài 1–700 chưa được xác minh tới cuối bài (giới hạn đã ghi ở Phase 3.15) — ảnh hưởng cả truy xuất rò rỉ dựa trên nội dung.
- Quyết định rò rỉ do LLM rà soát, phần lớn cặp không liên kết chỉ dựa trên tiêu đề + đoạn mở đầu (xem §3).
- Cụm toạ đàm 9 bài rơi vào Dev: Dev có 8/23 bài thoibaonganhang từ cùng một toạ đàm, làm giảm đa dạng chủ đề của Dev; không chỉnh tay để tránh can thiệp ad hoc.
- Phân bố thời gian lệch mạnh về tháng 10 và 12/2026 (theo cách thu thập); không chia theo thời gian.
- Quyền sử dụng nguồn chưa được xác minh; quyết định trong registry nguồn không thay đổi.
- **Test bị khoá**: không suy luận, đánh giá hay tinh chỉnh trên Test trong các phase phát triển.
