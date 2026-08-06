# services/mg2

FastAPI wrapper around [DS4SD/MarkushGrapher](https://github.com/DS4SD/MarkushGrapher)
(MarkushGrapher-2) — real structure recognition, todo.md Phase 3. Called by
`services/chem` (`mg2_client.py`) during `POST /patents/{id}/ingest`, the
same way `services/chem` is called by Node — a plain HTTP service.

Runs on this machine's local NVIDIA GPU (decided 2026-08-06 — see todo.md's
Phase 3 section for why this superseded the original "remote GPU box"
plan and the `mlx-vlm` idea from the architecture-decisions table).

## What's real

Everything. `POST /recognize` runs the actual two-stage MG2 pipeline
(ChemicalOCR via vllm, then MarkushGrapher-2 via a custom transformers
fork) against real formula images and returns real CXSMILES. Verified
during this integration against a real patent (US11773079B2) — the
predicted structure matched the patent's own compound name, and a
sanity-render of the CXSMILES back to a PNG (`services/chem`'s
`GET /patents/{id}/formulas/{id}/render.png`) was visually identical to
the original patent image.

**Not captured: per-formula confidence.** `markushgrapher.eval`'s default
generation call doesn't request `output_scores`, and its output JSONL has
no score field. `confidence` is honestly `null` on every result, not a
fabricated number. Real support would mean patching
`markushgrapher/utils/ocsr/utils_evaluation.py` upstream-side — not done.

## Setup

```bash
bash setup.sh          # clones mg2-src, patches it, runs its CUDA setup
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`setup.sh` needs a local NVIDIA GPU (`nvidia-smi` working), `uv`, and
network access to GitHub + HuggingFace. It downloads ~11GB of model
weights and builds two Python 3.10 venvs inside `../mg2-src/`
(gitignored — see the root `.gitignore` comment for why).

### Why a patch file (`gpu_memory_utilization.patch`)?

Found running this for real on an RTX 4070 (12GB): vllm's default GPU
memory request (~92%) fails outright if anything else is already using
the GPU — on a WSL2 desktop machine, the Xwayland compositor alone holds
~1-2GB at idle, which was enough to push free memory just under what vllm
wanted. The patch caps it at 75% (override via `MG2_VLLM_GPU_MEM_UTIL`).
`setup.sh` applies it idempotently — safe to re-run.

### Also found for real: WSL2 needs an explicit pinned-memory opt-in

Without `VLLM_WSL2_ENABLE_PIN_MEMORY=1` set at runtime, vllm's V1 engine
fails with `RuntimeError: UVA is not available` on WSL2 — pinned memory
is supported on WSL2 kernels ≥ 4.19.121 but **disabled by default** even
then (see `vllm/platforms/cuda.py`'s `is_pin_memory_available()`).
`runner.py` sets this env var on every subprocess call — you don't need
to set it yourself, but if you see that error, that's why.

## Run

```bash
.venv/bin/uvicorn main:app --port 8092
```

Point `services/chem` at it via `MG2_SERVICE_URL` (defaults to
`http://localhost:8092`).

## Architecture: why this isn't a resident-model service (yet)

Unlike `services/chem`'s own "load once, stay resident" principle, this
service shells out to two subprocesses per `/recognize` call — see
`runner.py`'s module docstring for the full reasoning (short version: the
upstream repo needs two Python environments with incompatible dependency
ranges, which can't share a process). **Cold start is ~3.5 minutes per
call regardless of batch size**, measured for real on this machine.
Consequences, not hypothetical:

- Always batch a whole patent's formulas into one `/recognize` call.
  Never call this once per formula.
- This is fine to run synchronously inside a patent ingest (already
  documented everywhere in this app as "slow, once ever") but must never
  sit on a chat-turn-latency path.
- A genuine future improvement is two resident-model services (one per
  venv) instead of subprocesses — real work, not done here.

## Manual check

```bash
curl http://localhost:8092/health
# Real recognition (uses the two subprocess stages — expect minutes, not seconds):
curl -X POST http://localhost:8092/recognize -H 'content-type: application/json' -d '{
  "patent_id": "test",
  "formulas": [{"formula_id": "f1", "image_path": "/absolute/path/to/a/chemistry/image.png"}]
}'
```
