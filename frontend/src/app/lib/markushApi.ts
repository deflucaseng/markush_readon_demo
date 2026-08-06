// Minimal SSE client for the stripped-down backend's single endpoint
// (POST /chat). No auth, no persistence — see backend/src/routes/chat.ts.

export type ChatRole = "user" | "assistant";

export type RawPatentCitation = {
    ref: number;
    kind: "patent";
    patent_number: string;
    title: string | null;
    claim_ref: string | null;
    url: string | null;
    quote: string;
};

export type MarkushChatEvent =
    | { type: "content_delta"; text: string }
    | { type: "tool_call_start"; name: string }
    | { type: "citations"; citations: RawPatentCitation[] }
    | { type: "done" }
    | { type: "error"; message: string };

const API_BASE_URL =
    process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:3001";

/**
 * Streams a chat turn from the backend, invoking `onEvent` for each SSE
 * frame as it arrives. Resolves once the stream ends (whether via a "done"
 * event or the connection closing).
 */
export async function streamMarkushChat(
    messages: { role: ChatRole; content: string }[],
    onEvent: (event: MarkushChatEvent) => void,
    signal?: AbortSignal,
): Promise<void> {
    const res = await fetch(`${API_BASE_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages }),
        signal,
    });

    if (!res.ok || !res.body) {
        const detail = await res.text().catch(() => "");
        let message = detail;
        try {
            message = JSON.parse(detail).detail ?? detail;
        } catch {
            // not JSON — use the raw text
        }
        throw new Error(message || `Request failed (${res.status})`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let separatorIndex: number;
        while ((separatorIndex = buffer.indexOf("\n\n")) !== -1) {
            const frame = buffer.slice(0, separatorIndex);
            buffer = buffer.slice(separatorIndex + 2);
            const dataLine = frame
                .split("\n")
                .find((line) => line.startsWith("data: "));
            if (!dataLine) continue;
            try {
                onEvent(JSON.parse(dataLine.slice(6)) as MarkushChatEvent);
            } catch {
                // Malformed frame — skip it rather than killing the stream.
            }
        }
    }
}
