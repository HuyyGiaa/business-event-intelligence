# Experiment A — Hyperparameter huấn luyện (A01, A02, A03, A04, A06, A08)

Nguồn: `experiments/experiment_a/configs/*.toml`, profile `full`. Profile `smoke` (CPU) và `gpu_smoke` (GPU, checkpoint
thật) chỉ giới hạn số bài/bước, không đổi siêu tham số mô hình. Mọi run ghi config đã resolve và sha256 của nó trong
`config.json` / `run_manifest.json`. Seed 319 cho mọi thực nghiệm (nhiều seed: đổi `training.seed`, mỗi seed là một run mới).

## 1. Bảng tổng hợp

| | A01 BiLSTM-CRF | A02 PhoBERT-softmax | A03 PhoBERT-CRF | A04 XLM-R-softmax | A06 GLiNER fine-tuned | A08 Qwen3-4B QLoRA |
|---|---|---|---|---|---|---|
| Checkpoint | — (khởi tạo ngẫu nhiên) | `vinai/phobert-base` @ `ce23bbd9` | = A02 | `FacebookAI/xlm-roberta-base` @ `e73636d4` | `urchade/gliner_multi-v2.1` @ `443d26d6` (sha256 file được kiểm) | `Qwen/Qwen3-4B` @ `1cfa9a72` |
| Đơn vị huấn luyện | trường (`title` / `clean_content`) | window ≤ 256 token | = A02 | window ≤ 512 token | window ≤ 384 từ (≤ 512 subword gồm prompt) | 1 chunk A0 (prompt + câu trả lời JSON) |
| Số mẫu Train / Dev (đo) | 1.840 / 230 trường | 4.395 / 573 window | = A02 | 3.657 / 472 window | 5.633 / 739 window | 1.026 / 134 chunk |
| Tách từ / tokenizer | regex GLiNER | VnCoreNLP + tách dấu câu mép; BPE PhoBERT | = A02 | regex GLiNER; SentencePiece | regex GLiNER; mDeBERTa-v3 SPM | tokenizer Qwen3 |
| Overlap window | — (không cắt) | 32 từ | = A02 | 64 từ | 32 từ | chunk A00: 200 token |
| Head / output | linear + CRF (9 tag BIO) | dropout 0,1 + linear + softmax | dropout 0,1 + linear + **CRF** | dropout 0,1 + linear + softmax | lớp span/prompt của GLiNER | LM head (sinh JSON) |
| Loss | CRF NLL / từ | cross-entropy (subword đầu mỗi từ) | CRF NLL / từ | cross-entropy | loss span của GLiNER | CE next-token, chỉ token câu trả lời |
| Optimizer | AdamW | AdamW | = A02 | AdamW | AdamW | AdamW |
| LR (encoder / backbone) | 1e-3 (toàn mô hình) | 3e-5 | 3e-5 | 3e-5 | 1e-5 | 2e-4 (chỉ LoRA) |
| LR head | — | 1e-3 | 1e-3 (linear + chuyển tag CRF) | 1e-3 | 5e-5 | — |
| Weight decay | 0 | 0,01 (không áp cho bias/LayerNorm) | = A02 | 0,01 | 0,01 | 0 |
| Warm-up / lịch LR | không warm-up, giảm tuyến tính từ bước đầu | 10% bước, rồi giảm tuyến tính | = A02 | 10%, tuyến tính | 10%, tuyến tính | 5%, tuyến tính |
| Batch × grad accum (hiệu dụng) | 16 × 1 (16 trường) | 16 × 1 (16 window) | = A02 | 8 × 2 (16 window) | 8 × 1 (8 window) | 1 × 16 (16 chunk) |
| Bước tối ưu / epoch (≈) | 115 | 275 | 275 | 229 | 705 | 65 |
| Epoch tối đa | 50 | 20 | 20 | 20 | 10 | 2 |
| Early stopping | patience 8 | patience 4 | patience 4 | patience 4 | patience 3 | patience 1 |
| Chọn checkpoint | Dev strict micro F1 (eval-v3) | Dev strict micro F1 | = A02 | Dev strict micro F1 | Dev strict micro F1 (ngưỡng 0,5) | **Dev loss** |
| Gradient clipping | 5,0 | 1,0 | 1,0 | 1,0 | 1,0 | 1,0 |
| Precision | FP32 | BF16 autocast | BF16 | BF16 | BF16 | NF4 base + BF16 compute |
| Gradient checkpointing | không | không | không | không | không | có |
| Dropout | 0,5 (+ word dropout 0,05) | 0,1 (head) + dropout của PhoBERT | = A02 | 0,1 + của XLM-R | của GLiNER | LoRA dropout 0,05 |
| Riêng | emb 200, BiLSTM 1 lớp × 256/hướng, vocab Train `min_freq` 2, chữ số → 0 | `max_length` 256 | **chỉ khác A02 ở head** | `max_length` 512 | 4 prompt nhãn cố định, `max_width` 12 từ | r 16, α 32, 7 projection; n_ctx 8192 |
| Eval batch | — | 64 | 64 | 32 | 8 | vLLM như A00 |
| Ngân sách VRAM preflight | 22 GiB | 22 GiB | 22 GiB | 22 GiB | 22 GiB | 22 GiB |

Ghi chú chung:
- Mỗi epoch: train → Dev loss → dự đoán Dev → eval-v3 (A01–A06); A08 chỉ tính Dev loss mỗi epoch, sinh Dev một lần
  sau khi merge adapter được chọn. Lịch LR tính trên số bước của `epochs` tối đa; early stopping dừng sớm hơn.
- Checkpoint `last.pt` mỗi epoch (resume), `best.pt` khi tiêu chí chọn cải thiện; cuối run nạp lại `best.pt` để dự đoán.
- Không tinh chỉnh siêu tham số trên Dev ngoài early stopping/chọn checkpoint đã nêu; Test không được dùng.

## 2. Cơ sở lựa chọn

**A01 BiLSTM-CRF.** Theo cấu hình kinh điển của Lample et al. (2016) / Ma & Hovy (2016): embedding 100–300 chiều,
LSTM 100–300 đơn vị/hướng, dropout 0,5, clipping 5. LR 1e-3 với Adam là mặc định ổn định cho mô hình nhỏ học từ đầu
(SGD 0,01–0,015 trong bài gốc cần lịch giảm thủ công). Mô hình từ đầu hội tụ chậm hơn → 50 epoch, patience 8. Batch
16 trường (trường `clean_content` dài, ~1.000 từ) cân bằng giữa số bước cập nhật và ổn định gradient. Không cắt chuỗi
vì LSTM không giới hạn độ dài. FP32 vì mô hình nhỏ và CRF nhạy với độ chính xác số; chi phí không đáng kể.

**A02/A03 PhoBERT.** LR 3e-5 nằm trong dải 1e-5–5e-5 khuyến nghị cho fine-tune BERT/RoBERTa-base (Devlin et al. 2019;
PhoBERT fine-tune NER dùng 5e-5 / 1e-5 tùy tác vụ); head khởi tạo ngẫu nhiên học nhanh hơn với 1e-3 (tách nhóm tham số
là thực hành phổ biến với CRF trên BERT, vì ma trận chuyển cần LR lớn hơn encoder). Warm-up 10% + giảm tuyến tính,
weight decay 0,01, clipping 1,0 là thiết lập chuẩn của RoBERTa. `max_length` 256 là giới hạn vật lý của PhoBERT
(max_position 258); window chồng 32 từ để từ gần mép luôn có ngữ cảnh ở window khác. 20 epoch với patience 4: tập nhỏ
(920 bài) thường đạt đỉnh sau 5–10 epoch; patience 4 tránh dừng do dao động. Batch 16 vừa VRAM thoải mái ở BF16.
**Ablation CRF:** A03 dùng chính xác cùng config (kiểm bằng test `test_a02_a03_differ_only_in_head` trên cả 3 profile);
khác biệt duy nhất là head/objective/giải mã. `head_lr` áp cho linear head ở cả hai và cho ma trận chuyển CRF ở A03;
loss CRF lấy trung bình theo từ để cùng thang với cross-entropy, nên cùng LR có ý nghĩa.

**A04 XLM-R.** Cùng dải LR, warm-up, decay như A02 để so sánh encoder công bằng. `max_length` 512 là giới hạn của
XLM-R; batch 8 × accum 2 giữ batch hiệu dụng 16 window như A02 trong khi window dài gấp đôi (VRAM). Overlap 64 từ
(tương đương tỷ lệ ngữ cảnh của A02 với window dài hơn).

**A06 GLiNER.** LR lấy đúng từ config gốc của checkpoint (`lr_encoder` 1e-5, `lr_others` 5e-5) — giá trị mà tác giả
dùng để huấn luyện chính mô hình này; LR lớn hơn dễ phá tri thức zero-shot. Batch 8 window × 384 từ (giới hạn
`max_len` của checkpoint) vì GLiNER chấm điểm mọi span ≤ 12 từ (384 × 12 ứng viên/window) — tốn bộ nhớ hơn token
classification. 10 epoch, patience 3: mô hình đã pretrained cho NER nên hội tụ nhanh. Ngưỡng 0,5 và prompt giữ như A05
để cô lập tác động của fine-tuning.

**A08 Qwen3 QLoRA.** Theo QLoRA (Dettmers et al. 2023): NF4 + double quantization + BF16 compute, LoRA trên mọi lớp
tuyến tính (q/k/v/o/gate/up/down) cho chất lượng gần full fine-tune; LR 2e-4 là giá trị bài báo dùng cho mô hình
7B–13B; r 16 / α 32 (tỷ lệ α/r = 2) là cấu hình phổ biến cho tác vụ trích xuất có cấu trúc, đủ dung lượng mà ít tham
số (≈33M ≈ 0,8% của 4,02B, ước tính từ kích thước ma trận; số đo ghi trong `model_info.json`). Batch 1 × accum 16 vì
mỗi mẫu dài 4–5,7k token; gradient checkpointing để vừa 24 GB. 2 epoch: 1.026 mẫu, LLM lớn dễ overfit nhanh định dạng
đầu ra; chọn theo Dev loss mỗi epoch (patience 1) vì sinh trên Dev tốn kém và loss là proxy hợp lý khi định dạng cố
định. n_ctx 8192 và chunking giống hệt A00 để mẫu huấn luyện trùng phân phối với lúc suy luận.

## 3. A08 chi tiết

| Mục | Giá trị |
|---|---|
| LoRA rank / alpha / dropout | r = 16, α = 32, dropout 0,05, bias `none`, task `CAUSAL_LM` |
| Target modules | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj` (cả 36 lớp) |
| Tham số trainable (ước tính) | 16 × Σ(in+out) × 36 lớp = 33.030.144; base đóng băng |
| Quantization | bitsandbytes 0.51.0: `load_in_4bit`, `bnb_4bit_quant_type="nf4"`, `bnb_4bit_use_double_quant=True`, `bnb_4bit_compute_dtype=bfloat16`; `prepare_model_for_kbit_training` (gradient checkpointing bật) |
| Định dạng mẫu | prompt A0 v1 render đúng như A00: `<|im_start|>system … <|im_end|>`, user message (title + chunk), `<|im_start|>assistant\n<think>\n\n</think>\n\n` (non-thinking) |
| Loss masking | nhãn −100 cho toàn bộ prompt (system, user, tiền tố assistant và khối think rỗng) và padding; loss chỉ trên JSON câu trả lời + `<|im_end|>` |
| Target | `{"entities": [{"text","label","field"}]}` — mỗi bộ (text, label, field) của gold trong chunk một lần, thứ tự theo vị trí |
| Mẫu quá dài | lỗi (không cắt); ví dụ dài nhất trong A00 là 5.062 token prompt (< 8192) |
| Chọn checkpoint | Dev loss (134 chunk Dev) sau mỗi epoch; lưu riêng adapter (`best.pt` chỉ chứa trọng số LoRA); patience 1 |
| Sau train | merge adapter được chọn vào base BF16 → `checkpoints/merged_model` (sha256 từng file ghi vào config vLLM của run) → sinh Dev bằng pipeline vLLM của A00 (cùng sampling, constrained JSON, `max_tokens`) |

## 4. Kiểm tra đã thực hiện cho đợt chạy GPU

- **A02 ≡ A03 trừ head:** test tự động so sánh config đã resolve của hai thực nghiệm trên `smoke`, `gpu_smoke`, `full`.
- **A05 dùng checkpoint gốc:** `load_gliner` đối chiếu sha256 của `model.safetensors`
  (`2100142f…a199`) và `gliner_config.json` (`e25f61d9…3017`) với bản phát hành ở revision đã ghim mỗi lần nạp, từ chối
  nếu khác (test `test_gliner_checkpoint_digest_mismatch_is_refused`); digest ghi vào `metrics/model_info.json`. A06 chỉ
  lưu trọng số fine-tune trong `checkpoints/` của run A06, không ghi vào cache Hugging Face. Trên lịch mới A05 cũng chạy
  **trước** A06 trên cùng instance.
- **Reference Dev không bị adapter cắt bớt:** eval-v3 nhận `dataset.references` (annotation gốc), không nhận nhãn đã
  qua adapter; span không align được vẫn là gold và bị tính FN nếu không dự đoán đúng (test
  `test_unalignable_gold_span_is_kept_as_reference_and_counted_as_miss`).
