/**
 * Patent-number validation, shared by every place a model-supplied string
 * is about to be forwarded to a fetcher/subprocess/HTTP call (Phase 0 of
 * todo.md: "never pass model-supplied strings to a fetcher or subprocess
 * unvalidated"). The model chooses this string from free-form user text —
 * treat it the same as any other untrusted input.
 *
 * Deliberately permissive across offices (US/EP/WO/JP/CN/KR/...) rather
 * than US-only: the app already talks about "patent number(s)" generically
 * in todo.md's stated goal. What this rejects is *shape* garbage — path
 * traversal, shell metacharacters, multi-line input, anything that isn't
 * recognizable as "office code + number + optional kind code" — not
 * "is this a real, currently-issued patent." That check happens downstream
 * (the lookup itself fails honestly if the number doesn't resolve).
 */

// Office/country code (2 letters, or "WO" for PCT — already 2 letters, kept
// as its own alternative for readability) + 4-13 digits (covers old short
// numbers through modern long ones, plus WO's year-prefixed numbers) +
// optional kind code (1-2 letters, optional trailing digit, e.g. B2, A1,
// U, S1). No spaces, commas, or punctuation — normalize() strips those
// before this ever runs.
const PATENT_NUMBER_SHAPE_RE = /^[A-Z]{2}\d{4,13}[A-Z]{0,2}\d{0,2}$/;

const MAX_LENGTH = 32;

/** 'US 10,123,456 B2' / 'us-10123456-b2' -> 'US10123456B2'. */
export function normalizePatentNumber(raw: string): string {
  return raw
    .trim()
    .toUpperCase()
    .replace(/[\s,./_-]/g, "")
    .slice(0, MAX_LENGTH);
}

export function isValidPatentNumberShape(normalized: string): boolean {
  return normalized.length > 0 && normalized.length <= MAX_LENGTH && PATENT_NUMBER_SHAPE_RE.test(normalized);
}

export type PatentNumberValidation =
  | { ok: true; normalized: string }
  | { ok: false; error: string };

/** Normalize + validate in one call — the entry point every caller should use. */
export function validatePatentNumber(raw: string): PatentNumberValidation {
  const normalized = normalizePatentNumber(raw);
  if (!isValidPatentNumberShape(normalized)) {
    return {
      ok: false,
      error:
        `'${raw}' doesn't look like a patent number (expected an office code ` +
        `plus digits, e.g. 'US10123456B2' or 'WO2020123456A1').`,
    };
  }
  return { ok: true, normalized };
}
