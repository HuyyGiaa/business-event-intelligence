# Experiment A: Model Selection Report

- **Bản gốc máy đọc được:** `experiments/outputs/experiment_a/_final/model_selection_report.json`
  (sha256 `9ac09b8e35e4b404…`). File này nằm trong gitignore và được kèm trong gói review. File markdown này diễn
  giải lại nội dung đó.
- **Quyết định:** trên **Dev**, với `decided_on = "dev"` và `test_seen = false`.
- **Thứ tự thời gian** (UTC, 2026-12-25):

  | Thời điểm | Sự kiện |
  |---|---|
  | 10:30:07 | Run seed 2 cuối cùng (A06) hoàn tất: đã tải về, kiểm tra checksum và verify CPU. |
  | 10:30:26 | A09 (run `20261225T103023Z-nos-374a1980-full`) ghi Model Selection Report. |
  | 10:30:53 | Freeze: `frozen_evaluation_manifest.json` (sha256 `a41fb0dba3d17922…`) ghi lại report này. |
  | 10:30:58 | Tạo Test bundle chỉ chứa văn bản. Chưa có dự đoán Test nào trước thời điểm này. |

## Mục đích

Experiment A là thực nghiệm so sánh các phương pháp Business NER. Report này chỉ xác định mô hình dùng cho các giai
đoạn tiếp theo theo một quy tắc đặt trước; nó không xếp hạng các kiến trúc theo nghĩa khẳng định kiến trúc nào vượt
trội.

## Quy tắc chọn

Quy tắc được chốt ngày 2026-12-25, trước khi có kết quả seed 2. Code: `compare.SELECTION_RULE`. Trong code và JSON
đã freeze, hai vai trò dưới đây mang key `champion` và `runner_up`; tên key được giữ nguyên.

- **Selected Model** (`champion`): run chính thức có strict micro F1 trên Dev cao nhất (eval-v3, 115 bài Dev).
- **Alternative Model** (`runner_up`): run có F1 cao thứ hai.
- **Khi hòa** ở 4 chữ số thập phân: chọn run có strict macro F1 trên Dev cao hơn.
- **Khoảng tin cậy:** CI bootstrap được báo cáo như chỉ báo mô tả độ bất định. CI chồng nhau thì ghi là "không tách
  biệt trên Dev". Đây không phải kiểm định thống kê; chưa làm kiểm định ghép cặp.
- **Test:** không dùng để chọn. Lựa chọn không được xem lại sau khi có kết quả Test.

**Run chính thức**
- A01, A02, A03, A04, A06: run seed 2, cố định theo chính sách, không chọn seed theo điểm.
- A00, A05, A07: run Dev đã được kiểm chứng.
- A08: adapter seed 319, đã merge lại và khớp sha256 từng byte.

## Xếp hạng trên Dev

| Hạng | ID | Mô hình | Run | Strict micro F1 | CI 95% | Strict macro F1 |
|---|---|---|---|---|---|---|
| 1 | A06 | GLiNER fine-tuned | `20261225T091335Z-s2-7a45f4f5-full` | **0,9637** | 0,9534–0,9730 | 0,9696 |
| 2 | A03 | PhoBERT-CRF | `20261225T091332Z-s2-0767f0e9-full` | **0,9630** | 0,9509–0,9731 | 0,9683 |
| 3 | A02 | PhoBERT-softmax | `20261225T093246Z-s2-bcee54f3-full` | 0,9554 | 0,9438–0,9651 | 0,9606 |
| 4 | A04 | XLM-R-softmax | `20261225T093735Z-s2-5e167ff9-full` | 0,9522 | 0,9385–0,9644 | 0,9625 |
| 5 | A01 | BiLSTM-CRF | `20261225T091654Z-s2-8074e52c-full` | 0,8709 | 0,8459–0,8923 | 0,8848 |
| 6 | A08 | Qwen3-4B QLoRA | `20261224T143632Z-s319-24767fe6-full` | 0,8013 | 0,7723–0,8273 | 0,8235 |
| 7 | A05 | GLiNER zero-shot | `20261224T150523Z-nos-e07fc212-full` | 0,6509 | 0,5889–0,7020 | 0,6130 |
| 8 | A07 | Qwen3-4B few-shot | `20261224T142407Z-s318-48c84cb4-full` | 0,5492 | 0,4817–0,6103 | 0,4611 |
| 9 | A00 | Qwen3-4B zero-shot | `20261224T110952Z-nos-1427acfc-full` | 0,5004 | 0,4374–0,5566 | 0,4156 |

## Kết quả

- **Selected Model: A06 GLiNER fine-tuned.** Được chọn để dùng trong các giai đoạn tiếp theo vì đạt Dev strict micro
  F1 cao nhất theo tiêu chí đã thống nhất.
- **Alternative Model: A03 PhoBERT-CRF.** Phương án thay thế có hiệu năng tương đương về mặt thực tiễn trong phạm vi
  thực nghiệm hiện tại.
- **Chênh lệch:** +0,0007 F1. `separable_on_dev_by_bootstrap_ci = false`: hai CI chồng nhau gần như hoàn toàn.
  A06 được chọn theo quy tắc, không phải vì Dev chứng minh A06 tốt hơn A03.
- A02 và A04 cũng nằm trong cùng dải (0,952–0,955, CI chồng lấn với A06 và A03).

## Sau Test (chỉ ghi nhận, không thay đổi lựa chọn)

- A06 đạt 0,9638 trên Test, A03 đạt 0,9539. Chênh lệch này cũng nằm trong độ rộng CI và không làm thay đổi lựa chọn.
- Notebook A09 kiểm tra lại mỗi lần chạy rằng report vẫn khớp với kết quả Dev hiện tại. Lần chạy sau Test
  (`20261225T111717Z-nos-374a1980-full`) cho kết quả khớp: True.
