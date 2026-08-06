"""Compound-string -> canonical SMILES resolution (todo.md Phase 4).

Detection order, cheap/unambiguous signals first, per the plan:
  InChI= prefix -> CXSMILES rejection -> InChIKey -> CAS RN rejection ->
  SMILES (only when it looks SMILES-ish) -> name (OPSIN, then PubChem
  fallback) -> unresolved.

## Ambiguity — not hypothetical, this is why two resolvers ever both run

Per the plan: "if two resolvers succeed and disagree, ask the user —
never coin-flip." Concretely: a string with no strong structural markers
(no ring-closure digits, no brackets, no bond symbols — todo.md's own
example is `"CON"`, simultaneously valid SMILES for a small, unstable
fragment AND a string someone might have typed meaning something else
entirely) gets tried against BOTH a direct SMILES parse and name
resolution (OPSIN, then PubChem), not just one. If more than one distinct
structure (compared by InChIKey, not by string equality — different
SMILES can be the same molecule) comes back successful, this returns
`status: "ambiguous"` with every candidate rather than silently picking
one. Callers (the chat layer) can surface that to the user instead of a
system silently guessing which one was meant. A string WITH strong
SMILES markers (digits, brackets, `=`, `#`, `@`) skips this — those are
essentially never also a plausible English/trivial name, so there's
nothing real to disambiguate against.

**This isn't hypothetical — it fired on the first plausible test case
tried.** `"CCO"` (ethanol, no ring digits/brackets — exactly the
"CON"-shaped case the plan warns about) parses as SMILES = ethanol, but
PubChem's name endpoint ALSO resolves `"CCO"` — to a completely unrelated
compound (CID 446195, 2-{[3-(3-chlorophenyl)-1,2,4-oxadiazol-5-yl]sulfanyl}
acetic acid), because PubChem's synonym table has `"CCO"` registered as a
short catalog/supplier code for that compound (confirmed directly against
PubChem — not a bug in this code, a real ambiguity in PubChem's own
data). Without the cross-check, a naive implementation would have
silently returned one or the other. This resolver instead reports
`ambiguous` with both candidates, which is the correct, safe outcome —
worse for a quick "just resolve ethanol" case, but the alternative is a
believable-looking wrong structure feeding a verdict downstream. Short,
markerless alphabetic strings that happen to double as SMILES for a
simple molecule are a genuine, recurring risk class for this app's input,
not just an academic curiosity — flagging clearly rather than quietly
narrowing the check to make the common case faster.

## What's real vs. deferred

Real: InChI, CXSMILES-rejection, SMILES-ish gating, OPSIN (systematic
names — verified against this session's own recognized patent compound),
PubChem (InChIKey + trivial/brand names — verified against real PubChem
responses), CAS-RN rejection, MolStandardize normalization (parent
structure via Cleanup + LargestFragmentChooser + Uncharger, salt-stripped
— verified against a real salt), InChIKey computation, rendered-PNG
echo-back.

Deferred, honestly: the mid-conversation "ask the user" UX itself isn't
built — this module can only ever return `status: "ambiguous"` with the
candidates; today's chat flow (routes/chat.ts, a single tool-call round
trip) has no shape for pausing to ask a clarifying question and resuming.
markushTool.ts currently just reports the ambiguity in the tool result
text and lets the model narrate it in its answer, which is honest but not
the same as an actual structured pause-and-ask. Full InChIKey-keyed
(patent, compound) result caching (the plan's last Phase 4 item) also
isn't built — matching is already "near-instant" per the architecture
decision, so there was no performance need driving it; the InChIKey is
computed and returned here so that caching layer has what it needs
whenever it's actually built.
"""

from __future__ import annotations

import io
import re
from typing import Any, Literal, TypedDict

from rdkit import Chem, RDLogger
from rdkit.Chem import Draw
from rdkit.Chem.MolStandardize import rdMolStandardize

import opsin_resolver
import pubchem_client

# RDKit logs parse failures to stderr by default, which is expected/normal
# here (we try-and-fall-through) rather than a real warning — silence it.
RDLogger.DisableLog("rdApp.*")

MAX_INPUT_LENGTH = 1000
RENDER_SIZE = (300, 300)

# Digits (ring closures), brackets (isotopes/charges/stereo), bond symbols,
# or stereo '@' — any of these make a string overwhelmingly likely to be
# SMILES and not also a plausible English/trivial name. Absence of all of
# them (todo.md's "CON" example) means it's worth checking both paths.
_STRONG_SMILES_SIGNAL_RE = re.compile(r"[0-9\[\]=#@]")
_INCHIKEY_RE = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")
_CAS_RN_RE = re.compile(r"^\d{2,7}-\d{2}-\d$")


class ResolveSuccess(TypedDict):
    ok: bool
    input: str
    canonical_smiles: str  # parent structure (post salt-stripping/neutralization) — used for matching
    original_smiles: str  # as submitted, pre-standardization — salt form is itself reportable claim info
    inchikey: str
    method: str
    rendered_png_base64: str | None


class ResolveAmbiguous(TypedDict):
    ok: bool
    input: str
    status: Literal["ambiguous"]
    candidates: list[dict[str, str]]  # [{"method": ..., "canonical_smiles": ..., "inchikey": ...}]
    error: str


class ResolveFailure(TypedDict):
    ok: bool
    input: str
    error: str


def _looks_like_smiles(text: str) -> bool:
    return bool(_STRONG_SMILES_SIGNAL_RE.search(text))


def _to_result(smiles: str, method: str, original: str) -> ResolveSuccess | None:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    cleaned = rdMolStandardize.Cleanup(mol)
    parent = rdMolStandardize.LargestFragmentChooser().choose(cleaned)
    neutral = rdMolStandardize.Uncharger().uncharge(parent)
    # isomericSmiles defaults True — stereochemistry is preserved without
    # any extra flag; confirmed, not assumed.
    canonical = Chem.MolToSmiles(neutral)
    return {
        "ok": True,
        "input": original,
        "canonical_smiles": canonical,
        "original_smiles": Chem.MolToSmiles(mol),
        "inchikey": Chem.InchiToInchiKey(Chem.MolToInchi(neutral)),
        "method": method,
        "rendered_png_base64": _render_png_base64(neutral),
    }


def _render_png_base64(mol: Chem.Mol) -> str | None:
    try:
        img = Draw.MolToImage(mol, size=RENDER_SIZE)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        import base64

        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001 — echo-back rendering is a nice-to-have, never fail resolution over it
        return None


def resolve_compound(raw: str) -> ResolveSuccess | ResolveAmbiguous | ResolveFailure:
    text = raw.strip()
    if not text:
        return {"ok": False, "input": raw, "error": "Empty compound input."}
    if len(text) > MAX_INPUT_LENGTH:
        return {"ok": False, "input": raw, "error": f"Input too long ({len(text)} chars, max {MAX_INPUT_LENGTH})."}

    # --- InChI= prefix -------------------------------------------------
    if text.startswith("InChI="):
        mol = Chem.MolFromInchi(text)
        if mol is None:
            return {"ok": False, "input": raw, "error": "Could not parse as InChI."}
        result = _to_result(Chem.MolToSmiles(mol), "inchi", raw)
        return result or {"ok": False, "input": raw, "error": "Parsed as InChI but failed standardization."}

    # --- CXSMILES: reject, not a single compound ------------------------
    if "|" in text:
        return {
            "ok": False,
            "input": raw,
            "error": (
                "Looks like CXSMILES (contains '|...|'). Genus-subsumption input "
                "is a different question and out of scope here — provide a single "
                "fully-specified compound."
            ),
        }

    # --- InChIKey --------------------------------------------------------
    if _INCHIKEY_RE.match(text):
        smiles = pubchem_client.resolve_by_inchikey(text)
        if smiles is None:
            return {"ok": False, "input": raw, "error": f"InChIKey '{text}' not found in PubChem."}
        result = _to_result(smiles, "inchikey_pubchem", raw)
        return result or {"ok": False, "input": raw, "error": "PubChem returned an unparseable structure."}

    # --- CAS Registry Number: reject, no free resolver -------------------
    if _CAS_RN_RE.match(text):
        return {
            "ok": False,
            "input": raw,
            "error": (
                f"'{text}' looks like a CAS Registry Number. No free/open CAS resolver exists — "
                "provide a name, SMILES, or InChI instead."
            ),
        }

    # --- SMILES (only when it looks SMILES-ish) / name — see module
    # docstring for why both get tried when the string lacks strong
    # SMILES markers.
    strong_smiles = _looks_like_smiles(text)
    candidates: dict[str, ResolveSuccess] = {}  # keyed by inchikey, dedupes same-structure hits

    # A string with strong SMILES markers and a successful parse is
    # resolved immediately, no cross-check — those markers are essentially
    # never also a plausible name (see module docstring). Otherwise, the
    # SMILES attempt (if it parses at all) becomes just one candidate
    # among the name-resolution attempts below, so a coincidental parse
    # can be caught as ambiguous rather than trusted blindly.
    smiles_result = _to_result(text, "smiles", raw)
    if strong_smiles and smiles_result:
        return smiles_result
    if not strong_smiles and smiles_result:
        candidates[smiles_result["inchikey"]] = smiles_result

    opsin_smiles = opsin_resolver.resolve_name(text)
    if opsin_smiles:
        opsin_result = _to_result(opsin_smiles, "opsin_name", raw)
        if opsin_result:
            candidates[opsin_result["inchikey"]] = opsin_result

    # PubChem name lookup is skipped once OPSIN has already resolved it —
    # OPSIN is authoritative for names it accepts (deterministic, offline;
    # preferred over any API per the plan). Still tried when OPSIN found
    # nothing, as the fallback for trivial/brand names OPSIN can't parse.
    if not opsin_smiles:
        pubchem_smiles = pubchem_client.resolve_by_name(text)
        if pubchem_smiles:
            pubchem_result = _to_result(pubchem_smiles, "pubchem_name", raw)
            if pubchem_result:
                candidates[pubchem_result["inchikey"]] = pubchem_result

    if len(candidates) == 1:
        return next(iter(candidates.values()))

    if len(candidates) > 1:
        return {
            "ok": False,
            "input": raw,
            "status": "ambiguous",
            "candidates": [
                {"method": c["method"], "canonical_smiles": c["canonical_smiles"], "inchikey": c["inchikey"]}
                for c in candidates.values()
            ],
            "error": (
                f"'{text}' resolved to {len(candidates)} different structures depending on how it's "
                "interpreted — refusing to guess. See candidates."
            ),
        }

    return {
        "ok": False,
        "input": raw,
        "error": (
            f"Could not resolve '{text}' as SMILES, InChI, InChIKey, or a chemical name "
            "(tried OPSIN for systematic names, PubChem for trivial/brand names)."
        ),
    }
