"""Substituent membership testing (todo.md Phase 5c).

Answers one narrow question: does a concrete R-group VALUE (from Phase
5b's decomposition, e.g. `"Cl"`) satisfy a claim's stated DEFINITION for
that position (from claimtext.py, e.g. `"—H or —CH3"`)? This is a
classification test on one already-known value — never enumeration, never
"try every possible substituent and see which fit."

Rule, same as every other stage of Phase 5: `violated` requires being
CERTAIN the value doesn't fit ANY understood alternative — if even one
alternative in the definition couldn't be parsed, the result is
`unresolvable`, never a confident `violated`. Silence (an unparseable
definition) is not evidence of absence.

## Curated, not exhaustive — deliberately, per todo.md's own framing

Phase 5c's checklist calls this "Curated homology → SMARTS table, grown
incrementally from real failures" — this is that table, seeded from what
actually showed up in the one real patent this was built and tested
against (US11427552B2: "—CH3", "—H", "—CF3", "—CO2H" as condensed-formula
tokens). It is not, and isn't trying to be, a general chemical-name
resolver — that's OPSIN's job (todo.md Phase 4, not built). A definition
written as a full IUPAC name rather than a condensed formula or a generic
class name (halogen, alkyl, ...) will land as `unresolvable` until Phase 4
exists and this module is wired to fall back to it.
"""

from __future__ import annotations

import re
from typing import Literal, TypedDict

from rdkit import Chem, RDLogger

RDLogger.DisableLog("rdApp.*")

MembershipStatus = Literal["satisfied", "violated", "unresolvable"]


class MembershipResult(TypedDict):
    status: MembershipStatus
    reasoning: str


# ---------------------------------------------------------------------------
# Curated condensed-formula table — patent claim text writes substituents as
# structural shorthand ("—CH3", "—CO2H"), not English names. Values are
# SMILES for the substituent AS IT WOULD APPEAR once attached (i.e.
# including the atom that bonds to the core) so it can be compared directly
# against Phase 5b's extracted, dummy-stripped fragment.
# ---------------------------------------------------------------------------
_CONDENSED_FORMULA_SMILES: dict[str, str] = {
    "H": "[H]",
    "F": "F",
    "CL": "Cl",
    "BR": "Br",
    "I": "I",
    "OH": "O",
    "NH2": "N",
    "CH3": "C",
    "CH2CH3": "CC",
    "CF3": "C(F)(F)F",
    "CCL3": "C(Cl)(Cl)Cl",
    "CO2H": "C(=O)O",
    "COOH": "C(=O)O",
    "OCH3": "OC",
    "OCF3": "OC(F)(F)F",
    "CN": "C#N",
    "NO2": "[N+](=O)[O-]",
    "CHO": "C=O",
    "C(=O)CH3": "C(C)=O",
}

# Generic category name -> SMARTS. Matched against the WHOLE extracted
# fragment (post dummy-stripping) — i.e. "is this fragment, in its
# entirety, an instance of this class", not "does it contain one somewhere".
_CATEGORY_SMARTS: dict[str, str] = {
    "HALOGEN": "[F,Cl,Br,I]",
    "HYDROGEN": "[H]",
    "PHENYL": "c1ccccc1",
    "ARYL": "[a]",  # any single aromatic atom as the attachment point — a real simplification, see module docstring
    "CYCLOPROPYL": "C1CC1",
    "CYCLOBUTYL": "C1CCC1",
    "CYCLOPENTYL": "C1CCCC1",
    "CYCLOHEXYL": "C1CCCCC1",
}

_ALKYL_RANGE_RE = re.compile(
    r"\bC\s*(\d+)\s*[-–—]\s*C?\s*(\d+)\s*(alkylene|alkoxy|alkenyl|alkynyl|alkyl)\b", re.IGNORECASE
)

_SPLIT_RE = re.compile(r"\s*,?\s+or\s+|\s*,\s*(?:and\s+)?", re.IGNORECASE)


def _normalize_token(raw: str) -> str:
    """'—CH 3' -> 'CH3'. Patent text renders subscripts/superscripts as
    plain-text with stray spaces (HTML <sub>/<sup> tags losing their
    formatting) — collapse those, and strip the leading bond dash claim
    text always prefixes a substituent with."""
    text = raw.strip()
    text = re.sub(r"^[‐-―\-]+", "", text)  # leading hyphen/dash variants
    text = re.sub(r"\s+", "", text)  # patent text: "CH 3" -> "CH3"
    return text.strip()


def _split_alternatives(definition: str) -> list[str]:
    """'—H or —CH3' -> ['—H', '—CH3']. Deliberately simple (no
    paren-depth tracking) — good enough for flat lists, and a definition
    with internal parens/complexity (e.g. this patent's real
    R^D = "—N(RF)C(=O)XCH(RG)—CY") should end up as ONE unsplit,
    unresolvable token rather than be incorrectly torn apart, which this
    naive split risks. Not fixed here — flagged as a known limitation,
    see module docstring."""
    parts = [p for p in _SPLIT_RE.split(definition) if p.strip()]
    return parts or [definition]


def _canonical(smiles: str) -> str | None:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    return Chem.MolToSmiles(mol)


def _check_single_token(fragment_canonical: str, token: str) -> bool | None:
    """True/False if resolvable, None if this token can't be checked."""
    normalized = _normalize_token(token)
    key = normalized.upper()

    if key in _CONDENSED_FORMULA_SMILES:
        candidate = _canonical(_CONDENSED_FORMULA_SMILES[key])
        return candidate is not None and candidate == fragment_canonical

    if key in _CATEGORY_SMARTS:
        pattern = Chem.MolFromSmarts(_CATEGORY_SMARTS[key])
        fragment_mol = Chem.MolFromSmiles(fragment_canonical)
        if pattern is None or fragment_mol is None:
            return None
        # "entirety" match: every heavy atom in the fragment must be
        # covered by the SMARTS match, not just a sub-piece of it.
        match = fragment_mol.GetSubstructMatch(pattern)
        return bool(match) and len(match) == fragment_mol.GetNumHeavyAtoms()

    range_match = _ALKYL_RANGE_RE.search(normalized) or _ALKYL_RANGE_RE.search(token)
    if range_match:
        return _check_alkyl_range(fragment_canonical, range_match)

    return None  # unrecognized token — not a failure, just not curated yet


def _check_alkyl_range(fragment_canonical: str, range_match: re.Match) -> bool | None:
    lo, hi, kind = int(range_match.group(1)), int(range_match.group(2)), range_match.group(3).lower()
    mol = Chem.MolFromSmiles(fragment_canonical)
    if mol is None:
        return None

    atoms = list(mol.GetAtoms())
    if any(a.GetIsAromatic() or a.IsInRing() for a in atoms):
        return False  # alkyl/alkoxy families are explicitly acyclic, non-aromatic
    if any(b.GetBondTypeAsDouble() != 1.0 for b in mol.GetBonds()):
        return False  # "alkyl"/"alkoxy" (not alkenyl/alkynyl) require full saturation

    if kind in ("alkyl", "alkylene"):
        if any(a.GetAtomicNum() not in (6, 1) for a in atoms):
            return False
        carbon_count = sum(1 for a in atoms if a.GetAtomicNum() == 6)
        return lo <= carbon_count <= hi

    if kind == "alkoxy":
        # First (attachment) atom must be O, everything after it a plain
        # saturated carbon chain.
        if mol.GetNumAtoms() == 0 or atoms[0].GetAtomicNum() != 8:
            return False
        carbon_count = sum(1 for a in atoms if a.GetAtomicNum() == 6)
        non_oc = [a for a in atoms if a.GetAtomicNum() not in (6, 8, 1)]
        return not non_oc and lo <= carbon_count <= hi

    return None  # alkenyl/alkynyl matched the range regex but aren't handled (would need bond-order carve-outs)


def check_membership(fragment_smiles: str, definition: str) -> MembershipResult:
    fragment_canonical = _canonical(fragment_smiles)
    if fragment_canonical is None:
        return {"status": "unresolvable", "reasoning": f"Extracted fragment did not parse: {fragment_smiles!r}."}

    alternatives = _split_alternatives(definition)
    results = [_check_single_token(fragment_canonical, alt) for alt in alternatives]

    if any(r is True for r in results):
        return {"status": "satisfied", "reasoning": f"Matched one of the defined alternatives: {definition!r}."}

    if any(r is None for r in results):
        unrecognized = [alt for alt, r in zip(alternatives, results) if r is None]
        return {
            "status": "unresolvable",
            "reasoning": (
                f"Could not check against every stated alternative — unrecognized: "
                f"{', '.join(unrecognized)!r} (not in the curated table yet; see substituent.py)."
            ),
        }

    return {
        "status": "violated",
        "reasoning": f"Matched none of the defined alternatives, all of which were understood: {definition!r}.",
    }
