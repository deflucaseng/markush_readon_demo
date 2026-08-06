"use client";

// Narrowed-scope MVP: single local user, no auth/session provider needed.
export function Providers({ children }: { children: React.ReactNode }) {
    return <>{children}</>;
}
