"use client";

import {
    useState,
    useRef,
    forwardRef,
    useImperativeHandle,
} from "react";
import { ArrowRight, Square } from "lucide-react";
import type { Message } from "../shared/types";
import { cn } from "@/app/lib/utils";

// Placeholder for future imperative controls (e.g. focusing the input from
// a parent). Empty for now — ChatView holds a ref to this component but
// doesn't call anything on it yet.
export type ChatInputHandle = Record<string, never>;

interface Props {
    onSubmit: (message: Message) => void;
    onCancel: () => void;
    isLoading: boolean;
}

export const ChatInput = forwardRef<ChatInputHandle, Props>(function ChatInput(
    { onSubmit, onCancel, isLoading }: Props,
    ref,
) {
    const [value, setValue] = useState("");
    const textareaRef = useRef<HTMLTextAreaElement>(null);

    useImperativeHandle(ref, () => ({}));

    const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
        setValue(e.target.value);
        const el = e.target;
        el.style.height = "auto";
        el.style.height = `${el.scrollHeight}px`;
    };

    const submitMessage = () => {
        const query = value.trim();
        if (!query || isLoading) return;
        setValue("");
        if (textareaRef.current) {
            textareaRef.current.style.height = "auto";
        }
        onSubmit({ role: "user", content: query });
    };

    const handleActionClick = () => {
        if (isLoading) {
            onCancel();
        } else {
            submitMessage();
        }
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submitMessage();
        }
    };

    return (
        <div className="relative w-full">
            <div className="rounded-[18px] border border-white/65 bg-white/60 shadow-[0_4px_10px_rgba(15,23,42,0.12),inset_0_1px_0_rgba(255,255,255,0.85),inset_0_-6px_14px_rgba(255,255,255,0.18)] backdrop-blur-2xl md:rounded-[22px]">
                <div className="px-4 pt-4">
                    <textarea
                        ref={textareaRef}
                        rows={1}
                        placeholder="Name a patent (or a few) and a compound..."
                        value={value}
                        onChange={handleChange}
                        onKeyDown={handleKeyDown}
                        className="w-full resize-none text-sm overflow-hidden border-0 text-base p-0 bg-transparent outline-none placeholder:text-gray-400 leading-6 max-h-48"
                    />
                </div>

                <div className="flex items-center justify-end p-2 md:p-2.5">
                    <button
                        type="button"
                        className={cn(
                            "relative bg-gradient-to-b from-neutral-700 to-black text-white rounded-[10px] h-8 w-8 flex items-center justify-center cursor-pointer disabled:cursor-default disabled:from-neutral-600 disabled:to-black backdrop-blur-xl border border-white/30 active:enabled:scale-95 transition-all duration-150",
                            "shadow-[0_5px_14px_rgba(15,23,42,0.18),inset_0_1px_0_rgba(255,255,255,0.24)]",
                        )}
                        onClick={handleActionClick}
                        disabled={!isLoading && !value.trim()}
                    >
                        {isLoading ? (
                            <Square
                                className="h-4 w-4"
                                fill="currentColor"
                                strokeWidth={0}
                            />
                        ) : (
                            <ArrowRight className="h-4 w-4" />
                        )}
                    </button>
                </div>
            </div>
        </div>
    );
});
