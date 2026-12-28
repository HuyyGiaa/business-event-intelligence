# B05 root-cause diagnostics and B05-R CPU smoke (2026-12-28, post-hoc, after the B05 Dev result)

Train / inner-val articles only; no Dev text used here, no Test.

* `rca_b05_artifact.json`: `scripts/rca.py` on the downloaded B05 refit artifact and the pinned ViT5 base:
  initialisation of the 22 added rows, loss masking / EOS / decoder start, gradient of one real batch at init,
  AdamW movement bound, trained-row distances, teacher-forced accuracy on added vs other tokens (16 shortest
  inner-val articles), free and forced-first-token generation.
* `cpu_smoke_ab_*.json|log`: `scripts/smoke_ab.py`, real ViT5-base on CPU, 16 shortest inner-train articles,
  15 epochs (60 AdamW steps, lr 1e-4, wd 0.01, warm-up 5 %, clip 1.0); arms differ only in how the added
  characters reach the model (`new_rows` = B05/D2, `sentinel` = B05-R/D2-R). Free greedy generation (no teacher
  forcing) on the 16 training articles at epochs 5/10/15 and on 8 held-out inner-val articles at the end.
  Smoke-only deviations: grad_accum 1, batch_tokens 4096, max_new_tokens 600.
* `scripts/sent.py`: the pretrained `<extra_id_*>` sentinels exist (96), are distinct (pairwise 29) and do not
  come from literal text.
