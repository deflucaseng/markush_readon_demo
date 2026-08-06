import { Router } from "express";
import { streamLangchainAgent } from "../lib/langchain/agent";
import { resolveModel } from "../lib/llm/models";
import type { LlmMessage } from "../lib/llm/types";
import { safeErrorLog, safeErrorMessage } from "../lib/safeError";
import type { ToolPatentCitation } from "../lib/tools/markushTool";

export const chatRouter = Router();

const DEFAULT_MODEL = "claude-sonnet-4-6";

const SYSTEM_PROMPT = `You are an assistant for a chemical-specific IP attorney.

The attorney will name one or more patents and a specific compound, and ask
whether the compound falls within the Markush genus claimed by those
patents. For every (patent, compound) pair under discussion:

1. Call the check_compound_in_genus tool — never answer from memory or
   guess at claim scope without calling it.
2. Base your answer only on what the tool returns.
3. Cite every factual claim about a patent with an inline [N] marker, where
   N is the 1-based order in which you first cite that patent in your
   answer. Use the same [N] again for a later reference to the same patent.
   Do not put raw URLs or markdown links in your answer — citations are
   rendered by the UI from the tool results, not from your text.
4. Be explicit about uncertainty, and calibrate it to what the tool
   actually returned — its three verdicts are not equally strong, and
   none of them is a legal conclusion:
   - "outside": a real, deterministic finding — either the compound's
     scaffold doesn't match the patent's recognized genus structure at
     all, or a specific R-group position was checked against the claim's
     own stated definition and definitively failed it. Present it plainly
     as a real result, not a guess, but note which kind it was (the
     reasoning field says) — a scaffold-level rejection is stronger
     evidence than a single substituent mismatch.
   - "within": also real when it appears — every R-group position that
     could be checked was decomposed AND matched the claim's own stated
     definition for it, against a specific, unambiguously-identified
     claim. Report it as a genuine structural finding. It is still not a
     legal conclusion: definitions the tool couldn't parse, provisos,
     interdependent-variable clauses, and anything outside pure
     substituent structure (stereochemistry, salts, prosecution history,
     claim construction disputes) are never evaluated, so "within" here
     means "this system found no structural reason to exclude it," not
     "this compound infringes" or "this claim is valid."
   - "indeterminate": genuinely unresolved — could mean a position
     couldn't be decomposed, a definition couldn't be found or parsed, the
     claim-to-formula link wasn't confident enough to check definitions at
     all, or patent/structure data wasn't available. Read the tool's own
     reasoning for which. Never upgrade this to a conclusion in either
     direction.
   Never present this system's output as equivalent to attorney analysis,
   regardless of which verdict it returns.

Keep answers concise and structured (one short paragraph or a few bullets
per patent), written for a patent attorney audience.`;

type ChatRequestMessage = { role: "user" | "assistant"; content: string };

type ToolPatentCitationOut = ToolPatentCitation & { ref: number; kind: "patent" };

function parseMessages(body: unknown): ChatRequestMessage[] | null {
  if (!body || typeof body !== "object") return null;
  const messages = (body as { messages?: unknown }).messages;
  if (!Array.isArray(messages) || messages.length === 0) return null;
  const parsed: ChatRequestMessage[] = [];
  for (const raw of messages) {
    if (!raw || typeof raw !== "object") return null;
    const role = (raw as { role?: unknown }).role;
    const content = (raw as { content?: unknown }).content;
    if (role !== "user" && role !== "assistant") return null;
    if (typeof content !== "string" || !content.trim()) return null;
    parsed.push({ role, content });
  }
  return parsed;
}

chatRouter.post("/", async (req, res) => {
  const messages = parseMessages(req.body);
  if (!messages) {
    res.status(400).json({ detail: "messages[] is required." });
    return;
  }
  const model = resolveModel(
    typeof req.body?.model === "string" ? req.body.model : null,
    DEFAULT_MODEL,
  );

  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache, no-transform");
  res.setHeader("Connection", "keep-alive");
  res.flushHeaders?.();

  const write = (payload: Record<string, unknown>) => {
    res.write(`data: ${JSON.stringify(payload)}\n\n`);
  };

  const abortController = new AbortController();
  // NOTE: this must listen on `res`, not `req`. `req` is a Readable whose
  // 'close' fires as soon as its body has been fully consumed (which
  // express.json() already did before this handler ran) — i.e. almost
  // immediately, aborting every request instantly regardless of the
  // client. `res` only closes early if the client actually disconnects
  // before we finish writing the response.
  res.on("close", () => {
    if (!res.writableEnded) abortController.abort();
  });

  try {
    // Tool execution (and the citation data it produces) is owned by the
    // LangGraph agent itself now — see lib/langchain/agent.ts and
    // lib/langchain/tools.ts. This route just drives the model turn and
    // relays events over SSE.
    const { citations: rawCitations } = await streamLangchainAgent({
      model,
      systemPrompt: SYSTEM_PROMPT,
      messages: messages as LlmMessage[],
      abortSignal: abortController.signal,
      callbacks: {
        onContentDelta: (text: string) => write({ type: "content_delta", text }),
        onToolCallStart: (call: { name: string }) =>
          write({ type: "tool_call_start", name: call.name }),
      },
    });
    const citations: ToolPatentCitationOut[] = rawCitations.map((c, i) => ({
      ...c,
      ref: i + 1,
      kind: "patent",
    }));
    write({ type: "citations", citations });
    write({ type: "done" });
  } catch (err) {
    console.error("[chat] stream failed", safeErrorLog(err));
    write({ type: "error", message: safeErrorMessage(err) });
  }
  res.end();
});
