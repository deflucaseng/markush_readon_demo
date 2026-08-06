"""R-group decomposition (todo.md Phase 5b, RDKit half — the
`RGroupDecompose` checklist items; the "cross-check with MarkushMatcher"
item is a separate, large ML integration NOT attempted here, see the
module's bottom note and todo.md for why).

Only called after the scaffold gate (markush.py) already matched — this
module answers "given the compound's scaffold fits, what concrete
substituent sits at each R-group position", not "does it fit at all".

## Two kinds of Markush variability — real finding, not assumed

Verified against the same real formula as markush.py (US11427552B2,
Formula XI). Its genus CXSMILES has FIVE dummy (R-group) atoms, but
they're not all the same kind of thing:

  - **Terminal** dummies (`RA`, `RC`, `RD` — degree 1, a substituent
    hanging off a single bond): genuine R-groups. RDKit's
    `RGroupDecompose` extracts these cleanly and reliably — confirmed by
    building a compound with known atoms at every dummy position and
    checking the exact right atom came back for each.
  - **Non-terminal** dummies (`L`, `A1` — degree 2, sitting *within* the
    ring/chain backbone: a linker atom or a "this ring position can be C
    or N" choice): structurally quite different from a substituent, and
    RDKit's `RGroupDecompose` — even with `allowNonTerminalRGroups=True`,
    which exists specifically so the call doesn't outright fail on them —
    does NOT reliably expose them as separate, extractable R-group
    values. They get folded back into the reported "Core" instead.
    Checked directly, not assumed from the parameter name.

So: this module only decomposes terminal (degree-1) dummy atoms. A
non-terminal dummy's value is reported as `unresolvable` rather than
silently guessed at or dropped — which is exactly todo.md Phase 5c's own
stated fallback ("Everything else... → `unresolvable` for that variable
→ whole claim `indeterminate`"), just arrived at one phase early because
5b's own tooling draws the line here for a structural reason, not a
content reason.

## Real, unresolved gap found while building Phase 5c's tests: symmetric cores can mislabel which value goes to which R-group

Found while building a test fixture, not from real patent data (Formula
XI doesn't have this problem — RA/RC/RD sit on chemically distinct parts
of the molecule) — but the mechanism is general and could hit a real
patent whose Markush core happens to have two R-group positions related
by a local symmetry (e.g. a symmetrically-substituted ring with no other
distinguishing feature nearby).

**Mechanism**: `_build_decomposition_core` assigns atom MAP numbers to
identify terminal dummies to our own labels, and that mapping is exact —
confirmed. What's NOT guaranteed: RDKit's substructure matcher (used both
by `RGroupDecompose` internally and by this module's own ambiguity check)
does not use atom map numbers as part of what it matches on — they're
metadata, not a matching constraint. So if two dummy positions in the
core are graph-equivalent under some symmetry of the rest of the molecule
(a plain 1,2-disubstituted benzene ring, for instance — swapping which
substituent is "first" produces an indistinguishable graph), the matcher
is free to align either position with either dummy, and `RGroupDecompose`
can silently return the two values swapped relative to their intended
labels. Caught only because a hand-built test core happened to be
symmetric; there was no error, exception, or `ambiguous` status — the
call just quietly returned RA and RB's *values* transposed.

**Not fixed here.** The existing ambiguity check
(`GetSubstructMatches(uniquify=True)`, below) does NOT catch this case
either, for the same underlying reason — `uniquify` dedupes matches that
are related by the QUERY's own automorphisms, which is exactly the
symmetry that causes the mislabeling, so the "duplicate" match showing
the swap gets uniqued away instead of flagged. A real fix needs a
different check: something that specifically tests whether the core has
an automorphism mapping one dummy's position to a different dummy's
position (not just any symmetry), and reports `ambiguous` — genuinely
different from the general multi-alignment case already handled. Flagging
clearly rather than leaving this as an invisible correctness risk.

## Ambiguity

`RGroupDecompose`'s simple API returns one decomposition per input
molecule — it doesn't itself enumerate every way a wildcarded core could
overlay onto a compound. Ambiguity is instead detected the same way
markush.py's scaffold gate already builds its wildcarded query: if
`GetSubstructMatches(..., uniquify=True)` finds more than one distinct
alignment, there's more than one plausible way to assign R-groups, and
this module reports that honestly rather than trusting whichever one
`RGroupDecompose` happened to pick.
"""

from __future__ import annotations

from typing import Literal, TypedDict

from rdkit import Chem, RDLogger
from rdkit.Chem import rdRGroupDecomposition

import markush

RDLogger.DisableLog("rdApp.*")

DecomposeStatus = Literal["decomposed", "ambiguous", "no_match", "unusable_genus"]


class RGroupValue(TypedDict):
    label: str
    smiles: str | None  # None means unresolvable (non-terminal position — see module docstring)
    resolvable: bool


class DecomposeResult(TypedDict):
    status: DecomposeStatus
    rgroups: list[RGroupValue]
    reasoning: str


def _build_decomposition_core(genus_mol: Chem.Mol) -> tuple[Chem.Mol, dict[int, str], list[str]]:
    """Returns (core, label_by_mapnum, non_terminal_labels). Terminal
    (degree-1) dummies get a fresh, small atom-map number so
    RGroupDecompose's "R<N>" output columns can be mapped straight back to
    our real label — confirmed this mapping is exact and reliable, not
    just conventionally likely, by round-tripping a known-substituent test
    compound before writing this."""
    backbone = Chem.Mol(markush._largest_fragment(genus_mol))
    label_by_mapnum: dict[int, str] = {}
    non_terminal_labels: list[str] = []
    next_map = 1
    for atom in backbone.GetAtoms():
        if atom.GetAtomicNum() != 0:
            continue
        atom.SetIsotope(0)
        label = atom.GetPropsAsDict().get("atomLabel", f"R@{atom.GetIdx()}")
        if atom.GetDegree() == 1:
            atom.SetAtomMapNum(next_map)
            label_by_mapnum[next_map] = label
            next_map += 1
        else:
            non_terminal_labels.append(label)
    return backbone, label_by_mapnum, non_terminal_labels


def _strip_dummy_wrapper(fragment_smiles: str, map_num: int) -> str:
    """RGroupDecompose returns each R-group as e.g. 'F[*:1]' — the actual
    substituent plus the dummy atom it attached through. Strip the dummy
    for a clean, standalone substituent SMILES; keep it if stripping would
    leave nothing (e.g. an unsubstituted position, '[*:1][H]' or similar
    edge cases) rather than return an empty string."""
    mol = Chem.MolFromSmiles(fragment_smiles)
    if mol is None:
        return fragment_smiles
    rw = Chem.RWMol(mol)
    dummy_idx = next(
        (a.GetIdx() for a in rw.GetAtoms() if a.GetAtomicNum() == 0 and a.GetAtomMapNum() == map_num), None
    )
    if dummy_idx is None:
        return fragment_smiles
    rw.RemoveAtom(dummy_idx)
    try:
        stripped = rw.GetMol()
        Chem.SanitizeMol(stripped)
        smi = Chem.MolToSmiles(stripped)
        return smi if smi else fragment_smiles
    except Exception:  # noqa: BLE001 — fall back to the unstripped form, never crash on this
        return fragment_smiles


def decompose(query_smiles: str, genus_cxsmiles: str | None, genus_cxsmiles_opt: str | None) -> DecomposeResult:
    compound_mol = Chem.MolFromSmiles(query_smiles)
    if compound_mol is None:
        return {"status": "unusable_genus", "rgroups": [], "reasoning": f"Query compound SMILES did not parse: {query_smiles!r}."}

    genus_mol, parse_error = markush.parse_genus_mol(genus_cxsmiles, genus_cxsmiles_opt)
    if genus_mol is None:
        return {"status": "unusable_genus", "rgroups": [], "reasoning": f"Could not use genus structure: {parse_error}"}

    core, label_by_mapnum, non_terminal_labels = _build_decomposition_core(genus_mol)

    # Ambiguity check — same wildcarding markush.py's scaffold gate uses,
    # so "does the scaffold gate see one placement or several" is answered
    # consistently between the two modules.
    query = markush.build_scaffold_query(genus_mol)
    matches = compound_mol.GetSubstructMatches(query, uniquify=True)
    if len(matches) > 1:
        return {
            "status": "ambiguous",
            "rgroups": [],
            "reasoning": (
                f"{len(matches)} distinct ways to overlay the genus scaffold onto this compound "
                "were found — refusing to silently pick one and report its R-group values as if "
                "unambiguous (todo.md Phase 5b: 'handle multiple valid decompositions')."
            ),
        }
    if len(matches) == 0:
        return {
            "status": "no_match",
            "rgroups": [],
            "reasoning": "Compound does not match the genus scaffold at all (should have been ruled out at the scaffold gate already).",
        }

    params = rdRGroupDecomposition.RGroupDecompositionParameters()
    params.allowNonTerminalRGroups = True
    try:
        rows, unmatched = rdRGroupDecomposition.RGroupDecompose([core], [compound_mol], asSmiles=True, options=params)
    except Exception as exc:  # noqa: BLE001 — a decomposition-library error must never look like a verdict
        return {"status": "no_match", "rgroups": [], "reasoning": f"RGroupDecompose raised: {exc}"}

    if unmatched or not rows:
        return {
            "status": "no_match",
            "rgroups": [],
            "reasoning": "RGroupDecompose could not align this compound with the genus core.",
        }

    row = rows[0]
    rgroups: list[RGroupValue] = []
    for map_num, label in label_by_mapnum.items():
        column = f"R{map_num}"
        raw = row.get(column)
        if raw:
            rgroups.append({"label": label, "smiles": _strip_dummy_wrapper(raw, map_num), "resolvable": True})
        else:
            # No entry for this column at all is unexpected once matched —
            # report it honestly rather than assume a default (e.g. "H").
            rgroups.append({"label": label, "smiles": None, "resolvable": False})
    for label in non_terminal_labels:
        rgroups.append({"label": label, "smiles": None, "resolvable": False})

    unresolved = [g["label"] for g in rgroups if not g["resolvable"]]
    reasoning = f"Decomposed {len(rgroups) - len(unresolved)}/{len(rgroups)} R-group position(s)."
    if unresolved:
        reasoning += (
            f" Unresolvable: {', '.join(unresolved)} (ring-position/linker variables, not terminal "
            "substituents — RDKit's RGroupDecompose doesn't reliably extract these; see rgroup.py's "
            "module docstring)."
        )

    return {"status": "decomposed", "rgroups": rgroups, "reasoning": reasoning}
