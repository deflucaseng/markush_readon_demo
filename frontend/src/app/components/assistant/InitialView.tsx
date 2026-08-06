"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MikeIcon } from "@/app/components/chat/mike-icon";
import { ChatInput } from "./ChatInput";
import type { Message } from "../shared/types";

interface InitialViewProps {
    onSubmit: (message: Message) => void;
}

const ICON_SIZE = 30;
const GAP = 12; // gap-4 = 1rem = 16px

export function InitialView({ onSubmit }: InitialViewProps) {
    const [loaded, setLoaded] = useState(false);
    const [iconOffset, setIconOffset] = useState(0);
    const [textOffset, setTextOffset] = useState(0);
    const textRef = useRef<HTMLHeadingElement>(null);

    useLayoutEffect(() => {
        if (!textRef.current) return;
        const h1Width = textRef.current.offsetWidth;
        setIconOffset((h1Width + GAP) / 2);
        setTextOffset((ICON_SIZE + GAP) / 2);
    }, []);

    useEffect(() => {
        if (!iconOffset) return;
        const t = setTimeout(() => setLoaded(true), 100);
        return () => clearTimeout(t);
    }, [iconOffset]);

    return (
        <div className="grid h-full w-full grid-rows-[minmax(0,1fr)_auto_minmax(0,1fr)] px-6">
            <div className="flex min-h-0 items-end justify-center pb-6">
                <div className="relative h-10 w-full max-w-4xl px-0 xl:px-8">
                    <div
                        className="absolute h-[30px] w-[30px]"
                        style={{
                            left: "50%",
                            top: "50%",
                            transform: loaded
                                ? `translate(calc(-50% - ${iconOffset}px), -50%)`
                                : "translate(-50%, -50%)",
                            transition:
                                "transform 900ms cubic-bezier(0.25, 0.46, 0.45, 0.94)",
                        }}
                    >
                        <MikeIcon size={ICON_SIZE} />
                    </div>
                    <h1
                        ref={textRef}
                        className="absolute text-4xl font-serif font-light text-gray-900 whitespace-nowrap"
                        style={{
                            left: "50%",
                            top: "50%",
                            transform: loaded
                                ? `translate(calc(-50% + ${textOffset}px), -50%)`
                                : "translate(-50%, -50%)",
                            opacity: loaded ? 1 : 0,
                            transition:
                                "transform 900ms cubic-bezier(0.25, 0.46, 0.45, 0.94), opacity 800ms ease-in-out 300ms",
                        }}
                    >
                        Compound vs. genus
                    </h1>
                </div>
            </div>

            <div className="w-full max-w-4xl justify-self-center px-0 xl:px-8">
                <ChatInput onSubmit={onSubmit} onCancel={() => {}} isLoading={false} />
            </div>

            <div className="min-h-0 w-full max-w-4xl justify-self-center px-0 pt-1 xl:px-8">
                <div className="text-center">
                    <p className="text-xs py-2 mb-3 text-gray-500">
                        AI can make mistakes. Answers are not legal advice.
                    </p>
                    <p className="text-xs text-gray-400">
                        e.g. &ldquo;Does 2-phenylacetamide fall within the genus
                        claimed by US 10,123,456 and US 9,876,543?&rdquo;
                    </p>
                </div>
            </div>
        </div>
    );
}
