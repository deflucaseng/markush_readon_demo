"""Scaffold-gate matching (todo.md Phase 5a — "SHIP HERE").

Rule for every stage of Phase 5, this one included: failure mode is
`indeterminate`, never a wrong confident answer. This stage can only ever
produce two outcomes: `outside` (deterministic, high confidence — the
query compound's scaffold plainly isn't contained in the genus backbone)
or `indeterminate` (everything else, including "the scaffold matches" —
5a alone can never conclude `within`; R-group membership is Phase 5b/5c).

**Deliberately deterministic and un-overridable.** This is plain RDKit
substructure matching — no LLM in this path, by construction (nothing
here is reachable from the agent tool except the resulting verdict
string). Per todo.md: PatentFinder's documented false-positive mode is
exactly an LLM-adjudicated scaffold gate letting a mismatched compound
through. Don't add one here.

## What "genus CXSMILES" actually looks like — real evidence, not a guess

Verified against a real Markush claim's formula image (US11427552B2,
Formula XI — a real drawn ring system with R-group substituents, not one
of the abstract "Ring A - Ring B - Ring C" schematic diagrams also present
in that same patent, which have no real backbone to extract at all and
are a separate, unhandled case — see `parse_genus_cxsmiles`'s docstring).

MarkushGrapher-2's predictions carry TWO cxsmiles fields, and **the
"raw" one is the standard, RDKit-parseable one, not the "_opt" one** —
this inverts what the field names suggest and what an earlier version of
this integration assumed (fixed once this was actually checked against an
R-group-bearing formula rather than only fully-specified example
compounds):

  - `cxsmiles` (raw): standard CXSMILES. R-group attachment points are
    numbered dummy atoms (`[1*]`, `[2*]`, ...); their names live in the
    `|$...$|` atom-label extension block, e.g.:
    `[1*][2*]C1=CC=C(...)C=C1 |$RA;L;;;;...$|`
    RDKit's `Chem.MolFromSmiles` parses this correctly out of the box —
    confirmed, not assumed (each dummy atom's `atomLabel` property comes
    back exactly as named in the image).
  - `cxsmiles_opt`: NOT standard CXSMILES. R-group names are spliced in as
    literal `<r>NAME</r>` pseudo-XML inside the SMILES character stream
    (e.g. `<r>RA</r><r>L</r>C1=CC=C(...)`). RDKit cannot parse this.

So: always prefer `cxsmiles` (raw) here. `cxsmiles_opt` is kept as a
fallback only in case some future/different image produces a raw field
that doesn't parse but an opt field that does (untested — no observed
case of this yet).
"""

from __future__ import annotations

from typing import Literal, TypedDict

from rdkit import Chem, RDLogger
from rdkit.Chem import rdmolops

RDLogger.DisableLog("rdApp.*")

ScaffoldVerdict = Literal["outside", "indeterminate"]


class ScaffoldGateResult(TypedDict):
    verdict: ScaffoldVerdict
    reasoning: str


def parse_genus_mol(cxsmiles: str | None, cxsmiles_opt: str | None) -> tuple[Chem.Mol | None, str | None]:
    """Returns (mol, error). Tries the raw `cxsmiles` field first (see
    module docstring for why), falls back to `cxsmiles_opt`.

    Known unhandled case, real not hypothetical: some patent "Formula"
    images are abstract block diagrams (labeled circles like "Ring A" —
    "Ring B" — "Ring C" — connected by lines, no actual atoms or bonds)
    rather than drawn chemical structures. MarkushGrapher-2 correctly
    produces no usable CXSMILES for these (observed directly, not
    inferred) — `parse_genus_mol` will just fail to parse either field and
    report that honestly. Extracting a real scaffold for that kind of
    genus definition would require parsing the claim TEXT that defines
    what Ring A/B/C can be, which is Phase 5c/5d territory, not this
    module's job.
    """
    for candidate in (cxsmiles, cxsmiles_opt):
        if not candidate:
            continue
        mol = Chem.MolFromSmiles(candidate)
        if mol is not None:
            return mol, None
    if not cxsmiles and not cxsmiles_opt:
        return None, "No CXSMILES available for this formula."
    return None, "CXSMILES did not parse (neither the raw nor _opt field) — likely a non-structural formula image (e.g. an abstract Ring-A/B/C block diagram) or a recognition artifact."


def _largest_fragment(mol: Chem.Mol) -> Chem.Mol:
    """Genus CXSMILES can be multi-fragment (`.`-separated) — real example:
    a disconnected `[6*]C` piece tied back into the main ring system via a
    CXSMILES `m:` multicenter-attachment record (encoding "this group can
    attach at any one of several ring positions" — i.e. an
    uncertain-position ring attachment, the same concept todo.md's
    dialect-decision note flags for E-SMILES). Parsing that linkage
    properly is real work not done here; for the scaffold gate, the
    LARGEST fragment (by heavy-atom count) is the actual rigid backbone —
    small disconnected dummy-atom pieces are alternate-placement noise for
    a substituent, not part of what defines the genus's ring system."""
    frags = rdmolops.GetMolFrags(mol, asMols=True, sanitizeFrags=False)
    if len(frags) == 1:
        return frags[0]
    return max(frags, key=lambda f: f.GetNumHeavyAtoms())


def build_scaffold_query(genus_mol: Chem.Mol) -> Chem.Mol:
    """R-group dummy atoms (`*`) become wildcard query atoms — matches any
    atom/substituent at that position. Everything else (ring membership,
    ring size, heteroatom identity, heteroatom position, bond pattern)
    stays a literal requirement. This is exactly todo.md 5a's spec: "ring
    sizes, heteroatom identity AND position" — it falls out of plain
    substructure matching once dummies are wildcarded, no extra
    ring-counting logic needed.

    Isotope numbers on the dummy atoms (`[1*]`, `[2*]`, ...) are MG2's own
    R-group *index* labels, not real isotope data — but RDKit's
    `makeDummiesQueries` explicitly leaves isotope-labeled dummies alone
    (treats the isotope as a real constraint to match), which silently
    turned every wildcard back into "must be a dummy atom with this exact
    isotope" and made every real compound fail to match. Found by testing
    against a compound built to match by construction and watching it
    fail. Isotopes must be cleared before adjusting query properties."""
    backbone = Chem.Mol(_largest_fragment(genus_mol))
    for atom in backbone.GetAtoms():
        if atom.GetAtomicNum() == 0:
            atom.SetIsotope(0)
    params = Chem.AdjustQueryParameters.NoAdjustments()
    params.makeDummiesQueries = True
    params.adjustDegree = False  # a real substituent's atom count shouldn't have to match the dummy's degree
    return Chem.AdjustQueryProperties(backbone, params)


def scaffold_gate(query_smiles: str, genus_cxsmiles: str | None, genus_cxsmiles_opt: str | None) -> ScaffoldGateResult:
    """The actual Phase 5a check. query_smiles is the (already-resolved,
    canonical) compound SMILES from /resolve — not raw user input."""
    compound_mol = Chem.MolFromSmiles(query_smiles)
    if compound_mol is None:
        return {"verdict": "indeterminate", "reasoning": f"Query compound SMILES did not parse: {query_smiles!r}."}

    genus_mol, parse_error = parse_genus_mol(genus_cxsmiles, genus_cxsmiles_opt)
    if genus_mol is None:
        return {"verdict": "indeterminate", "reasoning": f"Could not use genus structure for scaffold check: {parse_error}"}

    try:
        query = build_scaffold_query(genus_mol)
        match = compound_mol.HasSubstructMatch(query)
    except Exception as exc:  # noqa: BLE001 — a query-building bug must never look like a verdict
        return {"verdict": "indeterminate", "reasoning": f"Scaffold query construction failed: {exc}"}

    if not match:
        return {
            "verdict": "outside",
            "reasoning": (
                "Query compound's scaffold (ring system / heteroatom pattern) does not match "
                "the genus backbone — ruled out at the scaffold gate (todo.md Phase 5a), before "
                "any R-group membership check."
            ),
        }
    return {
        "verdict": "indeterminate",
        "reasoning": (
            "Query compound's scaffold matches the genus backbone. Scaffold match alone cannot "
            "confirm membership — R-group/substituent checking (todo.md Phase 5b/5c) is not "
            "implemented yet, so this cannot be resolved to 'within'."
        ),
    }
