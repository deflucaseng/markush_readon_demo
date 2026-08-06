#!/bin/bash
# Reproduces this machine's MarkushGrapher-2 setup from scratch (todo.md
# Phase 3). mg2-src/ itself is gitignored (vendored external repo, own git
# history, ~11GB weights, two custom-named venvs) — this script is what
# makes a fresh clone of *this* repo end up with a working services/mg2
# instead of silently missing a directory nobody committed.
#
# Requires: an NVIDIA GPU reachable from this shell (`nvidia-smi` works),
# `uv` (https://docs.astral.sh/uv/ — used to fetch Python 3.10 without
# needing system/apt access; that's how this was done originally, no sudo
# involved), and network access to GitHub + HuggingFace.
#
# Usage: bash services/mg2/setup.sh   (from backend/)

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICES_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
MG2_SRC_DIR="$SERVICES_DIR/mg2-src"

echo "=== services/mg2 setup ==="

if ! command -v nvidia-smi &>/dev/null; then
    echo "ERROR: nvidia-smi not found — this integration targets a local NVIDIA GPU." >&2
    echo "       (todo.md's Phase 3 decision: local GPU via WSL2/native passthrough." >&2
    echo "       No GPU here means this isn't the right setup path — see todo.md.)" >&2
    exit 1
fi

if [ ! -d "$MG2_SRC_DIR" ]; then
    echo "[1/3] Cloning DS4SD/MarkushGrapher..."
    git clone --depth 1 https://github.com/DS4SD/MarkushGrapher.git "$MG2_SRC_DIR"
else
    echo "[1/3] mg2-src already present, skipping clone."
fi

echo "[2/3] Applying gpu_memory_utilization patch (WSL2/shared-GPU fix — see"
echo "      gpu_memory_utilization.patch for why this exists)..."
if grep -q "MG2_VLLM_GPU_MEM_UTIL" "$MG2_SRC_DIR/markushgrapher/ocr/chemical_ocr.py" 2>/dev/null; then
    echo "      Already applied."
else
    git -C "$MG2_SRC_DIR" apply "$SCRIPT_DIR/gpu_memory_utilization.patch"
fi

echo "[3/3] Running upstream CUDA setup (this downloads ~11GB of model"
echo "      weights and builds two venvs — took several minutes on this"
echo "      machine's RTX 4070)..."
(cd "$MG2_SRC_DIR" && bash setup-cuda.sh)

echo ""
echo "=== Done. Start the wrapper service with: ==="
echo "  cd $SERVICES_DIR/mg2 && .venv/bin/uvicorn main:app --port 8092"
echo "(services/mg2 itself needs its own small venv too — see its README.md)"
