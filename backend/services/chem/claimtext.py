"""Claim-text R-group definition lookup (todo.md Phase 5c).

Phase 5b decomposition gives a concrete VALUE at each R-group position
(e.g. `RC = "Cl"`). Nothing before this module has ever read what the
claim actually says that position is allowed to BE. This is that: given
a claim number and a label, find the defining clause in the claim text.

## Real, not synthetic — findings from actually reading a patent's claims

Tested against US11427552B2's real claim text (the same patent 5a/5b were
verified against), which surfaced two real, load-bearing findings:

1. **Definitions are scattered across dependent claims, not just the
   independent one.** This patent's claim 1 defines the base genus;
   claim 3 ("The compound of claim 1, wherein R^C is —CH3 and R^D is
   —N(R^F)C(=O)XCH(R^G)—CY") narrows R^C and introduces R^D, R^F, R^G;
   claim 4 further narrows R^F and R^G. Checking "does this compound fall
   within claim 4" requires the definitions from claims 1, 3, AND 4
   together, with the narrower (more specific, i.e. numerically closer to
   the queried claim) one winning when they overlap. `find_definition`
   walks the "compound of claim N" dependency chain upward from the
   queried claim and returns the first (closest) match.
2. **A real charset bug was hiding in claim text until this module went
   looking at it closely**: `services/chem/patents.py`'s fetcher was
   letting `requests` guess ISO-8859-1 for a response with no declared
   charset (Google Patents sends `content-type: text/html` with no
   `charset=` parameter), silently mangling every em-dash and special
   character in claim text (confirmed against raw response bytes — the
   source is correctly UTF-8). This went unnoticed through Phases 2/3/5a/5b
   because none of them read claim text closely enough to notice —
   `"—CH3"` mangled into 3 garbage characters doesn't break claims
   *parsing* (still valid text, still splits into claims fine), it just
   makes every substituent definition unparseable. Fixed in `patents.py`;
   flagging here because it's exactly the kind of thing this module would
   have silently failed on forever without ever raising an error.

## What this module does NOT attempt

Definitions given by REFERENCE TO AN IMAGE ("Ring A is a 5 membered
heteroarene selected from one of: [table of drawn rings]" — this same
patent's claim 1) have no text to parse at all. `find_definition` will
correctly return nothing for these — that's honest, not a bug — and
`substituent.py`'s caller reports `unresolvable`, same as any other
un-checkable definition.
"""

from __future__ import annotations

import re
from typing import TypedDict

# "R C is —CH 3" / "RC is CH3" / "R^C is..." — claim text renders a
# superscript label as "R" + whitespace + the label (HTML <sup> tags lose
# their visual distinction in plain text extraction, leaving just a
# space). Label itself: one or more letters/digits (RA, RC, R1, R4a...).
_DEFINITION_RE_TEMPLATE = r"\bR\s*{label}\b\s+(?:is|are)\s+(.*?)(?=(?:,?\s+and\s+R\s*[A-Za-z0-9]+\s+(?:is|are)\b)|[.;]|$)"

_CLAIM_BACKREF_RE = re.compile(r"\bclaim\s+(\d+)\b", re.IGNORECASE)


class DefinitionLookup(TypedDict):
    definition: str | None
    found_in_claim: int | None


def _claim_by_number(claims: list[dict], number: int) -> dict | None:
    return next((c for c in claims if c.get("number") == number), None)


def _parent_claim_number(claim_text: str) -> int | None:
    """First 'claim N' backreference in the claim's own text — patent
    convention is a dependent claim opens with "The compound/method of
    claim N, wherein...", so the first match is reliably the parent."""
    match = _CLAIM_BACKREF_RE.search(claim_text)
    return int(match.group(1)) if match else None


def find_definition_in_text(claim_text: str, label: str) -> str | None:
    """Search ONE claim's own text for "R<label> is ..." — doesn't walk
    the dependency chain (see find_definition for that)."""
    letter_part = label[1:] if label[:1].upper() == "R" else label
    pattern = re.compile(_DEFINITION_RE_TEMPLATE.format(label=re.escape(letter_part)), re.IGNORECASE)
    match = pattern.search(claim_text)
    if not match:
        return None
    definition = match.group(1).strip()
    return definition or None


def find_definition(claims: list[dict], claim_number: int, label: str, *, max_chain_depth: int = 10) -> DefinitionLookup:
    """Walk from `claim_number` up through its "claim of claim N" parents,
    returning the first (closest / most specific) definition found for
    `label`. Real patents chain claim 20 -> 18 -> 16 -> 1, etc. — bounded
    depth guards against a malformed/circular backreference looping
    forever rather than trusting patent text to always be well-formed."""
    visited: set[int] = set()
    current: int | None = claim_number
    for _ in range(max_chain_depth):
        if current is None or current in visited:
            break
        visited.add(current)
        claim = _claim_by_number(claims, current)
        if claim is None:
            break
        definition = find_definition_in_text(claim.get("text", ""), label)
        if definition:
            return {"definition": definition, "found_in_claim": current}
        current = _parent_claim_number(claim.get("text", ""))
    return {"definition": None, "found_in_claim": None}
