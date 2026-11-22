// Models the assistant can run on (Ollama Cloud ids). Admins narrow or extend the list with ASSISTANT_MODELS.
export const MODEL_INFO: Record<string, { label: string; note: string }> = {
  "kimi-k3": { label: "Kimi K3", note: "Default. Strong all-rounder" },
  "kimi-k3.1-pro": { label: "Kimi K3.1 Pro", note: "Most capable Kimi, a bit slower" },
  "glm-5.3": { label: "GLM-5.3", note: "Good at long, multi-step tasks" },
  "deepseek-v4-pro:0813": { label: "DeepSeek V4 Pro", note: "Careful reasoning" },
  "mistral-large-4": { label: "Mistral Large 4", note: "European model" },
  "minimax-m3.1-flash": { label: "MiniMax M3.1 Flash", note: "Fast" },
  "deepseek-v4.1-flash": { label: "DeepSeek V4.1 Flash", note: "Fast" },
  "gpt-oss:120b": { label: "gpt-oss 120B", note: "OpenAI's open-weight model" },
};

export const DEFAULT_MODEL_LIST = Object.keys(MODEL_INFO);

/** CopilotKit agent id for a model (ids with ':' or '.' are not nice in URLs). */
export const agentIdFor = (model: string) => "m_" + model.replace(/[^a-zA-Z0-9]/g, "_");

export const labelFor = (model: string) => MODEL_INFO[model]?.label ?? model;

export type AssistantModel = { id: string; agent_id: string; label: string; note: string };
