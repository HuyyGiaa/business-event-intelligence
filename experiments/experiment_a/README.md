# Experiment A: Business NER (A00–A09)

> **Đính chính nguồn gốc nhãn (2026-12-28).** Owner xác nhận đã tự rà soát và sửa toàn bộ 1.150 bài của bộ nhãn v0.4-cumulative-1150. Nhãn tham chiếu vì vậy là **nhãn do người (owner) gán và duyệt**, không phải prelabel LLM chưa qua kiểm tra như các mô tả cũ bên dưới. Nhãn ban đầu được tạo với sự hỗ trợ của LLM; `record_manifest.jsonl` vẫn ghi `review_status = LLM_PRELABEL_NOT_HUMAN_REVIEWED` vì được tạo trước lần rà soát của owner và được giữ nguyên như artifact lịch sử (checksum không đổi). Bộ nhãn do **một người** gán: chưa có annotator thứ hai kiểm định độc lập, chưa có adjudication và **chưa đo inter-annotator agreement**. Các câu cũ mô tả nhãn là "prelabel do LLM sinh", và các nhận định về nhiễu hay thiên lệch nhãn dựa trên giả định đó, được giữ lại để truy vết và cần đọc theo đính chính này.

## Status: COMPLETE (2026-12-25)

| Item | State |
|---|---|
| Methods | 9 methods, A00–A08: Qwen3-4B zero-shot, BiLSTM-CRF, PhoBERT-softmax, PhoBERT-CRF, XLM-R-softmax, GLiNER zero-shot, GLiNER fine-tuned, Qwen3-4B few-shot, Qwen3-4B QLoRA |
| Comparison | A09 Model Comparison (15 sections, every figure with its CSV) |
| Selected Model | **A06 GLiNER fine-tuned**: highest Dev strict micro F1 under the pre-registered rule (Dev 0.9637, Test 0.9638) |
| Alternative Model | **A03 PhoBERT-CRF**: practically equivalent within this experiment (Dev 0.9630, Test 0.9539) |
| Selection | Decided on Dev before Test; frozen evaluation manifest written before any Test prediction |
| Dev/Test results | All 9 methods, in `docs/EXPERIMENT_A_FINAL_REPORT_vi.md` (sections 8 and 9) |
| Model artifacts | Preserved locally under `experiments/model_artifacts/experiment_a/` (gitignored, checksummed, reload-verified) |
| GPU cost | 5.23 USD on Vast.ai in total (final campaign 1.80 USD); no instance left running |
| Deferred | Comparative Error Analysis, after Experiment B; all predictions and error records are kept locally for it |

The code and JSON keep the keys `champion` / `runner_up` for the Selected / Alternative Model, so that the frozen
files stay unchanged. Most reference annotations are LLM prelabels that have not been fully verified by human experts.

| Report | Location |
|---|---|
| Final report | `docs/EXPERIMENT_A_FINAL_REPORT_vi.md` |
| Model Selection Report | `docs/EXPERIMENT_A_MODEL_SELECTION_REPORT_vi.md` |

## Overview

The task is Business NER over `title` and `clean_content`, with four labels: `COMPANY`, `PERSON`, `LOCATION` and `MONEY`.

- **Canonical output:** `{field, start, end, text, label}`, using zero-based, half-open character offsets.
- **Data:** split v1, Train 920 / Dev 115 / Test 115. Test stayed locked until the frozen evaluation manifest was
  written; after that only the `test-*` commands read it, and Test labels are read only by the local `test-score`.
- **Metric:** strict entity-level micro F1, computed with eval-v3. The code reuses
  `se363_baseline.evaluation.evaluate_a0` from `experiments/initial_baseline` unchanged.

| Part | Location |
|---|---|
| Notebooks A00–A09 | `experiments/notebooks/experiment_a/` |
| Reusable logic (adapters, models, recipes, trainer, runs, figures) | `src/se363_experiment_a/` |
| One config per experiment (`[profiles.smoke]` and `full`) | `configs/` |
| Run outputs | `experiments/outputs/experiment_a/<ID>_<name>/run_<run_id>/` |
| Implementation report | `docs/EXPERIMENT_A_IMPLEMENTATION_REPORT_vi.md` |
| GPU execution plan | `docs/EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md` |

## Environments (uv, one `uv.lock`)

| Environment | Command | Used by |
|---|---|---|
| CPU (local, smoke) | `uv sync --locked --extra cpu` | tests, smoke runs, A00, A09 |
| CUDA 12.6 (GPU instance) | `uv sync --locked --extra cu126` | A01–A06, A08 training (torch cu126 + bitsandbytes) |
| vLLM (GPU instance) | `UV_PROJECT_ENVIRONMENT=.venv-vllm uv sync --locked --extra vllm` | Qwen3 generation for A07 and A08 (called as a subprocess) |

The three extras conflict with each other (declared under `[tool.uv] conflicts`), because vLLM 0.35.0 pins torch
2.14.0 while training uses 2.14.1. That conflict is the only reason for the separate environment.

## Run locally (CPU)

```bash
cd experiments/experiment_a
uv sync --locked --extra cpu
uv run --locked --extra cpu ruff check src tests
uv run --locked --extra cpu python -m pytest -q          # unit tests (synthetic data)
uv run --locked --extra cpu python -m pytest -q -m slow  # A00 == Initial Baseline (needs local data)
uv run --locked --extra cpu se363-exp-a alignment-check  # round trip of every adapter on Train + Dev
uv run --locked --extra cpu se363-exp-a run-notebook A01_bilstm_crf --profile smoke
uv run --locked --extra cpu se363-exp-a run-notebook A00_qwen3_zero_shot_baseline --profile full   # import, no inference
uv run --locked --extra cpu se363-exp-a run-notebook A09_model_comparison --profile full
```

`run-notebook` works as follows:

1. It executes the notebook in a fresh kernel, with `SE363_PROFILE` and `SE363_RUNNER=1` set.
2. It copies the executed notebook into the run as `executed_notebook.ipynb`.
3. It refreshes `SHA256SUMS`.
4. It packages the run as `<exp>/_packages/<run>.tar.gz` with a `.sha256` file. Checkpoints are excluded unless
   `--with-checkpoints` is passed.

A notebook opened interactively does the same, without the copy step. The default profile is `smoke`.

- **Smoke runs** (`smoke` on CPU, `gpu_smoke` on the GPU with real checkpoints) use a tiny subset and a few
  steps; the CPU profile uses random small encoders where weights are gated. They are
  marked `kind=smoke`, `comparable=false`, and their figure titles carry `[SMOKE TEST: not a result]`. A09 never
  compares them.
- **Runs are never overwritten.** A new run id is created every time (`<UTC>-s<seed>-<config sha8>-<profile>`).

## Run on a GPU instance (one experiment per instance)

See `docs/EXPERIMENT_A_GPU_EXECUTION_PLAN_vi.md` for the proposed schedule, VRAM figures and costs. All of those
figures are estimates. Nothing in this repository rents a GPU.

1. **Data (only after the owner confirms that processing on external infrastructure is allowed).**
   1. Build the Train/Dev-only bundle locally:
      ```bash
      uv run --extra cpu se363-exp-a bundle --out <dir>
      ```
      The bundle contains Train/Dev texts and annotations, split files, the VnCoreNLP segmentation cache and
      `bundle_manifest.json`, with `test_articles: 0` and file hashes.
   2. Copy the bundle to the instance and set `SE363_DATA_BUNDLE=<dir>`. The full Silver snapshot, Test and the
      complete annotation file stay local.
2. **Environment.**
   1. Install the CUDA environment:
      ```bash
      uv sync --locked --extra cu126
      ```
   2. A07 and A08 also need the vLLM environment, from the `UV_PROJECT_ENVIRONMENT=.venv-vllm` command above.
   3. Set `HF_HOME` to a persistent directory. Every model download goes through it, so consecutive experiments on
      the same instance reuse the cache.
3. **Gated weights.** PhoBERT-base (`vinai/phobert-base`) is a gated repository on Hugging Face. Accept its terms
   with the account whose token will be used, then enter the token only into the shell's environment. Never put it
   in a file, notebook, config or command line:
   ```bash
   read -rs HF_TOKEN && export HF_TOKEN
   uv run --extra cpu python -m se363_experiment_a.hf_access   # prints "passed": true when access is granted
   ```
   Run manifests record only whitelisted environment variables, and packaging refuses any file that contains a
   token-like string.
4. **Qwen3-4B weights** (A07, A08): download into `data/models/Qwen3-4B/<revision>`. The pinned file hashes are in
   `experiments/initial_baseline/configs/baseline_v1_vllm.toml`.
5. **Checks before full training.**
   1. `se363-exp-a preflight` (add `--require-phobert` for A02/A03) checks CUDA, BF16, VRAM, disk, the dataset and
      gated access.
   2. Run the GPU smoke test with the real checkpoint:
      ```bash
      se363-exp-a run-notebook <NB> --profile gpu_smoke
      ```
      It uses CUDA, a small subset, a few steps, the memory probe, and real vLLM for A07/A08. The run is
      `kind=smoke` and is never compared.
   3. Every full run starts again with a GPU memory probe on its longest batch (`metrics/gpu_preflight.json`). It
      stops if the probe exceeds `gpu_memory_budget_gib` (22 GiB) or runs out of memory.
6. **Run the experiment:**
   ```bash
   uv run --extra cu126 se363-exp-a run-notebook A02_phobert_softmax --profile full
   ```
   - **If interrupted:** resume with `--resume <run_id>`. Resuming continues from `checkpoints/last.pt`, and is
     refused if the config changed.
   - **No silent fallback:** if CUDA is missing, the full profile stops. It never falls back to the CPU.
7. **Bring back** `_packages/<run>.tar.gz` and its `.sha256`, then verify:
   ```bash
   se363-exp-a verify-run <run_dir>
   ```
   Checkpoints and merged weights stay on the instance unless they are explicitly needed.

No DDP, FSDP or DeepSpeed: every experiment fits on 1× RTX 4090 24 GB, using BF16, gradient accumulation,
optional gradient checkpointing, and 4-bit QLoRA for A08.

## Output layout of a run

```
run_<id>/
  config.json            resolved config (profile merged) + sha256
  run_manifest.json      experiment/run id, kind, comparable, git revision + dirty flag, source tree sha, dataset
                         version and hashes, model revision, seed, environment, hardware, start/end, status, N/A
  metrics/               dev_metrics.json (eval-v3), summary.json (what A09 reads), training_history.jsonl,
                         training_summary.json, gpu_preflight.json, alignment_*.json, dev_latency*.json, ...
  predictions/           dev predictions and error records (contain article text: gitignored, not in review zips)
  figures/               PNG (300 dpi) + SVG + CSV of the plotted data
  checkpoints/           last.pt / best.pt (or LoRA adapter, merged weights): not in SHA256SUMS or packages
  logs/                  train_steps.jsonl (loss, lr per group, grad norm), device.json, vllm_generation.log
  executed_notebook.ipynb
  SHA256SUMS
```
