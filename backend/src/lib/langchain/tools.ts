import { DynamicStructuredTool } from "@langchain/core/tools";
import {
  MARKUSH_TOOLS,
  runCheckCompoundInGenus,
  type ToolPatentCitation,
} from "../tools/markushTool";

/**
 * LangChain tool wrapper around the shared `runCheckCompoundInGenus` domain
 * function (src/lib/tools/markushTool.ts). Reuses the exact same JSON
 * Schema as `MARKUSH_TOOLS` (the direct-Anthropic-SDK path in ../llm) —
 * one schema, two adapters, same source of truth.
 *
 * Built via `new DynamicStructuredTool(...)` rather than the `tool()`
 * helper: `tool()`'s overload set (it type-checks against both zod v3 and
 * zod v4 schema shapes) blows tsc's type-instantiation recursion limit
 * here (TS2589, and once, mid-debugging, an outright OOM) under
 * `strict: true`, as installed (@langchain/core 0.3.80). The class
 * constructor has no such overload set, so passing a plain JSON Schema
 * object (LangChain accepts either Zod or JSON Schema — it just skips
 * client-side input validation for the latter, per its own docs comment
 * on DynamicStructuredTool) sidesteps the problem entirely rather than
 * suppressing it.
 *
 * `responseFormat: "content_and_artifact"` lets `func` return
 * `[content, artifact]`: `content` is the plain-text/JSON string that goes
 * into the model's message history (what the model reasons over), while
 * `artifact` rides along on the resulting ToolMessage without being sent
 * to the model — that's how the structured citation gets back out to
 * agent.ts's caller without stuffing it into the model's context.
 */
export const checkCompoundInGenusTool = new DynamicStructuredTool({
  name: "check_compound_in_genus",
  description: MARKUSH_TOOLS[0].function.description,
  schema: MARKUSH_TOOLS[0].function.parameters,
  responseFormat: "content_and_artifact",
  func: async (rawInput: unknown): Promise<[string, ToolPatentCitation]> => {
    // JSON Schema input isn't validated for us (see the class doc comment
    // above) — parse defensively rather than trusting the shape.
    const input = (rawInput ?? {}) as { patent_number?: unknown; compound?: unknown; claim_number?: unknown };
    const patentNumber = typeof input.patent_number === "string" ? input.patent_number : "";
    const compound = typeof input.compound === "string" ? input.compound : "";
    const claimNumber = typeof input.claim_number === "number" ? input.claim_number : null;
    const { toolResultText, citation } = await runCheckCompoundInGenus({
      patentNumber,
      compound,
      claimNumber,
    });
    return [toolResultText, citation];
  },
});
