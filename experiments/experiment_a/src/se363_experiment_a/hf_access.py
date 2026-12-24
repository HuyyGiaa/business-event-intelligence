"""Check access to the gated PhoBERT-base checkpoint at the pinned revision, without downloading weights.

The token is read from the environment (``HF_TOKEN``) or from the Hugging Face login cache
(``hf auth login``); it is never printed, logged or written anywhere by this script.

    uv run --extra cpu python -m se363_experiment_a.hf_access   # token from HF_TOKEN or `hf auth login`
"""

from __future__ import annotations

import json
import sys

REPO = "vinai/phobert-base"
REVISION = "ce23bbd954438fd5299906435183a8f9c93d009a"
FILES = ["config.json", "pytorch_model.bin", "vocab.txt", "bpe.codes"]


def check_phobert() -> dict[str, object]:
    from huggingface_hub import get_hf_file_metadata, get_token, hf_hub_url
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError

    report: dict[str, object] = {"repo": REPO, "revision": REVISION, "token_found": get_token() is not None}
    files = {}
    ok = True
    for name in FILES:
        try:
            meta = get_hf_file_metadata(hf_hub_url(REPO, name, revision=REVISION))
            files[name] = {"accessible": True, "size_bytes": meta.size, "commit": meta.commit_hash}
            ok &= meta.commit_hash == REVISION
        except GatedRepoError:
            files[name] = {"accessible": False, "reason": "gated: accept the terms on the model page with this account"}
            ok = False
        except HfHubHTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            files[name] = {"accessible": False, "reason": f"HTTP {status}"}
            ok = False
    report["files"] = files
    report["passed"] = ok
    return report


def main() -> int:
    report = check_phobert()
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
