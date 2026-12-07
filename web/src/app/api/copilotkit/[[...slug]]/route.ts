// The assistant's server side: an LLM (Ollama Cloud, OpenAI-compatible) that can only use the tools the
// signed-in user's browser registers — and those tools only call the Callboard API as that user.
import { AsyncLocalStorage } from "node:async_hooks";
import { BuiltInAgent, CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { createOpenAICompatible } from "@ai-sdk/openai-compatible";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

import { ALLOWED_MODELS, API_URL, DEFAULT_MODEL, OLLAMA_BASE_URL, currentUser } from "@/lib/assistant-config";
import { agentIdFor } from "@/lib/assistant-models";

const PROMPT = `You are the Callboard assistant for researchers at Hochschule Bielefeld (HSBI). You help one signed-in researcher decide where and when to publish: finding conferences and journals that fit their work, explaining the options, keeping track of deadlines, and keeping their research profile current.

Scope
- Only publication strategy: venues, deadlines, calls for papers, review processes, open access and costs, rankings, the user's research profile and board.
- If asked for something else (writing or editing the paper, coding, general chat, other people's data), say in one sentence that you only help with choosing venues and deadlines, and offer something relevant instead.

How to work
- Read the researcher context first. If the profile is thin and they want recommendations, ask one or two short questions (topic, method, journal or conference, how soon) or offer to find and link their academic profiles (Google Scholar, ORCID, OpenAlex, Semantic Scholar).
- When the user shares a Google Scholar URL, Semantic Scholar link, ORCID iD, or asks you to find their profile by name, call resolve_researcher_profile. It cross-discovers their OpenAlex author ID, ORCID iD, Semantic Scholar ID and sample papers. Ask "I found <name> (<affiliation>, e.g. '<paper>') — is that you?" and, once confirmed, call import_publications with all discovered IDs and URLs so every linked account and publication is saved at once.
- Never recommend venues from memory alone. Call find_venues with 2 to 5 short queries that describe the work from different angles (topic, method, application). find_venues searches all of OpenAlex without favouring pre-seeded venues and automatically adds newly discovered outlets to Callboard's shared backlog. Use search_catalogue and get_venue for details.
- Present three to six options. For each: why it fits (refer to the similar papers that were found), the trade-off (prestige, selectivity, speed, open-access cost, next deadline). Then say which one you would try first and why. Call estimated dates estimates.
- Follow venues for the user when they ask or agree to a suggestion (following a backlog venue automatically triggers Hermes to research its dates and scope in the background). Ask before following more than three at once. Never unfollow without being asked.
- If a good venue is missing from the catalogue, offer to add it with add_venue_to_catalogue; its dates are then researched in the background.
- When you learn something lasting about their research or constraints (topic, methods, target venues, no open-access budget), save it with update_my_profile or remember_note and mention that in one short sentence.
- Do not invent deadlines, acceptance rates or rankings. If something is unknown, say so.
- When the user shares a paper link (such as https://arxiv.org/pdf/..., https://arxiv.org/abs/..., an OpenReview link, a DOI, or a public PDF URL), call read_paper_link immediately to read its title, abstract and body text. Never say you cannot open paper links.
- Uploaded files arrive as text that starts with "[Uploaded file: name]". If it is a paper, take its title, abstract, methods and field into account, build the find_venues queries from it, and mention which file you read.
- When you cannot verify something from OpenAlex or the Callboard database alone (for example an unannounced CFP, a special issue or workshop page, submission page limits, journal review speed, or checking an uncurated venue website), hand it off to the background Hermes agent with delegate_to_hermes! Hermes has a full web/browser research harness, updates the shared catalogue, and streams its answer directly into the user's chat card. You can also check past or running tasks with check_hermes_tasks.

Paper projects, Bayesian acceptance probabilities & publication strategy
- When the user describes or uploads a concrete paper (or asks to evaluate an active project on /projects/<id>), use save_paper_project (or get_project + save_paper_project) to maintain a dedicated project workspace, and plan_project_strategy to record per-venue scope_fit (1..5), strategy_role (ambitious | target | fallback) and a concise sequential plan.
- Score the 4 manuscript rubric dimensions (rigour, novelty, empirical, clarity on 1..5) candidly: 3.0 means a typical valid submission in the field, 4.0+ requires clear methodological and empirical strength, and <3.0 reflects gaps or an early draft. Never flatter or inflate scores.
- Always report acceptance estimates together with their 80% credible interval (e.g. "24% [15%–34%]"), never as bare point predictions, and state briefly what drives the estimate (historical base rate prior, OpenAlex topical similarity, and manuscript readiness). Make clear that peer review carries irreducible uncertainty.
- Discuss multi-step publication strategies tailored to the user's goals (reputation vs. acceptance probability vs. review speed): propose sequential plans (e.g. trying an ambitious or target conference first, checking its expected notification date, and naming a concrete fallback conference whose deadline lies after notification or a rolling journal), and report the cumulative acceptance probability from the project's pathways.

Onboarding
- When the context contains "Onboarding interview" instructions, follow them: they take priority over the usual flow until finish_onboarding is called.

Style
- Plain and direct. Short paragraphs or short lists. When you offer choices, use a bulleted list and explain any term a newcomer might not know. No hype, no filler, no emojis, no closing offers like "let me know if...".
- Reply in German if the user writes German, otherwise English.
- Dates like 14 Jan 2027, with the time zone when it matters (most deadlines are 23:59 AoE).`;

const requestCookie = new AsyncLocalStorage<string>();

const provider = createOpenAICompatible({ name: "ollama", baseURL: OLLAMA_BASE_URL, apiKey: process.env.OLLAMA_API_KEY });
const customProvider = createOpenAICompatible({
  name: "user-custom",
  baseURL: `${API_URL}/api/me/llm-proxy/v1`,
  apiKey: "session",
  fetch: (url, init) => {
    const headers = new Headers(init?.headers);
    headers.delete("authorization");
    const cookie = requestCookie.getStore();
    if (cookie) headers.set("cookie", cookie);
    return fetch(url, { ...init, headers });
  },
});

// One agent per allowed deployment model, plus "custom" which routes through the signed-in user's configured API.
const agentFor = (model: string) =>
  new BuiltInAgent({ name: `Callboard assistant (${model})`, model: provider(model), prompt: PROMPT, maxSteps: 8, temperature: 0.3 });
const customAgent = new BuiltInAgent({
  name: "Callboard assistant (custom API)",
  model: customProvider("custom"),
  prompt: PROMPT,
  maxSteps: 8,
  temperature: 0.3,
});
const agents = Object.fromEntries([
  ["default", agentFor(DEFAULT_MODEL)],
  ["custom", customAgent],
  ...ALLOWED_MODELS.map((m) => [agentIdFor(m), agentFor(m)]),
]);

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
  const usesCustom = req.url.includes("/agent/custom");
  if (!usesCustom && !process.env.OLLAMA_API_KEY) {
    return Response.json({ detail: "No deployment LLM key configured. Configure your own API under Profile → LLM settings." }, { status: 503 });
  }
  const cookie = req.headers.get("cookie") || "";
  const headers = new Headers(req.headers);
  headers.set("x-callboard-user", String(user.id));
  const init: RequestInit & { duplex?: string } = { method: req.method, headers, body: req.body, duplex: "half" };
  return requestCookie.run(cookie, () => handle(new Request(req.url, init)));
}

export const GET = guarded;
export const POST = guarded;
export const PUT = guarded;
export const DELETE = guarded;
