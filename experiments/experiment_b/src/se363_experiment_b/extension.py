"""Experiment B Extension (exploratory study, owner approval 2026-12-28): BX01 and BX02, Train and Dev only.

* **BX01 hybrid event verification** (adapted from Reflective Agreement, EMNLP 2025; not a reproduction): the
  official B06 refit Dev events are kept unchanged; the B03 Dev events are candidates. A deterministic,
  label-free filter (:func:`bx01_candidates`) keeps a candidate only if its type is in the taxonomy, every
  evidence excerpt is found in the article (grounding ``exact`` or ``normalized``) and it does not duplicate a
  B06 event or an earlier candidate (evidence overlap coefficient >= 0.5, any type; the evaluator's evidence
  similarity computed between predictions only). Qwen3-4B base (no adapter) then answers ACCEPT or REJECT for
  each remaining candidate (:func:`verifier_prompt`); only accepted candidates are added (:func:`bx01_merge`).
  No Dev label enters the filter, the verifier or the merge; :func:`bx01_audit` (naive union, oracle,
  recoverable FN) reads the labels and is a diagnostic only.
* **BX02 event-type-conditioned QLoRA** (adapted from guideline-based instruction tuning for EE, Findings ACL
  2025): one prompt per (article chunk, event type) asks only for events of that type; the training data and
  the merge rule live here, the training and generation in :mod:`se363_experiment_b.bx02`."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from se363_baseline.evaluation import event_item, evidence_score, normalize_name
from se363_nlp_core.contracts import Article

TYPES = ("earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other")
ACCEPT_GROUNDING = ("exact", "normalized")
DUP_THRESHOLD = 0.5

B06_DEV = "experiments/outputs/experiment_b/B06_qwen3_qlora/run_20261227T151437Z-s2-0e3c11ff-full"
B03_DEV = "experiments/outputs/experiment_b/B03_fewshot_retrieval/run_20261227T150646Z-s318-e23f4362-full"
B06_REFIT_PRED = f"{B06_DEV}/predictions/refit_dev_predictions.jsonl"
B06_INNER_PRED = f"{B06_DEV}/predictions/inner_dev_predictions.jsonl"
B03_PRED = f"{B03_DEV}/predictions/dev_predictions.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checked_predictions(root: Path, rel: str) -> tuple[dict[str, dict[str, Any]], str]:
    """Predictions of an official run, after its SHA256SUMS (every file of the run) are verified."""
    from se363_experiment_a.runs import verify_checksums
    from se363_nlp_core.io import sha256_file

    path = Path(root) / rel
    run = path.parents[1]
    bad = verify_checksums(run)
    if bad:
        raise RuntimeError(f"{run}: checksums differ: {bad}")
    return {p["article_id"]: p for p in read_jsonl(path)}, sha256_file(path)


# ----------------------------------------------------------------------------------------- BX01


def _item(article: Article, e: Mapping[str, Any]) -> Any:
    return event_item(article, e["event_type"], e["participants"], e["evidence"])


def bx01_candidates(
    article: Article, b06: Mapping[str, Any], b03: Mapping[str, Any], threshold: float = DUP_THRESHOLD
) -> list[dict[str, Any]]:
    """One record per B03 event of the article with the filter decision (no reference annotation is read)."""
    kept = [_item(article, e) for e in b06.get("events") or []] if b06.get("status") != "failed" else []
    n_b06 = len(kept)
    out = []
    events = b03.get("events") or [] if b03.get("status") != "failed" else []
    for j, e in enumerate(events):
        methods = [g["method"] if g else None for g in e.get("evidence_grounding") or []]
        rec: dict[str, Any] = {
            "article_id": article.article_id,
            "candidate_index": j,
            "event_type": e["event_type"],
            "participants": list(e.get("participants") or []),
            "evidence": list(e.get("evidence") or []),
            "grounding_methods": methods,
        }
        if e["event_type"] not in TYPES or not isinstance(e.get("participants"), list):
            rec.update(stage="filter", decision="rejected", reason="invalid_schema")
        elif not e.get("evidence"):
            rec.update(stage="filter", decision="rejected", reason="no_evidence")
        elif len(methods) != len(e["evidence"]) or any(m not in ACCEPT_GROUNDING for m in methods):
            rec.update(stage="filter", decision="rejected", reason="evidence_not_verbatim")
        else:
            item = _item(article, e)
            scores = [evidence_score(item.spans, k.spans) for k in kept]
            best = max(range(len(scores)), key=scores.__getitem__) if scores else None
            if best is not None and scores[best] >= threshold:
                rec.update(
                    stage="filter",
                    decision="rejected",
                    reason="duplicate_of_b06" if best < n_b06 else "duplicate_of_candidate",
                    duplicate_of=best if best < n_b06 else best - n_b06,
                    duplicate_type_differs=kept[best].event_type != e["event_type"],
                    evidence_overlap=round(scores[best], 4),
                )
            else:
                rec.update(
                    stage="filter",
                    decision="to_verifier",
                    reason="new_grounded_candidate",
                    max_overlap_with_b06=round(max(scores[:n_b06]), 4) if n_b06 else 0.0,
                )
                kept.append(item)
        out.append(rec)
    return out


def union_predictions(
    b06: Mapping[str, Mapping[str, Any]],
    b03: Mapping[str, Mapping[str, Any]],
    candidates: Sequence[Mapping[str, Any]],
    accept: Any,
    tag: str,
) -> list[dict[str, Any]]:
    """B06 predictions + the B03 events whose candidate record satisfies ``accept`` (appended in B03 order)."""
    by_article: dict[str, list[Mapping[str, Any]]] = {}
    for c in candidates:
        if accept(c):
            by_article.setdefault(c["article_id"], []).append(c)
    out = []
    for aid, p in b06.items():
        row = json.loads(json.dumps(p))
        added = [b03[aid]["events"][c["candidate_index"]] for c in by_article.get(aid, [])]
        if added and row.get("status") == "failed":
            row["status"] = "ok_from_candidates"
        row["events"] = list(row.get("events") or []) + [json.loads(json.dumps(e)) for e in added]
        row[tag] = {"b06_events": len(p.get("events") or []), "added": len(added)}
        out.append(row)
    return out


def candidate_labels(
    article: Article,
    gold_events: Sequence[Any],
    b06_events: Sequence[Mapping[str, Any]],
    added: Sequence[Mapping],
    ev: Any,
) -> list[bool]:
    """Diagnostic (reads the reference): for B06 events + ``added``, whether each added event is a typed TP of the
    evaluator's one-to-one matching on the merged list."""
    from se363_baseline.evaluation import match_events

    gold = [event_item(article, g.event_type, g.participants, g.evidence) for g in gold_events]
    pred = [_item(article, e) for e in list(b06_events) + list(added)]
    t = match_events(gold, pred, ev.evidence_overlap_threshold, ev.participant_weight, typed=True)
    matched = {pi for _, pi in t}
    n = len(b06_events)
    return [n + k in matched for k in range(len(added))]


def bx01_audit(root: Path, dataset: Any, ev: Any) -> dict[str, Any]:
    """CPU audit before the GPU: candidate counts per filter reason, B06 FN recoverable by a candidate, naive
    union (B06 + every filtered candidate) and the oracle (B06 + only the candidates that are typed TPs in the
    naive union). Union and oracle read the Dev labels: diagnostics, not model results."""
    from se363_experiment_b.evaluate import headline, score

    b06, b06_sha = checked_predictions(root, B06_REFIT_PRED)
    b03, b03_sha = checked_predictions(root, B03_PRED)
    ids = dataset.ids("dev")
    if set(b06) != set(ids) or set(b03) != set(ids):
        raise RuntimeError("B06/B03 Dev predictions do not cover the Dev split exactly")
    cands = []
    for aid in ids:
        cands.extend(bx01_candidates(dataset.articles[aid], b06[aid], b03[aid]))
    to_v = lambda c: c["decision"] == "to_verifier"  # noqa: E731
    naive = union_predictions(b06, b03, cands, to_v, "bx01_naive")
    for aid in ids:
        mine = [c for c in cands if c["article_id"] == aid and to_v(c)]
        if not mine:
            continue
        added = [b03[aid]["events"][c["candidate_index"]] for c in mine]
        labels = candidate_labels(
            dataset.articles[aid], dataset.references[aid].events, b06[aid].get("events") or [], added, ev
        )
        for c, ok in zip(mine, labels, strict=True):
            c["diagnostic_typed_tp_in_union"] = ok
    oracle = union_predictions(b06, b03, cands, lambda c: c.get("diagnostic_typed_tp_in_union", False), "bx01_oracle")
    res = {}
    for name, preds in (("B06_refit", list(b06.values())), ("naive_union", naive), ("oracle_upper_bound", oracle)):
        m, rows, _ = score(preds, dataset, ids, ev)
        res[name] = {"headline": headline(m), "metrics": m, "rows": rows}
    reasons: dict[str, int] = {}
    for c in cands:
        reasons[c["reason"]] = reasons.get(c["reason"], 0) + 1
    to_verify = [c for c in cands if to_v(c)]
    b06_t = res["B06_refit"]["metrics"]["typed_event_micro"]
    oracle_t = res["oracle_upper_bound"]["metrics"]["typed_event_micro"]
    return {
        "inputs": {
            "b06_refit_dev": {"path": B06_REFIT_PRED, "sha256": b06_sha},
            "b03_dev": {"path": B03_PRED, "sha256": b03_sha},
        },
        "b03_candidates": len(cands),
        "b06_events": sum(len(p.get("events") or []) for p in b06.values()),
        "filter_reasons": reasons,
        "schema_valid": sum(c["reason"] != "invalid_schema" for c in cands),
        "evidence_valid": sum(
            c["reason"] not in ("invalid_schema", "no_evidence", "evidence_not_verbatim") for c in cands
        ),
        "duplicates_of_b06": reasons.get("duplicate_of_b06", 0),
        "to_verifier": len(to_verify),
        "articles_with_candidates": len({c["article_id"] for c in to_verify}),
        "diagnostic": {
            "note": "reads the Dev labels; diagnostic only, never an input of BX01",
            "candidates_typed_tp_in_union": sum(bool(c.get("diagnostic_typed_tp_in_union")) for c in to_verify),
            "candidates_fp_in_union": sum(not c.get("diagnostic_typed_tp_in_union") for c in to_verify),
            "b06_fn": b06_t["fn"],
            "b06_fn_recoverable": oracle_t["tp"] - b06_t["tp"],
            "naive_union": res["naive_union"]["headline"],
            "oracle_upper_bound": res["oracle_upper_bound"]["headline"],
            "b06_refit": res["B06_refit"]["headline"],
        },
        "_candidates": cands,
        "_results": res,
    }


VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "maxLength": 400},
        "decision": {"type": "string", "enum": ["ACCEPT", "REJECT"]},
    },
    "required": ["reason", "decision"],
}


def event_line(e: Mapping[str, Any], k: int | None = None) -> str:
    parts = ", ".join(e.get("participants") or []) or "(none)"
    quoted = " | ".join(f'"{x}"' for x in e.get("evidence") or [])
    head = f"[{k}] " if k is not None else ""
    return f"{head}event_type: {e['event_type']}; participants: {parts}; evidence: {quoted}"


def verifier_user(
    article: Article, b06_events: Sequence[Mapping[str, Any]], candidate: Mapping[str, Any], template: str
) -> str:
    """The whole article (title + full text: verification needs the context of the evidence), the B06 events and
    one candidate. The guideline is the system prompt (the B0/B01 annotation guideline, unchanged)."""
    listing = "\n".join(event_line(e, k) for k, e in enumerate(b06_events, start=1)) or "(none)"
    return template.format(
        title=article.title, content=article.clean_content, events=listing, candidate=event_line(candidate)
    )


def parse_verdict(text: str) -> tuple[str | None, str]:
    """(``ACCEPT`` | ``REJECT`` | None for an invalid output, reason)."""
    from se363_nlp_core.parsing import ParseError, extract_json_object

    try:
        obj = extract_json_object(text)
    except (ParseError, ValueError):
        return None, ""
    d = obj.get("decision") if isinstance(obj, dict) else None
    return (d if d in ("ACCEPT", "REJECT") else None), str(obj.get("reason", "")) if isinstance(obj, dict) else ""


# ----------------------------------------------------------------------------------------- BX02


def merge_typed(
    article: Article, per_type: Mapping[str, Sequence[Mapping[str, Any]]], threshold: float = DUP_THRESHOLD
):
    """Pre-registered BX02 merge of the six per-type outputs of one article (no reference read).

    Types are visited in :data:`TYPES` order and events in output order. An event is dropped as a duplicate only
    when an already-kept event has the **same type** and evidence overlap coefficient >= ``threshold``.
    Cross-type near-duplicates are kept (two prompts may legitimately describe one sentence differently) and
    logged. An event whose ``event_type`` differs from its prompt's type is kept with the type the model wrote
    and logged as ``type_mismatch``; it is never re-typed."""
    kept_items: list[Any] = []
    kept: list[dict[str, Any]] = []
    log = []
    for t in TYPES:
        for j, e in enumerate(per_type.get(t) or []):
            item = _item(article, e)
            rec = {
                "article_id": article.article_id,
                "prompt_type": t,
                "index": j,
                "event_type": e["event_type"],
                "type_mismatch": e["event_type"] != t,
            }
            same = [
                (evidence_score(item.spans, k.spans), i)
                for i, k in enumerate(kept_items)
                if k.event_type == e["event_type"]
            ]
            cross = [
                (evidence_score(item.spans, k.spans), i)
                for i, k in enumerate(kept_items)
                if k.event_type != e["event_type"]
            ]
            best_same = max(same) if same else (0.0, None)
            best_cross = max(cross) if cross else (0.0, None)
            if best_same[1] is not None and best_same[0] >= threshold:
                rec.update(fate="duplicate_dropped", duplicate_of=best_same[1], overlap=round(best_same[0], 4))
            else:
                rec.update(fate="kept", merged_index=len(kept))
                if best_cross[1] is not None and best_cross[0] >= threshold:
                    rec.update(cross_type_near_duplicate_of=best_cross[1], cross_overlap=round(best_cross[0], 4))
                kept.append(dict(e, bx02_prompt_type=t))
                kept_items.append(item)
            log.append(rec)
    return kept, log


def type_targets(events: Sequence[Any]) -> dict[str, list[Any]]:
    return {t: [e for e in events if e.event_type == t] for t in TYPES}


def negative_pick(article_id: str, event_type: str, seed: int, rate: float) -> bool:
    """Deterministic negative sampling: keep a (article, type) pair without events iff a hash of the pair and the
    seed falls below ``rate`` (independent of order and of the other pairs)."""
    h = hashlib.sha256(f"{seed}:{article_id}:{event_type}".encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF < rate


def names_in(events: Sequence[Mapping[str, Any]]) -> set[str]:
    return {normalize_name(p) for e in events for p in e.get("participants") or []}
