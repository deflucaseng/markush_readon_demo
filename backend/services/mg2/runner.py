"""Drives the real MarkushGrapher-2 two-stage pipeline as subprocesses.

Mirrors `mg2-src/scripts/inference/inference.sh` exactly (same two venvs,
same config templates) but as a Python function callable from FastAPI,
batched per request instead of per shell invocation.

Why subprocess, not an in-process resident model (unlike services/chem's
own "load once, stay resident" principle): the upstream repo requires TWO
incompatible Python environments — `chemicalocr-env` (vllm, needs
tokenizers>=0.19) and `markushgrapher-env` (custom transformers fork,
needs tokenizers<0.14). They cannot share a process. Making them into two
separate long-lived resident-model services is real future work (todo.md
notes it), not done here.

**This matters for how you call this service — read before wiring a
caller**: cold start alone (vllm engine init + both model loads) took
~3.5 minutes for a 2-image batch in real testing on this machine's RTX
4070, versus ~12 seconds of actual inference once warm. That cost is paid
on *every* call, not amortized within a process. Consequences:
  - Batch every formula from a patent into ONE call to recognize(). Never
    call this once per formula — todo.md's Phase 3 already flagged this,
    and now there are real numbers behind it.
  - This is fine to run synchronously inside `POST /patents/{id}/ingest`
    (todo.md always described ingest as "slow, once ever") but is NOT
    something to put on any request-latency-sensitive path. Nothing
    downstream should call this per chat turn.

Confidence scores: NOT captured. `markushgrapher.eval`'s default
`model.generate()` call doesn't request `output_scores`/
`return_dict_in_generate`, and the JSONL it writes has no per-sample score
field — only `cxsmiles`/`cxsmiles_opt` (see the predictions file this
module parses). Real per-formula confidence would mean patching
`markushgrapher/utils/ocsr/utils_evaluation.py`'s generate() call
upstream-side. Not done — every result below reports `confidence: None`
rather than a fabricated number.

`cxsmiles` vs `cxsmiles_opt` — **found running this for real on a genus
formula with actual R-groups** (not just fully-specified example
compounds, which is all the earlier single-molecule testing covered):
`cxsmiles` is standard, RDKit-parseable CXSMILES — R-group attachment
points as numbered dummy atoms (`[1*]`, `[2*]`, ...) with real names in
the `|$...$|` atom-label block. `cxsmiles_opt` is NOT standard CXSMILES —
it embeds R-group names as literal `<r>NAME</r>` pseudo-XML spliced into
the SMILES character stream, which RDKit cannot parse. This module returns
*both* fields as-is and leaves the choice to the caller (services/chem,
which owns RDKit-aware validation) rather than guessing here — don't
special-case a "preferred" field in this module again without re-checking
against a real R-group-bearing formula, not just a simple compound.
rather than a fabricated number.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

MG2_SRC_DIR = Path(os.environ.get("MG2_SRC_DIR", Path(__file__).parent.parent / "mg2-src")).resolve()
CHEMICALOCR_PYTHON = MG2_SRC_DIR / "chemicalocr-env" / "bin" / "python"
MARKUSHGRAPHER_PYTHON = MG2_SRC_DIR / "markushgrapher-env" / "bin" / "python"
CHEMICALOCR_MODEL_PATH = MG2_SRC_DIR / "models" / "chemicalocr"
MARKUSHGRAPHER_MODEL_PATH = MG2_SRC_DIR / "models" / "markushgrapher-2"
RUNS_DIR = Path(__file__).parent / "data" / "runs"

# Per-call subprocess timeouts. Generous — cold start is genuinely minutes,
# not a bug to be tuned away here (see module docstring).
OCR_TIMEOUT_S = 900
EVAL_TIMEOUT_S = 900

# Enables pinned memory on WSL2 for vllm — off by default there even on
# compatible kernels, and without it vllm's V1 engine fails outright with
# "UVA is not available". Found running this for real on this machine
# (kernel 5.15.167.4-microsoft-standard-WSL2, which is >= the 4.19.121
# floor vllm checks for). See mg2-src's
# chemical_ocr.py comment (patched in this integration) and
# vllm/platforms/cuda.py's is_pin_memory_available() for the upstream
# reasoning.
_SUBPROCESS_ENV_EXTRA = {
    "VLLM_WSL2_ENABLE_PIN_MEMORY": "1",
    "PYTHONPATH": str(MG2_SRC_DIR),
}


class RecognizedFormula(TypedDict):
    formula_id: str
    ok: bool
    cxsmiles: str | None
    cxsmiles_opt: str | None
    confidence: None  # always None — see module docstring
    error: str | None


@dataclass
class RecognizeInput:
    formula_id: str
    image_path: str


def check_installed() -> tuple[bool, str | None]:
    """Cheap static check for /health — does NOT load any model."""
    missing = [
        p
        for p in (CHEMICALOCR_PYTHON, MARKUSHGRAPHER_PYTHON, CHEMICALOCR_MODEL_PATH, MARKUSHGRAPHER_MODEL_PATH)
        if not p.exists()
    ]
    if missing:
        return False, f"Missing: {', '.join(str(m) for m in missing)}. Run mg2-src/setup-cuda.sh first."
    return True, None


def _run(cmd: list[str], *, timeout: int, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, **_SUBPROCESS_ENV_EXTRA}
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def recognize(patent_id: str, formulas: list[RecognizeInput]) -> list[RecognizedFormula]:
    if not formulas:
        return []

    installed_ok, install_error = check_installed()
    if not installed_ok:
        return [
            {"formula_id": f.formula_id, "ok": False, "cxsmiles": None, "cxsmiles_opt": None, "confidence": None, "error": install_error}
            for f in formulas
        ]

    run_id = f"{patent_id}-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    run_dir = RUNS_DIR / run_id
    staging_dir = run_dir / "images"
    ocr_dir = run_dir / "ocr"
    staging_dir.mkdir(parents=True, exist_ok=True)

    # Copy (not symlink — the OCR stage subprocess runs under a different
    # venv/user context in general deployments) each image under a
    # filename keyed by formula_id, since the pipeline's own "id" field is
    # derived from filename stem — this is how results get mapped back
    # reliably regardless of the original patent image filename.
    id_by_stem: dict[str, str] = {}
    for f in formulas:
        src = Path(f.image_path)
        stem = f.formula_id
        dest = staging_dir / f"{stem}{src.suffix or '.png'}"
        try:
            shutil.copyfile(src, dest)
            id_by_stem[stem] = f.formula_id
        except OSError as exc:
            id_by_stem[stem] = f.formula_id  # still map it, so the error surfaces per-formula below
            (run_dir / f"{stem}.copyerror").write_text(str(exc))

    results: dict[str, RecognizedFormula] = {
        f.formula_id: {"formula_id": f.formula_id, "ok": False, "cxsmiles": None, "cxsmiles_opt": None, "confidence": None, "error": None}
        for f in formulas
    }

    # ---- Stage 1: ChemicalOCR (vllm, chemicalocr-env) ----------------------
    ocr_cmd = [
        str(CHEMICALOCR_PYTHON),
        str(MG2_SRC_DIR / "scripts" / "dataset" / "image_dir_to_hf_dataset.py"),
        "--image_dir", str(staging_dir),
        "--output_dir", str(ocr_dir),
        "--apply_ocr",
        "--ocr_model_path", str(CHEMICALOCR_MODEL_PATH),
    ]
    try:
        ocr_proc = _run(ocr_cmd, timeout=OCR_TIMEOUT_S, cwd=MG2_SRC_DIR)
    except subprocess.TimeoutExpired:
        error = f"ChemicalOCR stage timed out after {OCR_TIMEOUT_S}s"
        for r in results.values():
            r["error"] = error
        return list(results.values())

    if ocr_proc.returncode != 0:
        error = f"ChemicalOCR stage failed (exit {ocr_proc.returncode}): {_tail(ocr_proc.stderr)}"
        for r in results.values():
            r["error"] = error
        return list(results.values())

    # ---- Stage 2: MarkushGrapher-2 (custom transformers, markushgrapher-env) ----
    datasets_cfg_path = run_dir / "datasets_predict.yaml"
    predict_cfg_path = run_dir / "predict.yaml"
    eval_out_dir = run_dir / "evaluation"

    datasets_cfg_path.write_text(
        f"""mdu_dataset:
  apply_ocr: false
  augment_test: false
  class_name: MDU_Dataset
  condense_labels: true
  dataset_path: {ocr_dir}
  encode_definition_group: false
  encode_index: true
  encode_position: false
  grounded_smiles: false
  load_from_cache: false
  mask_ratio: 1
  module_name: mdu_dataset
  name: mdu
  normalize_bbox: true
  splits:
  - test
  stream: false
  task: Question Answering
  training_dataset_name: mdu_3008_aug
  type: supervised
  udop_tokenizer_only: false
"""
    )
    predict_cfg_path.write_text(
        f"""{{
    model_name_or_path: {MARKUSHGRAPHER_MODEL_PATH},
    tokenizer_path: auto,
    output_dir: {eval_out_dir},
    datasets_config: {datasets_cfg_path},
    max_seq_length: 512,
    image_size: 512,
    max_seq_length_decoder: 512,
    model_type: UdopUnimodel,
    architecture_variant: me-lf-stack-1,
    beam_search: True,
    normalize_bbox: True,
    use_pretrained_molscribe: True,
    freeze_ocsr_encoder: True,
    freeze_vtl_decoder: False,
    freeze_mlp_projector: False,
    do_train: False,
    do_eval: False,
    do_predict: True,
    dataloader_num_workers: 1,
    log_level: "DEBUG",
    viz_out_dir: {run_dir / "visualization"},
    prediction_loss_only: True,
    label_names: ["labels"],
    unit: word,
    apply_ocr: False,
    max_eval_samples: {len(formulas)},
}}
"""
    )

    eval_cmd = [str(MARKUSHGRAPHER_PYTHON), "-m", "markushgrapher.eval", str(predict_cfg_path)]
    try:
        eval_proc = _run(eval_cmd, timeout=EVAL_TIMEOUT_S, cwd=MG2_SRC_DIR)
    except subprocess.TimeoutExpired:
        error = f"MarkushGrapher-2 stage timed out after {EVAL_TIMEOUT_S}s"
        for r in results.values():
            r["error"] = error
        return list(results.values())

    if eval_proc.returncode != 0:
        error = f"MarkushGrapher-2 stage failed (exit {eval_proc.returncode}): {_tail(eval_proc.stderr)}"
        for r in results.values():
            r["error"] = error
        return list(results.values())

    # ---- Parse predictions ----------------------------------------------
    pred_files = sorted(eval_out_dir.glob("predictions_*.jsonl"))
    if not pred_files:
        error = "MarkushGrapher-2 stage produced no predictions file."
        for r in results.values():
            r["error"] = error
        return list(results.values())

    seen_ids: set[str] = set()
    for line in pred_files[-1].read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        stem = row.get("id")
        formula_id = id_by_stem.get(stem)
        if formula_id is None or formula_id not in results:
            continue
        seen_ids.add(formula_id)
        cxsmiles = row.get("cxsmiles")
        cxsmiles_opt = row.get("cxsmiles_opt")
        results[formula_id] = {
            "formula_id": formula_id,
            "ok": cxsmiles is not None or cxsmiles_opt is not None,
            "cxsmiles": cxsmiles,
            "cxsmiles_opt": cxsmiles_opt,
            "confidence": None,
            "error": None if (cxsmiles or cxsmiles_opt) else "Model produced no CXSMILES for this image.",
        }

    for f in formulas:
        if f.formula_id not in seen_ids:
            results[f.formula_id]["error"] = "No prediction row found for this formula (dropped upstream?)."

    return list(results.values())


def _tail(text: str, n: int = 2000) -> str:
    return text[-n:] if text else "(no stderr captured)"
