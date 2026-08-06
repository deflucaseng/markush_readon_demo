/**
 * Shared types for the "stream a chat turn" entry point. Originally this
 * directory also held a hand-rolled direct-Anthropic-SDK implementation
 * (`claude.ts`, per comments elsewhere referencing `streamClaude()`) as an
 * alternative to the LangGraph agent path. That implementation is gone —
 * lib/langchain/agent.ts is the only StreamChatParams consumer now — but
 * these types are still load-bearing: lib/langchain/agent.ts,
 * lib/tools/markushTool.ts, and routes/chat.ts all import from here.
 *
 * Keep this file to "what's actually referenced." If you're tempted to
 * flesh out a second provider path, that's a real feature, not a
 * reconstruction — design it fresh against what LangGraph's agent actually
 * needs today.
 */

export type LlmMessage = {
  role: "user" | "assistant";
  content: string;
};

export type ToolCallStartEvent = {
  id?: string;
  name: string;
  input: Record<string, unknown>;
};

export type StreamCallbacks = {
  onContentDelta?: (text: string) => void;
  onToolCallStart?: (call: ToolCallStartEvent) => void;
};

/** OpenAI-style function-tool schema — the shape MARKUSH_TOOLS is written in. */
export type OpenAIToolSchema = {
  type: "function";
  function: {
    name: string;
    description: string;
    parameters: Record<string, unknown>;
  };
};

export type StreamChatParams = {
  model: string;
  systemPrompt: string;
  messages: LlmMessage[];
  callbacks?: StreamCallbacks;
  /** Per-request API key overrides; falls back to server-side env vars. */
  apiKeys?: { claude?: string };
  abortSignal?: AbortSignal;
  /**
   * Intentionally unused by lib/langchain/agent.ts — it always exposes
   * exactly checkCompoundInGenusTool. Kept on the shared param type so a
   * caller-supplied tool list still type-checks; wire it up for real if a
   * second tool-execution path is ever added.
   */
  tools?: OpenAIToolSchema[];
  runTools?: boolean;
};

export type StreamChatResult = {
  fullText: string;
};
