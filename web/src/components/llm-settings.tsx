"use client";

import { useState } from "react";
import useSWR from "swr";
import { Check, Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SectionTitle } from "@/components/page-header";
import { useAssistantModel, useSession } from "@/hooks/data";
import { api, fetcher } from "@/lib/api";
import type { HermesLlmConfig, LlmPreset, UserLlmConfig } from "@/lib/types";
import { cn } from "@/lib/utils";

const inputCls = "h-10 rounded-none border-[var(--input)]";

function CustomProviderEditor({
  initial,
  presets,
  onSave,
  onProbe,
  envModels,
  envLabel,
  currentEnvModel,
  onPickEnvModel,
}: {
  initial: { mode: "default" | "custom"; provider_label: string | null; base_url: string | null; model: string | null; has_key: boolean; key_hint: string | null };
  presets: LlmPreset[];
  onSave: (body: { mode: "default" | "custom"; provider_label?: string; base_url?: string; api_key?: string; clear_key?: boolean; model?: string }) => Promise<void>;
  onProbe: (body: { base_url: string; api_key?: string }) => Promise<string[]>;
  envModels: { id: string; label: string; note?: string }[];
  envLabel: string;
  currentEnvModel: string | null;
  onPickEnvModel: (modelId: string) => Promise<void>;
}) {
  const [mode, setMode] = useState<"default" | "custom">(initial.mode);
  const [presetId, setPresetId] = useState<string>(initial.provider_label || "openrouter");
  const [baseUrl, setBaseUrl] = useState<string>(
    initial.base_url || presets.find((p) => p.id === (initial.provider_label || "openrouter"))?.base_url || "https://openrouter.ai/api/v1",
  );
  const [apiKey, setApiKey] = useState<string>("");
  const [model, setModel] = useState<string>(
    initial.model || presets.find((p) => p.id === (initial.provider_label || "openrouter"))?.example_model || "",
  );
  const [discoveredModels, setDiscoveredModels] = useState<string[]>([]);
  const [probing, setProbing] = useState(false);
  const [saving, setSaving] = useState(false);
  // The server keeps a saved key only for the base URL it was saved with (it never sends it to another host).
  const trimUrl = (u: string | null) => (u ?? "").trim().replace(/\/+$/, "").toLowerCase();
  const keepsSavedKey = initial.has_key && trimUrl(baseUrl) === trimUrl(initial.base_url);

  function selectPreset(p: LlmPreset) {
    setPresetId(p.id);
    if (p.base_url) setBaseUrl(p.base_url);
    if (!model || presets.some((x) => x.example_model === model)) {
      setModel(p.example_model);
    }
    setDiscoveredModels([]);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap">
        <button
          type="button"
          onClick={async () => {
            setMode("default");
            if (initial.mode === "custom") {
              setSaving(true);
              try {
                await onSave({ mode: "default" });
              } finally {
                setSaving(false);
              }
            }
          }}
          className={cn(
            "h-9 border px-3.5 text-[13.5px] font-semibold",
            mode === "default" ? "border-black bg-black text-white" : "border-[var(--input)] bg-white hover:border-black",
          )}
        >
          {envLabel}
        </button>
        <button
          type="button"
          onClick={() => setMode("custom")}
          className={cn(
            "-ml-px h-9 border px-3.5 text-[13.5px] font-semibold",
            mode === "custom" ? "relative z-10 border-black bg-black text-white" : "border-[var(--input)] bg-white hover:border-black",
          )}
        >
          Custom API (OpenRouter, OpenAI, Gemini, Ollama, LiteLLM…)
        </button>
      </div>

      {mode === "default" ? (
        <div className="border border-border bg-[var(--sand-light)] p-4">
          <div className="text-[13px] font-semibold">Deployment models</div>
          <p className="mt-0.5 text-[12.5px] text-muted-foreground">
            Uses the server&apos;s configured provider (currently Ollama Cloud). Pick any available model:
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {envModels.map((m) => {
              const active = currentEnvModel === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => void onPickEnvModel(m.id)}
                  className={cn(
                    "border px-3 py-1.5 text-[13px] font-medium transition-colors",
                    active ? "border-black bg-black text-white" : "border-[var(--input)] bg-white hover:border-black",
                  )}
                >
                  {m.label}
                </button>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="space-y-4 border border-black bg-[var(--sand-light)] p-5">
          <div>
            <div className="text-[12.5px] font-semibold uppercase tracking-wider text-[var(--bronze)]">1. Choose provider preset</div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {presets.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => selectPreset(p)}
                  className={cn(
                    "border px-2.5 py-1 text-[12.5px] font-semibold transition-colors",
                    presetId === p.id ? "border-black bg-black text-white" : "border-[var(--input)] bg-white hover:border-black",
                  )}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="block text-[13px] font-semibold">OpenAI-compatible Base URL</label>
              <Input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://openrouter.ai/api/v1"
                className={cn(inputCls, "mt-1 bg-white font-mono text-[13px]")}
              />
            </div>

            <div>
              <label className="block text-[13px] font-semibold">
                API key{" "}
                {keepsSavedKey && (
                  <span className="font-mono text-[11.5px] font-normal text-[var(--ok)]">
                    (saved {initial.key_hint}; leave blank to keep)
                  </span>
                )}
                {initial.has_key && !keepsSavedKey && (
                  <span className="text-[11.5px] font-normal text-muted-foreground">
                    (new base URL: enter its API key; the saved key is only used with {initial.base_url || "its own URL"})
                  </span>
                )}
              </label>
              <Input
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={keepsSavedKey ? "Leave empty to keep stored key" : "Paste your API key…"}
                className={cn(inputCls, "mt-1 bg-white font-mono text-[13px]")}
              />
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
            <div>
              <label className="block text-[13px] font-semibold">Model ID</label>
              <Input
                list={`models-${presetId}`}
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="e.g. anthropic/claude-sonnet-4.5, gpt-4.1, gemini-2.5-pro"
                className={cn(inputCls, "mt-1 bg-white font-mono text-[13px]")}
              />
              {discoveredModels.length > 0 && (
                <datalist id={`models-${presetId}`}>
                  {discoveredModels.map((id) => (
                    <option key={id} value={id} />
                  ))}
                </datalist>
              )}
              {discoveredModels.length > 0 && (
                <div className="mt-2">
                  <select
                    value={discoveredModels.includes(model) ? model : ""}
                    onChange={(e) => e.target.value && setModel(e.target.value)}
                    className="h-9 w-full max-w-md border border-[var(--input)] bg-white px-2 font-mono text-[12.5px]"
                  >
                    <option value="">Pick from {discoveredModels.length} live models returned by this API…</option>
                    {discoveredModels.map((id) => (
                      <option key={id} value={id}>
                        {id}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={probing || !baseUrl.trim()}
                onClick={async () => {
                  setProbing(true);
                  try {
                    const list = await onProbe({ base_url: baseUrl.trim(), ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}) });
                    setDiscoveredModels(list);
                    if (list.length && !model.trim()) setModel(list[0]);
                    toast(`Connected — ${list.length} models available`);
                  } catch (e) {
                    toast.error(e instanceof Error ? e.message : "Connection test failed");
                  } finally {
                    setProbing(false);
                  }
                }}
              >
                {probing ? <Loader2 className="animate-spin" /> : <Sparkles />} Test &amp; list models
              </Button>

              <Button
                type="button"
                disabled={saving || !baseUrl.trim() || !model.trim()}
                onClick={async () => {
                  setSaving(true);
                  try {
                    await onSave({
                      mode: "custom",
                      provider_label: presetId,
                      base_url: baseUrl.trim(),
                      ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
                      model: model.trim(),
                    });
                    setApiKey("");
                  } catch (e) {
                    toast.error(e instanceof Error ? e.message : "Could not save LLM settings");
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                {saving ? <Loader2 className="animate-spin" /> : <Check />} Use custom model
              </Button>
            </div>
          </div>

          <p className="text-[12px] text-muted-foreground">
            Your API key is stored only on the server (never exposed to the browser, chat prompts, or other users) and works with any OpenAI-compatible <code>/v1/chat/completions</code> API.
          </p>
        </div>
      )}
    </div>
  );
}

export function LlmSettingsSection() {
  const { user } = useSession();
  const { models, defaultId, current, llm, mutateLlm, choose } = useAssistantModel(!!user);
  const isAdmin = user?.role === "admin";
  const { data: hermesStatus, mutate: mutateHermesStatus } = useSWR<{ mode: string; provider_label: string; model: string }>(
    user ? "/api/hermes/llm-status" : null,
    fetcher,
  );
  const { data: hermesAdmin, mutate: mutateHermesAdmin } = useSWR<HermesLlmConfig>(
    isAdmin ? "/api/admin/hermes-llm" : null,
    fetcher,
  );

  if (!user || !llm) return null;

  return (
    <section id="llm" className="mt-14">
      <SectionTitle aside="Switch models or bring any OpenAI-compatible API">LLM &amp; AI agents</SectionTitle>

      <div className="grid gap-2 border-b border-border py-5 md:grid-cols-[220px_1fr] md:gap-8">
        <div>
          <div className="font-semibold">In-app assistant</div>
          <div className="mt-1 text-[13px] text-muted-foreground">
            Powers chat, onboarding, venue fit scoring and publication advising for your account.
          </div>
        </div>
        <div>
          <CustomProviderEditor
            key={`user-${llm.mode}-${llm.model}-${llm.has_key}`}
            initial={llm}
            presets={llm.presets}
            envLabel="Provided models (deployment)"
            envModels={models.map((m) => ({ id: m.id, label: m.id === defaultId ? `${m.label} (default)` : m.label, note: m.note }))}
            currentEnvModel={llm.mode === "default" ? (current?.id ?? defaultId) : null}
            onPickEnvModel={async (id) => {
              await choose(id);
              toast(`Assistant switched to ${id}`);
            }}
            onProbe={async (body) => {
              const r = await api<{ models: string[] }>("/api/me/llm/models", { json: body });
              return r.models;
            }}
            onSave={async (body) => {
              const updated = await api<UserLlmConfig>("/api/me/llm", { method: "PUT", json: body });
              await mutateLlm(updated, { revalidate: false });
              toast(updated.mode === "custom" ? `Assistant now uses ${updated.model}` : "Assistant switched to deployment models");
            }}
          />
        </div>
      </div>

      <div className="grid gap-2 border-b border-border py-5 md:grid-cols-[220px_1fr] md:gap-8">
        <div>
          <div className="font-semibold">Hermes background agent</div>
          <div className="mt-1 text-[13px] text-muted-foreground">
            Browses official websites in the background to curate backlog venues, check dates and answer delegated web-research tasks.
          </div>
        </div>
        <div>
          {isAdmin && hermesAdmin ? (
            <CustomProviderEditor
              key={`hermes-${hermesAdmin.mode}-${hermesAdmin.model}-${hermesAdmin.has_key}`}
              initial={hermesAdmin}
              presets={hermesAdmin.presets}
              envLabel="Provided models (deployment)"
              envModels={hermesAdmin.env_models.map((id) => ({
                id,
                label: id === hermesAdmin.env_default_model ? `${id} (env default)` : id,
              }))}
              currentEnvModel={hermesAdmin.mode === "default" ? hermesAdmin.model : null}
              onPickEnvModel={async (id) => {
                const updated = await api<HermesLlmConfig>("/api/admin/hermes-llm", {
                  method: "PUT",
                  json: { mode: "default", model: id },
                });
                await Promise.all([mutateHermesAdmin(updated, { revalidate: false }), mutateHermesStatus()]);
                toast(`Hermes background agent now uses ${id}`);
              }}
              onProbe={async (body) => {
                const r = await api<{ models: string[] }>("/api/admin/hermes-llm/models", { json: body });
                return r.models;
              }}
              onSave={async (body) => {
                const updated = await api<HermesLlmConfig>("/api/admin/hermes-llm", { method: "PUT", json: body });
                await Promise.all([mutateHermesAdmin(updated, { revalidate: false }), mutateHermesStatus()]);
                toast(`Hermes background agent now uses ${updated.model}`);
              }}
            />
          ) : (
            <div className="border border-border bg-[var(--sand-light)] p-4 text-[13.5px]">
              Currently running on <strong className="font-mono">{hermesStatus?.model ?? "kimi-k3"}</strong> (
              {hermesStatus?.provider_label ?? "deployment default"}). Because Hermes maintains the shared catalogue for all users, administrators switch its model and API under <strong>Admin</strong> (or here when signed in with an admin account).
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
