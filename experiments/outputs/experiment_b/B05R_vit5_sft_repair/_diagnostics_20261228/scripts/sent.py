import torch
from tokenizers import Tokenizer
from transformers import T5ForConditionalGeneration
B="/home/huyy-giaa/Develop/business-event-intelligence/data/models/vit5-base/2209a38d735ede63e88f5aa52bcdc11a05a37b85"
t=Tokenizer.from_file(B+"/tokenizer.json")
ids=[t.token_to_id(f"<extra_id_{k}>") for k in range(100)]
print("sentinels present",sum(i is not None for i in ids),"ids",ids[:3],ids[21:23],[i for i in ids if i is not None][-1])
print("literal text encodes to sentinel?", t.encode("a <extra_id_0> b").ids)
m=T5ForConditionalGeneration.from_pretrained(B); E=m.shared.weight.detach()
s=[i for i in ids[:22]]
print("sentinel norms", E[s].norm(dim=1).mean().item(), "pairwise", torch.cdist(E[s],E[s]).mean().item(), "old mean", E[:36000].norm(dim=1).mean().item())
enc=t.encode("Công ty ABC công bố lợi nhuận quý 3 tăng mạnh.").ids
with torch.no_grad():
    lg=m(input_ids=torch.tensor([enc]),decoder_input_ids=torch.tensor([[0]])).logits[0,-1]
print("base first-step top5", [(t.id_to_token(i),round(v,2)) for v,i in zip(*[x.tolist() for x in torch.topk(lg,5)])])
