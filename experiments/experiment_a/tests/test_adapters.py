from __future__ import annotations

from se363_experiment_a.adapters.gliner_spans import window_examples
from se363_experiment_a.adapters.qwen_json import policy_round_trip, select_examples, target_entities
from se363_experiment_a.adapters.subwords import IGNORE, SubwordEncoder, collate
from se363_experiment_a.adapters.word_tagging import RegexSegmenter, assemble_predictions, build_docs
from se363_experiment_a.bio import TAG2ID, TAGS
from se363_experiment_a.windows import merge_window_tags, plan_windows


class FakeTokenizer:
    """Character-pair 'subwords'; '​' yields no piece (like XLM-R)."""

    cls_token_id, sep_token_id, pad_token_id, unk_token_id = 0, 2, 1, 3

    def __call__(self, text, add_special_tokens=False):
        if text == "​":
            return {"input_ids": []}
        return {"input_ids": [10 + sum(map(ord, text[i : i + 2])) % 50 for i in range(0, len(text), 2)]}


def test_build_docs_full_coverage_and_round_trip(dataset):
    docs, rep = build_docs(dataset, dataset.train_ids, RegexSegmenter())
    assert rep["documents"] == 2 * len(dataset.train_ids)
    assert rep["round_trip"]["recovered_rate"] == 1.0
    preds = assemble_predictions(dataset.train_ids, docs, lambda d: d.tags)
    for aid in dataset.train_ids:
        gold = {m.key() for m in dataset.references[aid].entities}
        got = {(e["field"], e["start"], e["end"], e["label"]) for e in preds[aid]["entities"]}
        assert got == gold
        for e in preds[aid]["entities"]:
            assert dataset.articles[aid].text(e["field"])[e["start"] : e["end"]] == e["text"]


def test_subword_windows_special_tokens_padding_and_merge(dataset):
    docs, _ = build_docs(dataset, dataset.dev_ids, RegexSegmenter())
    enc = SubwordEncoder(FakeTokenizer(), max_length=24, overlap_words=3)
    windows = enc.encode(docs)
    assert enc.stats["multi_window_documents"] > 0
    for w in windows:
        assert w.input_ids[0] == 0 and w.input_ids[-1] == 2 and len(w.input_ids) <= 24
        assert len(w.first_index) == len(w.labels) == len(w.window)
    batch = collate(windows[:3], pad_id=1)
    widths = {len(r) for r in batch["input_ids"]}
    assert len(widths) == 1 and batch["labels"][0][-1] in (IGNORE, *range(len(TAGS)))
    per_doc = {}
    for w in windows:
        per_doc.setdefault(w.doc_index, []).append(w)
    for d, doc in enumerate(docs):
        ws = per_doc[d]
        merged = merge_window_tags([w.window for w in ws], [[TAGS[t] for t in w.labels] for w in ws], len(doc.words))
        assert merged == doc.tags


def test_word_without_subword_maps_to_unk():
    enc = SubwordEncoder(FakeTokenizer(), max_length=16, overlap_words=0)
    assert enc.pieces("​") == [3]
    assert enc.stats["words_without_subword"] == 1


def test_gliner_examples_and_max_width(dataset):
    docs, _ = build_docs(dataset, dataset.train_ids[:1], RegexSegmenter())
    windows = {d: plan_windows([1] * len(doc.words), 1000, 0) for d, doc in enumerate(docs)}
    labels = {"COMPANY": "company", "PERSON": "person", "LOCATION": "location", "MONEY": "money"}
    ex, rep = window_examples(dataset, docs, windows, labels, max_width=3)
    assert rep["lost_by_cause"].get("longer_than_max_width_3", 0) >= 1  # "Công ty CP FPT" has 4 words
    first = ex[0]
    assert first["ner_labels"] == list(labels.values())
    for i, j, lab in first["ner"]:
        assert 0 <= i <= j < len(first["tokenized_text"]) and lab in labels.values()


def test_qwen_target_dedup_and_policy_ceiling(dataset):
    aid = dataset.train_ids[0]
    art, ref = dataset.articles[aid], dataset.references[aid]
    target = target_entities(art, ref)
    assert len({(t["text"], t["label"], t["field"]) for t in target}) == len(target)
    assert target[0]["field"] == "title"
    rt = policy_round_trip(art, ref)
    assert rt["recovered"] == rt["gold"]
    # Drop one of the three FPT mentions in clean_content: the policy labels every occurrence -> one extra.
    from se363_nlp_core.contracts import ArticleAnnotation

    fpts = [m for m in ref.entities if m.text == "FPT" and m.field == "clean_content"]
    partial = ArticleAnnotation(aid, tuple(m for m in ref.entities if m != fpts[-1]))
    assert len(policy_round_trip(art, partial)["extra"]) == 1


def test_fewshot_selection_is_deterministic_and_train_only(dataset):
    a, info = select_examples(dataset, dataset.train_ids, 2, 10_000, 7)
    b, _ = select_examples(dataset, dataset.train_ids, 2, 10_000, 7)
    assert a == b and set(a) <= set(dataset.train_ids) and info["pool"] == "train"


def test_tag_ids_are_stable():
    assert TAGS[0] == "O" and TAG2ID["B-COMPANY"] == 1 and len(TAGS) == 9
