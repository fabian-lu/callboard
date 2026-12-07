// Stream large base64 PDF uploads directly to FastAPI without hitting Next's 10 MB rewrite buffer.
import { API_URL } from "@/lib/assistant-config";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const headers = new Headers();
  headers.set("content-type", req.headers.get("content-type") || "application/json");
  headers.set("accept", "application/json");
  const cookie = req.headers.get("cookie");
  if (cookie) headers.set("cookie", cookie);
  const origin = req.headers.get("origin");
  if (origin) headers.set("origin", origin);

  const init: RequestInit & { duplex?: string } = {
    method: "POST",
    headers,
    body: req.body,
    duplex: "half",
  };
  const upstream = await fetch(`${API_URL}/api/me/extract-text`, init);
  return new Response(upstream.body, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") || "application/json" },
  });
}
