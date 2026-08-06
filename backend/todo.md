# TODO — Markush Genus Membership Checker

Goal: user submits patent number(s) + a compound; system reports, per claim, whether
the compound falls within the claimed genus, with citations back to claim text.

**Non-goal:** legal conclusions. Output is "does this read on claim N," not "does this infringe."

---

## 🚩 MVP checkpoint (2026-08-06)

Stopped here by explicit user choice after Phase 4, as a deliberate MVP
boundary — not a natural end of the plan, more phases remain (see below).
What that actually means, concretely:

- **Can genuinely do end-to-end**: attorney types a patent number + a
  compound **name** (not just SMILES) in chat → real Google Patents
  retrieval → real MG2 structure recognition on local GPU → real
  deterministic scaffold + R-group + substituent-definition matching →
  a real `within`/`outside`/`indeterminate` verdict, cited back to claim
  text. Every step in that chain is real, not stubbed, verified against
  actual patents and actual chat turns this session.
- **Biggest open question, not closed by anything in this session**: how
  often a real patent's PRIMARY claim looks like US11427552B2's actual
  Formula I (an abstract "Ring A/B/C" block diagram MG2 can't recognize
  at all) vs. like Formula XI (a drawn structure the pipeline handles
  fine). Every real `within`/`outside` demonstrated this session came
  from a secondary embodiment formula or a synthetic test case — never
  that patent's own actual claim 1. Try this on a handful of real patents
  before trusting it broadly.
- **Known, deliberately-scoped-out gaps**: Phase 5d (provisos,
  interdependent variables, salt/stereoisomer expansion clauses) and the
  MarkushMatcher cross-check (Phase 5b's ML accuracy safeguard) aren't
  built. Both degrade safely to `indeterminate`, never a wrong confident
  answer — but real claim language hits both often enough that
  `indeterminate` will be a common result on real patents, not a rare one.

---

## Current state

_Last updated 2026-08-06: fixed a build break, then did Phase 0, Phase 1,
most of Phase 2, most of Phase 3 (real MarkushGrapher-2 recognition,
running on this machine's local GPU), Phase 5a (real, deterministic
scaffold-gate matching), the RDKit half of Phase 5b (real R-group
decomposition), Phase 5c (real substituent-definition membership testing
— **`/match` can genuinely return `within`**), and Phase 4 (real compound
name resolution — OPSIN + PubChem — **an attorney can now type a compound
name in chat instead of needing a SMILES string already in hand**). This
was treated as an MVP-shaped stopping point by explicit user choice — see
checklists below for exactly what changed and what's still open in each.
The MarkushMatcher half of 5b and Phase 5d are still ahead whenever this
picks back up._

**Real and working**
- Express app: helmet, CORS, rate limit, `POST /chat` SSE endpoint
- SSE contract: `content_delta` / `tool_call_start` / `citations` / `done` / `error`
- Abort propagation from client disconnect down to `.streamEvents()`
- LangGraph ReAct agent over ChatAnthropic, one tool registered
- `content_and_artifact` split — citations ride the artifact channel, not the token budget
- Graceful degradation: lookup failure returns an honest string, doesn't throw
- Secret redaction in error paths (`safeError.ts`)
- `services/chem/` — long-lived FastAPI service (Phase 1). `/health`,
  `/resolve` (Phase 4 — full detection-order resolution: SMILES, InChI,
  InChIKey, IUPAC names via OPSIN, trivial/brand names via PubChem,
  MolStandardize salt-stripping, ambiguity detection between resolvers),
  `/patents/{id}/ingest` + `GET /patents/{id}` (Phase 2 — real Google
  Patents fetch, claim parsing, chemistry-image identification — **and now
  Phase 3 — real structure recognition via `services/mg2`**), and
  `GET /patents/{id}/formulas/{id}/render.png` (CXSMILES sanity-render)
  are real. `/match` now runs a real matching pipeline: Phase 5a
  (`markush.py`) scaffold-gates deterministically (`outside` is a genuine
  high-confidence finding); Phase 5b (`rgroup.py`) decomposes real
  substituent values per terminal R-group position; Phase 5c
  (`claimtext.py` + `substituent.py`) looks up each position's claim-text
  definition (walking the claim's dependency chain) and tests whether the
  decomposed value satisfies it. **`within` is genuinely reachable now**
  — verified end-to-end — when every position is satisfied and the
  (claim, formula) link is unambiguous; one violated position is enough
  for a real `outside`; anything unresolved (non-terminal R-group
  position, missing/unparseable definition, ambiguous claim-formula link)
  stays `indeterminate`, honestly. SQLite-backed patent store, one row
  per patent; formula images + recognized CXSMILES cached.
- `services/mg2/` — FastAPI wrapper around a real `DS4SD/MarkushGrapher`
  clone, running real inference on this machine's local NVIDIA GPU (RTX
  4070). Verified end-to-end on a real patent: correct CXSMILES,
  visually-confirmed via sanity-render. Not resident-model (subprocess per
  call, ~3.5 min cold start) — see Phase 3 checklist for why and what that
  means for how to call it.
- `src/lib/chemClient.ts` — Node's HTTP client for `services/chem`,
  replacing the old `execFile` subprocess call
- Patent-number shape validation (`src/lib/patentNumber.ts`, mirrored in
  `services/chem/patent_number.py`) — rejected before any network call
- Chemistry-image identification (`services/chem/patents.py`) — live-tested
  against 3 real patents; see Phase 2 checklist for the evidence

**Fake / broken / dead**
- Genus matching now covers scaffold (5a), decomposition (5b, RDKit half),
  and substituent-definition membership (5c) — `within` and a
  definition-violation `outside` are both genuinely reachable, not just
  the scaffold-level `outside` 5a alone produced. Still real gaps: no
  MarkushMatcher cross-check (5b's ML half), no provisos/interdependent-
  variable handling (5d — "when R1 is H, R2 is not halogen" style
  clauses), and the curated substituent table (5c) only knows what's
  showed up in one real patent so far. Claim-to-formula linkage still
  falls back to checking every recognized formula when it can't confidently
  link one to the requested claim number — and when it does, 5c's full
  membership evaluation is deliberately skipped even if decomposition
  looks clean, to avoid applying claim-specific definitions to a formula
  that claim might not even reference.
- A real charset bug (`patents.py` defaulting to ISO-8859-1 instead of
  UTF-8) was silently mangling claim text since Phase 2 — fixed, but any
  patent ingested before this fix has corrupted claim text in the store
  and needs re-ingesting.
- Symmetric Markush cores can silently mislabel which decomposed value
  belongs to which R-group (see `rgroup.py`'s docstring) — a real,
  unresolved correctness gap, not yet hit on real patent data but not
  proven absent either.
- Per-formula confidence and description-text context for MG2 recognition
  are both real gaps, not stubs pretending to be real — see Phase 3
  checklist for specifics on each.
- Formula images are located but not yet recognized — every `formulas[]`
  entry has `cxsmiles: null`. That's Phase 3's job (MG2, planned as a
  remote-GPU HTTP service — see Phase 3 below).
- Full description parsing (paragraph-by-paragraph, inline images kept in
  position) isn't built — only chemistry-image locations were extracted.
  Revisit if Phase 5d ever needs prose context beyond claim text.
- No zod runtime validation on tool input (deliberate; tsc hang workaround)

**Resolved this pass** (was listed above as broken; isn't anymore)
- ~~`src/lib/llm/` unreferenced by any route~~ — this was wrong: the
  directory was *missing entirely* (never committed), while
  `agent.ts`/`markushTool.ts`/`chat.ts` all still imported from it — the
  app didn't compile. Recreated the load-bearing pieces only
  (`types.ts`, `models.ts`); the old hand-rolled direct-Anthropic-SDK loop
  (`claude.ts`) that made the directory genuinely dead weight was already
  gone and was not reconstructed.
- ~~Subprocess-per-tool-call model~~ — replaced by `services/chem` + HTTP
  client (Phase 1).

---

## Architecture decisions (settled)

| Decision | Choice | Why |
|---|---|---|
| Patent source | Google Patents HTML | Claims + structure images inline at correct positions; no PDF segmentation, no region detector |
| Structure recognition | MarkushGrapher-2 (MIT, DS4SD) | Purpose-built for Markush. **Runs as a separate service on this dev machine's local GPU** (NVIDIA RTX 4070, 12GB VRAM, CUDA 13.1 driver, via WSL2 passthrough — confirmed working via `nvidia-smi`), called over HTTP — not `mlx-vlm` (Apple-Silicon-only) and not in-process with `services/chem`. Revised 2026-08-06: originally planned as a remote GPU box before this machine's own GPU was confirmed available; same separate-service shape either way, just `localhost` instead of a remote host. |
| Genus representation | CXSMILES | Native MG2 output; expresses R-groups and variability |
| Query compound representation | plain isomeric SMILES | Fully specified single molecule; no variability needed |
| Python integration | long-lived FastAPI service (`services/chem`) for RDKit/orchestration; MG2 itself is a **separate** local-GPU HTTP service (`services/mg2`), not loaded into `services/chem`'s process | Model load amortized; `services/chem` needs no GPU; keeping it a separate HTTP service (vs. in-process) means moving it to a remote/shared GPU box later is a config change, not a rewrite |
| Cache unit | the patent, not (patent, compound) | Matching is pure RDKit and near-instant once ingested |
| Verdict states | `within` / `outside` / `indeterminate` | Never a confident wrong answer |
| SMILES dialect | pick ONE and enforce it | CXSMILES (MG2) and E-SMILES (MolParser/MarkushParser) are different dialects — see risks |

---

## Upstream components — what they actually do

`github.com/syr-cn/patent_finder` — the public PatentFinder release.

⚠️ The *J. Cheminform.* review describes these two backwards. Per the primary paper
(arXiv 2412.07819):

| Component | What it actually is | Maps to |
|---|---|---|
| **MarkushParser** | OCSR. Vision-language model, Markush image → extended SMILES string. **Not** a claim-text parser. | Phase 3 — alternative to MarkushGrapher-2 |
| **MarkushMatcher** | T5 encoder-decoder, trained on 847k reverse-assembled samples. Takes (Markush structure, query molecule) → predicts the value at each R position. **Not** a scope/verdict engine. | **Phase 5b** — neural alternative to RDKit `RGroupDecomposition` |
| Agent layer (Planner, Sketch Extractor, Substituents Matcher, Requirements Examinator) | Produces the actual verdict | Phase 5c/5d + Phase 6 |

Neither model renders a verdict. The verdict is entirely the agent layer's job.

Model weights: `osf.io/ftq9g` (MarkushMatcher + its 847k training set),
`osf.io/jsqa3` (515 human-labeled MarkushParser fine-tune samples).

---

## Phase 0 — Structural prerequisites

- [x] ~~Move `src/lib/llm/` out of `src/`~~ — moot: it doesn't exist as
      dead weight, it was *missing and load-bearing* (see "Resolved this
      pass" above). Recreated `types.ts` + `models.ts` only.
- [x] Harden the hand-rolled tool input parser in `tools.ts` — done in
      `lib/tools/markushTool.ts` + new `lib/patentNumber.ts`, not `tools.ts`
      itself (that file is just the LangChain adapter; validation belongs
      in the domain function it wraps)
  - [x] Regex-validate patent numbers against a real format allowlist —
        `src/lib/patentNumber.ts` (office code + digits + optional kind
        code), mirrored server-side in `services/chem/patent_number.py`
        as defense in depth
  - [x] Reject anything that isn't a recognized country/number/kind shape
  - [x] Never pass model-supplied strings to a fetcher or subprocess
        unvalidated — invalid patent numbers short-circuit before any
        chem-service call; compound strings are length-capped and
        control-character-stripped before being sent
- [ ] Revisit the `DynamicStructuredTool` / zod workaround once tool count grows to 3 — still just 1 tool, not yet applicable

---

## Phase 1 — Replace the Python layer ✅ done (2026-08-06)

Kill the subprocess. This blocks everything downstream.

- [x] Stand up FastAPI service (`services/chem/`) — no models to load at
      startup yet (that's Phase 3); structured so MG2 can be loaded once
      there when it lands
- [x] Endpoints:
  - [x] `POST /patents/{id}/ingest` — contract only; always returns
        `ok: false` honestly (Phase 2/3 don't exist yet)
  - [x] `GET  /patents/{id}` — real read path against the SQLite store;
        `{ok, patent_id, title, claims[], formulas[], confidence}` when
        present, honest `ok: false` when not (store is always empty for
        now, since ingest is a stub)
  - [x] `POST /resolve` — **real**: RDKit canonicalizes explicit SMILES or
        `InChI=` input. Name/CAS resolution is still Phase 4 — rejected
        with an explicit message, not silently mishandled.
  - [x] `POST /match` — real contract, honest result: always
        `verdict: "indeterminate"` with a reason (no genus data exists to
        match against yet). Never fabricates `within`/`outside`.
  - [x] `GET  /health`
- [x] Node side: swapped `execFile` for `src/lib/chemClient.ts` (fetch-based).
      **Note the contract changed, deliberately** — the old
      `{ok:true,...}/{ok:false,error}` shape was specific to
      `patent_lookup.py`'s single "get title + claim text" call.
      `markushTool.ts` was rewritten to call `getPatent` +
      `resolveCompound` + `matchCompound` and assemble the tool-result JSON
      itself; nothing above `markushTool.ts` (the LangChain adapter, the
      route) had to change.
- [x] Deleted `scripts/patent_lookup.py`, `scripts/README.md`,
      `scripts/requirements.txt` — the `patent_client` dependency is gone,
      not replaced. Phase 2 builds retrieval fresh (see "Current state").
- [x] `docker-compose.yml` — went with **sqlite**, not postgres (see the
      file's own comment for why); `backend/Dockerfile` +
      `services/chem/Dockerfile` added to support it

---

## Phase 2 — Real patent retrieval ✅ mostly done (2026-08-06)

`services/chem/patents.py` (fetch/parse/cache) + `patent_number.py`, wired
into `POST /patents/{id}/ingest`. Verified against 3 real, live-fetched
patents (see the module docstring for the exact evidence) — not simulated.

- [x] Google Patents fetcher: `GET patents.google.com/patent/{id}/en` —
      with retry/backoff, a self-identifying User-Agent, and explicit
      detection of Google's bot-check interstitial (see "found in
      testing" below)
- [x] Parse claims section → `[{number, text, char_offsets}]` — offsets
      are into a concatenated `claims_text` blob (`\n\n`-joined, in claim
      order), not yet into substring-level quotes within a single claim;
      that finer-grained citation work is Phase 6's job, not this one's
- [ ] Parse description → blocks with inline `<img>` URLs preserved in
      position — **not done**: only chemistry-image locations are
      extracted (see below), not the full paragraph-by-paragraph
      description-with-inline-images structure. Chemistry images are
      captured with enough context (their id, nearby label) for Phase 3;
      full description parsing wasn't needed to get there and was skipped.
- [x] Filter chemistry images from drawings
  - [x] **The filename-pattern guess (`-C000NN.png` vs `-D000NN.png`) was
        real but turned out to be the wrong signal to build on.** Google
        Patents marks chemistry structures directly: every formula image
        is wrapped in a `<chemistry id="..." num="...">` tag and its
        `<img>` carries `img-content="chem"` — checked against 3 real,
        live patents (a Markush-claim patent with 120 correctly-identified
        structures and zero false positives; a non-chemistry patent with
        zero `<chemistry>` tags; a crystalline-form patent whose XRD/HPLC
        figures use a completely different `<figure-callout>` mechanism
        and never false-positive as chemistry). Filter on that instead;
        filename is still recorded per formula as a secondary signal.
  - [x] **Bonus finding, not in the original plan**: some formula images
        carry a sibling `<attachment attachment-type="cdx" file="....CDX">`
        — an actual ChemDraw file, not just a raster image. Worth
        exploiting in Phase 3: a CDX (or the SD file some patents ship)
        can potentially be parsed directly, skipping OCSR entirely for
        those formulas. Not implemented — flagging so Phase 3 doesn't
        reinvent this from scratch.
- [x] Formula label resolver: map "Formula (I)" / "Formula Ia" → the
      adjacent image — best-effort regex walk over preceding
      `description-paragraph` siblings (`services/chem/patents.py`,
      `_resolve_formula_label`). On the 120-structure test patent this
      resolved 60/120 (the other 120 are individual example compounds in
      a synthesis table with no nearby "Formula N" text — expected, not a
      bug). Good enough for Phase 2; a real evaluation of resolver
      accuracy belongs in Phase 7.
- [x] Permanent blob cache keyed by patent number; fetch each patent
      exactly once — `services/chem/data/blobs/{patent_id}/patent.html`
      plus every downloaded formula image, written once and reused
- [x] Polite scraping: real (self-identifying, not browser-spoofing)
      user-agent, exponential backoff with jitter, respects `Retry-After`
  - ⚠️ **Found in testing, not hypothetical**: Google 503s with a
        "Sorry... automated queries" bot-check interstitial after roughly
        half a dozen requests in quick succession — well before any
        documented rate limit. `_is_blocked()` in `patents.py` detects
        this by content, not just status code, and it's the exact thing
        that happened live during this session's own verification (a
        follow-up live-fetch test came back rate-limited and the code
        handled it correctly: an honest error after 4 backed-off
        attempts, not a crash or a false "patent not found"). **Pace real
        ingestion — this will trigger again on repeated/rapid ingests.**
- [ ] **Do not** use Google's own extracted structures (~41.5% molecule
      coverage vs PatCID's 56%). Take raw images, run own recognition —
      moot until Phase 3 exists to do the recognizing; nothing currently
      reads Google's own structure extraction, so this is passively true
      rather than actively enforced
- [ ] Handle gracefully: pre-2001 US (no HTML body), CN/JP/KR (MT text),
      unsupported → clear error — partially done: `ingest_patent()`
      returns an honest error when no claims section parses (covers the
      pre-2001/unsupported case in principle), but **not verified against
      a real pre-2001 or CN/JP/KR patent** — the one attempt at a
      pre-2001 US number during this session hit the rate-limit block
      before a real answer either way. Confirm this before relying on it.

---

## Phase 3 — MarkushGrapher-2 integration

**Backend decision (settled 2026-08-06, revised same day): local GPU.**
This dev machine has an NVIDIA RTX 4070 (12GB VRAM) reachable from WSL2 —
confirmed via `nvidia-smi`, not assumed. MG2 runs as its own HTTP service
(`services/mg2`) on that GPU, not `mlx-vlm` (Apple-Silicon-only) and not
loaded in-process into `services/chem`. Kept as a separate service even
though it's local, not remote — same reasoning as `services/chem` itself:
model load amortized across calls, and it stays a config change (not a
rewrite) if this ever needs to move to a shared/remote GPU box later.
  - `services/chem` calls it over HTTP the same way Node calls
    `services/chem` — same "fail closed to `indeterminate`, never throw"
    contract style applies to that client too
  - 12GB VRAM is a real constraint — check MG2's actual weight size before
    assuming it fits; don't discover this mid-integration
  - Batch across a patent's formulas in one request where possible, don't
    call once per R-group — matters less for latency now (localhost, no
    network hop) but still matters for GPU memory/throughput

### ✅ Mostly done (2026-08-06) — real, GPU-verified, not simulated

`services/mg2/` (FastAPI wrapper + `runner.py`) wraps a real clone of
`DS4SD/MarkushGrapher` (`services/mg2-src/`, gitignored — see
`services/mg2/setup.sh` for reproducing it on a fresh machine).
`services/chem` calls it during ingest (`mg2_client.py`). End-to-end
verified against a real patent (US11773079B2): recognized 11/11 formula
images, correct CXSMILES for the title compound (cross-checked against the
patent's own IUPAC name), and a sanity-render of the CXSMILES back to PNG
was **visually identical** to the original patent image.

- [x] Clone `DS4SD/MarkushGrapher`, get inference running standalone on a
      sample image — done via the real upstream `setup-cuda.sh` (two
      venvs: `chemicalocr-env` for vllm-based OCR, `markushgrapher-env`
      for the model itself — these need incompatible dependency ranges,
      confirmed from the repo's own README, not guessed)
  - ⚠️ **Two real, non-obvious fixes were needed to get inference running
        on this machine — neither was hypothetical, both hit live:**
    1. vllm's default GPU memory request (~92%) failed outright
       (`ValueError: Free memory ... is less than desired GPU memory
       utilization`) because WSL2's Xwayland compositor already held
       ~1-2GB on a 12GB card. Fixed by capping at 75%
       (`services/mg2/gpu_memory_utilization.patch`, applied to the
       vendored clone — override via `MG2_VLLM_GPU_MEM_UTIL`).
    2. Even after that, vllm's V1 engine failed with `RuntimeError: UVA is
       not available`. Root cause: WSL2 supports pinned CUDA memory on
       kernels ≥ 4.19.121 (this machine: 5.15.167.4, well above) but ships
       it **disabled by default** even then —
       `VLLM_WSL2_ENABLE_PIN_MEMORY=1` is required. `runner.py` sets this
       on every subprocess call.
  - See `services/mg2/README.md` for both, in case this moves to a
    different WSL2 box or the vllm version changes.
- [x] Adapter: PNGs → dir → `image_dir_to_hf_dataset.py --apply_ocr` →
      `markushgrapher.eval` — `services/mg2/runner.py` drives exactly
      this, as subprocesses (see architecture note below), batched per
      patent rather than per image
- [ ] Feed surrounding description text alongside the image (MG2 uses
      vision + text + layout) — **not done**. `image_dir_to_hf_dataset.py
      --apply_ocr` extracts text from the image itself (ChemicalOCR); the
      *surrounding patent description* text (e.g. "compounds of Formula I
      have the structure:") is never passed in. Real gap — may affect
      recognition quality on ambiguous images. Revisit if accuracy on
      real patents turns out to need it.
- [ ] Capture and store per-formula confidence — **not available from this
      pipeline as configured**. `markushgrapher.eval`'s `model.generate()`
      call doesn't request `output_scores`/`return_dict_in_generate`, and
      its output JSONL has no per-sample score field — checked the actual
      code, not assumed. Every formula's `confidence` is honestly `None`,
      not fabricated. Real fix means patching
      `markushgrapher/utils/ocsr/utils_evaluation.py` upstream-side —
      not done.
- [x] Store CXSMILES + variable table per formula label — CXSMILES: yes,
      stored per formula in `services/chem`'s SQLite store. Variable
      table: **not separately stored** — MG2's output on ordinary example
      compounds is a fully-specified molecule with an empty CXSMILES
      extension block (`... ||`); real R-group variable tables only show
      up on the genus-defining formula itself, which this integration
      hasn't specifically tested against (the verified test patent's
      formulas were mostly synthesis-intermediate examples, not the
      genus formula with live R-group variability). Confirm this against
      a patent's actual Formula (I) claim before assuming it's covered.
- [x] Sanity render: CXSMILES → PNG, for side-by-side human verification
      in UI — `services/chem`'s `GET /patents/{id}/formulas/{id}/render.png`
      (RDKit `Draw.MolToImage`). Visually verified correct on the test
      patent (see top of this section).
- [ ] **Dialect decision — do this before writing any consumer of the output.**
      MG2 emits CXSMILES. MarkushParser emits E-SMILES (the MolParser-7M extension:
      R-groups, connection points, abstract rings, uncertain-position ring attachments).
      Both claim RDKit compatibility; they are NOT the same string format.
  - [ ] Pick one recognition path and stick to it, OR
  - [ ] Write an explicit CXSMILES ↔ E-SMILES converter with round-trip tests
  - [ ] Never feed MG2 output straight into a MolParser-trained model — out of distribution
        — *moot for now*: only MG2/CXSMILES is wired up, MarkushParser was never
        integrated, so there's nothing to accidentally cross-feed yet.

**Architecture note, not in the original plan: this is subprocess-based,
not resident-model.** Unlike `services/chem`'s own "load once, stay
resident" principle (and unlike what this phase's problem statement
originally assumed), `services/mg2` shells out to two subprocesses per
`/recognize` call — the two venvs' incompatible dependency ranges can't
share a process. **Measured cold start: ~3.5 minutes per call, regardless
of batch size.** Real consequence, not theoretical: always batch a whole
patent's formulas into one call (already true of how `services/chem`
calls it); never call once per formula; never put this on a chat-turn
latency path (it isn't — matching, Phase 5, reads already-stored CXSMILES,
never calls MG2 live). Two genuinely resident-model services (one per
venv) is real follow-up work, not done here.

---

## Phase 4 — Compound input resolution  ✅ done (2026-08-06)

Detection order matters. Cheap unambiguous signals first.

`services/chem/resolve.py` fully rewritten, plus two new modules
(`opsin_resolver.py`, `pubchem_client.py`). Verified end-to-end through
the real chat pipeline — an attorney can now type a compound **name**
("2-fluoro-4-propylpyridine") in chat and get a real verdict, without
needing to already have a SMILES string. Before this phase, `/resolve`
only accepted literal SMILES or `InChI=` strings.

- [x] `InChI=` prefix → RDKit `MolFromInchi` (already done, Phase 1)
- [x] InChIKey regex (14-10-1 uppercase blocks) → PubChem lookup —
      `pubchem_client.resolve_by_inchikey`, verified against a real key
- [x] SMILES — **only if it looks SMILES-ish**... — implemented, but the
      final design is stricter than the literal checklist wording turned
      out to warrant. See "real finding" below — this item is done in a
      way that's more defensive than "ring digits, lowercase aromatics,
      brackets, no spaces" alone would have been.
- [x] IUPAC name → OPSIN (offline, deterministic — prefer over any API) —
      `opsin_resolver.py`, shells out to the real OPSIN CLI jar
      (`services/chem/vendor/`, fetched by `fetch_opsin.sh`, not
      committed — versioned release binary, same pattern as `mg2-src`).
      Verified against a real systematic name: this session's own test
      patent's title compound resolved to the **identical structure**
      MarkushGrapher-2 independently recognized from the image — a nice
      independent cross-validation of both pipelines against each other.
- [x] Trivial name / brand name → PubChem PUG-REST — `pubchem_client
      .resolve_by_name`, tried only when OPSIN doesn't resolve the string
      (OPSIN is authoritative for names it accepts, per the plan's own
      "prefer over any API" reasoning)
- [x] CAS RN → reject with explicit message (no free resolver) — regex-detected, rejected
- [x] CXSMILES input → reject (already done, Phase 1/3)
- [x] Ambiguity: if two resolvers succeed and disagree, ask the user —
      never coin-flip — **real, not hypothetical: fired on the first
      plausible test case tried.** See "real finding" below.
- [x] **Echo resolution back before matching**: input string + canonical
      SMILES + rendered PNG — `rendered_png_base64` is real (RDKit
      render), returned by `/resolve`, but **deliberately not forwarded
      into the model's tool-result text** by `markushTool.ts` — a 15KB+
      base64 blob in the token stream has no benefit to the model. The
      data exists for a future UI to actually show the user; that UI
      itself (frontend work, artifact-channel wiring) is not built.
- [x] Normalize with `MolStandardize`, keep both forms — Cleanup +
      LargestFragmentChooser + Uncharger → `canonical_smiles` (parent,
      used for matching); original submitted form kept as
      `original_smiles`. Verified against a real salt (sodium
      aspirinate → aspirin).
- [x] Preserve stereochemistry in canonical isomeric SMILES — was already
      true incidentally (`MolToSmiles`'s `isomericSmiles` defaults to
      `True`); confirmed, not just assumed.
- [ ] Use InChIKey as the `(patent, compound)` result cache key — InChIKey
      is computed and returned (`resolve.py`'s `inchikey` field), so a
      caching layer has what it needs, but **the caching layer itself
      isn't built**. Matching is already "near-instant" per the
      architecture decision (no urgent perf need), so this was descoped
      rather than silently dropped — flagging honestly.

### Real finding: the "CON" ambiguity guard isn't hypothetical

Todo.md's own example (`"CON"` — valid SMILES for a small fragment, also
readable as a word) turned out to have a real, concrete instance on the
very first plausible test: **`"CCO"`** (ethanol — no ring digits, no
brackets, exactly the shape the guard is about) parses as SMILES =
ethanol, but PubChem's name endpoint *also* resolves `"CCO"` — to a
completely unrelated compound (CID 446195,
2-{[3-(3-chlorophenyl)-1,2,4-oxadiazol-5-yl]sulfanyl}acetic acid), because
PubChem's own synonym table has `"CCO"` registered as a short
supplier/catalog code for that compound. Confirmed directly against
PubChem — a real ambiguity in PubChem's data, not a bug in this
integration.

This directly shaped the implementation: a naive reading of the checklist
item ("only try SMILES if it looks SMILES-ish, per this heuristic; else
try names") would have routed `"CCO"` to name resolution ALONE, and
silently returned the wrong, unrelated compound with no error — worse
than doing nothing. What's actually built instead: any input *without*
strong SMILES markers (digits, brackets, `=`, `#`, `@`) is tried against
**both** a direct SMILES parse and name resolution, and if more than one
distinct structure (compared by InChIKey) comes back, the result is
`status: "ambiguous"` with every candidate — verified end-to-end through
chat, where the model correctly asked the attorney to clarify rather than
guessing. Short, markerless strings that double as simple-molecule SMILES
are a genuine, recurring risk class for this app's input, not an academic
edge case — worth remembering if the SMILES-ish heuristic is ever
"simplified" later.

---

## Phase 5 — Matching engine (staged; each stage shippable)

Rule for every stage: failure mode is `indeterminate`, never a wrong confident answer.

### 5a — Scaffold gate  ✅ done (2026-08-06)

`services/chem/markush.py`, wired into `POST /match`. Real, RDKit-verified,
not simulated — see the module's own docstring for the full evidence
trail. `/match` now returns a genuinely deterministic `outside` for the
first time in this project's history (previously always `indeterminate`).

- [x] Strip R-groups from CXSMILES → bare backbone
  - **Real format, not assumed**: verified against an actual Markush
    formula with R-groups (US11427552B2, Formula XI — a real drawn ring
    system, not one of that same patent's abstract "Ring A/B/C" block
    diagrams, which have no real backbone to extract at all — see below).
    MG2's `cxsmiles` (raw) field is standard, RDKit-parseable CXSMILES:
    R-group positions are numbered dummy atoms (`[1*]`, `[2*]`, ...) with
    names in the `|$...$|` atom-label block.
  - ⚠️ **Bug found and fixed in the Phase 3 integration itself, not just
        here**: `cxsmiles_opt` — which the ingest/runner code was
        preferring — is NOT standard CXSMILES for R-group formulas; it
        splices R-group names in as literal `<r>NAME</r>` pseudo-XML that
        RDKit cannot parse. This only ever looked correct because every
        formula tested during Phase 3 itself happened to be a
        fully-specified compound (no real R-groups, so both fields
        degenerate to the same valid string). Only surfaced by testing
        against a genuine Markush formula for 5a. Fixed in
        `services/mg2/runner.py` (now returns both fields, doesn't guess)
        and `services/chem/main.py` (now validates which field actually
        parses via RDKit before storing it, prefers raw).
  - ⚠️ **Second bug found via a synthetic self-test, not inspection**:
        RDKit's `AdjustQueryProperties(makeDummiesQueries=True)` — the
        standard way to turn `*` atoms into wildcard query atoms —
        explicitly leaves *isotope-labeled* dummies alone (treats the
        isotope as a real constraint). MG2's `[1*]`, `[2*]` isotope
        numbers are just its own R-group index scheme, not real isotope
        data, but RDKit had no way to know that — every wildcard silently
        became "must literally be a dummy atom with this isotope," so
        every real compound failed to match, including ones built to
        match by construction. Caught by testing against a compound
        derived directly from the backbone (guaranteed match), not by
        eyeballing the SMARTS. Fixed by clearing isotopes before adjusting
        query properties (`build_scaffold_query`).
  - **Unhandled, real, not hypothetical**: some "Formula" images in a
    genuinely Markush patent are abstract block diagrams ("Ring A" —
    "Ring B" — "Ring C" as labeled circles, no atoms or bonds at all) —
    observed directly on US11427552B2's own Formula I/II/etc. MG2
    correctly produces no CXSMILES for these; `parse_genus_mol` reports
    that honestly rather than guessing. Extracting a scaffold for that
    kind of genus definition requires parsing claim *text* (Phase 5c/5d),
    not an image.
  - **Multi-fragment CXSMILES**: real formulas can include disconnected
    dummy-atom fragments tied back to the main structure via a CXSMILES
    `m:` multicenter-attachment record (encoding "this group attaches at
    any one of several ring positions" — an uncertain-position ring
    attachment, same concept as the E-SMILES dialect note below). Not
    specially parsed — the largest fragment by heavy-atom count is taken
    as the rigid backbone, which is correct for the scaffold gate's
    purposes even though the `m:` linkage itself is ignored.
- [x] RDKit substructure match: ring sizes, heteroatom identity AND
      position — falls out of plain `HasSubstructMatch` once dummies are
      wildcarded; no separate ring-counting logic needed or written.
- [x] No match → `outside`, high confidence, done. A match → `indeterminate`
      (never `within` — 5a alone can't confirm membership, only rule it out).
- [x] ~150 lines (`markush.py`), not ~100 — the extra length is mostly the
      two bug writeups above and the isotope-clearing step, not core logic.
- [x] **Keep this deterministic and un-overridable by the agent.** No LLM
      touches this path — `POST /match` is plain RDKit, called from
      Node's tool function, which only ever sees the resulting verdict
      string. Also updated `routes/chat.ts`'s system prompt (previously
      said "this tool is currently a stub" — no longer true) to calibrate
      the model's framing per verdict: `outside` is a real deterministic
      finding worth stating plainly; `indeterminate` must never be
      upgraded to a conclusion; `within` shouldn't be returned at all yet
      and should be treated with suspicion if it ever is.
- **Known real limitation, not yet solved**: `/match` doesn't know which
  formula_id belongs to which claim_number (the claims parser extracts
  text only — Phase 2's `_parse_claims` drops any `<chemistry>` images
  embedded inline in claim text, which real claim 1's often have). Current
  stand-in: regex-search the claim's own text for a "Formula X" mention
  and match it to a formula carrying that resolved label; falls back to
  checking every recognized formula on the patent (coarser, flagged
  explicitly in the response) if that fails. Real claim-to-formula
  linkage is follow-up work.

### 5b — R-group decomposition — RDKit half done (2026-08-06); MarkushMatcher cross-check NOT attempted

`services/chem/rgroup.py`, wired into `POST /match` (returned as a `rgroups`
array alongside the existing verdict/reasoning) and passed through to the
model (`ChemDecomposition` type in `chemClient.ts`, `rgroups` field in
`markushTool.ts`'s tool result). Verified against the same real formula as
5a (US11427552B2, Formula XI) — correct substituent extracted at every
terminal R-group position, checked against a compound built with known
atoms at every position, not just eyeballed.

- [x] RDKit `RGroupDecomposition` → concrete SMILES per attachment point
  - **Real, load-bearing finding, not an assumption**: Markush genus
    structures mix two structurally different kinds of variability, and
    RDKit's `RGroupDecompose` only reliably handles one of them.
    - *Terminal* dummy atoms (degree 1 — a substituent on a single bond,
      e.g. this formula's `RA`/`RC`/`RD`): genuine R-groups.
      `RGroupDecompose` extracts these correctly and reliably.
    - *Non-terminal* dummy atoms (degree ≥2 — sitting inside a ring or
      chain, e.g. this formula's `L` linker and `A1` "this ring position
      is C or N" choice): even with `RGroupDecompositionParameters
      .allowNonTerminalRGroups = True` (which exists specifically so the
      call doesn't error out on these — found via `dir()` on the params
      object, not docs, since this isn't prominently documented), RDKit
      does **not** reliably expose these as separate extractable values —
      they get folded back into the reported core silently. Confirmed by
      building a compound with a known, distinct atom at every dummy
      position and checking exactly which ones came back correctly.
  - So: this module only decomposes terminal positions. Non-terminal ones
    are reported `resolvable: false` — which is, not coincidentally,
    exactly Phase 5c's own stated fallback ("unresolvable for that
    variable") — arrived at one phase early, for a structural reason
    (RDKit's own limitation) rather than a content reason (claim text not
    parsed yet, which is *also* still true and *also* blocks these).
  - Atom-map-number bookkeeping: `RGroupDecompose`'s output columns
    (`R1`, `R2`, ...) are controllable by pre-assigning atom map numbers
    on the core's terminal dummies before calling it — confirmed this
    mapping is exact by round-tripping a known-substituent test compound,
    not assumed from convention.
- [x] Handle multiple valid decompositions (report ambiguity, don't pick
      silently) — implemented via `GetSubstructMatches(uniquify=True)`
      (the same query-building markush.py's scaffold gate already uses)
      finding more than one distinct alignment; reports `status:
      "ambiguous"` rather than trusting whichever one `RGroupDecompose`
      happened to pick. **Caveat**: this specific path hasn't been
      exercised against a real ambiguous case yet (none turned up in
      testing) — the mechanism is standard, well-understood RDKit
      behavior, not something bespoke, but flagging that it's
      unit-verified rather than real-world-verified, unlike the rest of
      this phase.
- [ ] **Cross-check with MarkushMatcher** (weights: `osf.io/ftq9g`) — **not
      attempted.** This is a separate, large ML integration (a T5
      encoder-decoder trained on 847k samples, per todo.md's own upstream-
      components notes above) on the same order of effort as Phase 3's MG2
      integration was, not a small addition to this one. Flagging clearly
      rather than silently skipping: real accuracy risk stays unmitigated
      until this exists — RDKit's `RGroupDecompose` is exactly the kind of
      brittle-on-real-scaffolds tool this cross-check was meant to guard
      against, and nothing in this pass guards against it. If 5b's RDKit
      path starts producing visibly wrong decompositions on real patents,
      this is the first place to look.
- [ ] Same lesson in the other direction: PatentFinder's documented false-*negative*
      mode is its Substituents Matcher agent overriding a correct MarkushMatcher
      prediction. Don't let the LLM layer relitigate the deterministic layer.
      — moot until MarkushMatcher exists to be overridden; the discipline
      (no LLM in the RDKit decomposition path) is already followed.

**Also fixed this pass, Node-side**: `check_compound_in_genus`'s tool
schema had no `claim_number` parameter, so 5a's claim-to-formula linkage
(regex-matching "Formula X" in claim text) could never actually trigger
through the real chat path — every real request silently fell back to the
coarser "check every formula" path regardless of whether the attorney
named a specific claim. Added `claim_number` to the tool schema,
`runCheckCompoundInGenus`, and `matchCompound` — verified via a real chat
turn that asking about "claim 1" specifically now skips the coarser-check
caveat, where the same question without a claim number still shows it.

### 5c — Membership tests per variable  ✅ done (2026-08-06) — first phase where `within` is reachable

Two new modules: `services/chem/claimtext.py` (finds a claim's stated
definition for an R-group label — nothing before this phase ever read
claim text for *meaning*, only for claim-to-formula linkage) and
`services/chem/substituent.py` (tests whether a decomposed R-group VALUE,
from Phase 5b, satisfies that definition). Wired into `POST /match` via
`_evaluate_rgroup_definitions` / `_aggregate_membership` in `main.py`.
Verified against this same session's real patent (US11427552B2) for the
text-parsing half, and against a purpose-built synthetic core for the
aggregation logic (see below for why real data alone couldn't validate
that part).

**Not enumeration.** This tests one already-known value against a parsed
rule — never generates or searches a space of possible substituents. See
the chat message explaining this if it needs re-explaining later.

- [x] Explicit lists (H, halogen, methyl, named groups) — curated table in
      `substituent.py`, seeded from what real claim text actually uses:
      patent claims write substituents as condensed structural formulas
      ("—CH3", "—CO2H", "—CF3"), not English names. Deliberately NOT a
      general name resolver — that's OPSIN's job (Phase 4, unbuilt); a
      definition written as a full IUPAC name lands as `unresolvable`
      until Phase 4 exists to feed this table.
- [x] `C(n-m) alkyl` — carbon count + saturation + acyclicity — real
      regex + RDKit property check (`_check_alkyl_range`), also covers
      `alkylene`. Verified against a real range from the patent's own
      claim 1 text ("W is C1-C3 alkylene").
- [x] alkoxy, haloalkyl, and other mechanically-checkable classes — alkoxy
      done (O + saturated acyclic chain, same range logic); haloalkyl
      **not done** — flagging rather than silently omitting, since it's
      explicitly named in this checklist item and isn't in the curated
      table yet.
- [x] Everything else ("optionally substituted heteroaryl", nested defs)
      → `unresolvable` for that variable → whole claim `indeterminate` —
      verified against this same patent's real claim 3 R^D definition
      ("—N(R^F)C(=O)XCH(R^G)—CY", a nested definition referencing three
      other R-group labels) correctly landing as `unresolvable` rather
      than a false match or crash.
- [x] Curated homology → SMARTS table, grown incrementally from real
      failures — this is genuinely how `substituent.py` is built and
      documented (its own docstring says so explicitly); nowhere near
      SpaceExpander's 246/1,800 scale yet, seeded from one real patent.

**Real findings from building and testing this, not from the original plan:**

- ⚠️ **A real charset bug was hiding in claim text this whole time.**
  Google Patents serves `content-type: text/html` with no charset
  declared; `requests` defaults to ISO-8859-1 in that case (RFC 2616),
  silently mangling every em-dash and special character in claim text
  into 2-3 garbage characters (confirmed against raw response bytes — the
  source is correctly UTF-8). This survived Phases 2/3/5a/5b untouched
  because none of them read claim text closely enough to notice — claims
  still parsed, split, and matched on "Formula X" patterns fine with
  mangled em-dashes in them. Only surfaced once Phase 5c went looking for
  "—CH3"-style condensed formulas and found them unparseable. **Fixed in
  `patents.py`** (`resp.encoding = "utf-8"` forced explicitly), and the
  already-cached, already-corrupted HTML for US11427552B2 was deleted and
  re-fetched to confirm the fix. Any other already-ingested patent in a
  real deployment would need re-ingesting too — nothing does this
  automatically.
- **Claim-to-definition linkage requires walking the dependency chain**,
  not just reading the queried claim's own text. This patent's R^C is
  defined in claim 3, R^F/R^G narrowed further in claim 4 — checking
  claim 4 needs claims 1, 3, AND 4's text together, with the closest
  (most specific) definition winning. `claimtext.find_definition` walks
  "claim of claim N" backreferences upward, bounded depth, verified
  against this real chain.
- ⚠️ **Symmetric cores can silently swap which value belongs to which
  R-group label — a real, unresolved gap, not a hypothetical.** Found
  while building this phase's own test fixture (not from real patent
  data — Formula XI doesn't trigger it). RDKit's substructure matcher
  doesn't use atom map numbers as a matching constraint, so two R-group
  positions related by a local symmetry in the rest of the molecule (e.g.
  a plain 1,2-disubstituted ring with no other distinguishing feature)
  can be matched either way — `RGroupDecompose` returns a value for the
  right *position* but possibly the wrong *label*, silently, no error, no
  `ambiguous` status (the existing ambiguity check doesn't catch this
  either — see `rgroup.py`'s own docstring for exactly why). Real
  patents' actual drawn structures likely disambiguate this visually more
  often than not, but nothing here verifies that assumption. Flagged
  clearly in `rgroup.py`, not fixed.
- **Safety boundary added, not in the original checklist**: full
  membership evaluation (and therefore `within`) is only attempted when
  the (claim, formula) link is unambiguous — a specific claim number AND
  exactly one confidently-linked formula (not the Phase 5a coarse
  "checked every recognized formula" fallback). Applying claim-specific
  R-group definitions to a formula we're not confident the claim actually
  references would be exactly the kind of overclaiming the "never a wrong
  confident answer" rule exists to prevent. The coarse-fallback path stays
  capped at `indeterminate` even when decomposition and membership checks
  would otherwise look clean.
- **One violated position rules out the whole compound**, regardless of
  how many other positions are satisfied (`_aggregate_membership`) — a
  single confidently-wrong R-group is real, sufficient grounds for
  `outside`, same logic as a scaffold mismatch in 5a.

### 5d — Provisos and dependencies
- [ ] LLM-adjudicated, with the specific claim language quoted as justification
- [ ] Interdependent variables ("when R1 is H, R2 is not halogen")
- [ ] Salt/stereoisomer/tautomer/prodrug expansion clauses
- [ ] `comprising` vs `consisting of`

---

## Phase 6 — Verdict contract & agent behavior

- [ ] Replace the string verdict with a structured object on BOTH channels
      (JSON in tool result text + artifact):

```json
{
  "verdict": "within | outside | indeterminate",
  "claim": 1,
  "scaffold_match": true,
  "variables": [
    {"label": "R1", "found": "OCH3", "definition": "C1-6 alkoxy",
     "status": "satisfied", "citation": {"claim": 1, "offset": [412, 448]}}
  ],
  "unresolved": ["R3: 'optionally substituted heteroaryl' not machine-evaluable"]
}
```

- [ ] Split the monolithic tool into three:
  - [ ] `resolve_compound(input)`
  - [ ] `get_patent(patent_number)` — triggers ingest if cold, returns claims + confidence
  - [ ] `check_compound_against_claim(patent_number, claim_number, smiles)`
- [ ] **Pre-warm**: scan the user message for patent-number patterns on request arrival,
      fire all ingestions in parallel BEFORE the agent's first turn. Sequential ingestion
      of 5 patents inside the ReAct loop will feel broken.
- [ ] System prompt: model may narrate the verdict but **may not upgrade
      `indeterminate` to a conclusion**. Models resolve ambiguity helpfully by default;
      that's the exact behavior that makes this a liability.
- [ ] Wire per-variable citation offsets into the existing artifact channel

---

## Phase 7 — Evaluation

Build this the moment 5a produces real verdicts. Before prompt tuning, not after.

- [ ] Pull MolPatent-240 from `github.com/syr-cn/patent_finder`
- [ ] CLI harness: run N pairs → confusion matrix + indeterminate rate
- [ ] Report the two numbers **separately**. Target: very high accuracy on *decided*
      cases; indeterminate rate is allowed to be embarrassing early on.
- [ ] Track per-stage: how many pairs resolved at scaffold gate vs needing 5c/5d
- [ ] Regression suite: pin 10 known-good patents so scraper changes get caught

### ⚠️ MolPatent-240 is labels-only

The release carries compound-level inclusion/exclusion labels — SMILES + Boolean
coverage flag — with **no aligned claim text and no substituent definitions**.

- ✅ Fine for end-to-end scoring. Patent ID + SMILES + boolean is exactly your
      system's input/output signature; you fetch the claim text yourself.
- ❌ Useless for fault isolation. A wrong verdict could be OCSR error, decomposition
      error, or definition-parsing error, and the label won't say which.

- [ ] **Build component-level ground truth by hand as you go.** For the 20–30 patents
      you hit most during development, record:
  - [ ] correct CXSMILES for Formula (I) → scores Phase 3 in isolation
  - [ ] correct R-group assignment for 2 compounds each → scores Phase 5b in isolation
  - [ ] correct per-variable verdicts → scores Phase 5c in isolation
- [ ] This is the difference between "accuracy dropped 8%" and "accuracy dropped 8%
      because the scraper started grabbing the wrong image."

---

## Phase 8 — Frontend / UX

- [ ] Per-patent ingestion progress (cold patents take ~a minute; silence reads as broken)
- [ ] Resolved-compound confirmation card: input → canonical SMILES → rendered structure
- [ ] Side-by-side: parsed CXSMILES render vs original patent image, for eyeball verification
- [ ] Verdict display with per-variable breakdown, `indeterminate` visually distinct
      from `outside` — these must never look like the same answer
- [ ] Citation panel: claim number + quoted definition + link to Google Patents
- [ ] Low-confidence MG2 recognition surfaced as a warning, not buried

---

## Cross-cutting

- [ ] Disclaimer in UI copy: structural reading, not legal advice; only sees patents provided
- [ ] Structured logging with timing per pipeline stage
- [ ] `.env.example` for the FastAPI service URL and any keys
- [ ] README: architecture diagram, the CXSMILES-vs-SMILES asymmetry, how to add a
      homology class to the SMARTS table

---

## Known risks

| Risk | Mitigation |
|---|---|
| Google Patents HTML changes / rate limits | Permanent cache, backoff; EPO OPS + USPTO ODP as migration path |
| OCSR error silently flips a verdict | Confidence gating → `indeterminate`; side-by-side human check |
| Formula-label resolver picks wrong structure | Every downstream verdict wrong and confident. Test explicitly. |
| Homology classes are unbounded work | Accept it. Grow the SMARTS table from eval failures, not speculatively. |
| Agent talks past an `indeterminate` | System prompt constraint + eval case that checks for it |
| CXSMILES / E-SMILES dialect mismatch | Pick one path, or converter + round-trip tests. Silent OOD failures otherwise. |
| MolPatent-240 gives no fault isolation | Hand-build component-level ground truth for 20–30 dev patents (Phase 7) |
| Borrowing upstream components piecemeal | Their models don't produce verdicts. Verdict logic is yours to own and yours to blame. |
