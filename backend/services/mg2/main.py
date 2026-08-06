"""services/mg2 — FastAPI wrapper around the real MarkushGrapher-2 pipeline
(todo.md Phase 3). Called by services/chem, the same way services/chem is
called by Node — a plain HTTP service, not shared Python state.

Real, not a stub: `/recognize` runs the actual two-stage MG2 pipeline
(ChemicalOCR via vllm, then MarkushGrapher-2 via a custom transformers
fork) against real formula images and returns real CXSMILES. Verified
during this integration against a real patent's chemistry images
(US11773079B2) — predicted structure matched the patent's own compound
name.

**Read runner.py's module docstring before calling this from anywhere new**
— cold start is ~3.5 minutes per call regardless of batch size (two
incompatible Python environments, no resident model between calls yet).
Always batch a whole patent's formulas into one call; never call once per
formula; never put this on a request-latency-sensitive path.

Run: uvicorn main:app --port 8092  (needs only fastapi/uvicorn/pydantic —
the actual ML deps live in mg2-src's own two venvs, invoked as
subprocesses by runner.py)
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

import runner

app = FastAPI(title="markush-mg2", version="0.1.0")


@app.get("/health")
def health() -> dict[str, Any]:
    ok, error = runner.check_installed()
    return {"ok": ok, "error": error}


class FormulaInput(BaseModel):
    formula_id: str = Field(..., min_length=1)
    image_path: str = Field(..., min_length=1)


class RecognizeRequest(BaseModel):
    patent_id: str = Field(..., min_length=1)
    formulas: list[FormulaInput] = Field(..., min_length=1)


@app.post("/recognize")
def recognize(req: RecognizeRequest) -> dict[str, Any]:
    inputs = [runner.RecognizeInput(formula_id=f.formula_id, image_path=f.image_path) for f in req.formulas]
    results = runner.recognize(req.patent_id, inputs)
    return {"ok": True, "patent_id": req.patent_id, "results": results}
