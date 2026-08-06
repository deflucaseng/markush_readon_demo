// This app no longer fetches/renders .docx bytes (document editing is out of
// scope for the narrowed MVP — see ChatView's edit-resolve handlers, which
// are unreachable since the backend never emits doc_edited events). The
// cache + invalidation function are kept because ChatView still calls
// invalidateDocxBytes from that dead-but-harmless code path.

const bytesCache = new Map<string, ArrayBuffer>();

/**
 * Evict cache entries for a given document. Pass a versionId to scope
 * eviction; omit to clear every cached version for that document.
 */
export function invalidateDocxBytes(
    documentId: string,
    versionId?: string | null,
): void {
    if (versionId !== undefined) {
        for (const key of Array.from(bytesCache.keys())) {
            if (key.startsWith(`${documentId}:${versionId ?? ""}:`)) {
                bytesCache.delete(key);
            }
        }
        return;
    }
    for (const key of Array.from(bytesCache.keys())) {
        if (key.startsWith(`${documentId}:`)) bytesCache.delete(key);
    }
}
