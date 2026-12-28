"""``se363-exp-b``: assets and CPU preflight, budget plan, runs (smoke / gpu_smoke / full), the GPU bundle,
B00 import, the B05/B06 pair decision and Dev scoring, artifact checks.

Development commands never read Test. The Test commands (freeze, test-assets, test-bundle, test-predict,
test-score) go through se363_experiment_b.final_test and refuse to run without the frozen evaluation manifest,
which is written once, after the owner approved the Dev-based selection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from se363_experiment_a.data import repo_root


def cmd_build_assets(args: argparse.Namespace) -> int:
    from se363_experiment_b.preflight import build_assets

    print(json.dumps(build_assets(), indent=1))
    return 0


def cmd_preflight_cpu(args: argparse.Namespace) -> int:
    from se363_experiment_b.preflight import audit, write_report

    report = audit()
    write_report(report, Path(args.out))
    print(json.dumps({k: report[k] for k in ("chunk_plan_vs_b00", "budget_plan")}, indent=1))
    return 0


def cmd_test_access_audit(args: argparse.Namespace) -> int:
    from se363_experiment_b.preflight import test_access_audit, write_report

    report = test_access_audit()
    write_report(report, Path(args.out))
    print(json.dumps({k: v for k, v in report.items() if k != "test_reads"}, indent=1))
    return 0 if report["test_ids_found_anywhere"] == 0 else 1


def cmd_budget(args: argparse.Namespace) -> int:
    from se363_experiment_b.budget import check_plan, load_campaign

    plan = check_plan(load_campaign())
    print(json.dumps(plan, indent=1))
    return 0 if plan["within_credit"] else 1


def cmd_run(args: argparse.Namespace) -> int:
    from se363_experiment_b.pipeline import run

    summary = run(args.experiment, args.profile)
    print(json.dumps({k: summary.get(k) for k in ("experiment_id", "run_id", "status")}, indent=1))
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    from se363_experiment_a.data import load_repo, write_bundle

    from se363_experiment_b import data as data_mod

    root = repo_root()
    ds = load_repo(root)
    assets = data_mod.assets_dir(root)
    names = [
        data_mod.ASSETS_MANIFEST,
        data_mod.INNER_SPLIT,
        data_mod.DEMOS,
        data_mod.NER_CANDIDATES,
        data_mod.VIT5_TOKENS,
    ]
    for n in names[1:]:
        data_mod.read_asset(n, root)  # digest check
    manifest = write_bundle(ds, Path(args.out), {f"experiment_b/{n}": assets / n for n in names})
    print(json.dumps({k: v for k, v in manifest.items() if k != "source_sha256"}, indent=1))
    return 0


def cmd_import_b00(args: argparse.Namespace) -> int:
    from se363_experiment_b.sft_pair import import_b00

    print(json.dumps(import_b00(repo_root()), indent=1))
    return 0


def cmd_score_pair(args: argparse.Namespace) -> int:
    from se363_experiment_b.sft_pair import score_pair

    print(json.dumps(score_pair(repo_root(), Path(args.b05), Path(args.b06)), indent=1))
    return 0


def cmd_score_posthoc(args: argparse.Namespace) -> int:
    from se363_experiment_b.sft_pair import score_posthoc

    print(json.dumps(score_posthoc(repo_root(), Path(args.run).resolve(), args.experiment), indent=1))
    return 0


def cmd_posthoc_preflight(args: argparse.Namespace) -> int:
    from se363_experiment_b.posthoc import preflight

    out = {e: preflight(e) for e in args.experiments}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0 if all(v["requests_over_budget"] == 0 for v in out.values()) else 1


def cmd_error_analysis(args: argparse.Namespace) -> int:
    from se363_experiment_b.analysis.earun import NOTEBOOKS
    from se363_experiment_b.analysis.runner import run_error_analysis

    out = run_error_analysis(repo_root(), tuple(args.notebooks) if args.notebooks else NOTEBOOKS)
    print(json.dumps(out, indent=1))
    return 0 if out["status"] == "completed" else 1


def cmd_report_notebooks(args: argparse.Namespace) -> int:
    from se363_experiment_b.analysis.runner import run_report_notebooks

    out = run_report_notebooks(repo_root(), args.experiments or None)
    print(json.dumps(out, indent=1))
    return 0 if all(v["exit_code"] == 0 and v["cell_errors"] == 0 for v in out.values()) else 1


def cmd_extension_preflight(args: argparse.Namespace) -> int:
    from se363_experiment_b import data as data_mod
    from se363_experiment_b.extension_run import preflight
    from se363_experiment_b.runner import b0_config

    root = repo_root()
    data = data_mod.load("auto", root)
    res = preflight(root, data.dataset, b0_config(root).evaluation, data)
    out = root / "experiments/outputs/experiment_b/_extension_preflight/extension_cpu_preflight.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {k: {kk: vv for kk, vv in v.items() if kk not in ("inner_train", "inner_val")} for k, v in res.items()},
            indent=1,
        )
    )
    return 0


def cmd_final_report(args: argparse.Namespace) -> int:
    from se363_experiment_b.analysis.runner import run_final_report

    res = run_final_report(repo_root())
    print(json.dumps(res, indent=1))
    return 0 if res["status"] == "completed" else 1


def cmd_verify_artifact(args: argparse.Namespace) -> int:
    from se363_experiment_b.artifacts import verify

    rep = verify(Path(args.artifact_dir), args.device, Path(args.run_dir) if args.run_dir else None, args.dev_articles)
    print(
        json.dumps(
            {k: rep.get(k) for k in ("passed", "report_path", "reload", "structure", "dev_regeneration")},
            indent=1,
            default=str,
        )
    )
    return 0 if rep["passed"] else 1


def cmd_check_run(args: argparse.Namespace) -> int:
    from se363_experiment_b.checks import check_run

    res = check_run(Path(args.run_dir))
    print(json.dumps(res, indent=1))
    return 0 if res["passed"] else 1


def cmd_check_artifact(args: argparse.Namespace) -> int:
    from se363_experiment_b.artifacts import check_sums

    res = check_sums(Path(args.artifact_dir))
    print(json.dumps(res, indent=1))
    return 0 if res["passed"] else 1


def cmd_freeze(args: argparse.Namespace) -> int:
    from se363_experiment_b import final_test

    official = json.loads(Path(args.official).read_text())
    print(json.dumps({"frozen": str(final_test.freeze(repo_root(), official, Path(args.selection)))}, indent=1))
    return 0


def cmd_test_assets(args: argparse.Namespace) -> int:
    from se363_experiment_b import final_test

    root = repo_root()
    print(json.dumps(final_test.prepare_test_assets(root, final_test.load_frozen(root, args.frozen)), indent=1))
    return 0


def cmd_test_bundle(args: argparse.Namespace) -> int:
    from se363_experiment_b import final_test

    root = repo_root()
    print(
        json.dumps(
            final_test.write_test_bundle(root, final_test.load_frozen(root, args.frozen), Path(args.out)), indent=1
        )
    )
    return 0


def cmd_test_predict(args: argparse.Namespace) -> int:
    from se363_experiment_b import final_test

    print(
        json.dumps(
            final_test.predict(repo_root(), args.experiment, Path(args.frozen) if args.frozen else None),
            indent=1,
            default=str,
        )
    )
    return 0


def cmd_test_score(args: argparse.Namespace) -> int:
    from se363_experiment_b import final_test

    print(
        json.dumps(final_test.score(repo_root(), args.experiment, Path(args.frozen) if args.frozen else None), indent=1)
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="se363-exp-b")
    sub = ap.add_subparsers(required=True)
    p = sub.add_parser("build-assets", help="inner split, ViT5 added characters, demos, A06 candidates (CPU, no Test)")
    p.set_defaults(fn=cmd_build_assets)
    p = sub.add_parser("preflight-cpu", help="CPU audits: tokenizer round trip, lengths, contexts, chunk plans, budget")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_preflight_cpu)
    p = sub.add_parser("test-access-audit", help="check every asset, cache and the bundle against the Test id list")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_test_access_audit)
    p = sub.add_parser("budget", help="worst-case campaign cost vs credit")
    p.set_defaults(fn=cmd_budget)
    p = sub.add_parser("run", help="one experiment run")
    p.add_argument(
        "experiment", choices=["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B05R", "B08", "B09", "BX01", "BX02"]
    )
    p.add_argument("--profile", required=True, choices=["smoke", "gpu_smoke", "full"])
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("bundle", help="Train/Dev-only GPU bundle with the Experiment B assets")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_bundle)
    p = sub.add_parser("import-b00", help="record the Phase 3.18 B0 Dev artifacts as B00 (digests checked)")
    p.set_defaults(fn=cmd_import_b00)
    p = sub.add_parser("score-sft-pair", help="decide the B05/B06 pair (refit or inner) and score it on Dev")
    p.add_argument("--b05", required=True)
    p.add_argument("--b06", required=True)
    p.set_defaults(fn=cmd_score_pair)
    p = sub.add_parser(
        "error-analysis", help="execute the Experiment B error-analysis notebooks into one analysis run (CPU)"
    )
    p.add_argument("--notebooks", nargs="*")
    p.set_defaults(fn=cmd_error_analysis)
    p = sub.add_parser(
        "report-notebooks", help="execute the per-experiment notebooks into outputs/experiment_b/_executed"
    )
    p.add_argument("--experiments", nargs="*")
    p.set_defaults(fn=cmd_report_notebooks)
    p = sub.add_parser("posthoc-preflight", help="CPU preflight of B08/B09 on Dev: chunk plans and context budget")
    p.add_argument("experiments", nargs="+", choices=["B08", "B09"])
    p.add_argument("--out")
    p.set_defaults(fn=cmd_posthoc_preflight)
    p = sub.add_parser("score-posthoc", help="score a post-hoc repair run (B05R) on Dev, outside _dev_official")
    p.add_argument("experiment", choices=["B05R"])
    p.add_argument("--run", required=True)
    p.set_defaults(fn=cmd_score_posthoc)
    p = sub.add_parser("extension-preflight", help="CPU preflight of BX01/BX02 (Train/Dev only, no model)")
    p.set_defaults(fn=cmd_extension_preflight)
    p = sub.add_parser(
        "final-report", help="execute B10_final_comparison into outputs/experiment_b/_final (after test-score)"
    )
    p.set_defaults(fn=cmd_final_report)
    p = sub.add_parser("verify-artifact", help="reload verification of a model artifact (report in verification/)")
    p.add_argument("artifact_dir")
    p.add_argument("--device", default="cpu")
    p.add_argument("--run-dir")
    p.add_argument("--dev-articles", type=int, default=2)
    p.set_defaults(fn=cmd_verify_artifact)
    p = sub.add_parser("check-run", help="completeness and checksums of a downloaded run")
    p.add_argument("run_dir")
    p.set_defaults(fn=cmd_check_run)
    p = sub.add_parser("check-artifact", help="SHA256SUMS of a model artifact")
    p.add_argument("artifact_dir")
    p.set_defaults(fn=cmd_check_artifact)
    p = sub.add_parser("freeze", help="frozen evaluation manifest (once, after the owner approved the Dev selection)")
    p.add_argument("--official", required=True, help="JSON: ID -> run_dir [, variant, artifact_dir]")
    p.add_argument("--selection", required=True)
    p.set_defaults(fn=cmd_freeze)
    for name, fn, help_ in (
        ("test-assets", cmd_test_assets, "B03 retrieval / B04 candidates for Test (local)"),
        ("test-bundle", cmd_test_bundle, "text-only Test bundle for the GPU"),
    ):
        p = sub.add_parser(name, help=help_ + " (frozen manifest required)")
        p.add_argument("--frozen")
        if name == "test-bundle":
            p.add_argument("--out", required=True)
        p.set_defaults(fn=fn)
    for name, fn in (("test-predict", cmd_test_predict), ("test-score", cmd_test_score)):
        p = sub.add_parser(name, help="frozen manifest required")
        p.add_argument("experiment")
        p.add_argument("--frozen")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
