"use client";

import useSWR, { useSWRConfig } from "swr";
import { api, fetcher } from "@/lib/api";
import type { BoardItem, Profile, Project, ProjectSummary, User, UserLlmConfig, Venue } from "@/lib/types";
import type { AssistantModel } from "@/lib/assistant-models";

// /api/session answers 200 with {user: null} when nobody is signed in, so a site behind
// basic auth never sees a 401 from the app (browsers would ask for the site password again).
const sessionFetcher = () => api<{ user: User | null }>("/api/session").then((r) => r.user);

export function useSession() {
  const { data, isLoading, mutate } = useSWR<User | null>("/api/me", sessionFetcher, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  return { user: data ?? null, isLoading, mutate };
}

type Meta = { registration_open: boolean; demo: boolean; owner: string | null };

/** Public site settings: registration open or closed, showcase mode with demo accounts. */
export function useMeta() {
  const { data, isLoading } = useSWR<Meta>("/api/meta", fetcher, { revalidateOnFocus: false });
  return {
    registrationOpen: data?.registration_open ?? true,
    demo: data?.demo ?? false,
    owner: data?.owner ?? null,
    isLoading,
    /** where "Sign in" leads: the start page in showcase mode */
    signInHref: data?.demo ? "/start" : "/login",
  };
}

export function useVenues() {
  const { data, error, isLoading, mutate } = useSWR<Venue[]>("/api/venues", fetcher, { revalidateOnFocus: false });
  return { venues: data ?? [], error, isLoading, mutate };
}

export function useVenue(id: string) {
  const { data, error, isLoading, mutate } = useSWR<Venue>(`/api/venues/${id}`, fetcher);
  return { venue: data, error, isLoading, mutate };
}

export function useBoard(enabled = true) {
  const { data, isLoading, mutate } = useSWR<BoardItem[]>(enabled ? "/api/me/board" : null, fetcher);
  return { board: data ?? [], isLoading, mutate };
}

export function useProfile(enabled = true) {
  const { data, isLoading, mutate } = useSWR<Profile>(enabled ? "/api/me/profile" : null, fetcher);
  return { profile: data, isLoading, mutate };
}

export function useProjects(enabled = true) {
  const { data, isLoading, mutate } = useSWR<ProjectSummary[]>(enabled ? "/api/me/projects" : null, fetcher);
  return { projects: data ?? [], isLoading, mutate };
}

export function useProject(id: string | null, enabled = true) {
  const { data, error, isLoading, mutate } = useSWR<Project>(enabled && id ? `/api/me/projects/${id}` : null, fetcher);
  return { project: data ?? null, error, isLoading, mutate };
}

/** Follow / hide / remove a venue and refresh everything that shows it. */
export function useBoardActions() {
  const { mutate } = useSWRConfig();
  const refresh = () =>
    Promise.all([
      mutate("/api/me/board"),
      mutate("/api/venues"),
      mutate((key) => typeof key === "string" && key.startsWith("/api/venues/")),
    ]);
  return {
    async follow(venueId: string, opts: { note?: string | null; priority?: 1 | 2 | 3 | null; added_by?: "user" | "assistant" } = {}) {
      await api(`/api/me/board/${venueId}`, { method: "PUT", json: { status: "following", ...opts } });
      await refresh();
    },
    async hide(venueId: string) {
      await api(`/api/me/board/${venueId}`, { method: "PUT", json: { status: "hidden" } });
      await refresh();
    },
    async remove(venueId: string) {
      await api(`/api/me/board/${venueId}`, { method: "DELETE" });
      await refresh();
    },
    async update(venueId: string, patch: { note?: string | null; priority?: 1 | 2 | 3 | null }) {
      await api(`/api/me/board/${venueId}`, { method: "PUT", json: { status: "following", ...patch } });
      await refresh();
    },
    refresh,
  };
}

/** Models the user may pick for the assistant, and the one in use (custom API if enabled, else their choice or default). */
export function useAssistantModel(enabled = true) {
  const { data } = useSWR<{ default: string; models: AssistantModel[] }>(enabled ? "/api/assistant/models" : null, fetcher, {
    revalidateOnFocus: false,
  });
  const { data: llm, mutate: mutateLlm } = useSWR<UserLlmConfig>(enabled ? "/api/me/llm" : null, fetcher, {
    revalidateOnFocus: false,
  });
  const { profile, mutate } = useProfile(enabled);
  const models = data?.models ?? [];
  const isCustom = llm?.mode === "custom" && !!llm?.model;
  const customCurrent: AssistantModel | null = isCustom
    ? {
        id: `custom:${llm!.model}`,
        agent_id: "custom",
        label: `${llm!.model} (${llm!.provider_label || "custom API"})`,
        note: llm!.base_url || "Custom OpenAI-compatible API",
      }
    : null;
  const envCurrent =
    models.find((m) => m.id === profile?.assistant_model) ?? models.find((m) => m.id === data?.default) ?? models[0] ?? null;
  const current = customCurrent ?? envCurrent;
  return {
    models,
    defaultId: data?.default ?? null,
    current,
    llm: llm ?? null,
    mutateLlm,
    async choose(id: string) {
      if (llm?.mode === "custom") {
        await api("/api/me/llm", { method: "PUT", json: { mode: "default" } });
        await mutateLlm();
      }
      await api("/api/me/profile", { method: "PATCH", json: { assistant_model: id } });
      await mutate();
    },
  };
}
