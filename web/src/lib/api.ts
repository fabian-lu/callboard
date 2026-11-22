// Tiny fetch wrapper. Same-origin: Next rewrites /api/* to the FastAPI service, so the session cookie flows.

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

type Init = Omit<RequestInit, "body"> & { json?: unknown };

export async function api<T = unknown>(path: string, init: Init = {}): Promise<T> {
  const method = (init.method || (init.json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json", ...(init.headers as Record<string, string>) };
  let body: string | undefined;
  if (method !== "GET" && method !== "HEAD") {
    headers["Content-Type"] = "application/json"; // the API's CSRF guard requires JSON on every write
    body = JSON.stringify(init.json ?? {});
  }
  const res = await fetch(path, { ...init, method, headers, body, credentials: "include" });
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* not json */
    }
    const msg =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail) && detail[0]?.msg
          ? String(detail[0].msg)
          : res.status === 429
            ? "Too many requests. Please wait a moment."
            : `Request failed (${res.status})`;
    throw new ApiError(res.status, msg, detail);
  }
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("json") ? res.json() : res.text()) as Promise<T>;
}

export const fetcher = <T,>(path: string) => api<T>(path);

/** For SWR: 401 → null instead of throwing. */
export const optionalFetcher = async <T,>(path: string): Promise<T | null> => {
  try {
    return await api<T>(path);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
};
