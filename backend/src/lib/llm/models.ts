/**
 * Client picks the model per-request (routes/chat.ts reads `req.body.model`
 * straight off an unauthenticated single-user endpoint — see app.ts's CORS
 * comment). resolveModel() is the only gate between that string and the
 * Anthropic SDK call: not a security boundary, just a sanity check so a
 * garbage/empty value falls back to a known-good default instead of
 * producing a confusing API error downstream.
 *
 * Deliberately NOT a hardcoded allowlist of specific model IDs — see
 * lib/langchain/agent.ts's topP comment for a live example of a hardcoded
 * model-name allowlist going stale the moment a new model ships. A shape
 * check is the stable invariant; the exact set of valid Claude model
 * strings is not something this file should be tracking.
 */
const CLAUDE_MODEL_SHAPE_RE = /^claude-[a-z0-9]+(?:-[a-z0-9]+)*$/;

export function resolveModel(requested: string | null | undefined, fallback: string): string {
  const trimmed = requested?.trim();
  if (trimmed && CLAUDE_MODEL_SHAPE_RE.test(trimmed)) return trimmed;
  return fallback;
}
