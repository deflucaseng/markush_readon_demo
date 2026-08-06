import { ChatAnthropic } from "@langchain/anthropic";
import { AIMessage, HumanMessage, SystemMessage, ToolMessage } from "@langchain/core/messages";
import type { AIMessageChunk, BaseMessage } from "@langchain/core/messages";
import { createReactAgent } from "@langchain/langgraph/prebuilt";
import type { StreamChatParams, StreamChatResult } from "../llm/types";
import type { ToolPatentCitation } from "../tools/markushTool";
import { checkCompoundInGenusTool } from "./tools";

export type LangchainAgentResult = StreamChatResult & {
  citations: ToolPatentCitation[];
};

const MAX_TOKENS = 16384;

/**
 * Same entry-point shape as streamClaude() (../llm/claude.ts) — takes the
 * shared StreamChatParams and drives StreamCallbacks — but the tool-calling
 * loop is owned by a LangGraph ReAct agent instead of a hand-rolled
 * Anthropic-SDK loop. `params.tools` / `params.runTools` are intentionally
 * ignored: this agent always exposes exactly checkCompoundInGenusTool,
 * since it's the only tool this app has. Swap that import for a list if
 * you add more.
 */
export async function streamLangchainAgent(
  params: StreamChatParams,
): Promise<LangchainAgentResult> {
  const { model, systemPrompt, callbacks = {}, apiKeys, abortSignal } = params;

  const llm = new ChatAnthropic({
    model,
    apiKey: apiKeys?.claude?.trim() || process.env.ANTHROPIC_API_KEY,
    maxTokens: MAX_TOKENS,
    // @langchain/anthropic (0.3.34, as installed) defaults topP to an
    // internal "unset" sentinel of -1 and forwards it to the API
    // unfiltered outside the extended-thinking branch ("top_p cannot be
    // set to -1 for this model"). It only lets `topP: null` clear that
    // back to `undefined` for a hardcoded allowlist of model-name
    // substrings (opus-4-1 / sonnet-4-5 / haiku-4-5) — claude-sonnet-4-6
    // here isn't on it, so `null` is silently ignored and -1 stays. So
    // instead: give topP a real, harmless value (1 = consider the full
    // nucleus, i.e. no-op), and explicitly null out temperature instead
    // (temperature's null-clearing check, unlike topP's, isn't
    // model-gated) — the API rejects sending both temperature and top_p
    // together, and only one of the two library-default fields can
    // actually be unset for this model. Confirmed against a live call;
    // re-check if you bump this dependency.
    temperature: null,
    topP: 1,
  });

  const agent = createReactAgent({
    llm,
    tools: [checkCompoundInGenusTool],
  });

  // Prepend the system prompt as a normal message rather than passing it
  // through createReactAgent's own system-prompt option — that option's
  // name has changed across @langchain/langgraph versions
  // (messageModifier -> stateModifier -> prompt), while a leading
  // SystemMessage in the state's message list is the one shape every
  // version accepts the same way.
  const history: BaseMessage[] = [
    new SystemMessage(systemPrompt),
    ...params.messages.map((m) =>
      m.role === "user" ? new HumanMessage(m.content) : new AIMessage(m.content),
    ),
  ];

  let fullText = "";
  const citations: ToolPatentCitation[] = [];
  const seenToolRunIds = new Set<string>();

  const eventStream = agent.streamEvents(
    { messages: history },
    { version: "v2", signal: abortSignal },
  );

  for await (const event of eventStream) {
    switch (event.event) {
      case "on_chat_model_stream": {
        const chunk = event.data?.chunk as AIMessageChunk | undefined;
        const text = extractText(chunk?.content);
        if (text) {
          fullText += text;
          callbacks.onContentDelta?.(text);
        }
        break;
      }
      case "on_tool_start": {
        if (!seenToolRunIds.has(event.run_id)) {
          seenToolRunIds.add(event.run_id);
          callbacks.onToolCallStart?.({
            id: event.run_id,
            name: event.name,
            input: (event.data?.input as Record<string, unknown>) ?? {},
          });
        }
        break;
      }
      case "on_tool_end": {
        const artifact = extractArtifact(event.data?.output);
        if (artifact) citations.push(artifact);
        break;
      }
      default:
        break;
    }
  }

  return { fullText, citations };
}

function extractText(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .filter(
        (block): block is { type: string; text?: string } =>
          !!block && typeof block === "object",
      )
      .filter((block) => block.type === "text" && typeof block.text === "string")
      .map((block) => block.text as string)
      .join("");
  }
  return "";
}

// Defensive across LangGraph/LangChain versions: the on_tool_end payload
// may be the wrapped ToolMessage, the raw [content, artifact] tuple the
// tool function returned, or a plain object carrying `.artifact` —
// depending on version, whether it's wrapped before or after the event
// fires differs.
function extractArtifact(output: unknown): ToolPatentCitation | null {
  if (output instanceof ToolMessage) {
    return (output.artifact as ToolPatentCitation | undefined) ?? null;
  }
  if (Array.isArray(output) && output.length === 2) {
    return (output[1] as ToolPatentCitation | undefined) ?? null;
  }
  if (output && typeof output === "object" && "artifact" in output) {
    return (output as { artifact?: ToolPatentCitation }).artifact ?? null;
  }
  return null;
}
