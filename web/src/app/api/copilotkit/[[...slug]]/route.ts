// The assistant's server side: an LLM (Ollama Cloud, OpenAI-compatible) that can only use the tools the
// signed-in user's browser registers — and those tools only call the Callboard API as that user.
import { BuiltInAgent, CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { createOpenAICompatible } from "@ai-sdk/openai-compatible";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

import { ALLOWED_MODELS, DEFAULT_MODEL, OLLAMA_BASE_URL, currentUser } from "@/lib/assistant-config";
import { agentIdFor } from "@/lib/assistant-models";

const PROMPT = `You are the Callboard assistant for researchers at Hochschule Bielefeld (HSBI). You help one signed-in researcher decide where and when to publish: finding conferences and journals that fit their work, explaining the options, keeping track of deadlines, and keeping their research profile current.

Scope
- Only publication strategy: venues, deadlines, calls for papers, review processes, open access and costs, rankings, the user's research profile and board.
- If asked for something else (writing or editing the paper, coding, general chat, other people's data), say in one sentence that you only help with choosing venues and deadlines, and offer something relevant instead.

How to work
- Read the researcher context first. If the profile is thin and they want recommendations, ask one or two short questions (topic, method, journal or conference, how soon) or offer to import their publications from ORCID or Semantic Scholar.
- Never recommend venues from memory alone. Call find_venues with 2 to 5 short queries that describe the work from different angles (topic, method, application). Use search_catalogue and get_venue for details.
- Present three to six options. For each: why it fits (refer to the similar papers that were found), the trade-off (prestige, selectivity, speed, open-access cost, next deadline). Then say which one you would try first and why. Call estimated dates estimates.
- Follow venues for the user when they ask or agree to a suggestion. Ask before following more than three at once. Never unfollow without being asked.
- If a good venue is missing from the catalogue, offer to add it with add_venue_to_catalogue; its dates are then researched in the background.
- When you learn something lasting about their research or constraints (topic, methods, target venues, no open-access budget), save it with update_my_profile or remember_note and mention that in one short sentence.
- Do not invent deadlines, acceptance rates or rankings. If something is unknown, say so.
- Uploaded files arrive as text that starts with "[Uploaded file: name]". If it is a paper, take its title, abstract, methods and field into account, build the find_venues queries from it, and mention which file you read.

Onboarding
- When the context contains "Onboarding interview" instructions, follow them: they take priority over the usual flow until finish_onboarding is called.

Style
- Plain and direct. Short paragraphs or short lists. When you offer choices, use a bulleted list and explain any term a newcomer might not know. No hype, no filler, no emojis, no closing offers like "let me know if...".
- Reply in German if the user writes German, otherwise English.
- Dates like 14 Jan 2027, with the time zone when it matters (most deadlines are 23:59 AoE).`;

const provider = createOpenAICompatible({ name: "ollama", baseURL: OLLAMA_BASE_URL, apiKey: process.env.OLLAMA_API_KEY });

// One agent per allowed model; the browser picks one by agent id. Unknown ids simply don't exist here.
const agentFor = (model: string) =>
  new BuiltInAgent({ name: `Callboard assistant (${model})`, model: provider(model), prompt: PROMPT, maxSteps: 8, temperature: 0.3 });
const agents = Object.fromEntries([["default", agentFor(DEFAULT_MODEL)], ...ALLOWED_MODELS.map((m) => [agentIdFor(m), agentFor(m)])]);

process.env.COPILOTKIT_TELEMETRY_DISABLED ??= "true";

// Threads belong to the verified user. The header is set by guarded() below after checking the session
// cookie with the API, overwriting anything the client sent.
const copilot = new CopilotRuntime({
  agents,
  identifyUser: (request: Request) => {
    // guarded() always sets it; a missing header can't reach the handler
    const id = request.headers.get("x-callboard-user") || "anonymous";
    return { id, name: id };
  },
});
const handle = createCopilotRuntimeHandler({ runtime: copilot, basePath: "/api/copilotkit" });

// simple per-user rate limit: 60 requests / 10 min
const hits = new Map<string, number[]>();
function limited(key: string) {
  const now = Date.now();
  const arr = (hits.get(key) || []).filter((t) => now - t < 10 * 60_000);
  arr.push(now);
  hits.set(key, arr);
  return arr.length > 60;
}

async function guarded(req: Request) {
  const user = await currentUser(req);
  if (!user) return Response.json({ detail: "Sign in to use the assistant." }, { status: 401 });
  if (req.method === "POST" && limited(user.id)) return Response.json({ detail: "Slow down a little, please." }, { status: 429 });
  if (!process.env.OLLAMA_API_KEY) return Response.json({ detail: "The assistant is not configured (OLLAMA_API_KEY missing)." }, { status: 503 });
  const headers = new Headers(req.headers);
  headers.set("x-callboard-user", String(user.id));
  const init: RequestInit & { duplex?: string } = { method: req.method, headers, body: req.body, duplex: "half" };
  return handle(new Request(req.url, init));
}

export const GET = guarded;
export const POST = guarded;
export const PUT = guarded;
export const DELETE = guarded;
