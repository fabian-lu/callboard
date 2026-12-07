"use client";

import "@copilotkit/react-core/v2/styles.css";
import { useEffect, useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { useSWRConfig } from "swr";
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
import { AuthorMatchCards, CandidateCards, Done, HermesTaskCard, parseResult, ProjectStrategyCard, Working } from "./result-cards";
import { api } from "@/lib/api";
import { useAssistantModel, useBoard, useBoardActions, useProfile, useProject, useProjects, useSession, useVenues } from "@/hooks/data";
import type { AuthorCandidate, Candidate, Profile, Project, Task, Venue } from "@/lib/types";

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
    review_days: v.turnaround_resolved?.days ?? null,
    next_deadline: d ? `${d.label} ${d.date} ${d.time || "23:59"} ${d.tz || "AoE"}${d.status === "estimated" ? " (estimated)" : ""}` : null,
    next_conference: e?.start ? `${e.start}–${e.end ?? e.start}, ${e.location ?? "location tba"}${e.status === "estimated" ? " (estimated)" : ""}` : null,
    following: v.my?.status === "following",
  };
}

function Tools() {
  const { venues } = useVenues();
  const actions = useBoardActions();
  const { mutate: mutateProfile } = useProfile();
  const { mutate: swrMutate } = useSWRConfig();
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
      // Refresh /api/venues so newly discovered OpenAlex venues appear in the shared backlog
      void swrMutate("/api/venues");
      return {
        total_papers: r.total_papers,
        candidates: r.candidates.map((c) => ({
          name: c.name,
          type: c.type,
          catalogue_id: c.venue_id,
          review_status: c.venue?.review_status ?? null,
          in_catalogue: !!c.venue,
          similar_papers: c.hits,
          score: Math.round(c.score * 100) / 100,
          example_papers: c.evidence.slice(0, 2).map((p) => `${p.title} (${p.year})`),
          h_index: c.metrics?.h_index ?? null,
          open_access: c.metrics?.is_oa ?? null,
          apc_usd: c.metrics?.apc_usd ?? null,
          acceptance_posterior: c.acceptance_estimate
            ? {
                mean_pct: Math.round(c.acceptance_estimate.mean * 1000) / 10,
                ci80_pct: [
                  Math.round(c.acceptance_estimate.ci80[0] * 1000) / 10,
                  Math.round(c.acceptance_estimate.ci80[1] * 1000) / 10,
                ],
                prior: c.acceptance_estimate.prior_label,
              }
            : null,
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
      // Omitted fields keep their value on the board (null would clear): a venue the user already follows
      // keeps their note unless the user dictated a new one, and stays "added by" whoever added it.
      const following = byId[venue_id]?.my?.status === "following";
      await actions.follow(venue_id, { ...(note ? { note } : {}), ...(following ? {} : { added_by: "assistant" as const }) });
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
    name: "read_paper_link",
    description:
      "Read a scholarly paper directly from an arXiv link (https://arxiv.org/pdf/... or /abs/...), OpenReview URL, DOI, or public PDF/HTML paper URL. Returns title, authors, abstract and extracted text.",
    parameters: z.object({
      url: z.string().min(4).max(600).describe("The arXiv link, OpenReview URL, DOI, or public PDF URL"),
    }),
    handler: async ({ url }) => {
      try {
        const res = await api<{ title: string; abstract: string | null; authors: string[]; year: number | null; url: string; text: string }>(
          "/api/me/fetch-paper",
          { json: { url } },
        );
        return { ok: true, ...res };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : "Could not read that paper link." };
      }
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Reading paper from link…" />;
      const r = parseResult<{ ok?: boolean; title?: string; error?: string }>(result);
      if (r?.ok === false) return <Done text={r.error ?? "Could not open that link"} />;
      return <Done text={`Read paper: ${r?.title ?? "loaded"}`} />;
    },
  });

  useFrontendTool({
    name: "delegate_to_hermes",
    description:
      "Hand off an open web-browsing or venue-verification task to Hermes (the background agent with full web/browser access) whenever OpenAlex or the local database does not have the answer — e.g. checking an official CFP, workshop/special issue, submission rules, journal review turnaround, or acceptance rate.",
    parameters: z.object({
      question: z.string().min(4).max(500).describe("Concrete question for Hermes to verify on official web sources"),
      venue_id: z.string().max(80).optional().describe("Catalogue/backlog venue_id if applicable"),
      name: z.string().max(200).optional().describe("Venue or event name"),
      url: z.string().max(400).optional().describe("Official homepage or CFP URL if known"),
    }),
    handler: async (body) => {
      const t = await api<Task>("/api/hermes/delegate", { json: body });
      return {
        task_id: t.id,
        status: t.status,
        note: "Hermes has taken over this web-research task in the background (starts within ~15s); the live card in chat will display its answer as soon as it finishes.",
        _task: t,
      };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Handing off to Hermes agent…" />;
      const r = parseResult<{ _task: Task }>(result);
      return <HermesTaskCard initialTask={r?._task ?? null} />;
    },
  });

  useFrontendTool({
    name: "check_hermes_tasks",
    description: "Check the status and findings (`result`) of tasks the user or assistant delegated to Hermes.",
    parameters: z.object({}),
    handler: async () => api<Task[]>("/api/me/tasks"),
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
    name: "resolve_researcher_profile",
    description:
      "Given a Google Scholar profile link, Semantic Scholar link, ORCID iD, or researcher name + affiliation, search OpenAlex and Semantic Scholar to cross-discover their ORCID, OpenAlex author ID, Semantic Scholar ID and sample papers. Always show the match and ask the user 'Is that you?' before calling import_publications (unless they gave their exact ORCID directly).",
    parameters: z.object({
      query: z.string().max(200).optional().describe("Researcher name or pasted link/ID"),
      google_scholar_url: z.string().max(400).optional(),
      orcid: z.string().max(200).optional(),
      semantic_scholar_url: z.string().max(300).optional(),
      affiliation: z.string().max(200).optional(),
    }),
    handler: async (body) => {
      const r = await api<{
        query_name: string | null;
        scholar_url: string | null;
        scholar_parsed: boolean;
        candidates: AuthorCandidate[];
      }>("/api/me/profile/resolve-author", { json: body });
      return { ...r, _candidates: r.candidates };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Looking up OpenAlex, Semantic Scholar & ORCID profiles…" />;
      const r = parseResult<{ _candidates: AuthorCandidate[] }>(result);
      return <AuthorMatchCards candidates={r?._candidates ?? []} />;
    },
  });

  useFrontendTool({
    name: "find_semantic_scholar_author",
    description: "Look up Semantic Scholar author profiles by name (prefer resolve_researcher_profile to find OpenAlex + ORCID + Semantic Scholar together).",
    parameters: z.object({ name: z.string() }),
    handler: async ({ name }) => api(`/api/me/profile/s2-search?name=${encodeURIComponent(name)}`),
  });

  useFrontendTool({
    name: "import_publications",
    description:
      "Save all confirmed researcher profile links (ORCID, OpenAlex author ID, Semantic Scholar ID, Google Scholar URL, homepage) and import publications from OpenAlex and Semantic Scholar, deriving top topics and venues.",
    parameters: z.object({
      orcid: z.string().optional(),
      openalex_id: z.string().optional().describe("OpenAlex author id, e.g. A5023888391"),
      semantic_scholar_id: z.string().optional().describe("Numeric Semantic Scholar author id or profile URL"),
      google_scholar_url: z.string().optional(),
      homepage: z.string().optional(),
    }),
    handler: async (body) => {
      const p = await api<Profile>("/api/me/profile/import", { json: body });
      await Promise.all([mutateProfile(), swrMutate("/api/venues")]);
      return {
        publications: p.publications.length,
        linked: p.links,
        top_topics: p.derived.topics.slice(0, 8),
        top_venues: p.derived.venues.slice(0, 8),
      };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Linking accounts & importing publications…" />;
      const r = parseResult<{ publications: number }>(result);
      return <Done text={`Imported ${r?.publications ?? 0} publications`} />;
    },
  });

  useFrontendTool({
    name: "list_my_projects",
    description: "List the user's paper project workspaces with their ids, stages, top candidate venues and acceptance intervals.",
    parameters: z.object({}),
    handler: async () => api("/api/me/projects"),
  });

  useFrontendTool({
    name: "get_project",
    description:
      "Read a paper project workspace: title, abstract, manuscript stage, Bayesian rubric, candidate venues with acceptance posteriors (mean and 80% credible interval), review durations, deadlines and sequential submission pathways.",
    parameters: z.object({ project_id: z.string() }),
    handler: async ({ project_id }) => {
      const p = await api<Project>(`/api/me/projects/${encodeURIComponent(project_id)}`);
      return {
        id: p.id,
        title: p.title,
        stage: p.stage,
        abstract: p.abstract ? p.abstract.slice(0, 4000) : null,
        queries: p.queries,
        rubric: p.rubric,
        weights: p.weights,
        strategy_notes: p.strategy_notes,
        candidates: p.candidates.map((c) => ({
          key: c.key,
          venue_id: c.venue_id,
          short: c.short,
          name: c.name,
          type: c.type,
          tier: c.venue?.tier ?? null,
          similar_papers: c.hits,
          scope_fit: c.scope_fit,
          strategy_role: c.strategy_role,
          posterior_mean_pct: Math.round(c.posterior.mean * 1000) / 10,
          ci80_pct: [Math.round(c.posterior.ci80[0] * 1000) / 10, Math.round(c.posterior.ci80[1] * 1000) / 10],
          prior: c.posterior.prior_label,
          pareto: c.pareto,
          review_days: c.turnaround_days,
          next_deadline: c.venue?.next_deadline
            ? `${c.venue.next_deadline.label} ${c.venue.next_deadline.date}${c.venue.next_deadline.status === "estimated" ? " (estimated)" : ""}`
            : null,
        })),
        pathways: p.pathways,
      };
    },
  });

  useFrontendTool({
    name: "save_paper_project",
    description:
      "Create a new paper project workspace or update an existing one (`project_id`), optionally scoring the manuscript's 4 rubric dimensions (1..5, where 3.0 is an average valid submission) and discovering candidate venues on OpenAlex to compute Bayesian acceptance posteriors.",
    parameters: z.object({
      project_id: z.string().optional().describe("Omit to create a new project; pass an existing id to update it."),
      title: z.string().min(2).max(300).optional(),
      abstract: z.string().max(15000).optional(),
      stage: z.enum(["idea", "draft", "submission_ready"]).optional(),
      queries: z.array(z.string()).min(1).max(6).optional().describe("2-5 short OpenAlex topic/method search queries"),
      rubric: z
        .object({
          rigour: z.number().min(1).max(5).describe("Methodological/theoretical soundness (3.0 = typical valid submission)"),
          novelty: z.number().min(1).max(5).describe("Originality of contribution (1..5)"),
          empirical: z.number().min(1).max(5).describe("Depth of evaluation/evidence (1..5)"),
          clarity: z.number().min(1).max(5).describe("Presentation clarity and completeness (1..5)"),
          note: z.string().max(1200).optional().describe("1-2 sentences explaining strengths and gaps driving the score"),
        })
        .optional(),
      weights: z
        .object({
          prestige: z.number().min(0).max(1),
          acceptance: z.number().min(0).max(1),
          speed: z.number().min(0).max(1),
        })
        .optional(),
      open_access_only: z.boolean().optional(),
      discover: z.boolean().optional().describe("Run OpenAlex venue search to populate/refresh candidates"),
    }),
    handler: async ({ project_id, title, abstract, stage, queries, rubric, weights, open_access_only, discover }) => {
      const rubricBody = rubric ? { ...rubric, assessed_by: "assistant" as const } : undefined;
      let proj: Project;
      if (project_id) {
        const patch: Record<string, unknown> = {};
        if (title !== undefined) patch.title = title;
        if (abstract !== undefined) patch.abstract = abstract;
        if (stage !== undefined) patch.stage = stage;
        if (queries !== undefined) patch.queries = queries;
        if (rubricBody !== undefined) patch.rubric = rubricBody;
        if (weights !== undefined) patch.weights = weights;
        if (open_access_only !== undefined) patch.open_access_only = open_access_only;
        proj = await api<Project>(`/api/me/projects/${encodeURIComponent(project_id)}`, { method: "PATCH", json: patch });
      } else {
        proj = await api<Project>("/api/me/projects", {
          json: {
            title: title || "Untitled manuscript",
            abstract: abstract ?? null,
            stage: stage ?? "draft",
            queries,
            rubric: rubricBody,
            weights,
            open_access_only: open_access_only ?? false,
          },
        });
      }
      if (discover ?? !project_id) {
        proj = await api<Project>(`/api/me/projects/${encodeURIComponent(proj.id)}/discover`, {
          json: queries ? { queries } : {},
        });
      }
      await Promise.all([swrMutate("/api/me/projects"), swrMutate(`/api/me/projects/${proj.id}`, proj, { revalidate: false })]);
      return {
        project_id: proj.id,
        url: `/projects/${proj.id}`,
        candidates: proj.candidates.slice(0, 8).map((c) => ({
          key: c.key,
          venue_id: c.venue_id,
          short: c.short,
          posterior_mean_pct: Math.round(c.posterior.mean * 1000) / 10,
          ci80_pct: [Math.round(c.posterior.ci80[0] * 1000) / 10, Math.round(c.posterior.ci80[1] * 1000) / 10],
          prior: c.posterior.prior_label,
          review_days: c.turnaround_days,
          next_deadline: c.venue?.next_deadline?.date ?? null,
        })),
        pathways: proj.pathways,
        _project: proj,
      };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Updating project & computing Bayesian posteriors…" />;
      const r = parseResult<{ _project: Project }>(result);
      return <ProjectStrategyCard project={r?._project ?? null} />;
    },
  });

  useFrontendTool({
    name: "plan_project_strategy",
    description:
      "Record per-venue scope-fit scores (1..5), strategy roles ('ambitious' | 'target' | 'fallback'), short notes, and an overall sequential publication strategy summary on a paper project.",
    parameters: z.object({
      project_id: z.string(),
      venues: z
        .array(
          z.object({
            key_or_venue_id: z.string().describe("Catalogue venue_id (e.g. 'acl') or candidate key (e.g. 'openalex:S123')"),
            scope_fit: z.number().min(1).max(5).optional().describe("Thematic & methodological fit to this specific venue (1..5)"),
            strategy_role: z.enum(["ambitious", "target", "fallback"]).optional(),
            note: z.string().max(400).optional(),
          }),
        )
        .max(12)
        .optional(),
      strategy_notes: z.string().max(4000).optional().describe("Concise multi-step publication strategy summary saved to the project"),
    }),
    handler: async ({ project_id, venues: items, strategy_notes }) => {
      let proj: Project | null = null;
      for (const item of items ?? []) {
        proj = await api<Project>(
          `/api/me/projects/${encodeURIComponent(project_id)}/candidates/${encodeURIComponent(item.key_or_venue_id)}`,
          {
            method: "PUT",
            json: {
              ...(item.scope_fit !== undefined ? { scope_fit: item.scope_fit } : {}),
              ...(item.strategy_role !== undefined ? { strategy_role: item.strategy_role } : {}),
              ...(item.note !== undefined ? { note: item.note } : {}),
            },
          },
        );
      }
      if (strategy_notes !== undefined) {
        proj = await api<Project>(`/api/me/projects/${encodeURIComponent(project_id)}`, {
          method: "PATCH",
          json: { strategy_notes },
        });
      }
      if (!proj) proj = await api<Project>(`/api/me/projects/${encodeURIComponent(project_id)}`);
      await Promise.all([swrMutate("/api/me/projects"), swrMutate(`/api/me/projects/${proj.id}`, proj, { revalidate: false })]);
      return {
        project_id: proj.id,
        top_candidates: proj.candidates.slice(0, 6).map((c) => ({
          short: c.short,
          role: c.strategy_role,
          posterior_mean_pct: Math.round(c.posterior.mean * 1000) / 10,
          ci80_pct: [Math.round(c.posterior.ci80[0] * 1000) / 10, Math.round(c.posterior.ci80[1] * 1000) / 10],
        })),
        pathways: proj.pathways,
        _project: proj,
      };
    },
    render: ({ status, result }) => {
      if (status !== "complete") return <Working text="Saving venue fit & strategy plan…" />;
      const r = parseResult<{ _project: Project }>(result);
      return <ProjectStrategyCard project={r?._project ?? null} />;
    },
  });

  return null;
}

function Context() {
  const { user } = useSession();
  const { profile } = useProfile();
  const { venues } = useVenues();
  const { board } = useBoard();
  const { projects } = useProjects(!!user);
  const pathname = usePathname();
  const activeProjectId = pathname.startsWith("/projects/") ? pathname.split("/")[2] || null : null;
  const { project: activeProject } = useProject(activeProjectId, !!user && !!activeProjectId);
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
      paper_projects: projects.map((p) => ({ id: p.id, title: p.title, stage: p.stage, candidates: p.candidate_count })),
    },
  });
  useAgentContext({
    description: "Active paper project workspace (when viewing /projects/<id>)",
    value: activeProject
      ? {
          project_id: activeProject.id,
          title: activeProject.title,
          stage: activeProject.stage,
          has_abstract: !!activeProject.abstract,
          rubric: activeProject.rubric
            ? {
                rigour: activeProject.rubric.rigour,
                novelty: activeProject.rubric.novelty,
                empirical: activeProject.rubric.empirical,
                clarity: activeProject.rubric.clarity,
                assessed_by: activeProject.rubric.assessed_by,
              }
            : null,
          weights: {
            prestige: activeProject.weights.prestige,
            acceptance: activeProject.weights.acceptance,
            speed: activeProject.weights.speed,
          },
          candidate_count: activeProject.candidates.length,
          top_pathways: activeProject.pathways.slice(0, 2).map((p) => p.summary),
        }
      : null,
  });
  useAgentContext({ description: "Page the user is looking at", value: pathname });
  useAgentContext({ description: "Today's date", value: new Date().toISOString().slice(0, 10) });
  useConfigureSuggestions({
    suggestions: activeProjectId
      ? [
          {
            title: "Assess paper & acceptance intervals",
            message: `Read my active project (${activeProjectId}), score its rubric honestly, assess scope fit for the top venues, and explain the Bayesian acceptance intervals.`,
          },
          {
            title: "Plan an ambitious → fallback strategy",
            message: `For project ${activeProjectId}, recommend a concrete sequential submission strategy (ambitious target, notification timeline, and realistic fallback) given my preferences.`,
          },
          {
            title: "Fastest path to publication",
            message: `For project ${activeProjectId}, compare fast-turnaround journals and upcoming conferences if speed to decision is my main priority.`,
          },
        ]
      : [
          { title: "Where should I submit my paper?", message: "I have a paper I want to submit. Can you set up a project workspace, estimate acceptance probabilities and suggest a strategy?" },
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
