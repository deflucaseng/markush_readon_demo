"use client";

import { useState } from "react";
import { PanelLeft, SquarePen } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { MikeIcon } from "@/app/components/chat/mike-icon";
import { cn } from "@/app/lib/utils";
import { APP_SURFACE_HOVER_CLASS } from "@/app/components/ui/liquid-surface";

interface AppSidebarProps {
    isOpen: boolean;
    onToggle: () => void;
}

// Narrowed-scope MVP: this app is a single chat surface (compound vs. patent
// genus), so the sidebar is just branding + a "new chat" action. There's no
// persisted chat history yet — see useMarkushChat.ts.
export function AppSidebar({ isOpen, onToggle }: AppSidebarProps) {
    const router = useRouter();
    const pathname = usePathname();
    const [shouldAnimate, setShouldAnimate] = useState(false);

    const handleToggle = () => {
        if (isOpen) setShouldAnimate(true);
        onToggle();
    };

    return (
        <>
            {isOpen && (
                <div
                    className="fixed inset-0 z-[98] bg-gray-300/20 md:hidden"
                    onClick={handleToggle}
                    aria-hidden="true"
                />
            )}
            <div
                className={cn(
                    isOpen
                        ? "w-64 h-[calc(100dvh-1rem)] md:h-[calc(100dvh-1.5rem)] bg-app-surface"
                        : "max-md:hidden w-14 md:h-[calc(100dvh-1.5rem)] md:bg-app-surface h-auto bg-transparent pointer-events-none md:pointer-events-auto",
                    "my-2 ml-2 mr-0 md:my-3 md:ml-3 md:mr-0 rounded-2xl border border-white/70 shadow-[0_-1px_6px_rgba(15,23,42,0.034),0_4px_9px_rgba(15,23,42,0.074),inset_0_1px_0_rgba(255,255,255,0.85)] backdrop-blur-2xl overflow-visible",
                    "flex flex-col transition-all duration-300 absolute md:relative z-[99]",
                )}
            >
                <div
                    className={`items-center justify-between px-2.5 py-3 ${
                        !isOpen ? "hidden md:flex" : "flex"
                    }`}
                >
                    {isOpen && (
                        <div className="px-2">
                            <Link
                                href="/assistant"
                                className="flex items-center gap-1.5 hover:opacity-80 transition-opacity"
                            >
                                <MikeIcon size={22} />
                                <span
                                    className={`text-2xl font-light font-serif ${
                                        shouldAnimate ? "sidebar-fade-in" : ""
                                    }`}
                                >
                                    Markush
                                </span>
                            </Link>
                        </div>
                    )}
                    <button
                        onClick={handleToggle}
                        className={cn(
                            "h-9 w-9 p-2.5 items-center flex transition-colors",
                            "rounded-md",
                            APP_SURFACE_HOVER_CLASS,
                        )}
                        title={isOpen ? "Close sidebar" : "Open sidebar"}
                    >
                        <PanelLeft className="h-4 w-4" />
                    </button>
                </div>

                <div className="py-0.5 px-2.5">
                    <button
                        onClick={() => router.push("/assistant")}
                        title={!isOpen ? "New chat" : ""}
                        className={cn(
                            "w-full h-9 flex items-center gap-3 px-2.5 py-2 rounded-md transition-colors text-left",
                            pathname === "/assistant"
                                ? "text-gray-900"
                                : `text-gray-700 ${APP_SURFACE_HOVER_CLASS}`,
                            !isOpen ? "hidden md:flex" : "flex",
                        )}
                    >
                        <SquarePen className="h-4 w-4 flex-shrink-0" />
                        {isOpen && (
                            <span
                                className={`text-sm font-medium ${
                                    shouldAnimate ? "sidebar-fade-in-2" : ""
                                }`}
                            >
                                New chat
                            </span>
                        )}
                    </button>
                </div>
            </div>
        </>
    );
}
