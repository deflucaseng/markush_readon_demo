"""HTTP client for services/mg2 (todo.md Phase 3) — the real MarkushGrapher-2
structure recognition service.

Same fail-closed shape as everything else calling out to a sibling
service in this app (see src/lib/chemClient.ts on the Node side for the
same pattern): a down or erroring mg2 service degrades ingest to "formulas
have image locations but no CXSMILES yet", never a hard failure of the
whole ingest. Ingest is useful on its own — claims + formula locations —
even if recognition doesn't happen this time.

**Cold start is genuinely ~3.5+ minutes per call** (see services/mg2's
runner.py docstring) — the timeout here is generous on purpose, not a bug.
Always call this once per patent with every formula batched in, never
once per formula.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

import requests

DEFAULT_BASE_URL = "http://localhost:8092"
REQUEST_TIMEOUT_S = 900  # cold start alone is minutes; see module docstring


def _base_url() -> str:
    return os.environ.get("MG2_SERVICE_URL", "").strip() or DEFAULT_BASE_URL


class RecognizedFormula(TypedDict):
    formula_id: str
    ok: bool
    cxsmiles: str | None  # raw field — standard CXSMILES, prefer this (see markush.py)
    cxsmiles_opt: str | None  # NOT standard CXSMILES for R-group formulas — see markush.py
    confidence: float | None
    error: str | None


def recognize(patent_id: str, formulas: list[dict[str, Any]]) -> tuple[bool, list[RecognizedFormula], str | None]:
    """formulas: list of {"formula_id": str, "local_path": str}. Returns
    (ok, results, error). ok=False means the *call itself* failed (service
    down, timeout, bad response) — callers should treat every formula as
    unrecognized-for-now, not retry per-formula."""
    if not formulas:
        return True, [], None

    payload = {
        "patent_id": patent_id,
        "formulas": [{"formula_id": f["formula_id"], "image_path": f["local_path"]} for f in formulas],
    }
    try:
        resp = requests.post(f"{_base_url()}/recognize", json=payload, timeout=REQUEST_TIMEOUT_S)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        return False, [], f"services/mg2 request failed: {exc}"
    except ValueError as exc:
        return False, [], f"services/mg2 returned non-JSON: {exc}"

    if not data.get("ok"):
        return False, [], data.get("error") or "services/mg2 returned ok:false"

    return True, data.get("results", []), None
