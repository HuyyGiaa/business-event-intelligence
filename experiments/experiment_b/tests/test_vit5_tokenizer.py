import json

import pytest
from conftest import VIT5

from se363_experiment_b import vit5_tokenizer as vt

pytestmark = pytest.mark.skipif(not (VIT5 / "tokenizer.json").exists(), reason="ViT5 tokenizer not available")
SAMPLE = '{"events": [{"event_type": "M&A", "participants": ["Công ty “ABC”"], "evidence": ["2020–2021 {x}"]}]}'


def test_released_tokenizer_loses_characters():
    base = vt.released(VIT5)
    assert vt.decode(base, vt.encode(base, SAMPLE)) != SAMPLE


def test_extended_tokenizer_round_trips_json():
    added = sorted(vt.unk_characters(vt.released(VIT5), [SAMPLE]))
    tok = vt.extended(VIT5, added)
    out = vt.decode(tok, vt.encode(tok, SAMPLE))
    assert out == SAMPLE and json.loads(out) == json.loads(SAMPLE)


def test_plain_text_tokenised_as_released():
    text = "Ngân hàng Nhà nước công bố lãi suất mới cho năm tài chính."
    tok = vt.extended(VIT5, ["{", "}", "“", "”"])
    assert vt.encode(tok, text) == vt.encode(vt.released(VIT5), text)


def test_full_train_round_trip(ds, assets):
    """Every Train target survives encode/decode exactly, up to ViT5's own NFKC normaliser (e.g. "²" -> "2",
    zero-width characters dropped), which is not repaired (owner rule: no evidence repair)."""
    from se363_experiment_b.targets import article_target

    tok = vt.extended(VIT5, assets["vit5"]["added_characters"])
    rep = vt.roundtrip_audit(vt.released(VIT5), tok, ds.articles, ds.references, ds.train_ids, article_target)
    c = rep["counts"]
    assert c["target_json_valid"] == c["targets"] == len(ds.train_ids)
    assert c["target_unk_tokens"] == 0
    assert c["target_event_count_equal"] == c["targets"]
    for aid in ds.train_ids:
        target = article_target(ds.references[aid])
        assert vt.decode(tok, vt.encode(tok, target)) == tok.normalizer.normalize_str(target)
    assert c["target_exact_roundtrip"] >= 0.99 * c["targets"]


def test_sentinel_tokenizer_b05r(tmp_path):
    """D2-R: same text and segmentation as D2, added characters on distinct pretrained sentinel ids, no resize."""
    added = ["{", "}", "“", "”", "–"]
    ext = vt.extended(VIT5, added)
    sen = vt.for_model(VIT5, added, "sentinel")
    text = '{"events": [{"event_type": "earnings", "evidence": ["Lãi “kỷ lục” – quý 3"]}]}'
    e_ids, s_ids = ext.encode(text).ids, sen.encode(text).ids
    assert len(e_ids) == len(s_ids) and max(s_ids) < vt.BASE_VOCAB and max(e_ids) >= vt.BASE_VOCAB
    mapped = [i for i in s_ids if vt.BASE_VOCAB - 96 <= i < vt.BASE_VOCAB]
    assert set(mapped) == {vt.sentinel_id(k) for k in range(len(added))}
    assert vt.decode(sen, s_ids) == vt.decode(ext, e_ids) == text
    assert sen.get_vocab_size() == vt.BASE_VOCAB and sen.token_to_id("{") == vt.sentinel_id(0)
    sen.save(str(tmp_path / "tokenizer.json"))
    back = vt.load_saved(tmp_path)
    assert back.encode(text).ids == s_ids and vt.decode(back, s_ids) == text
    plain = vt.load_saved(tmp_path.parent) if (tmp_path.parent / "tokenizer.json").exists() else None
    assert plain is None or plain is not back
    with pytest.raises(ValueError):
        vt.for_model(VIT5, added, "other")
