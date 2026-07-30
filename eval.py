# eval.py
import pandas as pd
from chem import normalize
from readon import check_readon
import storage

df = pd.read_csv("data/eval.csv", comment="#")
rows = []
for _, r in df.iterrows():
    res = check_readon(normalize(r.compound_smiles), storage.load(r.spec_id))
    rows.append({**r, "predicted": int(res.hit), "reason": res.reason})

out = pd.DataFrame(rows)
tp = ((out.predicted == 1) & (out.expected == 1)).sum()
fn = ((out.predicted == 0) & (out.expected == 1)).sum()
fp = ((out.predicted == 1) & (out.expected == 0)).sum()

print(f"Recall:    {tp / (tp + fn):.2f}   <-- the number that matters")
print(f"Precision: {tp / (tp + fp):.2f}")
print("\nMISSED READ-ONS (the malpractice-shaped error):")
print(out[(out.predicted == 0) & (out.expected == 1)][["common_name", "reason"]])