"""Build the hand-over ZIPs of the human annotation tool.

    uv run python -m human_annotation.package --repo-root ../.. \\
        --sample-dir ../../data/phase3/annotation_v2/sampling_seed42 \\
        --out-dir ../../local_artifacts/annotation_packages

Produces two packages:

* ``SE363_Human_Annotation_Package_v0.5.zip``: tool + pilot/main datasets (full article text). **Local only**:
  share privately, never commit or publish.
* ``SE363_Human_Annotation_Tool_Only_v0.5.zip``: tool + synthetic practice articles only, no corpus text.

Each ZIP holds a SHA256SUMS of its files and gets a ``.zip.sha256`` next to it. Datasets are checked to hold
article fields only (no labels, predictions or review data) before they are copied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path

from human_annotation import GUIDELINE_VERSION
from human_annotation.sampling import ARTICLE_FIELDS

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FULL = "SE363_Human_Annotation_Package_v0.5"
TOOL_ONLY = "SE363_Human_Annotation_Tool_Only_v0.5"
TOOL_FILES = {
    "annotation_tools/__init__.py": PROJECT / "annotation_tools" / "__init__.py",
    "annotation_tools/spans.py": PROJECT / "annotation_tools" / "spans.py",
    "annotation_tools/v04.py": PROJECT / "annotation_tools" / "v04.py",
    "schemas/article_annotation_v0.4.schema.json": PROJECT
    / "schemas"
    / "article_annotation_v0.4.schema.json",
    "pyproject.toml": PROJECT / "pyproject.toml",
    "uv.lock": PROJECT / "uv.lock",
}
HA_FILES = [
    "__init__.py",
    "server.py",
    "store.py",
    "validation.py",
    "static/index.html",
    "static/app.js",
    "static/app.css",
    "schemas/argument_annotation_v0.5-draft.schema.json",
]
FORBIDDEN_KEYS = {
    "entities",
    "events",
    "labels",
    "predictions",
    "review_status",
    "review_flags",
    "participants",
    "evidence",
    "event_type",
    "annotations",
}

START_LINUX = """#!/usr/bin/env bash
# SE363 Human Annotation Tool: start script (Linux/macOS). Requires uv (recommended) or Python >= 3.11.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/tool"
if command -v uv >/dev/null 2>&1; then
  exec uv run --locked --no-dev python -m human_annotation.server --data-root "$ROOT" "$@"
fi
PY="$(command -v python3 || command -v python)"
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "Không thấy uv; tạo môi trường Python tại $ROOT/.venv (cần Internet lần đầu)…"
  "$PY" -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/python" -m pip install --quiet --require-hashes -r "$ROOT/tool/requirements.txt"
fi
exec "$ROOT/.venv/bin/python" -m human_annotation.server --data-root "$ROOT" "$@"
"""

START_WINDOWS = """@echo off
rem SE363 Human Annotation Tool: start script (Windows). Requires uv (recommended) or Python 3.11+.
setlocal
set "ROOT=%~dp0"
cd /d "%ROOT%tool"
where uv >nul 2>nul
if %ERRORLEVEL%==0 (
  uv run --locked --no-dev python -m human_annotation.server --data-root "%ROOT%."
  goto :end
)
if not exist "%ROOT%.venv\\Scripts\\python.exe" (
  echo Khong thay uv; tao moi truong Python tai %ROOT%.venv (can Internet lan dau)...
  py -3 -m venv "%ROOT%.venv" || python -m venv "%ROOT%.venv"
  "%ROOT%.venv\\Scripts\\python.exe" -m pip install --quiet --require-hashes -r "%ROOT%tool\\requirements.txt"
)
"%ROOT%.venv\\Scripts\\python.exe" -m human_annotation.server --data-root "%ROOT%."
:end
pause
"""

ANNOTATIONS_README = """# annotations/

Công cụ tự tạo thư mục con theo mã annotator và dataset:

    annotations/<annotator>/pilot/work/     # mỗi bài một tệp JSON, lưu tự động
    annotations/<annotator>/pilot/backups/  # bản sao lưu ZIP định kỳ
    annotations/<annotator>/pilot/exports/  # kết quả khi bấm "Xuất kết quả"

Không sửa tay các tệp trong work/. Không chép thư mục của người khác vào đây.
Khi nộp kết quả, gửi thư mục exports/<thời điểm>/ mới nhất của từng dataset.
"""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_dataset(path: Path) -> int:
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        extra = set(row) - set(ARTICLE_FIELDS)
        if extra or FORBIDDEN_KEYS & set(row):
            raise SystemExit(f"{path.name}: unexpected fields {sorted(extra)} (labels must never be shipped)")
        count += 1
    return count


def requirements(target: Path) -> None:
    out = subprocess.run(
        ["uv", "export", "--locked", "--no-dev", "--format", "requirements-txt", "--no-emit-project"],
        cwd=PROJECT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    target.write_text(out, encoding="utf-8")


def build_tree(root: Path, name: str, datasets: dict[str, Path], manifest: dict, repo: Path) -> Path:
    pkg = root / name
    if pkg.exists():
        shutil.rmtree(pkg)
    (pkg / "tool" / "human_annotation").mkdir(parents=True)
    for rel, src in TOOL_FILES.items():
        (pkg / "tool" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, pkg / "tool" / rel)
    for rel in HA_FILES:
        (pkg / "tool" / "human_annotation" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / rel, pkg / "tool" / "human_annotation" / rel)
    requirements(pkg / "tool" / "requirements.txt")
    shutil.copy2(
        repo / "experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md",
        pkg / "ANNOTATION_GUIDELINES_v0.5_vi.md",
    )
    (pkg / "schemas").mkdir()
    shutil.copy2(PROJECT / "schemas" / "article_annotation_v0.4.schema.json", pkg / "schemas")
    shutil.copy2(HERE / "schemas" / "argument_annotation_v0.5-draft.schema.json", pkg / "schemas")
    (pkg / "examples").mkdir()
    shutil.copy2(HERE / "examples" / "synthetic_examples.jsonl", pkg / "examples")
    (pkg / "datasets").mkdir()
    counts = {}
    for ds, src in datasets.items():
        counts[ds] = check_dataset(src)
        shutil.copy2(src, pkg / "datasets" / f"{ds}_articles.jsonl")
    manifest = dict(manifest)
    manifest["datasets"] = {
        ds: {
            "file": f"{ds}_articles.jsonl",
            "articles": counts[ds],
            "sha256": sha256_file(pkg / "datasets" / f"{ds}_articles.jsonl"),
        }
        for ds in datasets
    }
    manifest["contains_labels"] = False
    (pkg / "datasets" / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (pkg / "annotations").mkdir()
    (pkg / "annotations" / "README.md").write_text(ANNOTATIONS_README, encoding="utf-8")
    for doc in ("README_vi.md", "QUICK_START_vi.md"):
        text = (HERE / "package_docs" / doc).read_text(encoding="utf-8")
        text = text.replace("{{PACKAGE}}", name).replace(
            "{{DATASETS}}", ", ".join(f"{ds} ({counts[ds]} bài)" for ds in datasets)
        )
        (pkg / doc).write_text(text, encoding="utf-8")
    shots = HERE / "package_docs" / "screenshots"
    if shots.exists():
        shutil.copytree(shots, pkg / "screenshots")
    (pkg / "start_linux.sh").write_text(START_LINUX, encoding="utf-8", newline="\n")
    (pkg / "start_linux.sh").chmod(0o755)
    (pkg / "start_windows.bat").write_text(START_WINDOWS.replace("\n", "\r\n"), encoding="utf-8", newline="")
    files = sorted(p for p in pkg.rglob("*") if p.is_file())
    (pkg / "SHA256SUMS").write_text(
        "".join(f"{sha256_file(p)}  {p.relative_to(pkg).as_posix()}\n" for p in files), encoding="utf-8"
    )
    return pkg


def zip_tree(pkg: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(p for p in pkg.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(
                f"{pkg.name}/{path.relative_to(pkg).as_posix()}", date_time=(2027, 1, 1, 0, 0, 0)
            )
            mode = 0o755 if path.name.endswith(".sh") else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    tmp.replace(target)
    (target.parent / f"{target.name}.sha256").write_text(
        f"{sha256_file(target)}  {target.name}\n", encoding="utf-8"
    )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path("../.."))
    parser.add_argument("--sample-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    repo = args.repo_root.resolve()
    demo = HERE / "examples" / "demo_articles.jsonl"
    manifest = json.loads((args.sample_dir / "dataset_manifest.json").read_text(encoding="utf-8"))
    guideline = repo / "experiments/annotation/guidelines/ANNOTATION_GUIDELINES_v0.5_vi.md"
    # the sample was drawn under the initial v0.5 text; the package ships the current draft
    manifest["sampling_guideline_sha256"] = manifest.pop("guideline_sha256", None)
    manifest["sampling_guideline_version"] = manifest.pop("guideline_version", None)
    manifest["guideline_version"] = GUIDELINE_VERSION
    manifest["guideline_sha256"] = sha256_file(guideline)
    build_dir = args.out_dir / "_build"
    full = build_tree(
        build_dir,
        FULL,
        {
            "pilot": args.sample_dir / "pilot_articles.jsonl",
            "main": args.sample_dir / "main_articles.jsonl",
            "demo": demo,
        },
        manifest,
        repo,
    )
    tool_manifest = {
        "dataset_version": "synthetic-demo-only",
        "guideline_version": manifest["guideline_version"],
        "guideline_sha256": manifest["guideline_sha256"],
        "note": "Tool-only package: no corpus article. Put pilot_articles.jsonl/main_articles.jsonl from the "
        "private data package into datasets/ to annotate real articles.",
    }
    tool = build_tree(build_dir, TOOL_ONLY, {"demo": demo}, tool_manifest, repo)
    for pkg in (full, tool):
        z = zip_tree(pkg, args.out_dir / f"{pkg.name}.zip")
        print(f"{z}  {z.stat().st_size} bytes  sha256 {sha256_file(z)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
