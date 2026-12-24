"""Reproducible 10-article human-review sample and a local review page for the v0.4 pilot.

Run from experiments/annotation:

    uv run python -m annotation_tools.v04_review --out-dir ../../data/phase3/annotations/pilot-v0.4

Selection: two articles per source, ordered by sha256(SEED + article_id).
- Slot "hard": the first article in that order with several events or a data-quality or ambiguity flag.
- Slot "contrast": the first remaining article with at most one event, from a different length tertile
  than the hard article.
If no zero-event article is chosen across all sources, the contrast slot of the first source (in sorted
order) that has one is replaced by its first zero-event article.

Outputs (in pilot-v0.4/review/):
- review_manifest.json: the 10 ids with selection reasons.
- review_interface.html: a self-contained page holding only annotations, never article text. The
  reviewer loads the local data/phase3/dataset/articles.jsonl in the browser, so full text stays local.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

SEED = "pilot-v0.4-review-2026-12"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _key(aid: str) -> str:
    return hashlib.sha256((SEED + aid).encode()).hexdigest()


def select(records: dict[str, dict], manifests: dict[str, dict], words: dict[str, int]) -> list[dict[str, Any]]:
    order = sorted(words.values())
    cut1, cut2 = order[len(order) // 3], order[2 * len(order) // 3]

    def tertile(aid: str) -> str:
        w = words[aid]
        return "short" if w < cut1 else "medium" if w < cut2 else "long"

    def flags(aid: str) -> list[str]:
        return [f for f in manifests[aid].get("review_flags", []) if f.split(":")[0] in ("data_quality", "ambiguity")]

    chosen: list[dict[str, Any]] = []
    by_source: dict[str, list[str]] = {}
    for aid, m in manifests.items():
        by_source.setdefault(m["source"], []).append(aid)
    for src in sorted(by_source):
        ids = sorted(by_source[src], key=_key)
        hard = next(a for a in ids if len(records[a]["events"]) > 1 or flags(a))
        contrast = next((a for a in ids if a != hard and len(records[a]["events"]) <= 1 and tertile(a) != tertile(hard)),
                        next(a for a in ids if a != hard and len(records[a]["events"]) <= 1))
        for slot, aid in (("hard", hard), ("contrast", contrast)):
            chosen.append({"article_id": aid, "source": src, "slot": slot})
    if not any(len(records[c["article_id"]]["events"]) == 0 for c in chosen):
        for c in chosen:
            if c["slot"] != "contrast":
                continue
            ids = sorted(by_source[c["source"]], key=_key)
            zero = next((a for a in ids if not records[a]["events"] and a not in {x["article_id"] for x in chosen}), None)
            if zero:
                c["article_id"] = zero
                break
    for c in chosen:
        aid = c["article_id"]
        r = records[aid]
        n_ev = len(r["events"])
        reasons = [f"{tertile(aid)} article ({words[aid]} words)",
                   "zero events" if n_ev == 0 else "single event" if n_ev == 1 else f"multi-event ({n_ev})"]
        if c["slot"] == "hard":
            reasons.append("hard case: " + ("; ".join(flags(aid)) if flags(aid) else "several events to segment"))
        if any(not e["participants"] for e in r["events"]):
            reasons.append("has an event without company participants")
        c.update(words=words[aid], length_tertile=tertile(aid), events=n_ev, entities=len(r["entities"]),
                 selection_reasons=reasons)
    return chosen


PAGE = r"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>v0.4 pilot – review of 10 articles</title>
<style>
body{font:15px/1.55 system-ui,sans-serif;margin:0;color:#1d1d1f;background:#fafafa}
header{padding:14px 22px;background:#fff;border-bottom:1px solid #ddd;position:sticky;top:0;z-index:2}
main{display:grid;grid-template-columns:240px 1fr;min-height:90vh}
nav{border-right:1px solid #ddd;background:#fff;padding:10px}nav button{display:block;width:100%;text-align:left;margin:2px 0;padding:6px 8px;border:1px solid #ddd;background:#fff;border-radius:6px;cursor:pointer}
nav button.on{background:#eef3ff;border-color:#7a9cff}nav button .s{color:#666;font-size:12px}
section{padding:16px 24px;max-width:980px}
.txt{white-space:pre-wrap;background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px}
mark{padding:0 2px;border-radius:3px}mark small{font-size:10px;font-weight:600;margin-left:2px;opacity:.75}
.COMPANY{background:#dbe7ff}.PERSON{background:#ffe0e6}.LOCATION{background:#dcf5e3}.MONEY{background:#fff1c7}
.ev{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:10px 0}
.ev q{display:block;background:#f4f4f6;margin:4px 0;padding:4px 8px;quotes:none}
.warn{color:#a33;font-weight:600}label{display:block;margin-top:8px;font-weight:600}
textarea,select{width:100%;font:inherit}textarea{min-height:60px}.note{color:#555;font-size:13px}
</style></head><body>
<header><b>Pilot v0.4 – human review (10 articles)</b>
<span class="note">· LLM-assisted prelabels, not ground truth · article text is read from your local file and never stored in this page</span><br>
Load <code>data/phase3/dataset/articles.jsonl</code>: <input type="file" id="f" accept=".jsonl">
<button id="exp">Export review JSON</button> <span id="st" class="note"></span>
<span class="note">· answers are kept in this browser's local storage when available; export them before closing</span></header>
<main><nav id="nav"></nav><section id="view"><p>Pick the local articles.jsonl file to begin.</p></section></main>
<script>
const DATA = __DATA__;
let ART = {}, cur = 0;
const KEY = 'v04-review-' + DATA.selection_seed;
let store=null; try{ store=window.localStorage; store.getItem(KEY); }catch(e){ store=null; }
const saved = store ? JSON.parse(store.getItem(KEY) || '{}') : {};
function esc(s){return s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function hl(text, ents){
  let out='',i=0;
  for(const e of ents.slice().sort((a,b)=>a.start-b.start)){
    if(e.start<i) continue;
    out+=esc(text.slice(i,e.start))+`<mark class="${e.label}">${esc(text.slice(e.start,e.end))}<small>${e.label[0]}</small></mark>`;
    i=e.end;
  }
  return out+esc(text.slice(i));
}
function nav(){
  document.getElementById('nav').innerHTML = DATA.items.map((it,k)=>
    `<button class="${k===cur?'on':''}" onclick="show(${k})">${k+1}. ${it.article_id.slice(0,8)} ${saved[it.article_id]?.decision?'✓':''}<br><span class="s">${it.source} · ${it.events} ev · ${it.slot}</span></button>`).join('');
}
function show(k){
  cur=k; nav();
  const it=DATA.items[k], rec=DATA.records[it.article_id], a=ART[it.article_id];
  const v=document.getElementById('view'); const s=saved[it.article_id]||{};
  if(!a){v.innerHTML=`<p class="warn">Article ${it.article_id} is not in the loaded file.</p>`;return;}
  const ok = a.content_hash===it.content_hash ? '' : '<p class="warn">content_hash differs from the annotated version.</p>';
  const by=f=>rec.entities.filter(e=>e.field===f);
  v.innerHTML = `${ok}<p class="note">${it.selection_reasons.map(esc).join(' · ')}</p>
  <h3>${hl(a.title||'',by('title'))}</h3><div class="txt">${hl(a.clean_content||'',by('clean_content'))}</div>
  <h3>Events (${rec.events.length})</h3>` + (rec.events.map((e,i)=>`<div class="ev"><b>E${i+1} · ${e.event_type}</b> — participants: ${e.participants.length?e.participants.map(esc).join(', '):'<i>none</i>'}${e.evidence.map(x=>`<q>${esc(x)}</q>`).join('')}</div>`).join('')||'<p><i>No events annotated.</i></p>') +
  `<h3>Manifest flags</h3><ul>${(it.flags.length?it.flags:['none']).map(f=>`<li>${esc(f)}</li>`).join('')}</ul>
  <h3>Review</h3>
  <label>Decision<select id="d"><option value="">–</option><option>accept</option><option>accept_with_corrections</option><option>reject</option></select></label>
  <label>Entity corrections (one per line: + LABEL text @field:start | - text | ~ old -> new)</label><textarea id="ce">${esc(s.entity_corrections||'')}</textarea>
  <label>Event corrections</label><textarea id="cv">${esc(s.event_corrections||'')}</textarea>
  <label>Notes</label><textarea id="n">${esc(s.notes||'')}</textarea>`;
  document.getElementById('d').value=s.decision||'';
  for(const id of ['d','ce','cv','n']) document.getElementById(id).oninput=()=>{
    saved[it.article_id]={decision:d.value,entity_corrections:ce.value,event_corrections:cv.value,notes:n.value,updated_at:new Date().toISOString()};
    if(store) store.setItem(KEY,JSON.stringify(saved)); nav();
  };
}
document.getElementById('f').onchange=async ev=>{
  const want=new Set(DATA.items.map(i=>i.article_id)); ART={};
  for(const line of (await ev.target.files[0].text()).split('\n')){ if(!line.trim()) continue; const a=JSON.parse(line); if(want.has(a.article_id)) ART[a.article_id]=a; }
  document.getElementById('st').textContent=`${Object.keys(ART).length}/10 articles found`; show(0);
};
document.getElementById('exp').onclick=()=>{
  const out={review_of:DATA.annotation_run_id,guideline_sha256:DATA.guideline_sha256,exported_at:new Date().toISOString(),
    items:DATA.items.map(i=>({article_id:i.article_id,...(saved[i.article_id]||{})}))};
  const b=new Blob([JSON.stringify(out,null,2)],{type:'application/json'});
  const u=URL.createObjectURL(b); const l=document.createElement('a'); l.href=u; l.download='pilot_v04_human_review.json'; l.click();
};
nav();
</script></body></html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--repo-root", type=Path, default=Path("../.."))
    ap.add_argument("--reuse-selection", type=Path,
                    help="existing review_manifest.json whose article selection must be kept (refresh only)")
    args = ap.parse_args(argv)
    out = args.out_dir
    records = {r["article_id"]: r for r in _jsonl(out / "annotations.jsonl")}
    manifests = {m["article_id"]: m for m in _jsonl(out / "record_manifest.jsonl")}
    words: dict[str, int] = {}
    with (args.repo_root / "data/phase3/dataset/articles.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            a = json.loads(line)
            if a["article_id"] in records:
                words[a["article_id"]] = len(((a.get("title") or "") + " " + (a.get("clean_content") or "")).split())
    items = select(records, manifests, words)
    if args.reuse_selection:
        kept = json.loads(args.reuse_selection.read_text(encoding="utf-8"))["items"]
        fresh = {it["article_id"]: it for it in items}
        refreshed = []
        for old in kept:
            r = records[old["article_id"]]
            it = dict(old, events=len(r["events"]), entities=len(r["entities"]))
            it.pop("content_hash", None); it.pop("flags", None)
            refreshed.append(it)
        items = refreshed
        if set(fresh) != {it["article_id"] for it in items}:
            print("note: re-running the selection rule on these records would pick a different set; kept the previous selection")
    for it in items:
        m = manifests[it["article_id"]]
        it["content_hash"] = m["content_hash"]
        it["flags"] = [f for f in m.get("review_flags", []) if not f.startswith("auto:")]
    run = json.loads((out / "run_v04.json").read_text(encoding="utf-8"))
    review = out / "review"
    review.mkdir(exist_ok=True)
    manifest = {
        "selection_seed": SEED,
        "selection_rule": __doc__.split("Outputs")[0].split("Selection:")[1].strip(),
        "annotation_run_id": run["annotation_run_id"], "guideline_sha256": run["guideline_sha256"],
        "review_status": "PENDING_HUMAN_REVIEW",
        "selection_reused_from": str(args.reuse_selection) if args.reuse_selection else None,
        "full_text_policy": "No article text is stored here or in the review page; the reviewer loads the local corpus file.",
        "items": items,
    }
    (review / "review_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    data = dict(manifest, records={it["article_id"]: records[it["article_id"]] for it in items})
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    (review / "review_interface.html").write_text(PAGE.replace("__DATA__", payload), encoding="utf-8")
    for it in items:
        print(it["source"], it["slot"], it["article_id"][:8], it["length_tertile"], it["events"], "|", "; ".join(it["selection_reasons"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
