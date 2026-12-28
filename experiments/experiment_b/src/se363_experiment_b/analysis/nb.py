"""Shared set-up of the error-analysis notebooks: data, evaluator config, official systems, the analysis run and
small writers (tables to CSV, figures into the figure index). Notebooks stay thin: logic lives in the package."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from IPython.display import Image, Markdown, display

from se363_experiment_b.analysis import earun, events
from se363_experiment_b.analysis.systems import IDS, System, load_systems


@dataclass
class Context:
    root: Path
    ds: Any
    ev: Any
    systems: dict[str, System]
    run: Any
    refs: pd.DataFrame = field(default_factory=pd.DataFrame)
    preds: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def fig_dir(self) -> Path:
        return self.run.dir / "figures"

    def table(self, frame: pd.DataFrame, name: str, show: bool = True, index: bool = False, **kw: Any) -> Path:
        path = self.run.path(f"tables/{name}.csv")
        frame.to_csv(path, index=index)
        if show:
            display(frame if not kw.get("head") else frame.head(kw["head"]))
        return path

    def figure(
        self,
        paths: dict[str, str],
        name: str,
        content: str,
        purpose: str,
        finding: str,
        notebook: str,
        width: int = 760,
    ) -> None:
        rel = {k: str(Path(v).relative_to(self.run.dir)) for k, v in paths.items()}
        self.run = earun.note(
            self.run,
            "figures",
            name,
            {"files": rel, "content": content, "purpose": purpose, "finding": finding, "notebook": notebook},
        )
        display(Image(filename=paths["png"], width=width))
        display(Markdown(f"*Phát hiện:* {finding}"))


def md(text: str) -> None:
    display(Markdown(text))


def start(notebook: str, with_events: bool = True, ids: tuple[str, ...] = IDS) -> Context:
    from se363_experiment_a.data import load_repo, repo_root

    from se363_experiment_b.runner import b0_config

    root = repo_root()
    ds = load_repo(root)
    ev = b0_config(root).evaluation
    systems = load_systems(root, ids)
    info = {
        "source": ds.source,
        "location": ds.location,
        "train_articles": len(ds.train_ids),
        "dev_articles": len(ds.dev_ids),
        "file_sha256": dict(ds.hashes),
        "split_version": "v1",
    }
    run = earun.open_run(root, info)
    run = earun.record_inputs(run, systems, root)
    run = earun.note(run, "notebooks", notebook, {"started_at": pd.Timestamp.utcnow().isoformat()})
    ctx = Context(root, ds, ev, systems, run)
    if with_events:
        ctx.refs, ctx.preds = events.all_tables(systems, ds, ev)
    where = run.dir.relative_to(root) if run.dir.is_relative_to(root) else run.dir
    md(
        f"Run phân tích `{run.manifest['run_id']}` → `{where}` · evaluator "
        f"`{ev.version}` · {len(ds.ids('dev'))} bài Dev · hệ thống: {', '.join(systems)}"
    )
    return ctx
