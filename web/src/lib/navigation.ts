// Any origin works as the base: only whether a value stays on it matters.
const BASE = "http://callboard.local";

/**
 * Where to go after signing in, from a `?next=` query value.
 *
 * Only same-site paths are followed (`/board`, `/projects/abc?tab=x`). Anything that would leave the
 * site falls back: absolute URLs, `//host` and `/\host` (which browsers read as `//host`), or paths
 * with tabs and line breaks, which browsers strip. Following such values would turn the login page
 * into an open redirect.
 *
 * @param next - The raw `next` value, if any.
 * @param fallback - The path used when `next` is missing or not a same-site path.
 * @returns A path starting with a single `/`, with its query and fragment.
 */
export function safeNextPath(next: string | null | undefined, fallback = "/board"): string {
  if (!next || !next.startsWith("/")) return fallback;
  try {
    const url = new URL(next, BASE);
    return url.origin === BASE ? `${url.pathname}${url.search}${url.hash}` : fallback;
  } catch {
    return fallback;
  }
}
