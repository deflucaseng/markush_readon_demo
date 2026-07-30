# Markush Read-On Checker — Hackathon Build Guide

A weekend-scale demo of automated chemical patent infringement screening. Takes a
specific compound and a Markush (genus) patent claim, and determines whether the
compound falls within the claimed scope — showing the exact R-group assignment
that makes it a hit.

---

## The thesis

Three claims, all demonstrable in one weekend:

1. **The chemistry decision is deterministic.** Whether a molecule reads on a
   claimed genus is a graph-matching problem, not a similarity problem. Embedding
   similarity and Tanimoto are recall devices for building a candidate set. They
   are not the test. The LLM must never be the thing that decides read-on.
2. **The legal layer is language.** Claim construction, prosecution history,
   doctrine of equivalents — that's text, and that's where retrieval belongs.
3. **The LLM's real job is translation.** Turning scattered prose R-group
   definitions ("wherein R¹ is selected from the group consisting of hydrogen,
   C₁–C₆ alkyl, ...") into a structured, machine-checkable spec. That's a genuine
   NLP problem that nothing else solves well, and it's the interesting part.

The demo makes all three visible, then breaks on purpose to show why the
commercial Markush engines (CAS MARPAT, Questel Markush DARC) exist.

---

## Scope

### In

- Claim text → structured Markush spec, via LLM with schema-constrained output
- Human verification step on the spec (this is a feature, not a shortcut)
- Deterministic read-on check, specific compound vs. claimed genus
- Enumeration path *and* non-enumerative path, with the failure boundary shown
- "Found in the wild" lookup via PubChem + ClinicalTrials.gov
- Evidence dossier with R-group assignment and source provenance
- A 20-pair labeled eval set

### Out (and why it's safe to cut)

| Cut | Why it's safe |
|---|---|
| Web crawling | All effort, no demo value. Two free APIs give a real "in commerce" signal. |
| OCSR / image parsing | Hand-pick patents where the Markush is expressible from claim text. |
| Genus-vs-genus overlap | The hard case. Specific-vs-genus is what gets asked most often. |
| RAG over case law | At 10 patents, full claim text fits in context. Retrieval is premature. Saying so out loud is a point in your favor. |
| Stereochemistry | Declare the policy explicitly; ignoring it knowingly beats handling it badly. |
| Structure sketcher | Accept SMILES strings. A sketcher eats an afternoon and adds nothing to judging. |

---

## Architecture

```
  Patent claim text ──► [ LLM parser ] ──► markush_spec.json
                                                │
                                        [ HUMAN VERIFY ]  ◄── do not skip
                                                │
                                                ▼
  Query compound ──► [ normalize ] ──► [ READ-ON CHECKER ]
   (SMILES)                                     │
                                    ┌───────────┴───────────┐
                                    │                       │
                          non-enumerative            enumeration
                          (RGroupDecomp)             (molzip, capped)
                                    │                       │
                                    └───────────┬───────────┘
                                                ▼
                                        [ dossier writer ]
                                                │
  PubChem / ClinicalTrials.gov ─────────────────┤
                                                ▼
                                  hit + R-group assignment
                                  + source text + review flag
```

---

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install rdkit anthropic streamlit requests pydantic pandas
export ANTHROPIC_API_KEY=sk-ant-...
```

`pip install rdkit` works directly now — no conda required. You need RDKit
**2022.09 or later** for `Chem.molzip`. Check with:

```python
import rdkit; print(rdkit.__version__)
```

Project layout:

```
markush-demo/
  spec.py        # data model + schema
  parse.py       # claim text -> spec (LLM)
  chem.py        # normalization helpers
  readon.py      # the deterministic checker
  wild.py        # PubChem / ClinicalTrials lookups
  dossier.py     # report rendering
  app.py         # Streamlit UI
  eval.py        # scoring harness
  data/
    specs/       # verified markush_spec.json files
    eval.csv     # 20 labeled compound/claim pairs
```

---

## The data model

The spec is the contract between the LLM and the chemistry engine. Everything
downstream depends on it being honest about what it couldn't parse.

```python
# spec.py
from typing import Literal, Optional
from pydantic import BaseModel, Field

class Option(BaseModel):
    """One allowed value for an R-group position."""
    type: Literal["hydrogen", "smiles", "smarts"]
    value: str = ""            # "smiles": exact fragment w/ [*:n]
                               # "smarts": generic class, full-coverage match
    label: str                 # verbatim claim language, e.g. "C1-C6 alkyl"

class Proviso(BaseModel):
    description: str                       # verbatim claim text, always shown
    kind: Literal["not_all_hydrogen", "not_both", "unmodeled"] = "unmodeled"
    labels: list[str] = Field(default_factory=list)

class MarkushSpec(BaseModel):
    patent_id: str
    claim_number: int
    claim_text: str                        # verbatim, for the dossier
    core_smiles: str                       # scaffold with [*:1], [*:2], ...
    r_groups: dict[str, list[Option]]      # {"R1": [...], "R2": [...]}
    provisos: list[Proviso] = Field(default_factory=list)
    closed: bool = True                    # "consisting of" vs "comprising"
    parse_notes: list[str] = Field(default_factory=list)
    verified_by: Optional[str] = None      # set by the human step
```

Three details that matter more than they look:

- **`closed`** — "selected from the group consisting of" is a closed Markush.
  "Comprising" is not. You may not use the flag in v1, but carry it.
- **`kind="unmodeled"`** — the default for provisos. Forces unparseable
  restrictions to *surface* rather than vanish. See failure modes below.
- **`label`** — verbatim claim language on every option, so the dossier can
  quote the claim rather than paraphrasing SMARTS back at a lawyer.

### Worked example

```json
{
  "patent_id": "US-DEMO-001",
  "claim_number": 1,
  "core_smiles": "c1cc([*:1])ccc1C(=O)N([*:2])c1ccccc1",
  "r_groups": {
    "R1": [
      {"type": "hydrogen", "value": "", "label": "hydrogen"},
      {"type": "smiles", "value": "[*:1]Cl", "label": "chloro"},
      {"type": "smiles", "value": "[*:1]F", "label": "fluoro"},
      {"type": "smarts", "value": "[*:1][CX4;H3,H2,H1]([CX4,#1])[#6,#1]",
       "label": "C1-C3 alkyl"}
    ],
    "R2": [
      {"type": "hydrogen", "value": "", "label": "hydrogen"},
      {"type": "smiles", "value": "[*:2]C", "label": "methyl"}
    ]
  },
  "provisos": [
    {"description": "with the proviso that R1 and R2 are not both hydrogen",
     "kind": "not_all_hydrogen", "labels": ["R1", "R2"]}
  ],
  "closed": true
}
```

---

## Step 1 — Claim text → spec

```python
# parse.py
import json, anthropic
from spec import MarkushSpec

SYSTEM = """You convert Markush patent claims into a machine-checkable spec.

Rules:
- The core scaffold is SMILES with numbered attachment points: [*:1], [*:2].
- Every R-group option is one of:
    "hydrogen"  -> value ""
    "smiles"    -> an EXACT fragment including its [*:n] attachment, e.g. "[*:1]Cl"
    "smarts"    -> a generic class matched with full-coverage semantics,
                   for claim language like "C1-C6 alkyl" or "halogen"
- Every option carries `label`: the verbatim claim wording for that option.
- PROVISOS: never drop one. If you cannot map a proviso to a supported `kind`,
  emit it with kind="unmodeled" and the verbatim text. Dropping a proviso makes
  a claim look BROADER than it is, which is the dangerous direction of error.
- `closed`: true for "consisting of", false for "comprising".
- If a definition is scattered or ambiguous, record it in parse_notes rather
  than guessing.

Do not attempt to decide infringement. You are only transcribing the claim."""

def parse_claim(claim_text: str, description_excerpts: str,
                patent_id: str, claim_number: int) -> MarkushSpec:
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-sonnet-5",
        max_tokens=4000,
        system=SYSTEM,
        tools=[{
            "name": "emit_spec",
            "description": "Emit the structured Markush spec.",
            "input_schema": MarkushSpec.model_json_schema(),
        }],
        tool_choice={"type": "tool", "name": "emit_spec"},
        messages=[{"role": "user", "content":
            f"PATENT: {patent_id}\nCLAIM {claim_number}:\n{claim_text}\n\n"
            f"RELEVANT DESCRIPTION PASSAGES:\n{description_excerpts}"}],
    )
    payload = next(b.input for b in msg.content if b.type == "tool_use")
    payload["claim_text"] = claim_text
    return MarkushSpec.model_validate(payload)
```

Forcing the tool call (`tool_choice`) gets you schema-validated JSON without
prose wrapping or fence-stripping.

---

## Step 2 — Human verification

Non-negotiable, and also the honest version of what a production system does.

```python
# in app.py, after parsing
st.subheader("Verify the parsed claim")
st.code(spec.model_dump_json(indent=2), language="json")
st.image(mol_to_png(Chem.MolFromSmiles(spec.core_smiles)))
for p in spec.provisos:
    if p.kind == "unmodeled":
        st.warning(f"UNMODELED PROVISO — not enforced by the checker: {p.description}")
if st.button("Approve spec"):
    spec.verified_by = reviewer_name
    save(spec)
```

Unmodeled provisos render as a loud warning and are carried into the dossier.
The system's position is: *this restriction exists, the checker does not enforce
it, a human must.* That single behavior is worth a slide.

---

## Step 3 — Normalization

Silent false negatives live here. Aromaticity perception, implicit hydrogens,
kekulization, salt forms, and charge states will all break naive string
comparison.

```python
# chem.py
from rdkit import Chem
from rdkit.Chem.MolStandardize import rdMolStandardize

_lfc = rdMolStandardize.LargestFragmentChooser()
_unchg = rdMolStandardize.Uncharger()

def normalize(smiles: str):
    """Canonicalize on the way in. Everything else assumes this ran."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    mol = rdMolStandardize.Cleanup(mol)   # sanitize, normalize functional groups
    mol = _lfc.choose(mol)                # strip salts / counterions
    mol = _unchg.uncharge(mol)            # neutralize
    Chem.SanitizeMol(mol)
    return mol

def skeleton_key(mol) -> str:
    """First InChIKey block: constitution only. Ignores stereo and protonation.

    This is our declared stereochemistry policy for the demo: we ignore it.
    Say so on the slide rather than pretending otherwise.
    """
    return Chem.MolToInchiKey(mol).split("-")[0]

def strip_maps(mol):
    m = Chem.Mol(mol)
    for a in m.GetAtoms():
        a.SetAtomMapNum(0)
    return m
```

**Compare on InChIKey, never on SMILES strings.** Two valid SMILES for the same
molecule are common; two identical InChIKeys for different molecules are not.

---

## Step 4 — The read-on checker

The core of the demo. Two paths.

### 4a. Fragment satisfaction

```python
# readon.py
from dataclasses import dataclass, field
from rdkit import Chem
from rdkit.Chem import rdRGroupDecomposition as rgd
from chem import strip_maps

def _is_hydrogen_frag(frag) -> bool:
    """True if the fragment is just the attachment point (+H)."""
    return not any(a.GetAtomicNum() > 1 for a in frag.GetAtoms())

def fragment_satisfies(frag, option) -> bool:
    if option.type == "hydrogen":
        return _is_hydrogen_frag(frag)

    if option.type == "smiles":
        want = Chem.MolFromSmiles(option.value)
        if want is None:
            return False
        return Chem.MolToSmiles(strip_maps(frag)) == Chem.MolToSmiles(strip_maps(want))

    if option.type == "smarts":
        patt = Chem.MolFromSmarts(option.value)
        if patt is None:
            return False
        # FULL-COVERAGE match: the pattern must account for every atom in the
        # fragment. Plain HasSubstructMatch would let ethyl satisfy "methyl",
        # which silently broadens every claim you check.
        n = frag.GetNumAtoms()
        return any(len(set(m)) == n for m in frag.GetSubstructMatches(patt))

    return False
```

That full-coverage trick is the single most important line in the file. It's
what lets you support generic claim language like "C1–C6 alkyl" without the
checker quietly saying yes to everything.

### 4b. Non-enumerative path (primary)

Decompose the query molecule against the core, then test each recovered
fragment against that position's allowed list. Bounded work, no combinatorial
blowup — and this is the path that survives contact with a real pharma claim.

```python
@dataclass
class ReadOnResult:
    hit: bool
    reason: str = ""
    assignment: dict = field(default_factory=dict)   # {"R1": ("chloro", "[*:1]Cl")}
    unenforced_provisos: list = field(default_factory=list)

def check_readon(mol, spec) -> ReadOnResult:
    core = Chem.MolFromSmiles(spec.core_smiles)
    if core is None:
        return ReadOnResult(False, "core SMILES failed to parse")

    params = rgd.RGroupDecompositionParameters()
    params.onlyMatchAtRGroups = True          # substituents only where claimed
    params.removeAllHydrogenRGroups = False   # keep H so we can test it

    decomp = rgd.RGroupDecomposition(core, params)
    if decomp.Add(mol) < 0:
        return ReadOnResult(False, "core scaffold not present in query compound")
    decomp.Process()

    unenforced = [p for p in spec.provisos if p.kind == "unmodeled"]

    # Symmetric cores can yield several valid decompositions. Any one that
    # satisfies every position is a hit.
    for row in decomp.GetRGroupsAsRows():
        assignment, ok = {}, True
        for label, options in spec.r_groups.items():
            frag = row.get(label)
            if frag is None:
                ok = False
                break
            match = next((o for o in options if fragment_satisfies(frag, o)), None)
            if match is None:
                ok = False
                break
            assignment[label] = (match.label, Chem.MolToSmiles(frag))
        if not ok:
            continue
        if not _provisos_pass(assignment, spec, row):
            continue
        return ReadOnResult(True, "reads on claim", assignment, unenforced)

    return ReadOnResult(False, "no substituent assignment satisfies all positions",
                        unenforced_provisos=unenforced)

def _provisos_pass(assignment, spec, row) -> bool:
    for p in spec.provisos:
        if p.kind == "not_all_hydrogen":
            if all(_is_hydrogen_frag(row[l]) for l in p.labels if l in row):
                return False
        elif p.kind == "not_both":
            # both listed positions carrying a non-hydrogen substituent
            if all(not _is_hydrogen_frag(row[l]) for l in p.labels if l in row):
                return False
        # kind == "unmodeled": not enforced, surfaced in the dossier instead
    return True
```

### 4c. Enumeration path (the one that breaks)

```python
import itertools

class EnumerationTooLarge(Exception):
    def __init__(self, n): 
        self.n = n
        super().__init__(f"{n:,} species — refusing to enumerate")

def enumerate_species(spec, cap=100_000):
    """Only works when every option is a concrete `smiles`/`hydrogen`.
    Generic `smarts` classes are not enumerable — which is itself the point."""
    labels = sorted(spec.r_groups)
    lists = []
    for l in labels:
        opts = spec.r_groups[l]
        if any(o.type == "smarts" for o in opts):
            raise ValueError(f"{l} contains a generic class; use the RGD path")
        lists.append(opts)

    total = 1
    for o in lists:
        total *= len(o)
    if total > cap:
        raise EnumerationTooLarge(total)

    core = Chem.MolFromSmiles(spec.core_smiles)
    out = {}
    for combo in itertools.product(*lists):
        m = core
        for opt in combo:
            frag = Chem.MolFromSmiles(opt.value if opt.type == "smiles"
                                      else f"[H][*:{_n(opt)}]")
            m = Chem.CombineMols(m, frag)
        prod = Chem.molzip(m)          # joins dummies by matching atom map number
        Chem.SanitizeMol(prod)
        out[Chem.MolToInchiKey(prod).split("-")[0]] = combo
    return out
```

Keep both paths. The enumeration path is what most people build first, and
showing exactly where it dies is more persuasive than never having built it.

---

## Step 5 — "Found in the wild"

Two free APIs, no scraping, real signal.

```python
# wild.py
import requests

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

def compound_by_name(name: str):
    r = requests.get(f"{PUBCHEM}/compound/name/{name}/property/"
                     f"CanonicalSMILES,IUPACName,MolecularFormula/JSON", timeout=20)
    if r.status_code != 200:
        return None
    return r.json()["PropertyTable"]["Properties"][0]

def synonyms(cid: int, limit=50):
    """CAS numbers, INN names, trade names, internal codenames.
    In the full system this is the join key for web crawling — recall lives here."""
    r = requests.get(f"{PUBCHEM}/compound/cid/{cid}/synonyms/JSON", timeout=20)
    if r.status_code != 200:
        return []
    return r.json()["InformationList"]["Information"][0]["Synonym"][:limit]

def trials_for(name: str, page_size=10):
    """ClinicalTrials.gov v2 — 'this compound is in active development'."""
    r = requests.get("https://clinicaltrials.gov/api/v2/studies",
                     params={"query.intr": name, "pageSize": page_size},
                     timeout=20)
    if r.status_code != 200:
        return []
    return [{
        "nct_id": s["protocolSection"]["identificationModule"]["nctId"],
        "title":  s["protocolSection"]["identificationModule"].get("briefTitle"),
        "sponsor": s["protocolSection"].get("sponsorCollaboratorsModule", {})
                    .get("leadSponsor", {}).get("name"),
        "status": s["protocolSection"]["statusModule"].get("overallStatus"),
    } for s in r.json().get("studies", [])]
```

Sponsor name + active trial status is a surprisingly strong "commercially
relevant party" signal, and it's free.

---

## Step 6 — The dossier

The output artifact. This is what a judge actually looks at.

```python
# dossier.py
def render(spec, query_smiles, result, wild) -> str:
    lines = [
        f"# Read-On Screening Result",
        f"**Status:** {'CANDIDATE READ-ON' if result.hit else 'NO READ-ON FOUND'}",
        f"**Query compound:** `{query_smiles}`",
        f"**Patent:** {spec.patent_id}, claim {spec.claim_number}",
        f"**Spec verified by:** {spec.verified_by or '*** UNVERIFIED ***'}",
        "", "## Claim as construed", "> " + spec.claim_text.replace("\n", "\n> "), "",
    ]
    if result.hit:
        lines += ["## Satisfying substituent assignment", "",
                  "| Position | Claim language | Fragment in query compound |",
                  "|---|---|---|"]
        lines += [f"| {k} | {lbl} | `{frag}` |"
                  for k, (lbl, frag) in sorted(result.assignment.items())]
    else:
        lines += [f"## Basis for exclusion", "", result.reason]

    if result.unenforced_provisos:
        lines += ["", "## ⚠ Provisos NOT enforced by this checker", ""]
        lines += [f"- {p.description}" for p in result.unenforced_provisos]
        lines += ["", "These restrictions appear in the claim but were not "
                  "machine-checkable. They must be evaluated manually."]

    if wild.get("trials"):
        lines += ["", "## Commercial / development signal", "",
                  "| NCT | Sponsor | Status |", "|---|---|---|"]
        lines += [f"| {t['nct_id']} | {t['sponsor']} | {t['status']} |"
                  for t in wild["trials"]]

    lines += ["", "---", "",
              "**FLAGGED FOR ATTORNEY REVIEW. NO INFRINGEMENT CONCLUSION IS DRAWN.**",
              "", "This tool performs a scope-overlap screen only. It does not "
              "address claim construction disputes, prosecution history estoppel, "
              "doctrine of equivalents, validity, or whether any infringing act "
              "(35 U.S.C. §271) has occurred in a relevant jurisdiction."]
    return "\n".join(lines)
```

That footer is not decoration. A tool that outputs "X infringes" is a tool no
firm can deploy; a tool that outputs "X warrants review, here's why, here's the
assignment" is one they can.

---

## Step 7 — UI

```python
# app.py
import streamlit as st
from rdkit import Chem
from rdkit.Chem import Draw
from chem import normalize
from readon import check_readon
import dossier, wild, storage

st.set_page_config(page_title="Markush Read-On Screen", layout="wide")
st.title("Markush Read-On Screen")

spec = storage.load(st.selectbox("Claim", storage.list_specs()))
smiles = st.text_input("Query compound (SMILES)", "CC(=O)Nc1ccc(O)cc1")

col1, col2 = st.columns(2)
with col1:
    st.caption("Claimed scaffold")
    st.image(Draw.MolToImage(Chem.MolFromSmiles(spec.core_smiles), size=(350, 250)))
with col2:
    st.caption("Query compound")
    mol = normalize(smiles)
    if mol:
        st.image(Draw.MolToImage(mol, size=(350, 250)))

if st.button("Run screen", type="primary") and mol:
    result = check_readon(mol, spec)
    w = {"trials": wild.trials_for(st.session_state.get("common_name", smiles))}
    st.markdown(dossier.render(spec, smiles, result, w))
```

Skip the sketcher. Preload a dropdown of demo compounds next to the free-text
SMILES box so you never type a structure live in front of judges.

---

## Evaluation

Build this *before* you build anything else. Twenty labels take an hour and give
you a number for the slide.

```csv
# data/eval.csv
compound_smiles,common_name,spec_id,expected,note
CC(=O)Nc1ccc(O)cc1,paracetamol,US-DEMO-001,0,scaffold absent
Clc1ccc(cc1)C(=O)Nc1ccccc1,,US-DEMO-001,1,R1=chloro R2=H
CCCc1ccc(cc1)C(=O)Nc1ccccc1,,US-DEMO-001,0,HARD NEG: propyl exceeds C1-C3 by one carbon
...
```

Weight it toward **hard negatives** — one atom outside the allowed substituent
list. Easy negatives (wrong scaffold entirely) prove nothing.

```python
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
```

**Report recall first and precision second.** In freedom-to-operate work a false
positive costs attorney time; a missed read-on is the error that ends careers.
Anyone in the room who does IP work will notice you got the asymmetry right.

---

## Known failure modes

Have answers ready for all of these — being asked one is a good sign.

| Failure | Symptom | Mitigation in this build |
|---|---|---|
| **Dropped provisos** | Claim silently reads broader than it is | `kind="unmodeled"` default; loud warning in UI and dossier |
| **Substructure-instead-of-exact** | Ethyl satisfies "methyl"; everything is a hit | Full-coverage match in `fragment_satisfies` |
| **Aromaticity / kekulization** | Silent false negatives on identical molecules | `normalize()` on every input; compare InChIKey |
| **Salts & charge states** | Hydrochloride misses the free base | `LargestFragmentChooser` + `Uncharger` |
| **Stereochemistry** | Enantiomer treated as a match | Declared out of scope; `skeleton_key` ignores it by design |
| **Tautomers** | Keto/enol forms diverge | Out of scope; note `TautomerEnumerator` as the fix |
| **Symmetric cores** | RGD returns several decompositions | Loop all rows, accept any satisfying assignment |
| **Enumeration blowup** | Hangs, then OOM | Hard cap + `EnumerationTooLarge`; RGD path is primary |
| **Closed vs. open Markush** | "Comprising" claims under-read | `closed` flag carried but unenforced — disclose it |

---

## Demo run of show (5 minutes)

1. **The hit.** Compound pulled from a live ClinicalTrials.gov record — so the
   "found in the wild" framing is real, not synthetic. Run it. Dossier shows
   the hit, the exact R-group assignment, the quoted claim language, and the
   attorney-review footer. *(90s)*
2. **The near-miss.** Same scaffold, propyl where the claim allows C1–C3 —
   one carbon outside. Correctly rejected, with the reason stated. This is the
   slide that proves it isn't doing similarity. *(45s)*
3. **The proviso catch.** A compound where R¹ and R² are both hydrogen. Rejected
   on the proviso, not on the scaffold. Then show an unmodeled proviso rendering
   as a warning — the system admitting what it can't check. *(45s)*
4. **The blowup.** Point the parser at a real pharma Markush. Enumeration path
   raises `EnumerationTooLarge: 3,481,000,000,000,000 species`. Switch to the
   RGD path; it answers in milliseconds. *(60s)*
5. **The numbers.** Recall / precision on the 20-pair set, missed read-ons listed
   by name. *(30s)*
6. **What's deliberately absent.** No crawling, no OCSR, no genus-vs-genus, no
   RAG — with one sentence each on why, and what it would take. Judges reward
   knowing where the edges are. *(30s)*

---

## Slide outline

1. Markush claims cover chemical *genera* — one claim, up to 10²⁰ compounds
2. So "is this compound infringing?" is not a search problem
3. Similarity is a recall device, not a test — *counterexample slide*
4. Split: LLM translates the claim, deterministic engine decides read-on
5. Live demo
6. Where it breaks, and why MARPAT / Markush DARC exist
7. Recall over precision, and why
8. What ships next: OCSR, genus-vs-genus, prosecution history

---

## Timeline

| Block | Hours | Deliverable |
|---|---|---|
| Eval set by hand | 1 | `data/eval.csv`, 20 pairs |
| `chem.py` + `readon.py` (RGD path) | 3 | Checker passing eval |
| `parse.py` + spec verification | 2 | 5 claims parsed and approved |
| Enumeration path + blowup demo | 1 | `EnumerationTooLarge` on a real claim |
| `wild.py` | 1 | PubChem + trials lookups |
| `dossier.py` + Streamlit | 2 | End-to-end demo |
| Slides + rehearsal | 2 | — |
| **Total** | **~12** | — |

Roughly two working days with slack. The eval set first is the ordering that
matters — it converts every later decision into a measurable one.

---

## Stretch goals, in priority order

1. **Genus-vs-genus overlap.** The real prize. When one claim's core appears
   inside another's R-group definitions, substructure search misses the overlap
   entirely. Even a partial answer on small specs is impressive.
2. **Prosecution history.** Pull the file wrapper from USPTO Patent Center; ask
   Claude whether any amendment narrowed the R-group definitions. Surfaces
   estoppel risk on a hit.
3. **OCSR for one patent.** DECIMER Segmentation + MolScribe on a single
   scaffold image, to show the ingestion path exists.
4. **Batch mode.** Screen a supplier catalog CSV against all loaded claims and
   rank by hit strength. Closest thing to the production shape.

---

## Standing constraints

- The system produces a ranked, evidence-backed candidate list and stops there.
  It never asserts infringement.
- Every hit shows its R-group assignment and quotes its source claim language.
  An unexplainable hit is a bug.
- Unmodeled provisos are surfaced, never dropped.
- Attorney sign-off is a workflow state, not a disclaimer at the bottom.
- Use only public APIs within their terms; no scraping, no paywalled content.

---

*Nothing here is legal advice, and the output of this system is not a freedom-to-operate
opinion.*
