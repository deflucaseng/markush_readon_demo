# Markush Assistant (stripped down from Mike.oss)

A narrow-scope fork of [Mike.oss](https://mikeoss.com), an open-source legal
AI platform. This fork does one thing: a chemical-specific IP attorney names
one or more patents and a specific compound, and the assistant determines —
via a real chemistry pipeline, not just an LLM guess — whether that compound
falls within the Markush genus claimed by those patents, citing its sources.

Everything else from the upstream project (projects, tabular review,
workflows, document editing/generation, file sharing, MCP connectors,
accounts/auth) has been removed. There is no database and no auth — it's a
single local user talking to a single backend endpoint.

## 🚩 Status: MVP checkpoint

This is real, end-to-end, not a demo of a stub. As of this checkpoint the
system can: take a patent number and a compound **name** (not just a SMILES
string) from chat, fetch the real patent from Google Patents, recognize its
Markush structures with a real vision-language model on local GPU, and run a
real deterministic chemistry pipeline — scaffold matching, R-group
decomposition, substituent-definition checking — to reach a genuine
`within` / `outside` / `indeterminate` verdict, cited back to claim text.

It's also intentionally not the full plan — stopped here as a deliberate
MVP boundary, not a natural end. See **`backend/todo.md`** for the complete
build log: what's real, what's verified against actual patents (with the
real bugs found and fixed along the way), what's explicitly deferred, and
the biggest open question about how well this generalizes beyond what's
been tested so far. That file is the authoritative status document — this
README is the front door, `todo.md` is the engineering record.

## Architecture

Four pieces, each independently runnable:

- **`frontend/`** — Next.js chat UI (kept from upstream Mike) — streaming
  events, citation pills/sources panel.
- **`backend/`** (Node/Express) — `POST /chat`, an SSE stream from Claude
  driving one tool, `check_compound_in_genus`. Owns the LangGraph agent
  loop and talks to the two Python services below over HTTP; holds no
  chemistry logic itself.
- **`backend/services/chem/`** (Python/FastAPI/RDKit) — the real chemistry:
  patent retrieval and claim parsing, compound-name resolution (OPSIN +
  PubChem), and the matching engine (scaffold gate → R-group decomposition
  → substituent-definition checking). See its own
  [README](backend/services/chem/README.md).
- **`backend/services/mg2/`** (Python/FastAPI, local GPU) — wraps a real
  [MarkushGrapher-2](https://github.com/DS4SD/MarkushGrapher) model that
  turns a Markush structure image into CXSMILES. Needs an NVIDIA GPU. See
  its own [README](backend/services/mg2/README.md).

There's no chat history, no persistence beyond the chemistry service's
patent cache — refreshing the page starts a new conversation.

## Running locally

### One-time setup

```bash
# Node backend
cd backend
cp .env.example .env   # set ANTHROPIC_API_KEY
npm install

# Frontend
cd frontend
cp .env.local.example .env.local
npm install

# Chem service (RDKit, retrieval, matching, name resolution)
cd backend/services/chem
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bash vendor/fetch_opsin.sh   # OPSIN CLI jar — needs Java, for name resolution

# MG2 (long: ~11GB model download, builds two Python venvs)
cd backend/services/mg2
bash setup.sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`CHEM_SERVICE_URL` / `MG2_SERVICE_URL` default to `localhost:8091` /
`localhost:8092` — no config needed unless you move them.

### Start everything

Start the two Python services first (order matters a little — `chem` calls
`mg2` during ingest, though it degrades gracefully if `mg2` isn't up yet),
then the Node backend, then the frontend.

```bash
# 1. MarkushGrapher-2 service — needs a local NVIDIA GPU
cd backend/services/mg2
.venv/bin/uvicorn main:app --port 8092

# 2. Chem service (new terminal)
cd backend/services/chem
.venv/bin/uvicorn main:app --port 8091

# 3. Node backend (new terminal) — http://localhost:3001
cd backend
npm run dev

# 4. Frontend (new terminal) — http://localhost:3000
cd frontend
npm run dev
```

Open `http://localhost:3000`.

## Try it

Ingesting a brand-new patent costs a real, ~3.5-minute GPU cold start on
MG2's first call (see `backend/services/mg2/README.md` for why) — worth
knowing before your first query looks like it's hung. A couple of prompts
that exercise the real pipeline:

> Does US11773079B2 claim 1 cover 4-(tert-butoxyamino)-6-(6-(trifluoromethyl)pyridin-2-yl)-N-(2-(trifluoromethyl)pyridin-4-yl)-1,3,5-triazin-2-amine?

(A compound *name*, not a SMILES string — exercises real name resolution.
This particular patent claims a specific crystalline form rather than a
true Markush genus, so expect `indeterminate` with a specific, honest
reason, not `within`.)

> Does US11773079B2 claim 1 cover ethanol?

A clean, deterministic `outside`.

## Where to look for more

- **`backend/todo.md`** — the real status document: phase-by-phase build
  log, what's verified against real patents vs. still assumed, known gaps,
  and the roadmap for what's left (provisos/interdependent variables, a
  neural cross-check for R-group decomposition, and more).
- **`backend/services/chem/README.md`** / **`backend/services/mg2/README.md`**
  — setup and endpoint details for each service.
- The SSE protocol between backend and frontend is intentionally small —
  see `backend/src/routes/chat.ts` and `frontend/src/app/lib/markushApi.ts`.
