# Phase 3.19 — Báo cáo EDA nâng cao và phân tích lỗi baseline

> **Bản công khai (2026-12-28).** Bản gốc nằm ở `data/phase3/eda/advanced/ADVANCED_EDA_AND_ERROR_ANALYSIS_REPORT_vi.md` (thư mục `data/` chỉ có ở máy local, không đưa lên GitHub), sha256 `ab3e1b51a1e22b71851b7d1b740602cc95adc0062258e15e62be744e5124ddc0`. Nội dung bên dưới giữ nguyên từng chữ so với bản gốc. Bản này chỉ thêm ghi chú và đính chính, và không chứa văn bản bài báo. Các đường dẫn `data/phase3/...` nhắc tới trong báo cáo trỏ tới artifact local (dataset, annotation, prediction); các artifact này không được công khai.
>
> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.
>
> Nhận định về các ca định tính ("của LLM agent") không thuộc phạm vi đính chính và giữ nguyên.

- **Phạm vi:** dữ liệu Train (920 bài) và Dev (115 bài) của split v1. Annotation `v0.4-cumulative-1150`. Baseline Phase 3.18 trên Dev, đánh giá bằng eval-v3.
- **Test:** không đọc nội dung, không đọc nhãn.
- **Những gì không làm:** không chạy inference, không thuê GPU, không sửa dữ liệu hay evaluator.
- **Về nhãn:** reference là nhãn do LLM sinh, chưa được người kiểm định. Mọi điểm số chỉ là sơ bộ.
- **Về ca định tính:** nhận định là của LLM agent, không phải của người.
- **Nguồn số liệu:** mọi con số dưới đây lấy từ bảng và summary do notebook sinh ra (`summaries/*.json`, `tables/`). Notebook tự kiểm tra rằng metric tính lại khớp với baseline đã lưu.

## 1. Tóm tắt điều hành

1. **Dev đại diện tốt cho Train.** Phân bố nguồn, độ dài, mật độ entity và sự kiện giữa hai tập không khác biệt có ý nghĩa: χ² p = 1,0; p của kiểm định KS nhỏ nhất trong 6 biến là 0,47. Khác biệt lớn nằm giữa các nguồn với nhau.
2. **NER (A0) bị giới hạn bởi recall, không phải precision.** Strict F1 = 0,500 [0,437; 0,557], P 0,645, R 0,409, số FN gấp 2,6 lần số FP.
   - 62,3% nhóm (bài, form, nhãn) bị mô hình bỏ hoàn toàn. Các form bị bỏ này gây ra **89,6% FN**.
   - Nguyên nhân gốc là pipeline "liệt kê form rồi gán nhãn": quên một form thì mất mọi lần xuất hiện của form đó.
3. **PERSON (F1 0,164) và MONEY (F1 0,400) thấp vì các lý do khác nhau:**
   - **PERSON:** tên một từ (chỉ họ hoặc chỉ tên) gần như không được tìm thấy (recall ≈ 0,01). 25% FN PERSON là dạng rút gọn của một tên mà mô hình đã dự đoán trong cùng bài.
   - **MONEY:** cả 145 dự đoán là "số + đơn vị tiền" đều đúng. Toàn bộ 90 FP là phần trăm hoặc số lượng không phải tiền.
4. **"Việt Nam" là form bị bỏ nhiều nhất:** recall 22% trên 350 mention ở Dev. FP của COMPANY và LOCATION tập trung ở cơ quan nhà nước, hiệp hội và chỉ số (lần lượt 24% và 36% số FP).
5. **Sự kiện (B0) bị giới hạn ở khâu detection.** Typed F1 = 0,250 [0,187; 0,316]; detection F1 = 0,331.
   - Khi sự kiện đã được ghép, loại đúng 74% và evidence gần như trùng hoàn toàn.
   - **Không có near-miss nào**, nên threshold 0,5 không phải nguyên nhân.
   - 65% dự đoán thừa có evidence hợp lệ nhưng không chạm sự kiện reference nào.
   - `other` chiếm 37% typed FN và 35% typed FP.
6. **Giới hạn của việc ghép chỉ dựa trên evidence.** Trong 20 ứng viên được review, 9 là cùng một sự kiện nhưng không ghép được, vì evidence khác nhau, bị viết lại hoặc bị gộp. Đây là ứng viên cần kiểm chứng trên Train, không phải lý do để sửa evaluator.
7. **Về hệ thống:** chi phí sinh ≈ 0,13 USD cho 1.000 bài (A0 + B0) ở giá 0,461 USD/giờ. Một chunk A0 bị cắt (truncation), không có OOM. Chất lượng, không phải chi phí, mới là ràng buộc chính.

## 2. Phát hiện về dataset (notebook 02)

- **Quy mô:** 29.847 entity mention và 1.460 sự kiện trên 1.035 bài.
- **Cân bằng nhãn:** tỷ lệ nhãn nhiều nhất / ít nhất là 2,98 (LOCATION > COMPANY > MONEY > PERSON).
- **Đuôi dài khác nhau theo nhãn:**

  | Nhãn | Singleton | Ghi chú |
  |---|---|---|
  | MONEY | 80% | gần như mỗi số tiền chỉ xuất hiện một lần |
  | LOCATION | — | tập trung cao: top-10% form chiếm 79% mention, Gini 0,83 |
  | PERSON | 61% | — |
  | COMPANY | 58% | — |

- **Chồng lấn Train–Dev theo surface form (cùng nhãn):** tỷ lệ form ở Dev chưa gặp ở Train là PERSON 65%, MONEY 70%, COMPANY 56%, LOCATION 25%.
  - Tính theo mention, 92,5% mention LOCATION ở Dev đã có form xuất hiện ở Train.
  - Đây chỉ là chồng lấn bề mặt, không phải đồng nhất ngữ nghĩa, vì chưa có entity linking.
- **Số sự kiện mỗi bài:** 17% bài không có sự kiện, 54–56% có đúng 1, 27–29% có từ 2 trở lên.
  - `other` là loại lớn nhất (30%).
  - Không có participant: 74% sự kiện legal_regulatory và 49% sự kiện `other`.
  - Evidence thường nằm ở đầu bài. Toàn bộ 1.978 excerpt đều ground được nguyên văn.
- **Tương quan:** mật độ entity và mật độ sự kiện tương quan ρ = 0,53. Đây là tương quan, không phải nhân quả. Chỉ 29% số COMPANY form phân biệt là participant của sự kiện.
- **Theo nguồn:** CafeF dày đặc thực thể và sự kiện nhất. Thời báo Ngân hàng và Báo Đầu tư có bài dài hơn nhưng thưa hơn.

## 3. Phát hiện về NER (notebook 03)

- **Taxonomy:** các loại lỗi loại trừ nhau trong từng phía (reference hoặc prediction).
  - FN: 1.746 `no_overlap`, 141 boundary, 44 label + boundary, 28 label.
  - FP: 548 `no_overlap`, 126 boundary, 45 label + boundary, 28 label.
  - Bị loại **trước** khi chấm, nên không tính là FP: 144 chuỗi ungrounded, 76 bản trùng, 99 xung đột chồng lấn.
  - Pipeline: 1 bài thất bại do truncation (44 mention reference thành FN); 41 mention nằm ngoài mọi cửa sổ chunk thành công.
- **Slice:**
  - F1 giảm ở tertile token dài nhất (0,409) và ở bài có 2 chunk (0,333).
  - Recall ở title là 0,235, so với 0,416 ở content.
  - Bài thưa thực thể có kết quả kém nhất.
  - Form đã gặp ở Train có precision 0,96 nhưng recall không cao hơn form chưa gặp. Vì vậy vấn đề là liệt kê thiếu, không phải thiếu kiến thức.
- **Nhầm nhãn hiếm:** chủ yếu LOCATION bị dự đoán thành COMPANY (23 trường hợp).
- **35 ca định tính (đủ 5 nguồn):** 30 lỗi mô hình, 3 lỗi pipeline, 2 không chắc chắn. Lỗi pipeline gồm tên rút gọn không được gán nhãn, và "ông" viết thường làm căn chỉnh thất bại.

## 4. Phát hiện về sự kiện (notebook 04)

- **Missing và spurious:** 106 sự kiện bị bỏ. 108 dự đoán thừa, gồm:
  - 70 có evidence ground được nhưng không chạm sự kiện reference nào;
  - 23 nằm trong bài reference không có sự kiện;
  - 13 có evidence không ground được;
  - 2 là bản lặp (redundant).
- **Sai loại và participant:**
  - 14 cặp sai loại, phân tán; lặp lại nhiều nhất là `other` → product_operations.
  - 24 cặp đúng loại nhưng participant lệch. Nguyên nhân chủ yếu: tên công ty có trong câu nhưng không phải participant (18), biến thể tên (9 + 9), participant thuộc sự kiện khác (8).
  - 4 dự đoán gộp từ 2 sự kiện reference trở lên.
- **Slice:**
  - Recall 0,40 ở bài có 1 sự kiện, giảm còn 0,25 ở bài có từ 3 sự kiện.
  - Sự kiện có từ 2 participant được tìm thấy tốt hơn nhiều.
  - Evidence dài được ghép tốt hơn: recall 0,51 so với 0,15 ở evidence ngắn. Một phần có thể do chính cơ chế ghép.
- **Kiểm toán ghép sự kiện:**
  - (a) Cùng sự kiện nhưng evidence khác: 9 trên 20 ứng viên được review (4 khác câu, 3 evidence viết lại, 2 gộp).
  - (b) Hai sự kiện reference khác nhau dùng chung evidence: 0 trên Dev, 3 cặp trên Train.
  - (c) Đúng sự kiện nhưng sai loại: 14.
  - (d) Đúng sự kiện nhưng thiếu participant: 16 cặp.
  - (e) Dự đoán có thể hợp lệ mà reference không có: nằm trong 8 ca `uncertain`.
- **`other`:** F1 0,085. Rất không đồng nhất: nhóm cue thị trường, hội nghị và giải thưởng, cùng 22% không khớp cue nào. Taxonomy giữ nguyên.
- **42 ca định tính:** 31 lỗi mô hình, 8 không chắc chắn, 2 do giới hạn evaluator, 1 lỗi pipeline.

## 5. Phát hiện về hệ thống (notebook 05)

**Độ trễ.** Độ trễ request (tính từ khi vào hàng đợi đến token cuối):

| Tác vụ | P50 | P95 | P99 (chỉ mô tả) |
|---|---|---|---|
| A0 | 12,3 s | 18,7 s | 25,0 s |
| B0 | 7,6 s | 12,1 s | 13,9 s |

Lưu ý khi đọc số này:
- Phần lớn độ trễ là thời gian chờ trong batch (batch 64 request); không đọc như độ trễ phục vụ trực tuyến.
- Độ trễ request đi theo số token sinh ra (ρ 0,86–0,91), không theo độ dài prompt.
- Ba loại độ trễ request, bài và batch được tính và báo cáo riêng.

**Độ tin cậy:**
- A0: thành công 99,1%, JSON hợp lệ 99,25%, coverage 99,46%.
- B0: 100% ở cả ba chỉ số.

**Tài nguyên GPU:**
- VRAM đỉnh 20.754 MiB. Đây là phần vLLM đặt trước, không phải nhu cầu thực.
- GPU utilization trung bình 62%.

**Chi phí:** 0,128 USD cho 1.000 bài nếu chỉ tính thời gian sinh; 0,168 USD nếu tính cả thời gian nạp model.

**Hạn chế:** đây là một lần chạy duy nhất với 2–3 batch mỗi tác vụ. Không rút ra kết luận nào về khả năng mở rộng hay SLO.

## 6. Vấn đề đã kiểm tra

- **Kiểm tra máy — tất cả đều sạch:**
  - không có span chồng lấn;
  - không có mention trùng;
  - không có participant nằm ngoài COMPANY mention;
  - không có evidence không ground được.
- **Ứng viên cần người xem** (`annotation_issue_candidates.csv`), không phải lỗi đã xác minh:
  - 206 lần một chuỗi đã gán nhãn xuất hiện lại mà không có nhãn. Review 36 ca (có seed): 26 là loại trừ đúng guideline, 8 nghi bỏ sót (ví dụ "Mỹ" trong "Tổng thống Mỹ"), 2 không chắc.
  - 9 span COMPANY kết thúc bằng dấu chấm của hậu tố pháp lý.
  - 25 form mang từ 2 nhãn trở lên.
  - 3 cặp sự kiện có evidence chồng lấn từ 0,5 trở lên.
  - Lưu ý: guideline v0.3 chỉ quy định chi tiết quy tắc biên cho COMPANY.
- **Ứng viên về evaluator và pipeline** (`evaluator_issue_candidates.csv`):
  - danh xưng ở PERSON khi so khớp strict;
  - căn chỉnh phân biệt hoa/thường;
  - ghép sự kiện chỉ dựa trên evidence;
  - evidence bị viết lại;
  - sự kiện bị gộp;
  - biến thể tên participant.
  - Threshold được xác nhận không cần đổi. Mọi đề xuất chỉ là chỉ số chẩn đoán và phải kiểm chứng trên Train.

## 7. Hạn chế

- Reference do LLM gán. Một phần "lỗi mô hình" có thể là lỗi nhãn.
- Dev chỉ có 115 bài (23 bài mỗi nguồn), nên CI theo nguồn và theo slice rất rộng.
- Nhiều phân loại là heuristic: danh xưng, loại MONEY, cơ quan nhà nước, alias, cue của `other`.
- Ca định tính lấy mẫu có seed với cỡ mẫu nhỏ, và do LLM agent đánh giá. Không dùng để ước lượng tỷ lệ cho toàn Dev.
- Mọi phát hiện từ Dev chỉ dùng để **sinh giả thuyết**. Kiểm chứng phương pháp phải làm trên Train (CV) để tránh overfit Dev.

## 8. Giả thuyết ưu tiên

Xem đầy đủ trong `research_hypotheses.csv` (13 giả thuyết).

**Ưu tiên cao:**
- **H-A1:** recall ở cấp form (liệt kê đầy đủ, hoặc gán nhãn token).
- **H-A2:** mở rộng alias cho PERSON.
- **H-A3:** gazetteer từ Train và quy tắc cho "Việt Nam".
- **H-A4:** bộ trích MONEY dựa trên mẫu "số + đơn vị tiền", có lọc phần trăm.
- **H-B1:** lỗi sự kiện là lỗi detection, nên ưu tiên cải thiện việc chọn sự kiện thay vì tinh chỉnh evaluator.
- **H-B2:** giảm FP từ bối cảnh, ý kiến và triển vọng bằng quy tắc A1 chặt hơn và một bước kiểm tra lại.

**Ưu tiên trung bình:** H-A5, H-A6, H-B3 đến H-B6, H-D1.

## 9. Hướng đề xuất cho Experiment A/B

Phần này **chưa chọn** mô hình hay phương pháp cuối cùng.

**Experiment A (NER):** so sánh trên Train CV các hướng sau:
- (i) prompt tăng recall, ví dụ hai lượt;
- (ii) hậu xử lý xác định: alias, bỏ danh xưng, lọc phần trăm, lọc cơ quan nhà nước;
- (iii) kết hợp với tài nguyên từ Train: gazetteer và quy tắc MONEY;
- (iv) mô hình gán nhãn token được fine-tune.

**Experiment B (sự kiện):** so sánh các hướng sau:
- quy tắc A1 chặt hơn và ví dụ phủ định;
- trích theo đoạn rồi gộp;
- evidence chép nguyên văn hoặc trả về chỉ số câu;
- dùng output NER làm tập ứng viên participant;
- ví dụ cho từng nhóm con của `other`.

**Đánh giá:** giữ eval-v3 làm thước đo chính. Các biến thể ghép sự kiện chỉ là chẩn đoán, và phải được kiểm chứng trên Train.

**Cần owner quyết định:**
- quy ước cho các ca nghi vấn của nhãn;
- có tách `other` thành chỉ số phụ hay không.
