import "server-only";
import { DEFAULT_MODEL_LIST } from "./assistant-models";

export const API_URL = process.env.API_URL || "http://127.0.0.1:8100";
export const OLLAMA_BASE_URL = process.env.OLLAMA_BASE_URL || "https://ollama.com/v1";
export const DEFAULT_MODEL = (process.env.ASSISTANT_MODEL || "kimi-k3").trim();

/** Allowed models: ASSISTANT_MODELS (comma list) or the built-in list; the default model always comes first. */
export const ALLOWED_MODELS: string[] = (() => {
  const raw = (process.env.ASSISTANT_MODELS || "").split(",").map((s) => s.trim()).filter(Boolean);
  const list = raw.length ? raw : DEFAULT_MODEL_LIST;
  return [DEFAULT_MODEL, ...list.filter((m) => m !== DEFAULT_MODEL)];
})();

/** The signed-in user (via the API session cookie), or null. */
export async function currentUser(req: Request): Promise<{ id: string } | null> {
  const cookie = req.headers.get("cookie") || "";
  const r = await fetch(`${API_URL}/api/me`, { headers: { cookie, accept: "application/json" }, cache: "no-store" }).catch(() => null);
  return r && r.ok ? ((await r.json()) as { id: string }) : null;
}

let cache: { at: number; ids: Set<string> | null } = { at: 0, ids: null };

/** Model ids Ollama currently offers for this key (cached 10 min); null if Ollama can't be reached. */
export async function availableModels(): Promise<Set<string> | null> {
  if (Date.now() - cache.at < 10 * 60_000) return cache.ids;
  let ids: Set<string> | null = null;
  try {
    const r = await fetch(`${OLLAMA_BASE_URL}/models`, {
      headers: { Authorization: `Bearer ${process.env.OLLAMA_API_KEY ?? ""}` },
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    if (r.ok) ids = new Set(((await r.json()).data as { id: string }[]).map((m) => m.id));
  } catch {
    /* keep null: offer the configured list unfiltered */
  }
  cache = { at: Date.now(), ids };
  return ids;
}
