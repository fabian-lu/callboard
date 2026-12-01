"use client";

import "@copilotkit/react-core/v2/styles.css";
import { useEffect, useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { z } from "zod";
import {
  CopilotKitProvider,
  CopilotSidebar,
  useAgentContext,
  useConfigureSuggestions,
  useAgent,
  useFrontendTool,
  UseAgentUpdate,
} from "@copilotkit/react-core/v2";
import { AnimatedAvatar } from "@/components/animated-avatar";
import { AssistantContext } from "./assistant-context";
import { attachmentsConfig } from "./attachments";
import { CandidateCards, Done, parseResult, Working } from "./result-cards";
import { api } from "@/lib/api";
import { useAssistantModel, useBoard, useBoardActions, useProfile, useSession, useVenues } from "@/hooks/data";
import type { Candidate, Profile, Venue } from "@/lib/types";

/** Compact venue description for the model (keeps prompts small). */
function brief(v: Venue) {
  const d = v.next_deadline;
  const e = v.next_event;
  return {
    id: v.id,
    short: v.short,
    name: v.name,
    kind: v.kind,
    fields: v.areas,
    tier: v.tier,
    h5: v.h5 ?? null,
    acceptance: v.acceptance ? `${Math.round(v.acceptance.rate * 100)}% (${v.acceptance.year})` : null,
    next_deadline: d ? `${d.label} ${d.date} ${d.time || "23:59"} ${d.tz || "AoE"}${d.status === "estimated" ? " (estimated)" : ""}` : null,
    next_conference: e?.start ? `${e.start}–${e.end ?? e.start}, ${e.location ?? "location tba"}${e.status === "estimated" ? " (estimated)" : ""}` : null,
    following: v.my?.status === "following",
  };
}

function Tools() {
  const { venues } = useVenues();
  const actions = useBoardActions();
  const { mutate: mutateProfile } = useProfile();
  const byId = useMemo(() => Object.fromEntries(venues.map((v) => [v.id, v])), [venues]);

  useFrontendTool({
    name: "find_venues",
    description:
      "Find conferences and journals where work similar to the user's has been published recently (OpenAlex evidence), joined with the Callboard catalogue (tier, deadlines). Use 2–5 short queries (3–8 words) describing the work from different angles: topic, method, application.",
    parameters: z.object({
      queries: z.array(z.string()).min(1).max(6),
      kinds: z.array(z.enum(["journal", "conference"])).optional(),
      open_access_only: z.boolean().optional(),
    }),
    handler: async ({ queries, kinds, open_access_only }) => {
      const r = await api<{ candidates: Candidate[]; total_papers: number }>("/api/recommend", {
        json: { queries, kinds, open_access_only, limit: 10 },
      });
      return {
        total_papers: r.total_papers,
        candidates: r.candidates.map((c) => ({
          name: c.name,
          type: c.type,
          catalogue_id: c.venue_id,
          in_catalogue: !!c.venue,
          similar_papers: c.hits,
          score: Math.round(c.score * 100) / 100,
          example_papers: c.evidence.slice(0, 2).map((p) => `${p.title} (${p.year})`),
          h_index: c.metrics?.h_index ?? null,
          open_access: c.metrics?.is_oa ?? null,
          apc_usd: c.metrics?.apc_usd ?? null,
          ...(c.venue ? { catalogue: brief(c.venue) } : {}),
        })),
        _cards: r.candidates,
      };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Looking for venues where similar work appears…" />;
      const r = parseResult<{ _cards: Candidate[] }>(result);
      return <CandidateCards candidates={r?._cards ?? []} />;
    },
  });

  useFrontendTool({
    name: "search_catalogue",
    description: "Search the Callboard catalogue of tracked venues by text, field (nlp, ml, dm, stats, bench) or kind. Returns compact venue info incl. next deadline.",
    parameters: z.object({
      text: z.string().optional(),
      field: z.enum(["nlp", "ml", "dm", "stats", "bench"]).optional(),
      kind: z.enum(["conference", "journal", "track"]).optional(),
    }),
    handler: async ({ text, field, kind }) => {
      const q = (text || "").toLowerCase();
      return venues
        .filter((v) => (!field || v.areas.includes(field)) && (!kind || v.kind === kind))
        .filter((v) => !q || `${v.short} ${v.name} ${v.summary} ${v.scope}`.toLowerCase().includes(q))
        .slice(0, 20)
        .map(brief);
    },
  });

  useFrontendTool({
    name: "get_venue",
    description: "Full details of one catalogue venue: scope, submission process, editions and all key dates.",
    parameters: z.object({ venue_id: z.string() }),
    handler: async ({ venue_id }) => {
      const v = await api<Venue>(`/api/venues/${venue_id}`);
      return {
        ...brief(v),
        summary: v.summary,
        scope: v.scope,
        submission: v.submission,
        cadence: v.cadence,
        editions: v.editions.slice(-3).map((e) => ({
          year: e.year,
          dates: `${e.start ?? "?"}–${e.end ?? "?"}`,
          location: e.location,
          status: e.status,
          key_dates: e.dates.map((d) => `${d.label}: ${d.date}${d.status === "estimated" ? " (est.)" : ""}`),
        })),
      };
    },
  });

  useFrontendTool({
    name: "list_my_board",
    description: "The venues the user follows, with their next deadlines and the user's notes.",
    parameters: z.object({}),
    handler: async () => venues.filter((v) => v.my?.status === "following").map((v) => ({ ...brief(v), note: v.my?.note ?? null })),
  });

  useFrontendTool({
    name: "follow_venue",
    description: "Add a catalogue venue to the user's board (and calendar feed). Only when the user asked or agreed.",
    parameters: z.object({ venue_id: z.string(), note: z.string().max(300).optional() }),
    handler: async ({ venue_id, note }) => {
      await actions.follow(venue_id, { note: note ?? null, added_by: "assistant" });
      return { ok: true, followed: byId[venue_id]?.short ?? venue_id };
    },
    render: ({ status, args: parameters }) =>
      status === "complete" ? <Done text={`Following ${byId[parameters.venue_id]?.short ?? parameters.venue_id}`} /> : <Working text="Updating your board…" />,
  });

  useFrontendTool({
    name: "unfollow_venue",
    description: "Remove a venue from the user's board. Only when the user explicitly asks.",
    parameters: z.object({ venue_id: z.string() }),
    handler: async ({ venue_id }) => {
      await actions.remove(venue_id);
      return { ok: true };
    },
    render: ({ status, args: parameters }) =>
      status === "complete" ? <Done text={`Removed ${byId[parameters.venue_id]?.short ?? parameters.venue_id}`} /> : <Working text="Updating your board…" />,
  });

  useFrontendTool({
    name: "add_venue_to_catalogue",
    description:
      "Add a venue that is missing from the catalogue (e.g. a find_venues result with in_catalogue=false) so its dates get researched and tracked. Then optionally follow it.",
    parameters: z.object({
      name: z.string().max(200),
      openalex_id: z.string().optional(),
      url: z.string().optional(),
      kind: z.enum(["conference", "journal"]).optional(),
      follow: z.boolean().optional(),
    }),
    handler: async ({ name, openalex_id, url, kind, follow }) => {
      const r = await api<{ venue: Venue; created: boolean }>("/api/venues/propose", { json: { name, openalex_id, url, kind } });
      if (follow) await actions.follow(r.venue.id, { added_by: "assistant" });
      else await actions.refresh();
      return { venue_id: r.venue.id, created: r.created, note: r.created ? "Added. Dates will be researched in the background." : "Already in the catalogue." };
    },
    render: ({ status, args: parameters }) =>
      status === "complete" ? <Done text={`${parameters.name} is in the catalogue`} /> : <Working text="Adding to the catalogue…" />,
  });

  useFrontendTool({
    name: "request_date_check",
    description: "Ask the maintenance agent to re-check a venue's dates on its official website (e.g. when the user suspects an extension).",
    parameters: z.object({ venue_id: z.string() }),
    handler: async ({ venue_id }) => api(`/api/venues/${venue_id}/request-check`, { method: "POST" }),
    render: ({ status }) => (status === "complete" ? <Done text="Date check requested" /> : <Working text="Requesting a check…" />),
  });

  useFrontendTool({
    name: "get_my_profile",
    description: "The user's research profile: summary, fields, keywords, methods, preferences, linked accounts, publications and saved notes.",
    parameters: z.object({}),
    handler: async () => {
      const p = await api<Profile>("/api/me/profile");
      return { ...p, publications: p.publications.slice(0, 25) };
    },
  });

  useFrontendTool({
    name: "update_my_profile",
    description: "Update parts of the research profile. Only send fields that change. Tell the user what you saved.",
    parameters: z.object({
      role: z.string().max(300).optional().describe("Position and faculty/department, e.g. 'PhD student, Faculty of Engineering and Mathematics'"),
      summary: z.string().max(1200).optional().describe("2-5 sentences on what they research and how"),
      current_work: z.string().max(1500).optional().describe("The paper or project they want to publish next, its state, and the timeline"),
      links: z
        .object({
          orcid: z.string().optional(),
          google_scholar: z.string().optional(),
          semantic_scholar: z.string().optional(),
          homepage: z.string().optional(),
        })
        .optional(),
      fields: z.array(z.string()).optional(),
      keywords: z.array(z.string()).optional(),
      methods: z.array(z.string()).optional(),
      career_stage: z.enum(["phd", "postdoc", "professor", "other"]).optional(),
      preferences: z
        .object({
          open_access: z.enum(["required", "preferred", "indifferent"]).optional(),
          speed: z.enum(["fast", "normal"]).optional(),
          prestige: z.enum(["top", "solid", "any"]).optional(),
          venue_types: z.array(z.enum(["conference", "journal"])).optional(),
        })
        .optional(),
    }),
    handler: async (patch) => {
      let body: Record<string, unknown> = patch;
      if (patch.preferences) {
        const cur = await api<Profile>("/api/me/profile");
        body = { ...patch, preferences: { ...cur.preferences, ...patch.preferences } };
      }
      await api("/api/me/profile", { method: "PATCH", json: body });
      await mutateProfile();
      return { ok: true };
    },
    render: ({ status }) => (status === "complete" ? <Done text="Research profile updated" /> : <Working text="Saving to your profile…" />),
  });

  useFrontendTool({
    name: "remember_note",
    description: "Save one durable fact about the user's research or publishing constraints (max 500 chars), e.g. 'Has no OA funding in 2027'.",
    parameters: z.object({ text: z.string().max(500) }),
    handler: async ({ text }) => {
      await api("/api/me/profile/notes", { json: { text } });
      await mutateProfile();
      return { ok: true };
    },
    render: ({ status, args: parameters }) => (status === "complete" ? <Done text={`Noted: ${parameters.text}`} /> : <Working text="Remembering…" />),
  });

  useFrontendTool({
    name: "find_semantic_scholar_author",
    description: "Look up Semantic Scholar author profiles by name, so the user can pick theirs for importing publications.",
    parameters: z.object({ name: z.string() }),
    handler: async ({ name }) => api(`/api/me/profile/s2-search?name=${encodeURIComponent(name)}`),
  });

  useFrontendTool({
    name: "import_publications",
    description: "Import the user's publications from ORCID (via OpenAlex) and/or a Semantic Scholar author id, then summarise topics and venues they publish in.",
    parameters: z.object({ orcid: z.string().optional(), semantic_scholar_id: z.string().optional() }),
    handler: async (body) => {
      const p = await api<Profile>("/api/me/profile/import", { json: body });
      await mutateProfile();
      return { publications: p.publications.length, top_topics: p.derived.topics.slice(0, 8), top_venues: p.derived.venues.slice(0, 8) };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Importing your publications…" />;
      const r = parseResult<{ publications: number }>(result);
      return <Done text={`Imported ${r?.publications ?? 0} publications`} />;
    },
  });

  return null;
}

function Context() {
  const { user } = useSession();
  const { profile } = useProfile();
  const { venues } = useVenues();
  const { board } = useBoard();
  const pathname = usePathname();
  const following = venues.filter((v) => v.my?.status === "following").map((v) => v.short);
  useAgentContext({
    description: "The signed-in researcher",
    value: {
      name: user?.name ?? null,
      role: profile?.role ?? null,
      research_summary: profile?.summary ?? null,
      current_work: profile?.current_work ?? null,
      onboarding_done: !!profile?.onboarded_at,
      fields: profile?.fields ?? [],
      keywords: profile?.keywords ?? [],
      methods: profile?.methods ?? [],
      career_stage: profile?.career_stage ?? null,
      preferences: profile?.preferences ?? null,
      linked: profile?.links ?? null,
      publications_imported: profile?.publications.length ?? 0,
      notes: (profile?.assistant_notes ?? []).map((n) => n.text),
      following,
      hidden: board.filter((b) => b.status === "hidden").map((b) => b.venue_id),
    },
  });
  useAgentContext({ description: "Page the user is looking at", value: pathname });
  useAgentContext({ description: "Today's date", value: new Date().toISOString().slice(0, 10) });
  useConfigureSuggestions({
    suggestions: [
      { title: "Where should I submit my paper?", message: "I have a paper I want to submit. Can you help me find good venues for it?" },
      { title: "What's due soon on my board?", message: "Which deadlines on my board are coming up in the next three months?" },
      { title: "Set up my profile", message: "Help me set up my research profile. You can import my publications." },
    ],
  });
  return null;
}

/** Sidebar header: the character, thinking while the assistant works. */
function AssistantHeader({ agentId, titleContent, closeButton }: { agentId: string; titleContent: React.ReactNode; closeButton: React.ReactNode }) {
  const { agent } = useAgent({ agentId, updates: [UseAgentUpdate.OnRunStatusChanged] });
  const busy = agent.isRunning;
  return (
    <div className="flex items-center gap-3 border-b border-border px-4 py-2.5">
      <AnimatedAvatar size={44} thinking={busy} />
      <div className="min-w-0 flex-1">
        {titleContent}
        <div className="text-[11.5px] text-muted-foreground">{busy ? "Looking into it…" : "Ask about venues, deadlines or your paper"}</div>
      </div>
      {closeButton}
    </div>
  );
}

const DEFAULT_WIDTH = 440;
const clampWidth = (w: number) => Math.round(Math.max(340, Math.min(w, Math.min(1100, window.innerWidth * 0.9))));

/** Drag the left edge of the assistant panel to resize it; double-click resets. The width is remembered. */
function ResizeHandle({ width, onChange }: { width: number; onChange: (w: number, done?: boolean) => void }) {
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the assistant panel"
      title="Drag to resize · double-click to reset"
      onDoubleClick={() => onChange(DEFAULT_WIDTH, true)}
      onPointerDown={(e) => {
        e.preventDefault();
        const el = e.currentTarget;
        el.setPointerCapture(e.pointerId);
        document.body.style.userSelect = "none";
        const move = (ev: PointerEvent) => onChange(clampWidth(window.innerWidth - ev.clientX));
        const up = (ev: PointerEvent) => {
          el.releasePointerCapture(ev.pointerId);
          el.removeEventListener("pointermove", move);
          el.removeEventListener("pointerup", up);
          document.body.style.userSelect = "";
          onChange(clampWidth(window.innerWidth - ev.clientX), true);
        };
        el.addEventListener("pointermove", move);
        el.addEventListener("pointerup", up);
      }}
      style={{ right: width - 5 }}
      className="group fixed top-0 bottom-0 z-[1300] hidden w-[10px] cursor-col-resize md:block"
    >
      <span className="absolute top-1/2 left-1/2 h-12 w-1 -translate-x-1/2 -translate-y-1/2 bg-[var(--input)] transition-colors group-hover:bg-black" />
    </div>
  );
}

export function AssistantShell({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  // the guided tour opens the panel with window.dispatchEvent(new CustomEvent("callboard:assistant", { detail: true }))
  useEffect(() => {
    const onEvent = (e: Event) => setOpen(Boolean((e as CustomEvent).detail));
    window.addEventListener("callboard:assistant", onEvent);
    return () => window.removeEventListener("callboard:assistant", onEvent);
  }, []);
  const { current } = useAssistantModel(!!user);
  // the sidebar only renders in the browser (after the session loads), so reading storage here is safe
  const [width, setWidth] = useState(() => {
    if (typeof window === "undefined") return DEFAULT_WIDTH;
    try {
      const saved = Number(localStorage.getItem("callboard:assistant-width"));
      return saved ? clampWidth(saved) : DEFAULT_WIDTH;
    } catch {
      return DEFAULT_WIDTH;
    }
  });
  const resize = (w: number, done?: boolean) => {
    setWidth(w);
    if (done)
      try {
        localStorage.setItem("callboard:assistant-width", String(w));
      } catch {
        /* no storage */
      }
  };
  if (!user) return <AssistantContext.Provider value={null}>{children}</AssistantContext.Provider>;
  return (
    <CopilotKitProvider runtimeUrl="/api/copilotkit" credentials="include" enableInspector={false}>
      <AssistantContext.Provider value={{ open, setOpen }}>
        {children}
        <Tools />
        <Context />
        {pathname !== "/welcome" && open && <ResizeHandle width={width} onChange={resize} />}
        {pathname !== "/welcome" && <CopilotSidebar
          agentId={current?.agent_id ?? "default"}
          attachments={attachmentsConfig}
          inspectorTools={false}
          width={width}
          header={{
            children: ({ titleContent, closeButton }) => (
              <AssistantHeader agentId={current?.agent_id ?? "default"} titleContent={titleContent} closeButton={closeButton} />
            ),
          }}
          open={open}
          onOpenChange={setOpen}
          labels={{
            modalHeaderTitle: current ? `Callboard assistant · ${current.label}` : "Callboard assistant",
            chatInputPlaceholder: "Describe your paper, upload it (PDF), or ask about a venue…",
            chatDisclaimerText: "Suggestions are based on where similar papers were published. Check the official call before submitting.",
          }}
        />}
      </AssistantContext.Provider>
    </CopilotKitProvider>
  );
}
