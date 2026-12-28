"""Local check of downloaded B05/B05-R/B06 checkpoints before the instance is destroyed (owner rule 2026-12-28):
sha256 of every file, ``best.pt`` reloads and equals the exported artifact of its phase (``artifacts.verify`` with
``checkpoint=``), ``last.pt`` reloads as a resume state (model + optimizer + scheduler + epoch). Writes
``checkpoint_verification.json`` next to the checkpoints. Usage: verify_checkpoints.py CKPT_RUN_DIR RUN_DIR"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import torch

from se363_experiment_b.artifacts import verify


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 24), b""):
            h.update(block)
    return h.hexdigest()


def main(ckpt_run: Path, run_dir: Path) -> int:
    art_parent = ckpt_run.parent.parent
    out: dict = {"checkpoint_dir": str(ckpt_run), "run_dir": str(run_dir), "phases": {}}
    ok = True
    for phase_dir in sorted(p for p in ckpt_run.iterdir() if p.is_dir()):
        phase = phase_dir.name
        rec: dict = {"files": {}}
        for f in sorted(phase_dir.glob("*.pt")):
            want = (phase_dir / f"{f.name}.sha256").read_text().split()[0]
            got = sha(f)
            rec["files"][f.name] = {"bytes": f.stat().st_size, "sha256": got, "sha256_ok": got == want}
            ok &= got == want
        last = phase_dir / "last.pt"
        if last.exists():
            state = torch.load(last, map_location="cpu", weights_only=False)
            keys = sorted(state)
            rec["last_pt"] = {
                "keys": keys,
                "epoch": state.get("epoch"),
                "mode": state.get("mode"),
                "has_optimizer": "optimizer" in state,
                "has_scheduler": "scheduler" in state,
            }
            ok &= "optimizer" in state and "model" in state
            del state
        else:
            rec["last_pt"] = None
            ok = False
        art = next(iter(sorted(art_parent.glob(f"{run_dir.name.removeprefix('run_')}__{phase}"))), None)
        if (phase_dir / "best.pt").exists() and art is not None:
            rep = verify(art, "cpu", run_dir, 0, checkpoint=phase_dir / "best.pt")
            rec["best_equals_artifact"] = {"artifact": str(art), "passed": rep["passed"], "report": rep["report_path"]}
            ok &= rep["passed"]
        else:
            rec["best_equals_artifact"] = None
            ok = False
        out["phases"][phase] = rec
    out["passed"] = bool(ok)
    (ckpt_run / "checkpoint_verification.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    print("CHECKPOINTS VERIFIED" if ok else "CHECKPOINT VERIFICATION FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
