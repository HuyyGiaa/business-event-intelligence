import json

from conftest import ROOT
from se363_nlp_core.io import iter_jsonl

from se363_experiment_b.evaluate import headline, score
from se363_experiment_b.runner import b0_config

B00 = ROOT / "data/phase3/initial_baseline/dev_vllm_bf16"


def test_evaluator_reproduces_b00_metrics(ds):
    preds = list(iter_jsonl(B00 / "b0_predictions.jsonl"))
    metrics, _, _ = score(preds, ds, ds.dev_ids, b0_config(ROOT).evaluation)
    ref = json.loads((B00 / "b0_metrics.json").read_text())
    for block in ("typed_event_micro", "event_detection_micro", "participants_end_to_end"):
        for m in ("precision", "recall", "f1"):
            assert metrics[block][m] == ref[block][m]
    h = headline(metrics)
    assert h["typed_event_micro_f1"] == ref["typed_event_micro"]["f1"]


def test_failed_articles_stay_in_denominator(ds):
    preds = {p["article_id"]: p for p in iter_jsonl(B00 / "b0_predictions.jsonl")}
    ev = b0_config(ROOT).evaluation
    base, _, _ = score(preds, ds, ds.dev_ids, ev)
    aid = max(ds.dev_ids, key=lambda a: len(ds.references[a].events))
    failed = dict(preds)
    failed[aid] = {**preds[aid], "events": [], "status": "failed"}
    worse, _, _ = score(failed, ds, ds.dev_ids, ev)
    assert worse["typed_event_micro"]["recall"] < base["typed_event_micro"]["recall"]
    assert worse.get("articles", len(ds.dev_ids)) == base.get("articles", len(ds.dev_ids))


def test_chunk_plans_identical_to_b00(ds, qwen_count):
    from se363_experiment_b.preflight import b00_chunk_plan_check

    count, _ = qwen_count
    res = b00_chunk_plan_check(ROOT, ds, count)
    assert res["different"] == 0 and res["identical_to_b00"] == len(ds.dev_ids)


def test_gpu_release_on_cpu(tmp_path):
    import torch

    from se363_experiment_b.pipeline import release_gpu

    class R:
        def __init__(self):
            self.written = {}

        def write_json(self, name, value):
            self.written[name] = value

    class C:
        device = torch.device("cpu")
        run = R()

    class Holder:
        model = torch.nn.Linear(2, 2)
        optimizer = object()

    h = Holder()
    out = release_gpu(C(), h)
    assert h.model is None and h.optimizer is None and out["device"] == "cpu"
