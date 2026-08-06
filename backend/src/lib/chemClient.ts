/**
 * HTTP client for services/chem (todo.md Phase 1) — replaces the old
 * execFile-per-call path to scripts/patent_lookup.py. The service is
 * long-lived (models loaded once at startup); this client is a thin
 * fetch() wrapper, no connection pooling or retry logic needed for a
 * single local Python process talked to over loopback.
 *
 * Every function here fails closed into an `{ ok: false, error }` shape
 * rather than throwing — network errors, timeouts, and non-JSON responses
 * all collapse into the same honest "couldn't get an answer" result the
 * chem service's own stub endpoints already return for "not implemented
 * yet". Callers (markushTool.ts) don't need to distinguish "service is
 * down" from "service said no" — both mean "don't claim a verdict."
 */

import { safeErrorMessage } from "./safeError";

const DEFAULT_BASE_URL = "http://localhost:8091";
const REQUEST_TIMEOUT_MS = 20_000;

function baseUrl(): string {
  return process.env.CHEM_SERVICE_URL?.trim() || DEFAULT_BASE_URL;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const res = await fetch(`${baseUrl()}${path}`, {
      ...init,
      signal: controller.signal,
      headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    });
    const text = await res.text();
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new Error(`chem service returned non-JSON (HTTP ${res.status}): ${text.slice(0, 200)}`);
    }
  } finally {
    clearTimeout(timeout);
  }
}

// ---------------------------------------------------------------------------
// GET /patents/{id}
// ---------------------------------------------------------------------------

export type ChemPatentClaim = { number?: number; text?: string };
export type ChemPatentSuccess = {
  ok: true;
  patent_id: string;
  title: string | null;
  claims: ChemPatentClaim[];
  formulas: unknown[];
  confidence: number | null;
};
export type ChemPatentFailure = { ok: false; patent_id: string; error: string };
export type ChemPatentResult = ChemPatentSuccess | ChemPatentFailure;

export async function getPatent(patentId: string): Promise<ChemPatentResult> {
  try {
    return await request<ChemPatentResult>(`/patents/${encodeURIComponent(patentId)}`);
  } catch (error) {
    return { ok: false, patent_id: patentId, error: safeErrorMessage(error, "chem service request failed") };
  }
}

// ---------------------------------------------------------------------------
// POST /resolve
// ---------------------------------------------------------------------------

// Phase 4 — full detection-order resolution (InChI, InChIKey, CAS-RN
// rejection, SMILES, OPSIN name, PubChem name), MolStandardize
// normalization, and ambiguity detection. `rendered_png_base64` is real
// (an actual RDKit render of the resolved structure) but deliberately
// NOT forwarded into the model's tool-result text by markushTool.ts — a
// 15KB+ base64 image blob in the token stream would be pure waste with
// no benefit to the model. It's here for a future UI echo-back
// (todo.md's "echo resolution back... rendered PNG" item) — that wiring
// itself (a real image shown to the user, not the model) is frontend/
// artifact-channel work not done in this pass.
export type ChemResolveSuccess = {
  ok: true;
  input: string;
  canonical_smiles: string;
  original_smiles: string;
  inchikey: string;
  method: string;
  rendered_png_base64: string | null;
};
export type ChemResolveAmbiguous = {
  ok: false;
  input: string;
  status: "ambiguous";
  candidates: { method: string; canonical_smiles: string; inchikey: string }[];
  error: string;
};
export type ChemResolveFailure = { ok: false; input: string; error: string };
export type ChemResolveResult = ChemResolveSuccess | ChemResolveAmbiguous | ChemResolveFailure;

export async function resolveCompound(input: string): Promise<ChemResolveResult> {
  try {
    return await request<ChemResolveResult>("/resolve", {
      method: "POST",
      body: JSON.stringify({ input }),
    });
  } catch (error) {
    return { ok: false, input, error: safeErrorMessage(error, "chem service request failed") };
  }
}

// ---------------------------------------------------------------------------
// POST /match
// ---------------------------------------------------------------------------

export type ChemVerdict = "within" | "outside" | "indeterminate";

// Phase 5b — one recognized formula's R-group decomposition, when the
// scaffold gate (Phase 5a) matched it. `smiles: null` means that position
// couldn't be resolved (see services/chem/rgroup.py — ring-position/linker
// variables aren't extractable the way terminal substituents are).
export type ChemRGroupValue = { label: string; smiles: string | null; resolvable: boolean };
export type ChemDecomposition = {
  formula_id: string;
  status: "decomposed" | "ambiguous" | "no_match" | "unusable_genus";
  rgroups: ChemRGroupValue[];
  reasoning: string;
};

export type ChemMatchResult = {
  ok: boolean;
  verdict: ChemVerdict;
  patent_id: string;
  claim_number: number | null;
  reasoning?: string;
  rgroups?: ChemDecomposition[];
  error?: string;
};

export async function matchCompound(args: {
  patentId: string;
  claimNumber?: number | null;
  smiles: string;
}): Promise<ChemMatchResult> {
  try {
    return await request<ChemMatchResult>("/match", {
      method: "POST",
      body: JSON.stringify({
        patent_id: args.patentId,
        claim_number: args.claimNumber ?? null,
        smiles: args.smiles,
      }),
    });
  } catch (error) {
    return {
      ok: false,
      verdict: "indeterminate",
      patent_id: args.patentId,
      claim_number: args.claimNumber ?? null,
      error: safeErrorMessage(error, "chem service request failed"),
    };
  }
}
