# services/chem

Long-lived FastAPI service replacing `backend/scripts/patent_lookup.py`'s
subprocess-per-call model (todo.md Phase 1). Called by the Node backend via
`src/lib/chemClient.ts` — not meant to be hit directly by a frontend.

## What's real vs. stub right now

| Endpoint | Status |
|---|---|
| `GET /health` | Real |
| `POST /resolve` | Real, full Phase 4 detection order (`resolve.py`): explicit SMILES/InChI, InChIKey → PubChem, IUPAC name → OPSIN (`opsin_resolver.py`), trivial/brand name → PubChem (`pubchem_client.py`), CAS-RN/CXSMILES rejected explicitly. MolStandardize salt-stripping, InChIKey, and a rendered-PNG echo-back all included in the response. Returns `status: "ambiguous"` with every candidate rather than guessing when two resolvers disagree — verified against a real case, see `resolve.py`'s docstring. |
| `POST /patents/{id}/ingest` | Real — fetches Google Patents HTML, parses claims + identifies chemistry formula images (Phase 2, `patents.py`), downloads them, and runs them through `services/mg2` for real structure recognition (Phase 3), storing CXSMILES per formula. `?skip_recognition=true` skips the MG2 call (fast dev iteration on retrieval/parsing alone — recognition costs ~3.5+ min per ingest, see `services/mg2/README.md`). MG2 being unreachable degrades gracefully — you still get claims + formula image locations, just no CXSMILES. |
| `GET /patents/{id}` | Real read path against the SQLite store. |
| `GET /patents/{id}/formulas/{id}/render.png` | Real — RDKit re-render of a recognized formula's CXSMILES, for side-by-side comparison against the original patent image. 404 (JSON body) if not recognized yet. |
| `POST /match` | Real matching pipeline, not a stub: Phase 5a scaffold gate (`markush.py`, deterministic RDKit substructure match — `outside` is a genuine high-confidence finding), Phase 5b R-group decomposition (`rgroup.py`, terminal positions only — see its docstring for why non-terminal ones can't be), Phase 5c substituent-definition membership (`claimtext.py` + `substituent.py`, walks the claim's dependency chain and tests decomposed values against the claim's own stated definitions). `within` is genuinely reachable when every position is satisfied against an unambiguously-linked claim; one violated position is enough for a real `outside`; anything unresolved stays `indeterminate` — never a fabricated verdict. |

Patent data is cached in a SQLite file at `services/chem/data/patents.db`
(created on first write) — one row per patent, per todo.md's "cache unit is
the patent, not (patent, compound)" decision.

See `todo.md` (repo root's `backend/todo.md`) for the full build log — what
was verified against real patents, real bugs found and fixed along the way
(a charset mismatch that silently mangled claim text, an RDKit query-building
gotcha that silently swapped R-group values, PubChem synonym collisions),
and what's still explicitly out of scope (Phase 5d provisos/interdependent
variables, the MarkushMatcher cross-check).

## Setup

```bash
cd backend/services/chem
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bash vendor/fetch_opsin.sh   # OPSIN CLI jar for name resolution — needs Java
```

## Run

```bash
.venv/bin/uvicorn main:app --reload --port 8091
```

Point the Node backend at it via `CHEM_SERVICE_URL` (see `backend/.env.example`;
defaults to `http://localhost:8091` if unset).

This service in turn calls `services/mg2` for structure recognition —
point it there via `MG2_SERVICE_URL` (defaults to `http://localhost:8092`).
See `services/mg2/README.md` for that service's own setup (needs a local
NVIDIA GPU).

## Manual check

```bash
curl http://localhost:8091/health

# SMILES, InChI, InChIKey, or a name — all go through the same endpoint
curl -X POST http://localhost:8091/resolve -H 'content-type: application/json' \
  -d '{"input": "aspirin"}'
curl -X POST http://localhost:8091/resolve -H 'content-type: application/json' \
  -d '{"input": "2-fluoro-4-propylpyridine"}'   # IUPAC name via OPSIN

# Note: "CCO" (ethanol's SMILES) is a real documented ambiguity case, not a
# bug — PubChem also has "CCO" registered as a synonym for an unrelated
# compound. Expect status: "ambiguous", not a clean resolve. See resolve.py.
```
