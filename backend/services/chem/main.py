"""FastAPI chem service — todo.md Phase 1.

Replaces the old subprocess-per-tool-call model (backend/scripts/
patent_lookup.py, shelled out to via execFile). Models/DB connections here
are meant to be loaded once at process startup and stay resident — the
whole point of this service existing is that MarkushGrapher-2 (Phase 3)
can't be reloaded on every call the way a subprocess implicitly would.

What's real in this file: /health, /resolve (RDKit SMILES/InChI
canonicalization), /patents/{id}/ingest (Phase 2 — real Google Patents
fetch + claim/formula parsing; Phase 3 — real structure recognition via
services/mg2, running on this machine's local GPU), GET /patents/{id},
and POST /match — Phase 5a (scaffold gate), 5b (R-group decomposition),
and 5c (substituent-definition membership, via claimtext.py +
substituent.py) are all real, deterministic RDKit/regex logic; `within`
and a definitively-ruled-out `outside` are both genuinely reachable now,
not just the scaffold-level `outside` 5a alone could produce. Still
incomplete, honestly: Phase 5d (provisos, interdependent variables,
salt/stereoisomer clauses) doesn't exist, so anything that needs those
still bottoms out at `indeterminate` — see todo.md Phase 5's rule:
failure mode is indeterminate, never a wrong confident answer.

Run: uvicorn main:app --reload --port 8091  (from backend/services/chem/,
with services/chem/.venv activated — see README.md)
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

import claimtext
import markush
import mg2_client
import patents
import render
import rgroup
import store
import substituent
from patents import FORMULA_LABEL_RE
from patent_number import is_valid_patent_number_shape, normalize_patent_number
from resolve import resolve_compound

app = FastAPI(title="markush-chem", version="0.1.0")


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


# ---------------------------------------------------------------------------
# POST /resolve — compound string -> canonical SMILES (real, RDKit-backed)
# ---------------------------------------------------------------------------


class ResolveRequest(BaseModel):
    input: str = Field(..., min_length=1)


@app.post("/resolve")
def resolve(req: ResolveRequest) -> dict[str, Any]:
    return resolve_compound(req.input)


# ---------------------------------------------------------------------------
# Patent ingest / retrieval — contract is real, chemistry behind it is not
# ---------------------------------------------------------------------------


def _validate_patent_id(raw: str) -> tuple[str, None] | tuple[None, dict[str, Any]]:
    normalized = normalize_patent_number(raw)
    if not is_valid_patent_number_shape(normalized):
        return None, {
            "ok": False,
            "patent_id": raw,
            "error": (
                f"'{raw}' doesn't look like a patent number (expected an office "
                "code plus digits, e.g. 'US10123456B2')."
            ),
        }
    return normalized, None


@app.post("/patents/{patent_id}/ingest")
def ingest_patent(patent_id: str, skip_recognition: bool = False) -> dict[str, Any]:
    normalized, err = _validate_patent_id(patent_id)
    if err:
        return err

    fetch_result = patents.fetch_patent_html(normalized)
    if not fetch_result.get("ok"):
        return {"ok": False, "patent_id": normalized, "error": fetch_result.get("error", "Fetch failed.")}

    parsed = patents.parse_patent(fetch_result["html"], normalized)
    if not parsed.claims:
        return {
            "ok": False,
            "patent_id": normalized,
            "error": (
                "No machine-readable claims found — likely a pre-2001 US filing "
                "(no HTML claim text on Google Patents), a non-English filing without "
                "a machine translation, or an unsupported format. "
                + " ".join(parsed.warnings)
            ).strip(),
        }

    # Formula images are downloaded to the permanent blob cache now — MG2
    # (Phase 3) reads them from disk below, no separate fetch needed there.
    patents.download_formula_images(normalized, parsed.formulas)

    # Real structure recognition (Phase 3, settled 2026-08-06: local GPU,
    # services/mg2). Failure here degrades gracefully, same as every other
    # honest-failure path in this app — an ingest with claims + formula
    # *locations* but no CXSMILES is still real, useful progress, not a
    # reason to fail the whole request. `skip_recognition=true` exists for
    # fast dev iteration on the retrieval/parsing path alone — recognition
    # costs ~3.5+ minutes per ingest (cold start dominates; see
    # services/mg2/runner.py) and there's no reason to pay that repeatedly
    # while testing something upstream of it.
    mg2_note: str | None = None
    downloaded = [f for f in parsed.formulas if f.get("local_path")]
    if skip_recognition:
        mg2_note = "Structure recognition skipped (skip_recognition=true)."
    elif downloaded:
        mg2_ok, mg2_results, mg2_error = mg2_client.recognize(normalized, downloaded)
        if not mg2_ok:
            mg2_note = f"Structure recognition unavailable: {mg2_error}"
        else:
            by_id = {r["formula_id"]: r for r in mg2_results}
            recognized_count = 0
            for formula in parsed.formulas:
                result = by_id.get(formula["formula_id"])
                if not result:
                    continue
                # Store whichever field actually parses as CXSMILES — prefer
                # the raw `cxsmiles` field, NOT `cxsmiles_opt` (see
                # markush.py's module docstring: `cxsmiles_opt` is not
                # standard CXSMILES for R-group formulas and RDKit can't
                # parse it; this was checked against a real Markush formula,
                # not assumed from the field names). Check each field
                # individually rather than trusting truthiness — a
                # non-empty string that fails to parse is not "recognized".
                for candidate in (result.get("cxsmiles"), result.get("cxsmiles_opt")):
                    if candidate and markush.parse_genus_mol(candidate, None)[0] is not None:
                        formula["cxsmiles"] = candidate
                        formula["confidence"] = result.get("confidence")  # currently always None — see runner.py
                        recognized_count += 1
                        break
            mg2_note = f"Structure recognition: {recognized_count}/{len(downloaded)} formula(s) recognized."

    store.put(
        normalized,
        title=parsed.title,
        claims=parsed.claims,
        formulas=parsed.formulas,
        confidence=None,  # per-patent aggregate confidence isn't computed (per-formula confidence isn't captured yet either — see mg2_note / runner.py)
    )

    return {
        "ok": True,
        "patent_id": normalized,
        "title": parsed.title,
        "claim_count": len(parsed.claims),
        "formula_count": len(parsed.formulas),
        "recognition": mg2_note,
        "from_cache": fetch_result.get("from_cache", False),
        "warnings": parsed.warnings,
    }


@app.get("/patents/{patent_id}")
def get_patent(patent_id: str) -> dict[str, Any]:
    normalized, err = _validate_patent_id(patent_id)
    if err:
        return err
    record = store.get(normalized)
    if record is None:
        return {
            "ok": False,
            "patent_id": normalized,
            "error": (
                f"Patent {normalized} has not been ingested. POST "
                f"/patents/{normalized}/ingest first."
            ),
        }
    return {"ok": True, **record}


@app.get("/patents/{patent_id}/formulas/{formula_id}/render.png")
def render_formula(patent_id: str, formula_id: str) -> Response:
    """Sanity render (todo.md Phase 3) — the recognized CXSMILES drawn back
    out as a PNG, for side-by-side comparison against the original patent
    image. 404s (as a JSON body, not an empty image) when there's nothing
    to render yet — not-ingested, unknown formula_id, or not recognized."""
    normalized, err = _validate_patent_id(patent_id)
    if err:
        return JSONResponse(status_code=404, content=err)

    record = store.get(normalized)
    if record is None:
        return JSONResponse(
            status_code=404,
            content={"ok": False, "patent_id": normalized, "error": f"Patent {normalized} has not been ingested."},
        )

    formula = next((f for f in (record.get("formulas") or []) if f.get("formula_id") == formula_id), None)
    if formula is None:
        return JSONResponse(
            status_code=404,
            content={"ok": False, "patent_id": normalized, "error": f"No formula '{formula_id}' on this patent."},
        )

    cxsmiles = formula.get("cxsmiles")
    if not cxsmiles:
        return JSONResponse(
            status_code=404,
            content={
                "ok": False,
                "patent_id": normalized,
                "error": f"Formula '{formula_id}' has not been recognized yet (no CXSMILES).",
            },
        )

    png = render.render_cxsmiles_png(cxsmiles)
    if png is None:
        return JSONResponse(
            status_code=404,
            content={
                "ok": False,
                "patent_id": normalized,
                "error": f"CXSMILES for '{formula_id}' didn't render (RDKit rejected it): {cxsmiles!r}",
            },
        )
    return Response(content=png, media_type="image/png")


# ---------------------------------------------------------------------------
# POST /match — verdict endpoint. Phase 5a (scaffold) + 5b (decomposition)
# + 5c (substituent-definition membership) all real now; 5d (provisos,
# interdependent variables) is not, so this still can't handle everything.
# ---------------------------------------------------------------------------


class MatchRequest(BaseModel):
    patent_id: str
    claim_number: int | None = None
    smiles: str = Field(..., min_length=1)


def _evaluate_rgroup_definitions(
    claims: list[dict[str, Any]], claim_number: int, decomposition: dict[str, Any]
) -> list[dict[str, Any]] | None:
    """Phase 5c: for each decomposed R-group value, look up the claim's
    stated definition and test membership. Returns None if there's
    nothing to evaluate (decomposition didn't succeed) — distinct from an
    empty list, which would mean "evaluated, zero R-groups"."""
    if decomposition.get("status") != "decomposed":
        return None

    evaluations = []
    for rg in decomposition.get("rgroups", []):
        label = rg["label"]
        if not rg.get("resolvable"):
            evaluations.append(
                {
                    "label": label,
                    "status": "unresolvable",
                    "reasoning": "R-group value itself could not be decomposed (todo.md Phase 5b limitation — see rgroup.py).",
                }
            )
            continue
        lookup = claimtext.find_definition(claims, claim_number, label)
        if lookup["definition"] is None:
            evaluations.append(
                {
                    "label": label,
                    "status": "unresolvable",
                    "reasoning": f"No textual definition found for {label} in claim {claim_number} or its ancestor claims.",
                }
            )
            continue
        membership = substituent.check_membership(rg["smiles"], lookup["definition"])
        evaluations.append(
            {
                "label": label,
                "status": membership["status"],
                "reasoning": membership["reasoning"],
                "definition": lookup["definition"],
                "defined_in_claim": lookup["found_in_claim"],
            }
        )
    return evaluations


def _aggregate_membership(evaluations: list[dict[str, Any]]) -> Literal["within", "outside", "indeterminate"]:
    statuses = [e["status"] for e in evaluations]
    if "violated" in statuses:
        return "outside"  # one definitively-failed position rules the whole compound out, regardless of the rest
    if all(s == "satisfied" for s in statuses):
        return "within"
    return "indeterminate"


@app.post("/match")
def match(req: MatchRequest) -> dict[str, Any]:
    normalized, err = _validate_patent_id(req.patent_id)
    if err:
        return {**err, "verdict": "indeterminate"}

    record = store.get(normalized)
    if record is None:
        return {
            "ok": True,
            "verdict": "indeterminate",
            "patent_id": normalized,
            "claim_number": req.claim_number,
            "reasoning": (
                f"Patent {normalized} has not been ingested yet — POST "
                f"/patents/{normalized}/ingest first."
            ),
        }

    claims = record.get("claims") or []
    claim_count = len(claims)
    formulas = record.get("formulas") or []
    recognized = [f for f in formulas if f.get("cxsmiles")]

    if not recognized:
        return {
            "ok": True,
            "verdict": "indeterminate",
            "patent_id": normalized,
            "claim_number": req.claim_number,
            "reasoning": (
                f"Patent is ingested ({claim_count} claims, {len(formulas)} chemistry "
                "formula images found), but none currently have a recognized structure "
                "(structure recognition — todo.md Phase 3 / MarkushGrapher-2 — may not "
                "have been run for this ingest, e.g. skip_recognition=true, or it may "
                "have failed; re-ingest to retry). No genus structure to match against."
            ),
        }

    # --- Scaffold gate (Phase 5a) — real, deterministic, un-overridable ---
    #
    # We don't yet track which formula_id belongs to which claim (the
    # claims parser extracts text only — see patents.py's _parse_claims —
    # and drops any <chemistry> images embedded inline in claim text,
    # which real Markush claim 1's often have). As a stand-in: look for a
    # "Formula <label>" mention in the claim's own text and match it
    # against a formula carrying that same resolved label
    # (patents.py's best-effort _resolve_formula_label). If that fails,
    # fall back to checking against every recognized formula on the
    # patent — coarser, but still a real, honest signal (see below).
    target_label = None
    if req.claim_number is not None:
        claim = next((c for c in claims if c.get("number") == req.claim_number), None)
        if claim:
            label_match = FORMULA_LABEL_RE.search(claim.get("text", ""))
            if label_match:
                target_label = f"Formula {label_match.group(1)}"

    candidates = [f for f in recognized if f.get("label") == target_label] if target_label else []
    linkage_caveat = ""
    if not candidates:
        candidates = recognized
        linkage_caveat = (
            " (No specific formula could be linked to this claim number — checked against "
            "every recognized formula on this patent instead, which is coarser than "
            "checking the one this claim actually references.)"
        )

    gate_results = [(f, markush.scaffold_gate(req.smiles, f.get("cxsmiles"), None)) for f in candidates]
    matched = [(f, r) for f, r in gate_results if r["verdict"] != "outside"]

    if not matched:
        checked_ids = ", ".join(f["formula_id"] for f, _ in gate_results)
        return {
            "ok": True,
            "verdict": "outside",
            "patent_id": normalized,
            "claim_number": req.claim_number,
            "reasoning": (
                f"Scaffold gate (todo.md Phase 5a): query compound's scaffold does not match "
                f"any recognized genus formula checked ({checked_ids})." + linkage_caveat
            ),
        }

    # --- R-group decomposition (Phase 5b, RDKit half) ---
    #
    # Scaffold match alone can't resolve a verdict — this extracts *what's
    # actually at each R-group position*, real, useful information on its
    # own, and the direct input to Phase 5c below.
    decompositions = [
        {"formula_id": f["formula_id"], **rgroup.decompose(req.smiles, f.get("cxsmiles"), None)}
        for f, _ in matched
    ]
    matched_ids = ", ".join(f["formula_id"] for f, _ in matched)

    # --- Substituent-definition membership (Phase 5c) ---
    #
    # Only attempted when the (claim, formula) link is UNAMBIGUOUS — a
    # specific claim number *and* exactly one formula confidently linked
    # to it (the target_label path, not the coarse "checked every
    # recognized formula" fallback). Applying claim-specific R-group
    # definitions to a formula we're not sure the claim actually
    # references would be exactly the kind of overclaiming this whole
    # project's "never a wrong confident answer" rule exists to prevent —
    # so the coarse-fallback path stays capped at `indeterminate`
    # regardless of how clean the decomposition looks.
    if req.claim_number is not None and not linkage_caveat and len(matched) == 1:
        (formula, _gate_result) = matched[0]
        decomposition = decompositions[0]
        evaluations = _evaluate_rgroup_definitions(claims, req.claim_number, decomposition)
        if evaluations is not None:
            verdict = _aggregate_membership(evaluations)
            per_rgroup_summary = "; ".join(f"{e['label']}={e['status']}" for e in evaluations)
            return {
                "ok": True,
                "verdict": verdict,
                "patent_id": normalized,
                "claim_number": req.claim_number,
                "reasoning": (
                    f"Scaffold gate + R-group decomposition + substituent-definition check "
                    f"(todo.md Phase 5a/5b/5c) against {formula['formula_id']}, claim "
                    f"{req.claim_number}: {per_rgroup_summary}."
                    + (
                        " All checked positions satisfied their claim definition."
                        if verdict == "within"
                        else " At least one position definitively violated its claim definition."
                        if verdict == "outside"
                        else " Not every position could be checked — see rgroups/evaluations for which and why."
                    )
                ),
                "rgroups": decompositions,
                "rgroup_evaluations": evaluations,
            }

    return {
        "ok": True,
        "verdict": "indeterminate",
        "patent_id": normalized,
        "claim_number": req.claim_number,
        "reasoning": (
            f"Scaffold gate (todo.md Phase 5a): query compound's scaffold matches "
            f"{len(matched)} recognized formula(s) ({matched_ids}). Scaffold match alone "
            "cannot confirm membership — substituent values were extracted where possible "
            "(see rgroups below). Substituent-definition checking (Phase 5c) was "
            + (
                "not attempted because the (claim, formula) link isn't unambiguous — see the "
                "coarse-check caveat below."
                if linkage_caveat or req.claim_number is None or len(matched) != 1
                else "attempted but nothing was resolvable."
            )
            + linkage_caveat
        ),
        "rgroups": decompositions,
    }
