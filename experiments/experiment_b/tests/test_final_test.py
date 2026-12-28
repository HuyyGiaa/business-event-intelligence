"""Freeze -> Test assets -> Test bundle -> Test predict -> Test score, on a SIMULATED repository in ``tmp_path``.

The simulated repository has 1,150 synthetic articles (920 / 115 / 115, generated text), the real code, configs
and prompts (symlinks) and the real tokenizers. The real Test split is never read; nothing is written under
experiments/outputs. B05 uses a tiny random T5 exported with the real export and verification code."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from conftest import QWEN, ROOT, VIT5

pytestmark = pytest.mark.skipif(not (QWEN.exists() and (VIT5 / "tokenizer.json").exists()), reason="tokenizers missing")

SOURCES = ["baodautu", "cafef", "thoibaonganhang", "tuoitre", "vnexpress"]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def make_repo(tmp: Path) -> tuple[Path, dict]:
    root = tmp / "repo"
    (root / ".git").mkdir(parents=True)
    for d in ("initial_baseline", "experiment_a", "experiment_b", "nlp_core", "dataset_split"):
        (root / "experiments").mkdir(exist_ok=True)
        os.symlink(ROOT / "experiments" / d, root / "experiments" / d)
    (root / "data").mkdir()
    os.symlink(ROOT / "data/models", root / "data/models")
    ids = [hashlib.sha256(f"synthetic-{i}".encode()).hexdigest() for i in range(1150)]
    split = {a: ("train" if i < 920 else "dev" if i < 1035 else "test") for i, a in enumerate(ids)}
    arts, anns = [], []
    for i, a in enumerate(ids):
        q = i % 4 + 1
        content = (
            f"Công ty Alpha{i} công bố kết quả kinh doanh quý {q}. Doanh thu tăng so với cùng kỳ. "
            f"Ban lãnh đạo dự kiến mở rộng thị trường trong năm tới."
        )
        arts.append(
            {
                "article_id": a,
                "source": SOURCES[i % 5],
                "title": f"Tin tổng hợp số {i}",
                "clean_content": content,
                "published_at": "2026-01-01 00:00:00",
            }
        )
        events = (
            []
            if i % 3 == 0
            else [
                {
                    "event_type": "earnings",
                    "participants": [f"Công ty Alpha{i}"],
                    "evidence": [f"Công ty Alpha{i} công bố kết quả kinh doanh quý {q}"],
                }
            ]
        )
        anns.append({"article_id": a, "entities": [], "events": events})
    paths = {
        "articles": root / "data/phase3/dataset/articles.jsonl",
        "annotations": root / "data/phase3/annotations/v0.4-cumulative-1150/annotations.jsonl",
    }
    _jsonl(paths["articles"], arts)
    _jsonl(paths["annotations"], anns)
    _jsonl(
        root / "data/phase3/annotations/v0.4-cumulative-1150/record_manifest.jsonl",
        [{"article_id": a, "review_flags": []} for a in ids],
    )
    sd = root / "data/phase3/splits/v1"
    for s in ("train", "dev", "test"):
        _jsonl(sd / f"{s}.jsonl", [{"article_id": a, "split": s} for a in ids if split[a] == s])
    _jsonl(
        sd / "article_group_mapping.jsonl",
        [{"article_id": a, "group_id": f"g-{a[:12]}", "split": split[a]} for a in ids],
    )
    manifest = {
        "inputs": {k: {"path": str(p.relative_to(root)), "sha256": _sha(p)} for k, p in paths.items()},
        "outputs": {n: _sha(sd / n) for n in ("train.jsonl", "dev.jsonl", "test.jsonl", "article_group_mapping.jsonl")},
    }
    (sd / "split_manifest.json").write_text(json.dumps(manifest))
    return root, {"ids": ids, "split": split}


def _sums(d: Path) -> None:
    lines = [
        f"{_sha(p)}  {p.relative_to(d).as_posix()}"
        for p in sorted(d.rglob("*"))
        if p.is_file() and p.name != "SHA256SUMS" and "verification" not in p.parts
    ]
    (d / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def _run(out: Path, eid: str, name: str, cfg: dict, extra: dict | None = None) -> Path:
    d = out / f"{eid}_{name}" / f"run_fixture-{eid}-full"
    (d / "metrics").mkdir(parents=True)
    cfg = {**cfg, "_meta": {**cfg.get("_meta", {}), "resolved_sha256": "fixture"}}
    (d / "config.json").write_text(json.dumps(cfg, default=str))
    (d / "run_manifest.json").write_text(
        json.dumps(
            {
                "experiment_id": eid,
                "experiment_name": name,
                "status": "completed",
                "profile": "full",
                "run_id": f"fixture-{eid}-full",
                "seed": 2,
                "config": cfg,
            },
            default=str,
        )
    )
    for k, v in (extra or {}).items():
        (d / k).parent.mkdir(parents=True, exist_ok=True)
        (d / k).write_text(json.dumps(v))
    _sums(d)
    return d


@pytest.fixture
def world(tmp_path, monkeypatch):
    from se363_experiment_b import config as config_mod
    from se363_experiment_b import data as data_mod

    root, info = make_repo(tmp_path)
    out = tmp_path / "outputs"
    monkeypatch.setenv("SE363_OUTPUTS", str(out))
    monkeypatch.setenv("SE363_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.setenv("SE363_TEST_ASSETS", str(tmp_path / "test_assets"))
    monkeypatch.delenv("SE363_DATA_BUNDLE", raising=False)
    monkeypatch.delenv("SE363_TEST_BUNDLE", raising=False)
    train = [a for a in info["ids"] if info["split"][a] == "train"]
    data_mod.write_asset(data_mod.assets_dir(root), data_mod.DEMOS, {"b02_fixed": {"demos": train[:3]}})
    ob = out / "experiment_b"
    b00 = ob / "B00_zero_shot_reuse"
    b00.mkdir(parents=True)
    (b00 / "import_record.json").write_text(json.dumps({"dev": {"typed_event_micro_f1": 0.25}}))
    _sums(b00)
    b02 = _run(ob, "B02", "fewshot_fixed", config_mod.load("B02", "full"))
    cfg5 = config_mod.load("B05", "full")
    cfg5["generation"] = {**cfg5["generation"], "max_new_tokens": 12}
    b05 = _run(
        ob,
        "B05",
        "vit5_sft",
        cfg5,
        {"metrics/summary.json": {"input": {"window": 4096, "overlap": None, "batch_tokens": 8192}}},
    )
    art = make_vit5_artifact(root, cfg5, json.loads((b05 / "run_manifest.json").read_text()))
    (ob / "_dev_official").mkdir()
    (ob / "_dev_official/pair_decision.json").write_text(json.dumps({"official_variant": "inner"}))
    sel = tmp_path / "selection.json"
    sel.write_text(
        json.dumps({"selected": "B05", "test_systems": ["B00", "B02", "B05"], "decided_on": "dev", "test_seen": False})
    )
    official = {
        "B00": {"run_dir": str(b00)},
        "B02": {"run_dir": str(b02)},
        "B05": {"run_dir": str(b05), "variant": "inner", "artifact_dir": str(art)},
    }
    return {"root": root, "info": info, "sel": sel, "official": official, "art": art, "tmp": tmp_path}


def make_vit5_artifact(root: Path, cfg: dict, manifest: dict) -> Path:
    from se363_experiment_b import config as config_mod
    from se363_experiment_b import vit5_tokenizer as vt
    from se363_experiment_b.artifacts import artifact_dir, finish_export, verify
    from se363_experiment_b.recipes.vit5_sft import load_model

    tok = vt.extended(VIT5, ["{", "}", "“", "”"])
    smoke = config_mod.load("B05", "smoke")["model"]["smoke_overrides"]
    model = load_model(VIT5, tok.get_vocab_size(), False, smoke)
    out = artifact_dir(root, manifest, "inner")
    out.mkdir(parents=True)
    model.save_pretrained(str(out / "model"), safe_serialization=True)
    tok.save(str(out / "tokenizer.json"))
    finish_export(
        out, cfg, manifest, "inner", {"best_epoch": 1}, {"train_articles": 736}, out / "model/model.safetensors"
    )
    assert verify(out, "cpu", None, 0)["passed"]
    return out


class Count:
    def __call__(self, text: str) -> int:
        return len(text.split())


def scripted(n_ctx: int):
    from se363_experiment_b.backends import ScriptedBackend

    return ScriptedBackend(Count(), n_ctx)


def test_freeze_predict_score_flow(world, monkeypatch):
    from se363_experiment_a import final_test as fa

    from se363_experiment_b import final_test as ft

    root = world["root"]
    path = ft.freeze(root, world["official"], world["sel"])
    with pytest.raises(FileExistsError):
        ft.freeze(root, world["official"], world["sel"])
    frozen = ft.load_frozen(root)
    assert set(frozen["systems"]) == {"B00", "B02", "B05"} and frozen["test_articles"] == 115
    assert frozen["systems"]["B05"]["artifact"]["variant"] == "inner"
    assert frozen["systems"]["B02"]["generation"]["n_ctx"] == 16384
    pin = frozen["systems"]["B02"]["pinned"]
    assert pin["model"]["revision"] and pin["generation"]["temperature"] == 0.2 and pin["chunking"]["max_text_tokens"]
    assert (
        "pinned" not in frozen["systems"]["B05"]
        and frozen["evaluation"]["settings"]["evidence_overlap_threshold"] == 0.5
    )

    assets = ft.prepare_test_assets(root, frozen)
    assert assets["files"] == {}  # B00/B02/B05 need no Test asset
    bundle = ft.write_test_bundle(root, frozen, world["tmp"] / "test_bundle")
    assert bundle["test_articles"] == 115 and bundle["annotations"] is None
    rows = [json.loads(x) for x in (world["tmp"] / "test_bundle/articles.jsonl").read_text().splitlines()]
    test_ids = {a for a, s in world["info"]["split"].items() if s == "test"}
    assert {r["article_id"] for r in rows} == test_ids and all("events" not in r for r in rows)

    def no_labels(*a, **k):
        raise AssertionError("reference labels loaded during Test prediction")

    with monkeypatch.context() as m:
        m.setattr(fa, "load_annotations", no_labels)
        for eid, n_ctx in (("B00", 8192), ("B02", 16384)):
            info = ft.predict(root, eid, backend=scripted(n_ctx))
            assert info["reference_labels_loaded"] is False and info["articles"] == 115
        info = ft.predict(root, "B05")  # real frozen-artifact generation path (tiny random model)
        assert info["articles"] == 115
    with pytest.raises(FileExistsError):
        ft.predict(root, "B02", backend=scripted(16384))
    with pytest.raises(fa.FrozenManifestError):
        ft.predict(root, "B03", backend=scripted(16384))

    for eid in ("B00", "B02", "B05"):
        res = ft.score(root, eid)
        assert res["typed_event_micro_recall"] == 0.0  # scripted / random outputs: nothing found
        m = json.loads((path.parent / "test" / eid / "metrics/test_metrics.json").read_text())
        assert m["split"] == "test" and m["frozen_manifest_sha256"] == frozen["_sha256"]
    with pytest.raises(FileExistsError):
        ft.score(root, "B02")


def test_freeze_refuses_bad_selection_and_tampering(world):
    from se363_experiment_a.final_test import FrozenManifestError

    from se363_experiment_b import final_test as ft

    root, tmp = world["root"], world["tmp"]
    bad = tmp / "bad.json"
    for sel in (
        {"selected": "B05", "test_systems": ["B00", "B02", "B05"], "decided_on": "dev", "test_seen": True},
        {"selected": "B05", "test_systems": ["B00", "B02", "B05"], "decided_on": "test", "test_seen": False},
        {"selected": "B05", "test_systems": ["B02", "B05"], "decided_on": "dev", "test_seen": False},
        {"selected": "B05", "test_systems": ["B00", "B02", "B03", "B05"], "decided_on": "dev", "test_seen": False},
    ):
        bad.write_text(json.dumps(sel))
        with pytest.raises(FrozenManifestError):
            ft.freeze(root, world["official"], bad, out_dir=tmp / "f_bad")
    wrong = {**world["official"], "B05": {**world["official"]["B05"], "variant": "refit"}}
    with pytest.raises(FrozenManifestError):
        ft.freeze(root, wrong, world["sel"], out_dir=tmp / "f_variant")

    path = ft.freeze(root, world["official"], world["sel"])
    # the artifact changes after freezing: Test prediction refused
    (world["art"] / "tokenizer.json").write_text("{}")
    with pytest.raises(FrozenManifestError):
        ft.predict(root, "B05")
    # the manifest changes after freezing: everything refused
    path.write_text(path.read_text().replace('"inner"', '"refit"', 1))
    with pytest.raises(FrozenManifestError):
        ft.load_frozen(root)


def test_test_split_stays_locked_for_development_code(world):
    from se363_experiment_a.data import load_repo

    from se363_experiment_b.data import DataB, TestSplitLocked

    ds = load_repo(world["root"])
    assert len(ds.train_ids) == 920 and len(ds.dev_ids) == 115
    with pytest.raises(TestSplitLocked):
        DataB(ds, ds.train_ids[:736], ds.train_ids[736:], {}).ids("test")


def test_b03_b04_test_assets(world):
    import numpy as np

    from se363_experiment_b import config as config_mod
    from se363_experiment_b import final_test as ft

    root, tmp, info = world["root"], world["tmp"], world["info"]
    ob = tmp / "outputs/experiment_b"
    b03 = _run(ob, "B03", "fewshot_retrieval", config_mod.load("B03", "full"))
    sel = tmp / "sel3.json"
    sel.write_text(
        json.dumps({"selected": "B03", "test_systems": ["B00", "B03"], "decided_on": "dev", "test_seen": False})
    )
    frozen_path = ft.freeze(root, {**world["official"], "B03": {"run_dir": str(b03)}}, sel, out_dir=tmp / "f3")
    frozen = ft.load_frozen(root, frozen_path)

    def embed(ds, ids):  # deterministic stand-in for e5
        rng = np.random.default_rng(0)
        m = rng.normal(size=(len(ids), 8))
        return m / np.linalg.norm(m, axis=1, keepdims=True)

    rec = ft.prepare_test_assets(root, frozen, embed=embed)
    table = json.loads((tmp / "test_assets/b03_retrieval_test.json").read_text())["targets"]
    test_ids = {a for a, s in info["split"].items() if s == "test"}
    train_ids = {a for a, s in info["split"].items() if s == "train"}
    assert set(table) == test_ids
    assert all(set(v["demos"]) <= train_ids and t not in v["demos"] for t, v in table.items())
    assert "b03_retrieval_test.json" in rec["files"]
    info_p = ft.predict(root, "B03", frozen_path, backend=scripted(16384))
    assert info_p["articles"] == 115
