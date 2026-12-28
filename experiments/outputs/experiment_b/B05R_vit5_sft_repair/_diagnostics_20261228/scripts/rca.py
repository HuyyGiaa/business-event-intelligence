"""B05 root-cause analysis on the downloaded B05 artifact and the pinned base (Train/inner-val articles only)."""
import json, sys, torch
from collections import Counter
from tokenizers import Tokenizer
from transformers import T5ForConditionalGeneration
from se363_experiment_a.data import load_dataset
from se363_experiment_b import data as data_mod, vit5_tokenizer as vt
from se363_experiment_b.recipes.vit5_sft import load_model, Vit5Recipe
from se363_experiment_b.sft_data import vit5_examples
torch.manual_seed(0)
ROOT="/home/huyy-giaa/Develop/business-event-intelligence"
BASE=ROOT+"/data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
ART=ROOT+"/experiments/model_artifacts/experiment_b/B05_vit5_sft/20261227T145123Z-s2-717a32c1-full__refit"
OLD=36096
R={}
tok=Tokenizer.from_file(ART+"/tokenizer.json")
added={i:tok.id_to_token(i) for i in range(OLD,tok.get_vocab_size())}
R["added_tokens"]=added
R["base_vocab_has_sentinels"]=Tokenizer.from_file(BASE+"/tokenizer.json").token_to_id("<extra_id_0>")
# 1. initialisation (fresh load_model, as in the run)
m0=load_model(BASE, tok.get_vocab_size(), False)
E0=m0.shared.weight.detach()
R["init"]={"new_rows_identical": bool(torch.all(E0[OLD:]==E0[OLD]).item()), "new_rows_equal_mean": bool(torch.allclose(E0[OLD], E0[:OLD].mean(0))),
  "norm_new": E0[OLD:].norm(dim=1).mean().item(), "norm_old_mean": E0[:OLD].norm(dim=1).mean().item(),
  "per_element_abs_mean_old": E0[:OLD].abs().mean().item(), "tied": m0.shared.weight.data_ptr()==m0.lm_head.weight.data_ptr(),
  "config_tie": m0.config.tie_word_embeddings, "scale_decoder_output_d_model^-0.5": True}
# data: 16 shortest inner-val (Train) articles
ds=load_dataset("auto"); split=data_mod.read_asset(data_mod.INNER_SPLIT)
val=sorted(split["inner_val"], key=lambda a: len(ds.articles[a].clean_content))[:16]
exs,_=vit5_examples(ds,val,tok,4096,None,1536,with_targets=True)
# 4. loss masking / special tokens
rec=Vit5Recipe(m0,exs,[],torch.device("cpu"),16384)
t=rec._tensors(exs[:4])
lab=t["labels"]
R["masking"]={"labels_end_with_eos": all(e["target_ids"][-1]==vt.EOS_ID for e in exs), "pad_in_targets": sum(e["target_ids"].count(vt.PAD_ID) for e in exs),
  "label_pad_is_minus100": bool(((lab==-100)|(lab>=0)).all()), "first_target_token": Counter(tok.id_to_token(e["target_ids"][0]) for e in exs),
  "decoder_input_starts_with": int(m0._shift_right(lab.clamp(min=0))[0,0]), "decoder_start_token_id": m0.config.decoder_start_token_id,
  "added_token_label_positions": int(((lab>=OLD)).sum()), "added_positions_counted_in_loss": int(((lab>=OLD)&(lab!=-100)).sum())}
cnt=Counter(i for e in exs for i in e["target_ids"] if i>=OLD); R["added_token_freq_in_targets"]={added[k]:v for k,v in cnt.items()}
R["added_share_of_target_tokens"]=sum(cnt.values())/sum(len(e["target_ids"]) for e in exs)
# 2. gradients of one real batch at init (fp32)
m0.train(); m0.zero_grad()
loss=m0(**rec._tensors(exs[:4])).loss; loss.backward()
G=m0.shared.weight.grad
used_old=sorted({i for e in exs[:4] for i in e["target_ids"]+e["source_ids"] if i<OLD})
R["grad_init"]={"loss":loss.item(),"grad_norm_new_rows_mean":G[OLD:].norm(dim=1).mean().item(),"grad_norm_new_rows_used":{added[i]:G[i].norm().item() for i in cnt},
  "grad_norm_old_rows_used_mean":G[used_old].norm(dim=1).mean().item(),"lm_head_grad_shared": m0.lm_head.weight.grad is G or m0.lm_head.weight.grad is None}
# relative step size: AdamW moves ~lr per element per step
steps={"inner":171,"refit":116}
R["adamw_bound"]={"lr":1e-4,"steps_refit":116,"max_move_per_element":1e-4*116,"per_element_abs_mean_old":E0[:OLD].abs().mean().item(),
  "max_relative_move": 1e-4*116/E0[:OLD].abs().mean().item()}
del m0
# 3./5. trained artifact
m=T5ForConditionalGeneration.from_pretrained(ART+"/model").eval()
E=m.shared.weight.detach()
R["trained"]={"new_rows_pairwise_dist":torch.cdist(E[OLD:],E[OLD:]).mean().item(),"new_rows_move_from_init":(E[OLD:]-E0[OLD:]).norm(dim=1).mean().item(),
  "old_rows_move_from_base_mean":(E[:OLD]-E0[:OLD]).norm(dim=1).mean().item(),"norm_new":E[OLD:].norm(dim=1).mean().item()}
acc_add=acc_oth=n_add=n_oth=0; first_rank=[]
with torch.no_grad():
    for e in exs:
        ids=torch.tensor([e["source_ids"]]); lab=torch.tensor([e["target_ids"]])
        lg=m(input_ids=ids,labels=lab).logits[0]; am=lg.argmax(-1)
        for p,(a,y) in enumerate(zip(am.tolist(),e["target_ids"])):
            if y>=OLD: n_add+=1; acc_add+=a==y
            else: n_oth+=1; acc_oth+=a==y
        first_rank.append(int((lg[0]>lg[0,e["target_ids"][0]]).sum()))
R["teacher_forced"]={"acc_on_added_tokens":acc_add/n_add,"acc_on_other_tokens":acc_oth/n_oth,"n_added":n_add,"n_other":n_oth,
  "rank_of_correct_first_token":first_rank}
# generation: free, and with the first token forced
e=exs[0]; ids=torch.tensor([e["source_ids"]])
with torch.no_grad():
    g=m.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=40,num_beams=1,do_sample=False,eos_token_id=1,pad_token_id=0,decoder_start_token_id=0)[0].tolist()
    pref=torch.tensor([[0,e["target_ids"][0]]])
    g2=m.generate(input_ids=ids,attention_mask=torch.ones_like(ids),decoder_input_ids=pref,max_new_tokens=60,num_beams=1,do_sample=False,eos_token_id=1,pad_token_id=0)[0].tolist()
R["generation"]={"free_first_ids":g[:12],"forced_first_token_continuation_ids":g2[:40],
  "forced_continuation_added_tokens_emitted":sum(1 for i in g2[2:] if i>=OLD),"reference_added_tokens_in_first_60":sum(1 for i in e["target_ids"][:60] if i>=OLD),
  "forced_continuation_pad_count":g2[2:].count(0)}
R["inner_val_articles_used"]=len(val)
json.dump(R,open(sys.argv[1],"w"),indent=1,ensure_ascii=False,default=str)
print(json.dumps({k:R[k] for k in R if k not in ("added_tokens",)},indent=1,ensure_ascii=False,default=str)[:6000])
