// Which assistant models the signed-in user can choose from.
import { ALLOWED_MODELS, DEFAULT_MODEL, availableModels, currentUser } from "@/lib/assistant-config";
import { MODEL_INFO, agentIdFor } from "@/lib/assistant-models";

export const dynamic = "force-dynamic";

export async function GET(req: Request) {
  if (!(await currentUser(req))) return Response.json({ detail: "Sign in first." }, { status: 401 });
  const live = await availableModels();
  const ids = ALLOWED_MODELS.filter((m) => !live || live.has(m));
  const def = ids.includes(DEFAULT_MODEL) ? DEFAULT_MODEL : ids[0] ?? DEFAULT_MODEL;
  return Response.json({
    default: def,
    models: ids.map((id) => ({ id, agent_id: agentIdFor(id), label: MODEL_INFO[id]?.label ?? id, note: MODEL_INFO[id]?.note ?? "" })),
  });
}
