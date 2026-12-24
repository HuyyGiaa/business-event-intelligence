"""Unit tests with hand-computed fixtures. No model is loaded (a fake backend stands in)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from se363_nlp_core.chunking import TextChunk
from se363_nlp_core.contracts import Article, Event

from se363_baseline.backend import Generation
from se363_baseline.config import ConfigError, load_config
from se363_baseline.guard import (
    TestSplitLocked,
    assert_no_test_articles,
    assert_split_allowed,
    load_split_ids,
)
from se363_baseline.prompting import render, user_message
from se363_baseline.runner import (
    CheckpointMismatch,
    CheckpointStore,
    build_predictions,
    merge_chunk_events,
    postprocess_a0,
    postprocess_b0,
    run_task,
    write_jsonl_strict,
)

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[1]

CONTENT = (
    "FPT ký hợp đồng 50 triệu USD với NEC tại Tokyo.\n"
    "Ông Trương Gia Bình cho biết FPT sẽ mở văn phòng tại Hà Nội.\n"
    "Vingroup công bố lợi nhuận 1.000 tỷ đồng."
)
ART = Article("a1", "s", "FPT và NEC hợp tác", CONTENT, "2026-12-01T00:00:00+07:00")
S1 = "FPT ký hợp đồng 50 triệu USD với NEC tại Tokyo."


# ------------------------------------------------------------------ guard


def test_test_split_is_locked(tmp_path: Path) -> None:
    with pytest.raises(TestSplitLocked):
        assert_split_allowed("test")
    with pytest.raises(TestSplitLocked):
        load_split_ids(tmp_path, "test")
    (tmp_path / "test.jsonl").write_text(json.dumps({"article_id": "t1"}) + "\n", encoding="utf-8")
    with pytest.raises(TestSplitLocked):
        assert_no_test_articles(["d1", "t1"], tmp_path)
    assert_no_test_articles(["d1"], tmp_path)
    assert_split_allowed("dev")
    with pytest.raises(ValueError):
        assert_split_allowed("holdout")


def test_cli_rejects_test_before_loading_anything() -> None:
    from se363_baseline.cli import main

    with pytest.raises(TestSplitLocked):
        main(["run", "--config", "does-not-exist.toml", "--split", "test"])


# ------------------------------------------------------------------ config


def test_llama_fingerprints_unchanged_by_the_vllm_config_extension() -> None:
    """The CPU smoke checkpoint was written under these fingerprints; they must not drift."""
    cpu = load_config(EXP / "configs" / "baseline_v1.toml", REPO).inference_fingerprint()
    gpu = load_config(EXP / "configs" / "baseline_v1_rtx4060.toml", REPO).inference_fingerprint()
    assert cpu == "ba17081116a09e611958ff329e0865db7d101c11b7f9bd477c6b33b3945da679"
    assert gpu == "9a713c894ce9c63f11f6af1e5eb8ca55cb9bf27682379e43654f38555a30ac62"


def test_vllm_config_shares_prompts_sampling_chunking_and_evaluation() -> None:
    cpu = load_config(EXP / "configs" / "baseline_v1.toml", REPO)
    vl = load_config(EXP / "configs" / "baseline_v1_vllm.toml", REPO)
    assert vl.runtime.backend == "vllm" and vl.vllm is not None and vl.vllm.dtype == "bfloat16"
    assert vl.batch_size == vl.vllm.batch_size > 1 and cpu.batch_size == 1
    assert vl.generation == cpu.generation and vl.chunking == cpu.chunking and vl.evaluation == cpu.evaluation
    assert {t: vl.prompt_sha256(t) for t in ("a0", "b0")} == {t: cpu.prompt_sha256(t) for t in ("a0", "b0")}
    assert vl.runtime.n_ctx == cpu.runtime.n_ctx and vl.runtime.thinking is False
    assert vl.model.revision == "1cfa9a7208912126459214e8b04321603b3df60c"
    assert all(d.startswith(("sha256:", "gitsha1:")) for d in vl.model.files.values())
    assert vl.inference_fingerprint() != cpu.inference_fingerprint()


def test_vllm_config_rejects_unpinned_files_and_quantized_dtype(tmp_path: Path) -> None:
    base = (EXP / "configs" / "baseline_v1_vllm.toml").read_text(encoding="utf-8")
    (tmp_path / "configs").mkdir()
    (tmp_path / "prompts").mkdir()
    for name in ("a0_ner_v1.md", "b0_events_v1.md"):
        (tmp_path / "prompts" / name).write_text("x", encoding="utf-8")
    bad_digest = base.replace('"sha256:328a91d3', '"md5:328a91d3')
    bad_dtype = base.replace('dtype = "bfloat16"', 'dtype = "int4"')
    for text in (bad_digest, bad_dtype):
        path = tmp_path / "configs" / "c.toml"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path, REPO)


def test_repository_config_loads_and_fingerprint_is_stable() -> None:
    cfg = load_config(EXP / "configs" / "baseline_v1.toml", REPO)
    assert cfg.runtime.thinking is False
    assert cfg.generation.max_tokens == {"a0": 3072, "b0": 1536}
    assert (
        cfg.inference_fingerprint()
        == load_config(EXP / "configs" / "baseline_v1.toml", REPO).inference_fingerprint()
    )


def test_config_rejects_thinking_mode(tmp_path: Path) -> None:
    text = (
        (EXP / "configs" / "baseline_v1.toml")
        .read_text(encoding="utf-8")
        .replace("thinking = false", "thinking = true")
    )
    (tmp_path / "configs").mkdir()
    (tmp_path / "prompts").mkdir()
    for name in ("a0_ner_v1.md", "b0_events_v1.md"):
        (tmp_path / "prompts" / name).write_text("x", encoding="utf-8")
    path = tmp_path / "configs" / "c.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path, REPO)


# ------------------------------------------------------------------ prompting


def test_prompt_is_non_thinking_and_contains_chunk() -> None:
    chunk = TextChunk(1, 10, 40)
    user = user_message(ART, chunk, 3)
    assert ART.title in user and CONTENT[10:40] in user and "part 2 of 3" in user
    prompt = render("SYS", user)
    assert prompt.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")


# ------------------------------------------------------------------ A0 post-processing


def _row(text: str, chunk: TextChunk, n: int, finish: str = "stop", error: str | None = None) -> dict:
    return {
        "task": "a0",
        "article_id": ART.article_id,
        "chunk_index": chunk.index,
        "chunk_start": chunk.start,
        "chunk_end": chunk.end,
        "n_chunks": n,
        "raw_text": text,
        "finish_reason": finish,
        "error": error,
    }


def test_a0_alignment_expands_occurrences_and_records_failures() -> None:
    payload = {
        "entities": [
            {"text": "FPT", "label": "COMPANY", "field": "clean_content"},
            {"text": "NEC", "label": "COMPANY", "field": "clean_content"},
            {"text": "Trương Gia Bình", "label": "PERSON", "field": "clean_content"},
            {"text": "50 triệu USD", "label": "MONEY", "field": "clean_content"},
            {"text": "Samsung", "label": "COMPANY", "field": "clean_content"},  # not in text -> unaligned
            {"text": "Tokyo", "label": "CITY", "field": "clean_content"},  # invalid label
        ]
    }
    full = TextChunk(0, 0, len(CONTENT))
    out = postprocess_a0(ART, [_row(json.dumps(payload, ensure_ascii=False), full, 1)])
    keys = {(m["field"], m["text"]) for m in out["entities"]}
    assert ("clean_content", "FPT") in keys
    assert ("title", "FPT") not in keys  # a candidate is aligned in its claimed field only
    fpt_content = [m for m in out["entities"] if m["text"] == "FPT" and m["field"] == "clean_content"]
    assert len(fpt_content) == 2  # both occurrences in the content
    assert out["alignment"]["unaligned"] == 1
    assert out["alignment"]["invalid"] == 1
    assert out["status"] == "ok"
    for m in out["entities"]:
        source = ART.title if m["field"] == "title" else ART.clean_content
        assert source[m["start"] : m["end"]] == m["text"]


def test_a0_chunk_window_and_merge() -> None:
    split_at = CONTENT.index("Ông")
    c0, c1 = TextChunk(0, 0, split_at + 20), TextChunk(1, split_at, len(CONTENT))
    r0 = _row(
        json.dumps({"entities": [{"text": "FPT", "label": "COMPANY", "field": "clean_content"}]}), c0, 2
    )
    r1 = _row(
        json.dumps(
            {
                "entities": [
                    {"text": "FPT", "label": "COMPANY", "field": "clean_content"},
                    {"text": "Hà Nội", "label": "LOCATION", "field": "clean_content"},
                ]
            }
        ),
        c1,
        2,
    )
    out = postprocess_a0(ART, [r0, r1])
    fpt = sorted(m["start"] for m in out["entities"] if m["text"] == "FPT" and m["field"] == "clean_content")
    assert fpt == [0, CONTENT.index("FPT sẽ")]  # second chunk only sees the second occurrence; no duplicates


def test_a0_truncated_and_invalid_json_are_structured_failures() -> None:
    full = TextChunk(0, 0, len(CONTENT))
    out = postprocess_a0(ART, [_row('{"entities": [{"text": "FPT"', full, 1, finish="length")])
    assert out["status"] == "failed" and out["chunk_failures"][0]["reason"] == "truncated_at_max_tokens"
    out = postprocess_a0(ART, [_row("không phải JSON", full, 1)])
    assert out["chunk_failures"][0]["reason"] == "invalid_json"
    out = postprocess_a0(ART, [_row('{"items": []}', full, 1)])
    assert out["chunk_failures"][0]["reason"] == "schema_mismatch"


# ------------------------------------------------------------------ B0 post-processing


def test_b0_grounding_dedup_and_cross_chunk_merge() -> None:
    ev = "FPT ký hợp đồng 50 triệu USD với NEC tại Tokyo."
    payload = {
        "events": [
            {"event_type": "business_deal", "participants": ["FPT", "NEC"], "evidence": [ev]},
            {
                "event_type": "business_deal",
                "participants": ["FPT", "NEC"],
                "evidence": [ev],
            },  # exact duplicate
            {
                "event_type": "earnings",
                "participants": ["Vingroup"],
                "evidence": ["Vingroup lãi lớn"],
            },  # ungrounded
            {"event_type": "merger", "participants": [], "evidence": [ev]},  # invalid type
        ]
    }
    row = {
        "task": "b0",
        "article_id": "a1",
        "chunk_index": 0,
        "chunk_start": 0,
        "chunk_end": len(CONTENT),
        "n_chunks": 1,
        "raw_text": json.dumps(payload, ensure_ascii=False),
        "finish_reason": "stop",
        "error": None,
    }
    out = postprocess_b0(ART, [row])
    assert out["exact_duplicates_removed"] == 1
    assert len(out["invalid_items"]) == 1
    assert out["events"][0]["evidence_grounding"][0]["method"] == "exact"
    assert out["events"][1]["evidence_grounding"] == [None]
    a = Event("business_deal", ("FPT", "NEC"), ("FPT ký hợp đồng 50 triệu USD",))
    b = Event("business_deal", ("fpt", "NEC"), ("hợp đồng 50 triệu USD với NEC",))
    c = Event("business_deal", ("FPT",), ("FPT ký hợp đồng 50 triệu USD",))
    merged, folded = merge_chunk_events(ART, [[a], [b, c]])
    assert folded == 1 and len(merged) == 2
    assert set(merged[0].evidence) == {a.evidence[0], b.evidence[0]}
    same_chunk, folded = merge_chunk_events(ART, [[a, b]])
    assert folded == 0 and len(same_chunk) == 2  # never merged within one chunk


# ------------------------------------------------------------------ checkpoint / resume


class FakeBackend:
    """Batched fake engine: a batch containing "BOOM" fails as a whole, like an engine exception."""

    def __init__(
        self, responses: dict[str, str], batch_size: int = 1, error: str = "backend failure"
    ) -> None:
        self.responses = responses
        self.batch_size = batch_size
        self.error = error
        self.calls = 0
        self.batches: list[int] = []

    def count_tokens(self, text: str) -> int:
        return max(1, len(text) // 4)

    def generate_batch(self, prompts: list[str], task: str, max_tokens: int) -> list[Generation]:
        self.calls += len(prompts)
        self.batches.append(len(prompts))
        if any("BOOM" in p for p in prompts):
            raise RuntimeError(self.error)
        return [Generation(self.responses[task], 10, 5, "stop", 0.01) for _ in prompts]


def _cfg():
    return load_config(EXP / "configs" / "baseline_v1.toml", REPO)


def test_checkpoint_resume_reuses_and_rejects_other_config(tmp_path: Path) -> None:
    cfg = _cfg()
    articles = [ART, Article("a2", "s", "BOOM", "Nội dung ngắn về FPT.", "")]
    backend = FakeBackend(
        {"a0": '{"entities": [{"text": "FPT", "label": "COMPANY", "field": "clean_content"}]}'}
    )
    store = CheckpointStore(tmp_path / "a0_raw.jsonl", "fp1")
    rows = run_task(cfg, backend, articles, "a0", store, "run")
    assert backend.calls == 2 and rows[1]["error"].startswith("RuntimeError")
    resumed_backend = FakeBackend(backend.responses)
    rows2 = run_task(
        cfg, resumed_backend, articles, "a0", CheckpointStore(tmp_path / "a0_raw.jsonl", "fp1"), "run"
    )
    assert resumed_backend.calls == 0 and rows2 == rows
    with pytest.raises(CheckpointMismatch):
        CheckpointStore(tmp_path / "a0_raw.jsonl", "fp2")
    preds = build_predictions(articles, rows, "a0")
    assert preds[0]["status"] == "ok" and preds[1]["status"] == "failed"
    assert preds[1]["chunk_failures"][0]["reason"] == "inference_error"


def test_strict_writer_never_silently_overwrites(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    write_jsonl_strict(path, [{"a": 1}])
    write_jsonl_strict(path, [{"a": 1}])  # identical content is fine
    with pytest.raises(FileExistsError):
        write_jsonl_strict(path, [{"a": 2}])


# ------------------------------------------------------------------ chunk budget, GPU config, determinism


def test_chunk_plan_keeps_every_prompt_inside_the_context() -> None:
    from se363_baseline.runner import plan_article

    cfg = _cfg()
    count = FakeBackend({}).count_tokens
    paragraph = "Công ty cổ phần FPT công bố kết quả kinh doanh quý III với doanh thu tăng trưởng mạnh. " * 12
    long_article = Article("long", "s", "Tiêu đề dài", "\n".join([paragraph] * 40), "")
    for task in ("a0", "b0"):
        plan = plan_article(long_article, count, cfg.prompt_text(task), cfg, task)
        assert len(plan.chunks) > 1
        assert plan.chunks[0].start == 0 and plan.chunks[-1].end == len(long_article.clean_content)
        for chunk in plan.chunks:
            prompt = render(cfg.prompt_text(task), user_message(long_article, chunk, len(plan.chunks)))
            assert count(prompt) + cfg.generation.max_tokens[task] <= cfg.runtime.n_ctx


def test_rtx4060_config_differs_only_in_device_settings() -> None:
    cpu = _cfg()
    gpu = load_config(EXP / "configs" / "baseline_v1_rtx4060.toml", REPO)
    assert gpu.runtime.n_gpu_layers == -1 and cpu.runtime.n_gpu_layers == 0
    assert gpu.generation == cpu.generation and gpu.chunking == cpu.chunking and gpu.model == cpu.model
    assert {t: gpu.prompt_sha256(t) for t in ("a0", "b0")} == {t: cpu.prompt_sha256(t) for t in ("a0", "b0")}
    assert gpu.evaluation == cpu.evaluation
    assert gpu.inference_fingerprint() != cpu.inference_fingerprint()  # CPU checkpoints are never reused
    assert gpu.smoke_output_dir != cpu.smoke_output_dir


def test_gpu_memory_sampler_without_nvidia(monkeypatch: pytest.MonkeyPatch) -> None:
    from se363_baseline import hardware

    monkeypatch.setattr(hardware.shutil, "which", lambda name: None)
    with hardware.GpuMemorySampler() as sampler:
        pass
    assert sampler.to_dict()["available"] is False and sampler.to_dict()["peak_used_mib"] is None


def test_predictions_are_rebuilt_identically_from_raw_responses(tmp_path: Path) -> None:
    cfg = _cfg()
    backend = FakeBackend(
        {
            "a0": '{"entities": [{"text": "FPT", "label": "COMPANY", "field": "clean_content"}]}',
            "b0": json.dumps(
                {
                    "events": [
                        {"event_type": "business_deal", "participants": ["FPT", "NEC"], "evidence": [S1]}
                    ]
                },
                ensure_ascii=False,
            ),
        }
    )
    for task in ("a0", "b0"):
        store = CheckpointStore(tmp_path / f"{task}.jsonl", "fp")
        rows = run_task(cfg, backend, [ART], task, store, "run")
        reloaded = list(CheckpointStore(tmp_path / f"{task}.jsonl", "fp").records.values())
        assert build_predictions([ART], rows, task) == build_predictions([ART], reloaded, task)


def test_batches_are_checkpointed_in_order_and_batch_failures_recorded(tmp_path: Path) -> None:
    cfg = _cfg()
    articles = [Article(f"a{i}", "s", "T", f"Nội dung số {i} về FPT.", "") for i in range(5)]
    articles[3] = Article("a3", "s", "BOOM", "Nội dung lỗi.", "")
    backend = FakeBackend({"a0": '{"entities": []}'}, batch_size=2, error="CUDA error: out of memory")
    rows = run_task(cfg, backend, articles, "a0", CheckpointStore(tmp_path / "a0.jsonl", "fp"), "run", "s1")
    assert backend.batches == [2, 2, 1]
    assert [r["article_id"] for r in rows] == [a.article_id for a in articles]
    assert [r["batch_index"] for r in rows] == [0, 0, 1, 1, 2]
    failed = [r for r in rows if r["error"]]
    assert {r["article_id"] for r in failed} == {"a2", "a3"}  # the whole failing batch
    assert all(r["oom"] for r in failed) and not any(r["oom"] for r in rows if not r["error"])
    assert all(r["session_id"] == "s1" and r["batch_wall_s"] is not None for r in rows)
    retry = FakeBackend({"a0": '{"entities": []}'}, batch_size=2)
    run_task(cfg, retry, articles, "a0", CheckpointStore(tmp_path / "a0.jsonl", "fp"), "run", "s2")
    assert retry.calls == 0  # failures are kept in the checkpoint, never silently regenerated


def test_context_overflow_is_a_recorded_request_error(tmp_path: Path) -> None:
    class Overflow(FakeBackend):
        def generate_batch(self, prompts: list[str], task: str, max_tokens: int) -> list[Generation]:
            return [
                Generation("", 9000, 0, "error", None, None, "prompt plus output budget exceeds the context")
                for _ in prompts
            ]

    rows = run_task(_cfg(), Overflow({}), [ART], "a0", CheckpointStore(tmp_path / "x.jsonl", "fp"), "run")
    assert rows[0]["error"].startswith("prompt plus output") and rows[0]["oom"] is False
    assert build_predictions([ART], rows, "a0")[0]["status"] == "failed"


@pytest.mark.gpu
def test_real_vllm_smoke_one_article() -> None:
    """Loads Qwen/Qwen3-4B BF16 with vLLM on a CUDA GPU (pytest -m gpu on the GPU host)."""
    from se363_baseline.backend import VllmBackend

    cfg = load_config(EXP / "configs" / "baseline_v1_vllm.toml", REPO)
    if not cfg.model.path.joinpath("model-00001-of-00003.safetensors").exists():
        pytest.skip("model snapshot not present")
    backend = VllmBackend(cfg)
    prompt = render(cfg.prompt_text("a0"), user_message(ART, TextChunk(0, 0, len(CONTENT)), 1))
    gens = backend.generate_batch([prompt, prompt], "a0", 512)
    assert len(gens) == 2 and all(g.text.lstrip().startswith("{") for g in gens)
    assert all(g.latency_s is not None for g in gens)


@pytest.mark.gpu
def test_real_model_smoke_one_article() -> None:
    """Loads the pinned GGUF file (run with ``pytest -m gpu``); skipped in the default unit-test run."""
    from se363_baseline.backend import LlamaCppBackend

    cfg = _cfg()
    if not cfg.model.path.exists():
        pytest.skip("model file not present")
    backend = LlamaCppBackend(cfg)
    gen = backend.generate(
        render(cfg.prompt_text("a0"), user_message(ART, TextChunk(0, 0, len(CONTENT)), 1)), "a0", 512
    )
    assert gen.finish_reason in {"stop", "length"} and gen.text.lstrip().startswith("{")
