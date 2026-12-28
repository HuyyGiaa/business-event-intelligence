# Experiment B: biểu đồ cuối (PNG 300 DPI + SVG + CSV dữ liệu)

| File | Nội dung | Nhận xét |
|---|---|---|
| `figures/final01_dev_11_configurations` | Typed F1 + CI95 trên Dev của 11 cấu hình | B06 (0,496) là hệ cao nhất; B09 trùng hệt B06. Không hệ prompting nào vượt 0,32. |
| `figures/final03_test_prf` | Typed P/R/F1 trên Test của B00, B03, B06 | B06 đạt typed F1 0.468 trên Test, so với 0.246 (B03) và 0.206 (B00). Precision của B06 vẫn cao hơn recall. |
| `figures/final02_dev_vs_test` | Typed F1 + CI95 trên Dev và Test của ba hệ | Typed F1 thay đổi từ Dev sang Test: B00 -0.044, B03 -0.070, B06 -0.028. Điểm Test nằm ngoài CI95 Dev của: B03 (CI Dev và CI Test vẫn chồng lấn). Thứ hạng giữ nguyên. |
| `figures/final06_improvement_vs_baseline` | ΔF1 so với B00 với CI paired, Dev và Test | Trên Test, B06 − B00 = +0.262 [+0.183; +0.348]; B03 − B00 = +0.040 [-0.019; +0.102]. |
| `figures/final04_test_per_type_f1` | Typed F1 theo loại trên Test | B06 cao nhất ở 5/6 loại trên Test. F1 của B06 thấp nhất ở `product_operations` (0.28), cao nhất ở `earnings` (0.77). |
| `figures/final05_participant_evidence` | Participant và evidence metrics của ba hệ, Dev và Test | Grounding nguyên văn của B06: Dev 98.0%, Test 97.5%; B03 trên Test 61.8%. Participant end-to-end phụ thuộc vào việc phát hiện đúng sự kiện. |
| `figures/final07_experiment_b_cost` | Chi phí Vast.ai thực tế theo giai đoạn | Tổng 4.442 USD (credit 5.4324 → 0.9905), không nạp thêm; B05-R chiếm phần lớn do phí băng thông. |
