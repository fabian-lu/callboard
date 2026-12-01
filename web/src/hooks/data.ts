"use client";

import useSWR, { useSWRConfig } from "swr";
import { api, fetcher, optionalFetcher } from "@/lib/api";
import type { BoardItem, Profile, User, Venue } from "@/lib/types";
import type { AssistantModel } from "@/lib/assistant-models";

export function useSession() {
  const { data, isLoading, mutate } = useSWR<User | null>("/api/me", optionalFetcher, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  return { user: data ?? null, isLoading, mutate };
}

/** Public site settings (e.g. whether new accounts can be created). Assumes open until it loads. */
export function useMeta() {
  const { data } = useSWR<{ registration_open: boolean }>("/api/meta", fetcher, { revalidateOnFocus: false });
  return { registrationOpen: data?.registration_open ?? true };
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

/** Models the user may pick for the assistant, and the one in use (their choice, else the default). */
export function useAssistantModel(enabled = true) {
  const { data } = useSWR<{ default: string; models: AssistantModel[] }>(enabled ? "/api/assistant/models" : null, fetcher, {
    revalidateOnFocus: false,
  });
  const { profile, mutate } = useProfile(enabled);
  const models = data?.models ?? [];
  const current = models.find((m) => m.id === profile?.assistant_model) ?? models.find((m) => m.id === data?.default) ?? models[0] ?? null;
  return {
    models,
    defaultId: data?.default ?? null,
    current,
    async choose(id: string) {
      await api("/api/me/profile", { method: "PATCH", json: { assistant_model: id } });
      await mutate();
    },
  };
}
