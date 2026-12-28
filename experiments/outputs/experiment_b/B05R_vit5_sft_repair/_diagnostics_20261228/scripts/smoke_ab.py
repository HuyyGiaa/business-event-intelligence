"""CPU smoke A/B for the B05 repair with the real ViT5-base: same 16 Train (inner-train) articles, same optimiser
(AdamW lr 1e-4, weight decay 0.01, 5% linear warm-up then linear decay, clip 1.0), fp32 on CPU; arms differ ONLY
in how the 22 added characters reach the model: D2 (B05: new mean rows) vs D2-R (B05-R: sentinel ids).
Smoke-only deviations (CPU time): 16 short articles, grad_accum 1, batch_tokens 4096, max_new_tokens 600.
Checks free greedy generation (no teacher forcing) on the 16 training articles and on 8 inner-val articles."""
import json, sys, time, random, torch
from transformers import get_linear_schedule_with_warmup
from se363_experiment_a.data import load_dataset
from se363_experiment_b import data as data_mod, vit5_tokenizer as vt
from se363_experiment_b.recipes.vit5_sft import load_model, Vit5Recipe
from se363_experiment_b.sft_data import vit5_examples
from se363_experiment_b.pipeline import vit5_generate
from se363_experiment_b.evaluate import score, headline
from se363_experiment_b.runner import b0_config
from pathlib import Path
ROOT="/home/huyy-giaa/Develop/business-event-intelligence"
BASE=ROOT+"/data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
arm, epochs, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
torch.manual_seed(2); random.seed(2)
ds=load_dataset("auto"); split=data_mod.read_asset(data_mod.INNER_SPLIT)
added=data_mod.read_asset(data_mod.VIT5_TOKENS)["added_characters"]
tok=vt.for_model(BASE, added, arm)
L=lambda a: len(ds.articles[a].clean_content)
train_ids=sorted(split["inner_train"], key=L)[:16]
held_ids=sorted(split["inner_val"], key=L)[:8]
exs,_=vit5_examples(ds,train_ids,tok,4096,None,1536,with_targets=True)
model=load_model(BASE, tok.get_vocab_size(), False)
rec=Vit5Recipe(model, exs, [], torch.device("cpu"), 4096)
opt=torch.optim.AdamW(model.parameters(), lr=1e-4, weight_decay=0.01)
rng=random.Random(2)
steps_per_epoch=len(rec.train_batches(0, random.Random(0)))
sched=get_linear_schedule_with_warmup(opt, max(1,int(0.05*steps_per_epoch*epochs)), steps_per_epoch*epochs)
from se363_baseline.evaluation import evaluate_b0  # noqa
ev=b0_config(Path(ROOT)).evaluation
gen={"max_new_tokens":600,"batch_tokens":32768}
log=[]
def check(ids, tag):
    model.eval(); t=time.time()
    rows,preds=vit5_generate(ds, ids, rec, tok, 4096, None, gen)
    m,_,_=score(preds, ds, ids, ev); h=headline(m)
    ok=sum(p["status"]=="ok" for p in preds)
    first=sum(r["raw_text"].lstrip().startswith("{") for r in rows)
    return {"set":tag,"articles":len(ids),"json_ok":ok,"starts_with_brace":first,"finished_eos":sum(r["finish_reason"]=="stop" for r in rows),
            "typed_f1":h["typed_event_micro_f1"],"detect_f1":h["event_detection_micro_f1"],"gen_s":round(time.time()-t)}
for ep in range(1,epochs+1):
    model.train(); t=time.time(); tot=0; n=0
    for b in rec.train_batches(ep, rng):
        loss=rec.loss(b); loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(),1.0); opt.step(); sched.step(); opt.zero_grad(set_to_none=True)
        tot+=loss.item(); n+=1
    row={"arm":arm,"epoch":ep,"train_loss":round(tot/n,4),"steps":n,"epoch_s":round(time.time()-t)}
    if ep in (5,10,epochs) or ep==epochs:
        row["train_gen"]=check(train_ids,"train16")
    print(json.dumps(row),flush=True); log.append(row)
final={"arm":arm,"held_out_inner_val":check(held_ids,"inner_val8")}
E=model.shared.weight.detach(); old=36096 if arm=="sentinel" else 36096
if arm=="new_rows": final["new_rows_pairwise_dist"]=torch.cdist(E[old:],E[old:]).mean().item()
print(json.dumps(final),flush=True); log.append(final)
json.dump(log,open(out,"w"),indent=1)
