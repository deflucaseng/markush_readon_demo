"use client";

import { useCallback, useRef, useState } from "react";
import { streamMarkushChat } from "@/app/lib/markushApi";
import type { AssistantEvent, Citation, Message } from "@/app/components/shared/types";

/**
 * Drives the single chat surface against the stripped-down backend. This is
 * deliberately dumb: no persistence, no chat history, one in-memory
 * conversation per page load. Swap in a real persisted-chat hook once the
 * backend grows a database.
 */
export function useMarkushChat() {
    const [messages, setMessages] = useState<Message[]>([]);
    const [isResponseLoading, setIsResponseLoading] = useState(false);
    const abortRef = useRef<AbortController | null>(null);
    const chatIdRef = useRef<string>(
        typeof crypto !== "undefined" && "randomUUID" in crypto
            ? crypto.randomUUID()
            : `chat-${Date.now()}`,
    );

    const updateLastAssistant = useCallback(
        (updater: (msg: Message) => Message) => {
            setMessages((prev) => {
                if (prev.length === 0) return prev;
                const lastIdx = prev.length - 1;
                if (prev[lastIdx].role !== "assistant") return prev;
                const next = prev.slice();
                next[lastIdx] = updater(next[lastIdx]);
                return next;
            });
        },
        [],
    );

    const appendEvent = useCallback(
        (event: AssistantEvent) => {
            updateLastAssistant((msg) => ({
                ...msg,
                events: [...(msg.events ?? []), event],
            }));
        },
        [updateLastAssistant],
    );

    const handleChat = useCallback(
        async (message: Message): Promise<string | null> => {
            const history = [...messages, message].map((m) => ({
                role: m.role,
                content: m.content,
            }));

            setMessages((prev) => [
                ...prev,
                { role: "user", content: message.content },
                { role: "assistant", content: "", events: [] },
            ]);
            setIsResponseLoading(true);

            const controller = new AbortController();
            abortRef.current = controller;

            try {
                await streamMarkushChat(
                    history,
                    (event) => {
                        if (event.type === "content_delta") {
                            updateLastAssistant((msg) => {
                                const events = [...(msg.events ?? [])];
                                const last = events[events.length - 1];
                                if (last?.type === "content") {
                                    events[events.length - 1] = {
                                        ...last,
                                        text: last.text + event.text,
                                        isStreaming: true,
                                    };
                                } else {
                                    events.push({
                                        type: "content",
                                        text: event.text,
                                        isStreaming: true,
                                    });
                                }
                                return {
                                    ...msg,
                                    content: msg.content + event.text,
                                    events,
                                };
                            });
                        } else if (event.type === "tool_call_start") {
                            appendEvent({
                                type: "tool_call_start",
                                name: event.name,
                            });
                        } else if (event.type === "citations") {
                            const citations: Citation[] = event.citations.map(
                                (c) => ({
                                    type: "citation_data",
                                    kind: "patent",
                                    ref: c.ref,
                                    patent_number: c.patent_number,
                                    title: c.title,
                                    claim_ref: c.claim_ref,
                                    url: c.url,
                                    quote: c.quote,
                                }),
                            );
                            updateLastAssistant((msg) => ({
                                ...msg,
                                citations,
                                citationStatus: "final",
                            }));
                        } else if (event.type === "error") {
                            updateLastAssistant((msg) => ({
                                ...msg,
                                error: event.message,
                            }));
                        }
                    },
                    controller.signal,
                );
            } catch (err) {
                if (!controller.signal.aborted) {
                    updateLastAssistant((msg) => ({
                        ...msg,
                        error:
                            err instanceof Error
                                ? err.message
                                : "Something went wrong.",
                    }));
                }
            } finally {
                updateLastAssistant((msg) => ({
                    ...msg,
                    events: (msg.events ?? []).map((e) =>
                        e.type === "content" ? { ...e, isStreaming: false } : e,
                    ),
                }));
                setIsResponseLoading(false);
                abortRef.current = null;
            }

            return chatIdRef.current;
        },
        [messages, updateLastAssistant, appendEvent],
    );

    const cancel = useCallback(() => {
        abortRef.current?.abort();
    }, []);

    return {
        messages,
        isResponseLoading,
        handleChat,
        cancel,
        chatId: chatIdRef.current,
    };
}
