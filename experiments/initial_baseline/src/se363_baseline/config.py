"""Validated, persisted TOML configuration of the Phase 3.18 baseline."""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

TASKS: tuple[str, ...] = ("a0", "b0")
BACKENDS: tuple[str, ...] = ("llama_cpp", "vllm")


class ConfigError(ValueError):
    """The configuration is missing a value or holds an invalid one."""


@dataclass(frozen=True)
class ModelConfig:
    """Pinned model. llama.cpp: one GGUF file (``filename``/``sha256``). vLLM: a local snapshot directory
    of the HF repo at ``revision`` whose files are verified against ``files`` (name -> "sha256:<hex>" for
    LFS files or "gitsha1:<hex>" for small git blobs)."""

    name: str
    repo: str
    revision: str
    filename: str
    sha256: str
    quantization: str
    path: Path
    license: str
    files: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeConfig:
    """Engine-independent runtime settings; n_batch/n_threads/n_gpu_layers apply to llama.cpp only
    (0 for vLLM). ``n_ctx`` is the context window (vLLM ``max_model_len``)."""

    backend: str
    n_ctx: int
    n_batch: int
    n_threads: int
    n_gpu_layers: int
    seed: int
    thinking: bool
    constrained_json: bool


@dataclass(frozen=True)
class VllmConfig:
    """vLLM engine settings. ``batch_size`` is the number of requests submitted per ``LLM.generate``
    call (and the checkpoint flush unit); vLLM schedules them concurrently up to ``max_num_seqs``."""

    dtype: str
    gpu_memory_utilization: float
    max_num_seqs: int
    max_num_batched_tokens: int
    enable_prefix_caching: bool
    enforce_eager: bool
    batch_size: int
    flashinfer_sampler: bool  # False: vLLM's PyTorch top-k/top-p sampler (no FlashInfer JIT build)


@dataclass(frozen=True)
class GenerationConfig:
    temperature: float
    top_k: int
    top_p: float
    min_p: float
    repeat_penalty: float
    presence_penalty: float
    max_tokens: dict[str, int]


@dataclass(frozen=True)
class ChunkConfig:
    max_text_tokens: int
    overlap_tokens: int
    safety_margin_tokens: int


@dataclass(frozen=True)
class EvalConfig:
    """Evaluation protocol parameters, fixed on Train before any Dev evaluation (see EVALUATION_PROTOCOL)."""

    version: str
    evidence_overlap_threshold: float
    participant_weight: float
    length_bin_edges: tuple[int, ...]
    entity_density_bin_edges: tuple[float, ...]
    event_count_bin_edges: tuple[int, ...]
    bootstrap_resamples: int
    bootstrap_seed: int
    bootstrap_unit: str


@dataclass(frozen=True)
class BaselineConfig:
    run_name: str
    articles: Path
    annotations: Path
    splits_dir: Path
    split_manifest: Path
    output_dir: Path
    smoke_output_dir: Path
    smoke_articles: int
    prompts: dict[str, Path]
    prompt_versions: dict[str, str]
    model: ModelConfig
    runtime: RuntimeConfig
    generation: GenerationConfig
    chunking: ChunkConfig
    evaluation: EvalConfig
    source_path: Path
    raw: dict[str, Any]
    vllm: VllmConfig | None = None
    source_articles: Path | None = None  # full Silver snapshot the article subset was derived from

    @property
    def group_mapping(self) -> Path:
        return self.splits_dir / "article_group_mapping.jsonl"

    @property
    def batch_size(self) -> int:
        """Requests per engine call: llama.cpp runs requests one by one."""
        return self.vllm.batch_size if self.vllm is not None else 1

    def prompt_text(self, task: str) -> str:
        return self.prompts[task].read_text(encoding="utf-8")

    def prompt_sha256(self, task: str) -> str:
        return hashlib.sha256(self.prompts[task].read_bytes()).hexdigest()

    def inference_fingerprint(self) -> str:
        """Hash of everything that can change a raw model response (used to key checkpoints)."""
        payload: dict[str, Any] = {
            "model": [self.model.repo, self.model.revision, self.model.filename, self.model.sha256],
            "runtime": asdict(self.runtime),
            "generation": asdict(self.generation),
            "chunking": asdict(self.chunking),
            "prompts": {t: self.prompt_sha256(t) for t in TASKS},
        }
        # Keys added for vLLM only, so llama.cpp fingerprints (and their checkpoints) stay unchanged.
        if self.model.files:
            payload["model_files"] = dict(sorted(self.model.files.items()))
        if self.vllm is not None:
            payload["vllm"] = asdict(self.vllm)
        text = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _get(table: dict[str, Any], key: str, where: str) -> Any:
    if key not in table:
        raise ConfigError(f"missing {where}.{key}" if where else f"missing {key}")
    return table[key]


def _positive(value: Any, name: str) -> int:
    if not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{name} must be a positive integer")
    return value


def load_config(path: Path, repo_root: Path) -> BaselineConfig:
    """Load and validate a baseline config. Relative paths resolve against ``repo_root``
    except prompt paths, which resolve against the config file's experiment directory."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    data = _get(raw, "data", "")
    model = _get(raw, "model", "")
    runtime = _get(raw, "runtime", "")
    gen = _get(raw, "generation", "")
    chunk = _get(raw, "chunking", "")
    ev = _get(raw, "evaluation", "")
    prompts = _get(raw, "prompts", "")
    experiment_dir = path.resolve().parent.parent

    backend = str(_get(runtime, "backend", "runtime"))
    if backend not in BACKENDS:
        raise ConfigError(f"runtime.backend must be one of {BACKENDS}")
    llama = backend == "llama_cpp"
    model_cfg = ModelConfig(
        name=str(_get(model, "name", "model")),
        repo=str(_get(model, "repo", "model")),
        revision=str(_get(model, "revision", "model")),
        filename=str(_get(model, "filename", "model")) if llama else str(model.get("filename", "")),
        sha256=str(_get(model, "sha256", "model")) if llama else str(model.get("sha256", "")),
        quantization=str(_get(model, "quantization", "model")),
        path=repo_root / str(_get(model, "path", "model")),
        license=str(model.get("license", "")),
        files={str(k): str(v) for k, v in model.get("files", {}).items()},
    )
    if len(model_cfg.revision) != 40:
        raise ConfigError("model.revision must be a full commit id")
    if llama and len(model_cfg.sha256) != 64:
        raise ConfigError("model.sha256 must be the SHA-256 of the GGUF file")
    if not llama:
        if not model_cfg.files:
            raise ConfigError("model.files must pin every file of the vLLM model snapshot")
        for name, digest in model_cfg.files.items():
            kind, _, value = digest.partition(":")
            if (kind, len(value)) not in {("sha256", 64), ("gitsha1", 40)}:
                raise ConfigError(f"model.files[{name!r}] must be 'sha256:<64 hex>' or 'gitsha1:<40 hex>'")
    runtime_cfg = RuntimeConfig(
        backend=backend,
        n_ctx=_positive(_get(runtime, "n_ctx", "runtime"), "runtime.n_ctx"),
        n_batch=_positive(_get(runtime, "n_batch", "runtime"), "runtime.n_batch") if llama else 0,
        n_threads=_positive(_get(runtime, "n_threads", "runtime"), "runtime.n_threads") if llama else 0,
        n_gpu_layers=int(_get(runtime, "n_gpu_layers", "runtime")) if llama else 0,
        seed=int(_get(runtime, "seed", "runtime")),
        thinking=bool(_get(runtime, "thinking", "runtime")),
        constrained_json=bool(_get(runtime, "constrained_json", "runtime")),
    )
    vllm_cfg = None
    if not llama:
        vt = _get(raw, "vllm", "")
        vllm_cfg = VllmConfig(
            dtype=str(_get(vt, "dtype", "vllm")),
            gpu_memory_utilization=float(_get(vt, "gpu_memory_utilization", "vllm")),
            max_num_seqs=_positive(_get(vt, "max_num_seqs", "vllm"), "vllm.max_num_seqs"),
            max_num_batched_tokens=_positive(
                _get(vt, "max_num_batched_tokens", "vllm"), "vllm.max_num_batched_tokens"
            ),
            enable_prefix_caching=bool(_get(vt, "enable_prefix_caching", "vllm")),
            enforce_eager=bool(_get(vt, "enforce_eager", "vllm")),
            batch_size=_positive(_get(vt, "batch_size", "vllm"), "vllm.batch_size"),
            flashinfer_sampler=bool(_get(vt, "flashinfer_sampler", "vllm")),
        )
        if vllm_cfg.dtype not in {"bfloat16", "float16"}:
            raise ConfigError("vllm.dtype must be bfloat16 or float16 (no silent quantization)")
        if not 0 < vllm_cfg.gpu_memory_utilization <= 0.95:
            raise ConfigError("vllm.gpu_memory_utilization must be in (0, 0.95]")
    if runtime_cfg.thinking:
        raise ConfigError(
            "the Phase 3.18 baseline runs Qwen3 in non-thinking mode (runtime.thinking = false)"
        )
    max_tokens = {str(k): int(v) for k, v in _get(gen, "max_tokens", "generation").items()}
    if set(max_tokens) != set(TASKS) or any(v <= 0 for v in max_tokens.values()):
        raise ConfigError("generation.max_tokens must give a positive budget for a0 and b0")
    gen_cfg = GenerationConfig(
        temperature=float(_get(gen, "temperature", "generation")),
        top_k=int(_get(gen, "top_k", "generation")),
        top_p=float(_get(gen, "top_p", "generation")),
        min_p=float(_get(gen, "min_p", "generation")),
        repeat_penalty=float(_get(gen, "repeat_penalty", "generation")),
        presence_penalty=float(_get(gen, "presence_penalty", "generation")),
        max_tokens=max_tokens,
    )
    chunk_cfg = ChunkConfig(
        max_text_tokens=_positive(_get(chunk, "max_text_tokens", "chunking"), "chunking.max_text_tokens"),
        overlap_tokens=int(_get(chunk, "overlap_tokens", "chunking")),
        safety_margin_tokens=int(_get(chunk, "safety_margin_tokens", "chunking")),
    )
    if not 0 <= chunk_cfg.overlap_tokens < chunk_cfg.max_text_tokens // 2:
        raise ConfigError("chunking.overlap_tokens must be in [0, max_text_tokens / 2)")
    eval_cfg = EvalConfig(
        version=str(_get(ev, "version", "evaluation")),
        evidence_overlap_threshold=float(_get(ev, "evidence_overlap_threshold", "evaluation")),
        participant_weight=float(_get(ev, "participant_weight", "evaluation")),
        length_bin_edges=tuple(int(x) for x in _get(ev, "length_bin_edges", "evaluation")),
        entity_density_bin_edges=tuple(float(x) for x in _get(ev, "entity_density_bin_edges", "evaluation")),
        event_count_bin_edges=tuple(int(x) for x in _get(ev, "event_count_bin_edges", "evaluation")),
        bootstrap_resamples=_positive(_get(ev, "bootstrap_resamples", "evaluation"), "bootstrap_resamples"),
        bootstrap_seed=int(_get(ev, "bootstrap_seed", "evaluation")),
        bootstrap_unit=str(_get(ev, "bootstrap_unit", "evaluation")),
    )
    if not 0 < eval_cfg.evidence_overlap_threshold <= 1:
        raise ConfigError("evaluation.evidence_overlap_threshold must be in (0, 1]")
    if not 0 <= eval_cfg.participant_weight < 1:
        raise ConfigError("evaluation.participant_weight must be in [0, 1)")
    for edges in (
        eval_cfg.length_bin_edges,
        eval_cfg.entity_density_bin_edges,
        eval_cfg.event_count_bin_edges,
    ):
        if list(edges) != sorted(set(edges)):
            raise ConfigError("evaluation bin edges must be strictly increasing")
    if eval_cfg.bootstrap_unit not in {"leakage_group", "article"}:
        raise ConfigError("evaluation.bootstrap_unit must be 'leakage_group' or 'article'")
    prompt_paths = {t: experiment_dir / str(_get(prompts, t, "prompts")) for t in TASKS}
    prompt_versions = {t: str(_get(prompts, f"{t}_version", "prompts")) for t in TASKS}
    cfg = BaselineConfig(
        run_name=str(_get(raw, "run_name", "")),
        articles=repo_root / str(_get(data, "articles", "data")),
        annotations=repo_root / str(_get(data, "annotations", "data")),
        splits_dir=repo_root / str(_get(data, "splits_dir", "data")),
        split_manifest=repo_root / str(_get(data, "split_manifest", "data")),
        output_dir=repo_root / str(_get(data, "output_dir", "data")),
        smoke_output_dir=repo_root / str(_get(data, "smoke_output_dir", "data")),
        smoke_articles=_positive(_get(data, "smoke_articles", "data"), "data.smoke_articles"),
        prompts=prompt_paths,
        prompt_versions=prompt_versions,
        model=model_cfg,
        runtime=runtime_cfg,
        generation=gen_cfg,
        chunking=chunk_cfg,
        evaluation=eval_cfg,
        source_path=path.resolve(),
        raw=raw,
        vllm=vllm_cfg,
        source_articles=repo_root / str(data["source_articles"]) if "source_articles" in data else None,
    )
    # Reference annotations are needed only for evaluation (the GPU host receives none) and the article
    # subset is created by export-bundle; both are checked where they are used.
    for p in (cfg.split_manifest, *prompt_paths.values()):
        if not p.exists():
            raise ConfigError(f"input file does not exist: {p}")
    return cfg
