import json

from conftest import ROOT

from se363_experiment_b.targets import article_target, chunk_targets, excerpt_in_chunk


def test_zero_event_target(ds):
    aid = next(a for a in ds.train_ids if not ds.references[a].events)
    assert json.loads(article_target(ds.references[aid])) == {"events": []}


def test_targets_parse_and_ground(ds):
    for aid in ds.train_ids[:200]:
        doc = json.loads(article_target(ds.references[aid]))
        assert len(doc["events"]) == len(ds.references[aid].events)
        for ev in doc["events"]:
            assert set(ev) == {"event_type", "participants", "evidence"}


def test_chunk_targets_never_contain_out_of_chunk_evidence(ds, qwen_count):
    from se363_experiment_b.runner import b0_plans

    count, _ = qwen_count
    arts = [ds.articles[a] for a in ds.train_ids]
    plans = b0_plans(ROOT, arts, count)
    chunked = [a for a in ds.train_ids if len(plans[a].chunks) > 1]
    assert chunked
    for aid in chunked:
        per_chunk, rep = chunk_targets(ds.articles[aid], ds.references[aid], plans[aid].chunks)
        for chunk, events in zip(plans[aid].chunks, per_chunk, strict=True):
            for e in events:
                assert e.evidence and all(excerpt_in_chunk(ds.articles[aid], x, chunk) for x in e.evidence)


def test_qwen_loss_mask_only_on_answer(ds, qwen_count):
    from se363_experiment_b import prompting
    from se363_experiment_b.runner import b0_plans
    from se363_experiment_b.sft_data import qwen_examples

    _, tok = qwen_count
    tokenize = lambda t: tok(t, add_special_tokens=False)["input_ids"]  # noqa: E731
    ids = ds.train_ids[:15]
    plans = b0_plans(ROOT, [ds.articles[a] for a in ids], lambda t: len(tokenize(t)))
    exs, rep = qwen_examples(ds, ids, plans, prompting.B01_PROMPT.read_text(encoding="utf-8"), tokenize, 8192)
    for ex in exs:
        n_masked = sum(1 for x in ex["labels"] if x == -100)
        assert 0 < n_masked < len(ex["labels"]) and ex["labels"][:n_masked] == [-100] * n_masked
        answer = tok.decode(ex["input_ids"][n_masked:])
        assert answer.endswith("<|im_end|>")
        json.loads(answer.removesuffix("<|im_end|>"))
