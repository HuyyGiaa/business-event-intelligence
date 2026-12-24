"""Compose the A0/B0 prompt files from the frozen guideline text (verbatim sections, no examples).

Sources (hashes are checked against experiments/annotation/guidelines/EFFECTIVE_v0.4-rev1+add1.json):
- ANNOTATION_GUIDELINES_v0.4.md: section 1 (general rules), section 3 (entities), section 4 (events)
- ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md: A1-A5 (events) and A6 (entities)
Section 2 (record format with an inline record) and section 5 (synthetic examples) are not included:
the baseline is zero-shot and uses its own output format.

Usage: uv run --locked python scripts/build_prompts.py   (writes prompts/a0_ner_v1.md, prompts/b0_events_v1.md)
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
GUIDE_DIR = HERE.parents[0] / "annotation" / "guidelines"
GUIDE = GUIDE_DIR / "ANNOTATION_GUIDELINES_v0.4.md"
ADD = GUIDE_DIR / "ANNOTATION_GUIDELINES_v0.4-rev1_ADDENDUM_1.md"
EFFECTIVE = GUIDE_DIR / "EFFECTIVE_v0.4-rev1+add1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _section(text: str, start: str, stop: str | None) -> str:
    begin = text.index(start)
    end = text.index(stop, begin) if stop else len(text)
    return text[begin:end].strip() + "\n"


def _check_hashes() -> None:
    effective = json.loads(EFFECTIVE.read_text(encoding="utf-8"))
    expected = {c["path"].rsplit("/", 1)[-1]: c["sha256"] for c in effective["components"]}
    for path in (GUIDE, ADD):
        if expected[path.name] != _sha(path):
            raise SystemExit(f"{path.name} does not match its frozen hash")


A0_TASK = """You are a careful annotator for Vietnamese business news. Task A0: named-entity recognition with
exactly four labels: COMPANY, PERSON, LOCATION, MONEY. Apply the frozen annotation guideline below.

Output: one JSON object and nothing else, of the form
{"entities": [{"text": "<verbatim span>", "label": "<COMPANY|PERSON|LOCATION|MONEY>", "field": "<title|clean_content>"}]}
- "text" must be copied character for character from the indicated field (same spelling, accents, case and
  punctuation). Do not add words that are not part of the span (no titles, honorifics or descriptive words the
  guideline excludes).
- List each distinct (text, label, field) once. The system locates every occurrence of the text in that field
  and assigns the label to each occurrence, so do not list a string that should not be labelled everywhere.
- Do not output character offsets. Use "entities": [] when there is no entity.
- The article may be given in parts; annotate only the text you are shown.
"""

B0_TASK = """You are a careful annotator for Vietnamese business news. Task B0: document-level extraction of
business events. Each event has exactly one event_type from: earnings, business_deal, legal_regulatory,
product_operations, corporate_change, other. Apply the frozen annotation guideline below.

Output: one JSON object and nothing else, of the form
{"events": [{"event_type": "<type>", "participants": ["<company name>"], "evidence": ["<verbatim excerpt>"]}]}
- "participants": companies that directly take part in the event, each written exactly as the company name
  appears in the article text; an empty list is valid.
- "evidence": one or more short excerpts copied character for character from the title or content.
- Use "events": [] when the text reports no concrete business event.
- The article may be given in parts; extract only events stated in the text you are shown.
"""


def main() -> None:
    _check_hashes()
    guide = GUIDE.read_text(encoding="utf-8")
    add = ADD.read_text(encoding="utf-8")
    general = _section(guide, "## 1. General rules", "## 2. Record format")
    entities = _section(guide, "## 3. Experiment A: entity labels", "## 4. Experiment B: events")
    events = _section(guide, "## 4. Experiment B: events", "## 5. Examples")
    add_events = _section(add, "## A1.", "## A6.")
    add_entities = _section(add, "## A6.", None)
    header = (
        "\n# Frozen guideline excerpts (v0.4-rev1 + addendum 1; verbatim)\n\n"
        "Where the addendum and the guideline differ, the addendum wins.\n\n"
    )
    a0 = A0_TASK + header + general + "\n" + entities + "\n" + add_entities
    b0 = B0_TASK + header + general + "\n" + events + "\n" + add_events
    # Section 4.3 refers to COMPANY mentions of the article; the B0 model sees no entity annotations.
    for text in (a0, b0):
        if re.search(r"^## 5\. Examples", text, flags=re.M):
            raise SystemExit("examples leaked into a prompt")
    out = HERE / "prompts"
    (out / "a0_ner_v1.md").write_text(a0, encoding="utf-8")
    (out / "b0_events_v1.md").write_text(b0, encoding="utf-8")
    meta = {
        "guideline": {"path": GUIDE.name, "sha256": _sha(GUIDE)},
        "addendum": {"path": ADD.name, "sha256": _sha(ADD)},
        "a0_ner_v1.md": _sha(out / "a0_ner_v1.md"),
        "b0_events_v1.md": _sha(out / "b0_events_v1.md"),
    }
    (out / "PROMPT_SOURCES.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
