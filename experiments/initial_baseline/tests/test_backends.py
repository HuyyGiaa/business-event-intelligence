"""Backend adapter tests with fake ``vllm``/``torch`` modules: no engine, no GPU, no download."""

from __future__ import annotations

import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

from se363_baseline.backend import (
    BackendUnavailable,
    ModelFileError,
    VllmBackend,
    create_backend,
    git_blob_sha1,
    request_timing,
    verify_snapshot,
)
from se363_baseline.config import load_config
from se363_baseline.prompting import A0_SCHEMA

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[1]


class FakeTokenizer:
    chat_template = "{{ template }}"

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        assert add_special_tokens is False
        return list(range(max(1, len(text) // 4)))


class FakeEngine:
    def __init__(self) -> None:
        self.calls: list[tuple[list, list]] = []

    def get_tokenizer(self) -> FakeTokenizer:
        return FakeTokenizer()

    def generate(self, prompts: list, params: list, use_tqdm: bool = True) -> list:
        self.calls.append((prompts, params))
        outputs = []
        for i, prompt in enumerate(prompts):
            completion = types.SimpleNamespace(
                text=f'{{"entities": []}} #{i}', token_ids=[1] * (i + 3), finish_reason="stop"
            )
            metrics = types.SimpleNamespace(
                queued_ts=10.0,
                scheduled_ts=10.5,
                first_token_ts=11.0,
                last_token_ts=12.0 + i,
                first_token_latency=1.0,
                num_preemptions=0,
            )
            outputs.append(
                types.SimpleNamespace(
                    outputs=[completion], prompt_token_ids=prompt["prompt_token_ids"], metrics=metrics
                )
            )
        return outputs


@pytest.fixture
def fake_engine_modules(monkeypatch: pytest.MonkeyPatch):
    def install(cuda: bool = True) -> None:
        torch = types.ModuleType("torch")
        torch.__version__ = "fake-torch"
        torch.version = types.SimpleNamespace(cuda="13.0")
        torch.cuda = types.SimpleNamespace(
            is_available=lambda: cuda,
            get_device_name=lambda i: "Fake RTX 4090",
            get_device_capability=lambda i: (8, 9),
        )
        vllm = types.ModuleType("vllm")
        vllm.__version__ = "0.35.0-fake"

        class SamplingParams:
            def __init__(self, **kwargs: object) -> None:
                self.__dict__.update(kwargs)

        class StructuredOutputsParams:
            def __init__(self, json: object = None) -> None:
                self.json = json

        vllm.LLM = object
        vllm.SamplingParams = SamplingParams
        sampling = types.ModuleType("vllm.sampling_params")
        sampling.StructuredOutputsParams = StructuredOutputsParams
        monkeypatch.setitem(sys.modules, "torch", torch)
        monkeypatch.setitem(sys.modules, "vllm", vllm)
        monkeypatch.setitem(sys.modules, "vllm.sampling_params", sampling)

    return install


def vllm_config():
    return load_config(EXP / "configs" / "baseline_v1_vllm.toml", REPO)


def test_vllm_batch_is_one_engine_call_with_pinned_sampling(fake_engine_modules) -> None:
    fake_engine_modules()
    engine = FakeEngine()
    backend = VllmBackend(vllm_config(), verify_files=False, engine=engine)
    prompts = ["a" * 40, "b" * 80, "c" * 120]
    gens = backend.generate_batch(prompts, "a0", 512)
    assert len(engine.calls) == 1  # real batching: all requests submitted together
    submitted, params = engine.calls[0]
    assert [len(p["prompt_token_ids"]) for p in submitted] == [10, 20, 30]
    p = params[0]
    assert (p.temperature, p.top_p, p.top_k, p.min_p, p.presence_penalty, p.repetition_penalty) == (
        0.7,
        0.8,
        20,
        0.0,
        1.5,
        1.0,
    )
    assert p.seed == 318 and p.max_tokens == 512 and p.stop == ["<|im_end|>", "<|endoftext|>"]
    assert p.structured_outputs.json == json.loads(json.dumps(A0_SCHEMA))
    assert [g.text for g in gens] == ['{"entities": []} #0', '{"entities": []} #1', '{"entities": []} #2']
    assert [g.completion_tokens for g in gens] == [3, 4, 5] and gens[1].prompt_tokens == 20
    assert [g.latency_s for g in gens] == [2.0, 3.0, 4.0]  # engine queue -> last token, per request
    assert gens[0].timing["first_token_latency_s"] == 1.0 and gens[0].timing["decode_s"] == 1.0
    assert backend.metadata()["gpu_name"] == "Fake RTX 4090" and backend.batch_size == 64


def test_vllm_sampler_choice_is_pinned_by_the_config(fake_engine_modules, monkeypatch) -> None:
    fake_engine_modules()
    monkeypatch.delenv("VLLM_USE_FLASHINFER_SAMPLER", raising=False)
    backend = VllmBackend(vllm_config(), verify_files=False, engine=FakeEngine())
    assert backend.metadata()["VLLM_USE_FLASHINFER_SAMPLER"] == "0"
    monkeypatch.setenv("VLLM_USE_FLASHINFER_SAMPLER", "1")
    with pytest.raises(BackendUnavailable, match="contradicts"):
        VllmBackend(vllm_config(), verify_files=False, engine=FakeEngine())


def test_vllm_context_overflow_is_rejected_per_request(fake_engine_modules) -> None:
    fake_engine_modules()
    engine = FakeEngine()
    backend = VllmBackend(vllm_config(), verify_files=False, engine=engine)
    too_long = "x" * (4 * 8000)
    gens = backend.generate_batch(["short prompt", too_long], "b0", 1536)
    assert len(engine.calls[0][0]) == 1  # the overflowing request is never sent
    assert gens[0].error is None and gens[1].error is not None and gens[1].finish_reason == "error"


def test_vllm_refuses_to_run_without_cuda_or_package(
    fake_engine_modules, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_engine_modules(cuda=False)
    with pytest.raises(BackendUnavailable, match="no CPU fallback"):
        VllmBackend(vllm_config(), verify_files=False, engine=FakeEngine())
    monkeypatch.setitem(sys.modules, "vllm", None)
    with pytest.raises(BackendUnavailable, match="not installed"):
        create_backend(vllm_config())  # never substitutes llama.cpp


def test_request_timing_absent_metrics_is_none() -> None:
    assert request_timing(None) is None
    assert request_timing(types.SimpleNamespace(last_token_ts=0.0)) is None


def test_verify_snapshot_checks_sha256_and_git_blob_sha1(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_bytes(b"hello\n")
    (tmp_path / "w.bin").write_bytes(b"weights")
    assert git_blob_sha1(tmp_path / "hello.txt") == "ce013625030ba8dba906f756967f9e9ca394464a"
    files = {
        "hello.txt": "gitsha1:ce013625030ba8dba906f756967f9e9ca394464a",
        "w.bin": "sha256:" + hashlib.sha256(b"weights").hexdigest(),
    }
    assert verify_snapshot(tmp_path, files) == files
    with pytest.raises(ModelFileError):
        verify_snapshot(tmp_path, {"w.bin": "sha256:" + "0" * 64})
    with pytest.raises(ModelFileError):
        verify_snapshot(tmp_path, {"absent.bin": "sha256:" + "0" * 64})


@pytest.mark.tokenizer
def test_render_matches_the_pinned_qwen3_chat_template_non_thinking() -> None:
    """Needs the pinned tokenizer files (data/models/...) and the ``tokenizer`` extra."""
    transformers = pytest.importorskip("transformers")
    from se363_nlp_core.chunking import TextChunk
    from se363_nlp_core.contracts import Article

    from se363_baseline.prompting import render, user_message

    cfg = vllm_config()
    if not (cfg.model.path / "tokenizer_config.json").exists():
        pytest.skip("pinned tokenizer files not present")
    tok = transformers.AutoTokenizer.from_pretrained(str(cfg.model.path), local_files_only=True)
    art = Article("x", "s", "Tiêu đề", "FPT ký hợp đồng với NEC.\nDòng hai.", "")
    for task in ("a0", "b0"):
        system = cfg.prompt_text(task)
        user = user_message(art, TextChunk(0, 0, len(art.clean_content)), 1)
        reference = tok.apply_chat_template(
            [{"role": "system", "content": system.strip()}, {"role": "user", "content": user}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        assert render(system, user) == reference
        assert reference.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
