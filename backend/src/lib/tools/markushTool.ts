// Patent + compound lookups below go through services/chem (Node calls it
// over HTTP via ../chemClient) instead of shelling out to
// backend/scripts/patent_lookup.py, which is gone — see
// backend/services/chem/README.md for what that service actually does.
//
// The genus/species (Markush substructure) comparison is real as of
// Phase 5a/5b (2026-08-06): services/chem's POST /match runs a real,
// deterministic RDKit scaffold-gate check (`outside` is a genuine
// high-confidence result) plus R-group decomposition when the scaffold
// matches. Still incomplete, honestly: `within` is never returned — no
// substituent-DEFINITION checking exists yet (that's Phase 5c/5d, claim-
// text parsing), so a scaffold + R-group match still can't resolve past
// `indeterminate`. This file's job stays "call the service, report what
// it says honestly" — it shouldn't need to change again once 5c/5d land
// either, since the verdict/reasoning contract is already shaped for it.

import { getPatent, matchCompound, resolveCompound } from "../chemClient";
import type { OpenAIToolSchema } from "../llm/types";
import { validatePatentNumber } from "../patentNumber";

export const MARKUSH_TOOLS: OpenAIToolSchema[] = [
  {
    type: "function",
    function: {
      name: "check_compound_in_genus",
      description:
        "Determine whether a specific chemical compound falls within the Markush genus claimed by a given patent. Call this once per (patent, compound) pair the attorney asks about. Always call this before concluding whether a compound is covered by a patent — do not answer from memory.",
      parameters: {
        type: "object",
        properties: {
          patent_number: {
            type: "string",
            description:
              "The patent identifier as given by the user, e.g. 'US 10,123,456 B2' or 'US10123456'.",
          },
          compound: {
            type: "string",
            description:
              "The specific compound to check, as given by the user — a name, SMILES string, or other identifier.",
          },
          claim_number: {
            type: "integer",
            description:
              "The specific claim number to check against, if the attorney named one (e.g. 'claim 1', 'claim 12'). Omit if they didn't specify — the check still runs, just against every recognized formula on the patent instead of the one specific claim references, which is coarser. Never guess a claim number that wasn't stated.",
          },
        },
        required: ["patent_number", "compound"],
      },
    },
  },
];

export type ToolPatentCitation = {
  patent_number: string;
  title: string | null;
  claim_ref: string | null;
  url: string | null;
  quote: string;
};

export type CheckCompoundInGenusResult = {
  /** JSON string to feed back to the model as the tool result. */
  toolResultText: string;
  /** Structured citation data the route turns into a Citation for the UI. */
  citation: ToolPatentCitation;
};

// Model-supplied free text — cap it before it goes anywhere (chem service,
// tool-result JSON, citation quote). Same "never pass unvalidated" rule as
// the patent number, just a length/shape bound rather than a format regex
// since compound input is legitimately free-form (name, SMILES, InChI).
const MAX_COMPOUND_LENGTH = 1000;

function sanitizeCompound(raw: string): string {
  // eslint-disable-next-line no-control-regex
  return raw.trim().replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, "").slice(0, MAX_COMPOUND_LENGTH);
}

export async function runCheckCompoundInGenus(args: {
  patentNumber: string;
  compound: string;
  claimNumber?: number | null;
}): Promise<CheckCompoundInGenusResult> {
  const compound = sanitizeCompound(args.compound) || "Unknown compound";
  const claimNumber = typeof args.claimNumber === "number" && Number.isInteger(args.claimNumber)
    ? args.claimNumber
    : null;

  // Never pass the model-supplied patent number to the chem service
  // unvalidated (todo.md Phase 0) — reject unrecognized shapes before any
  // network call is made.
  const patentValidation = validatePatentNumber(args.patentNumber);
  if (!patentValidation.ok) {
    const claimText = `[${patentValidation.error}]`;
    const result = {
      ok: false,
      patent_number: args.patentNumber,
      compound,
      verdict: "indeterminate" as const,
      claim_reference: null,
      claim_text: claimText,
      reasoning: "Patent number was rejected before any lookup was attempted.",
      source_url: null,
    };
    return {
      toolResultText: JSON.stringify(result),
      citation: {
        patent_number: args.patentNumber,
        title: null,
        claim_ref: null,
        url: null,
        quote: claimText,
      },
    };
  }
  const patentNumber = patentValidation.normalized;
  const sourceUrl = `https://patents.google.com/patent/${patentNumber}`;

  const [patentLookup, resolved] = await Promise.all([
    getPatent(patentNumber),
    resolveCompound(compound),
  ]);

  const title = patentLookup.ok ? patentLookup.title : null;
  // Prefer the specific claim the attorney named, when we can find it;
  // fall back to the first claim on the patent (previous behavior) so
  // there's still something to cite when no claim number was given or the
  // named one isn't on this patent.
  const targetClaim = patentLookup.ok
    ? (claimNumber !== null && patentLookup.claims.find((c) => c.number === claimNumber)) ||
      patentLookup.claims[0]
    : undefined;
  const claimRef =
    targetClaim && typeof targetClaim.number !== "undefined" ? `Claim ${targetClaim.number}` : null;
  const claimText = patentLookup.ok
    ? (typeof targetClaim?.text === "string" && targetClaim.text) ||
      `[Patent ${patentNumber}: no claim text available yet.]`
    : `[Patent lookup failed: ${patentLookup.error}]`;

  // Only ask for a verdict once the compound resolved to a structure —
  // services/chem's /match requires a SMILES, and a failed resolution is
  // itself a reportable reason not to have a verdict.
  const matchResult = resolved.ok
    ? await matchCompound({ patentId: patentNumber, claimNumber, smiles: resolved.canonical_smiles })
    : null;

  const reasoningParts: string[] = [];
  if (!patentLookup.ok) reasoningParts.push(`Patent lookup: ${patentLookup.error}`);
  if (!resolved.ok) {
    reasoningParts.push(`Compound resolution: ${resolved.error}`);
    // Phase 4 ambiguity detection: two resolvers disagreed on what the
    // input means. The error text alone says "see candidates" — actually
    // include them, or that's a dead end for both the model and the
    // attorney reading its answer.
    if ("status" in resolved && resolved.status === "ambiguous") {
      const listed = resolved.candidates
        .map((c) => `${c.method} → ${c.canonical_smiles} (InChIKey ${c.inchikey})`)
        .join("; ");
      reasoningParts.push(`Candidates: ${listed}. Ask the attorney which one they meant.`);
    }
  }
  if (matchResult?.reasoning) reasoningParts.push(matchResult.reasoning);

  const result = {
    ok: patentLookup.ok,
    patent_number: patentNumber,
    compound,
    resolved_smiles: resolved.ok ? resolved.canonical_smiles : null,
    verdict: matchResult?.verdict ?? "indeterminate",
    claim_reference: claimRef,
    claim_text: claimText,
    reasoning: reasoningParts.join(" ") || "No structure comparison could be attempted.",
    // Phase 5b — per-R-group substituent values, when the scaffold gate
    // (5a) matched. Passed through as-is so the model can narrate specific
    // findings ("Cl at RC") instead of just the bottom-line verdict — see
    // routes/chat.ts's system prompt for how it's told to treat this.
    rgroups: matchResult?.rgroups ?? null,
    source_url: sourceUrl,
  };

  return {
    toolResultText: JSON.stringify(result),
    citation: {
      patent_number: patentNumber,
      title,
      claim_ref: claimRef,
      url: sourceUrl,
      quote: claimText,
    },
  };
}
