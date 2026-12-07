"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { ArrowRight, Check, ExternalLink, Loader2, Plus } from "lucide-react";
import { AnimatedAvatar } from "@/components/animated-avatar";
import { Button } from "@/components/ui/button";
import { TierBadge, CountPill, Approx } from "@/components/badges";
import { FollowButton } from "@/components/follow-button";
import { fmtPct } from "@/components/project-charts";
import { api, fetcher } from "@/lib/api";
import { fDay } from "@/lib/dates";
import type { AuthorCandidate, Candidate, Profile, Project, Task, Venue } from "@/lib/types";
import { useBoardActions } from "@/hooks/data";
import { toast } from "sonner";

export function parseResult<T>(result: unknown): T | null {
  if (result == null) return null;
  if (typeof result === "string") {
    try {
      return JSON.parse(result) as T;
    } catch {
      return null;
    }
  }
  return result as T;
}

export function Working({ text }: { text: string }) {
  return (
    <div className="my-2 flex items-center gap-2.5 border border-border bg-[var(--sand-light)] px-3 py-2 text-[13px] text-muted-foreground">
      <AnimatedAvatar size={30} thinking /> {text}
    </div>
  );
}

export function Done({ text }: { text: string }) {
  return (
    <div className="my-2 flex items-center gap-2 border-l-2 border-black bg-[var(--sand-light)] px-3 py-2 text-[13px]">
      <Check className="size-3.5" /> {text}
    </div>
  );
}

function AddToCatalog({ c }: { c: Candidate }) {
  const [state, setState] = useState<"idle" | "busy" | Venue>("idle");
  const actions = useBoardActions();
  if (typeof state === "object")
    return (
      <Link href={`/venues/${state.id}`} className="text-[12.5px] font-semibold underline">
        Added · open
      </Link>
    );
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={state === "busy"}
      onClick={async () => {
        setState("busy");
        try {
          const r = await api<{ venue: Venue }>("/api/venues/propose", {
            json: { name: c.name, openalex_id: c.openalex_id, url: c.homepage, kind: c.type === "conference" ? "conference" : "journal" },
          });
          await actions.follow(r.venue.id, { added_by: "assistant" });
          toast(`${r.venue.short} added and followed`, { description: "Its dates will be looked up in the background." });
          setState(r.venue);
        } catch (e) {
          toast.error(e instanceof Error ? e.message : "Could not add it");
          setState("idle");
        }
      }}
    >
      <Plus /> Add & follow
    </Button>
  );
}

export function CandidateCards({ candidates }: { candidates: Candidate[] }) {
  if (!candidates.length) return <Done text="No matching venues found." />;
  return (
    <div className="my-2 space-y-2">
      {candidates.map((c) => {
        const v = c.venue;
        const d = v?.next_deadline;
        return (
          <div key={c.key} className="border border-border bg-white p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  {v && <TierBadge tier={v.tier} className="h-5 min-w-7 text-[11px]" />}
                  <span className="truncate text-[14px] font-bold">{v ? v.short : c.name}</span>
                </div>
                <div className="mt-0.5 truncate text-[12px] text-muted-foreground">
                  {v ? v.name : c.type} · {c.hits} similar {c.hits === 1 ? "paper" : "papers"}
                  {c.metrics?.h_index ? ` · h-index ${c.metrics.h_index}` : ""}
                  {c.metrics?.is_oa ? " · open access" : ""}
                </div>
                {c.acceptance_estimate && (
                  <div className="mt-1 font-mono text-[11.5px] tnum">
                    <span className="font-semibold">Est. {fmtPct(c.acceptance_estimate.mean)}</span>{" "}
                    <span className="text-muted-foreground">
                      [80% CI {fmtPct(c.acceptance_estimate.ci80[0])}–{fmtPct(c.acceptance_estimate.ci80[1])}]
                    </span>
                    {v?.turnaround_resolved && (
                      <span className="text-muted-foreground"> · ~{Math.round(v.turnaround_resolved.days / 7)}w review</span>
                    )}
                  </div>
                )}
              </div>
              {v ? <FollowButton venue={v} /> : <AddToCatalog c={c} />}
            </div>
            {d && (
              <div className="mt-2 flex items-center gap-2 text-[12.5px]">
                <span className="text-muted-foreground">{d.label}:</span>
                <span className="font-mono">
                  <Approx status={d.status} />
                  {fDay(d.date)}
                </span>
                <CountPill date={d} />
              </div>
            )}
            {c.evidence?.[0] && (
              <div className="mt-2 border-t border-dashed border-border pt-2 text-[12px] text-muted-foreground">
                e.g.{" "}
                {c.evidence[0].url ? (
                  <a href={c.evidence[0].url} target="_blank" rel="noreferrer" className="underline">
                    {c.evidence[0].title}
                  </a>
                ) : (
                  c.evidence[0].title
                )}{" "}
                ({c.evidence[0].year})
              </div>
            )}
            {!v && c.homepage && (
              <a href={c.homepage} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-[12px] underline">
                Website <ExternalLink className="size-3" />
              </a>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function ProjectStrategyCard({ project }: { project: Project | null }) {
  if (!project) return <Done text="Project updated." />;
  const top = project.candidates.slice(0, 4);
  const plan = project.pathways[0];
  return (
    <div className="my-2 border border-black bg-white p-3.5 text-[12.5px]">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="font-mono text-[10.5px] font-semibold uppercase tracking-wider text-[var(--bronze)]">
            Project workspace · {project.stage.replace("_", " ")}
          </div>
          <div className="mt-0.5 text-[14px] font-bold leading-snug">{project.title}</div>
        </div>
        <Link
          href={`/projects/${project.id}`}
          className="inline-flex shrink-0 items-center gap-1 border border-black bg-black px-2 py-1 text-[11.5px] font-semibold text-white hover:bg-black/85"
        >
          Open <ArrowRight className="size-3" />
        </Link>
      </div>

      {top.length > 0 && (
        <div className="mt-2.5 divide-y divide-dashed divide-border border-t border-border pt-1.5">
          {top.map((c) => (
            <div key={c.key} className="flex items-center justify-between gap-2 py-1 font-mono text-[11.5px] tnum">
              <span className="truncate font-sans font-semibold">
                {c.short}
                {c.strategy_role && (
                  <span className="ml-1.5 border border-border bg-[var(--sand-light)] px-1 py-0.2 font-mono text-[9.5px] uppercase font-normal">
                    {c.strategy_role}
                  </span>
                )}
              </span>
              <span>
                <strong>{fmtPct(c.posterior.mean)}</strong>{" "}
                <span className="text-muted-foreground">
                  [{fmtPct(c.posterior.ci80[0])}–{fmtPct(c.posterior.ci80[1])}]
                </span>
              </span>
            </div>
          ))}
        </div>
      )}

      {plan && (
        <div className="mt-2 border-t border-border bg-[var(--sand-light)] p-2 text-[11.5px]">
          <span className="font-semibold">Top sequential plan ({fmtPct(plan.cumulative_prob)} cumulative):</span>{" "}
          {plan.step1_name} → if rejected → {plan.step2_name}
        </div>
      )}
    </div>
  );
}

export function AuthorMatchCards({ candidates }: { candidates: AuthorCandidate[] }) {
  const { mutate } = useSWRConfig();
  const [busyIdx, setBusyIdx] = useState<number | null>(null);
  const [linkedIdx, setLinkedIdx] = useState<number | null>(null);

  if (!candidates.length) return <Done text="No matching researcher profile found." />;

  return (
    <div className="my-2 space-y-2">
      {candidates.map((c, idx) => {
        const platforms = [
          c.links.orcid && `ORCID ${c.links.orcid}`,
          c.links.openalex && `OpenAlex ${c.links.openalex}`,
          c.links.semantic_scholar && "Semantic Scholar",
          c.links.google_scholar && "Google Scholar",
        ].filter(Boolean);

        return (
          <div key={`${c.name}-${idx}`} className="border border-border bg-white p-3 text-[12.5px]">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="text-[14px] font-bold">{c.name}</div>
                <div className="mt-0.5 text-[12px] text-muted-foreground">
                  {c.affiliations.length ? c.affiliations.join(" · ") : "Affiliation unlisted"} · {c.works_count}{" "}
                  {c.works_count === 1 ? "work" : "works"}
                  {c.cited_by_count != null ? ` · ${c.cited_by_count} citations` : ""}
                </div>
                {platforms.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {platforms.map((p) => (
                      <span key={p} className="border border-border bg-[var(--sand-light)] px-1.5 py-0.5 font-mono text-[10.5px]">
                        {p}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {linkedIdx === idx ? (
                <span className="inline-flex shrink-0 items-center gap-1 bg-[var(--sand-light)] px-2 py-1 font-semibold text-[11.5px]">
                  <Check className="size-3.5" /> Linked
                </span>
              ) : (
                <Button
                  size="sm"
                  disabled={busyIdx !== null || (!c.links.orcid && !c.links.openalex && !c.links.semantic_scholar)}
                  onClick={async () => {
                    setBusyIdx(idx);
                    try {
                      const p = await api<Profile>("/api/me/profile/import", {
                        json: {
                          ...(c.links.orcid ? { orcid: c.links.orcid } : {}),
                          ...(c.links.openalex ? { openalex_id: c.links.openalex } : {}),
                          ...(c.links.semantic_scholar ? { semantic_scholar_id: c.links.semantic_scholar } : {}),
                          ...(c.links.google_scholar ? { google_scholar_url: c.links.google_scholar } : {}),
                        },
                      });
                      await Promise.all([mutate("/api/me/profile", p, { revalidate: false }), mutate("/api/venues")]);
                      setLinkedIdx(idx);
                      toast(`Linked profiles & imported ${p.publications.length} publications`);
                    } catch (e) {
                      toast.error(e instanceof Error ? e.message : "Could not import profile");
                    } finally {
                      setBusyIdx(null);
                    }
                  }}
                >
                  {busyIdx === idx && <Loader2 className="size-3.5 animate-spin" />}
                  Yes, link &amp; import
                </Button>
              )}
            </div>

            {c.sample_papers.length > 0 && (
              <div className="mt-2 border-t border-dashed border-border pt-1.5 text-[11.5px] text-muted-foreground">
                Recent: {c.sample_papers.slice(0, 2).join(" · ")}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function HermesTaskCard({ initialTask }: { initialTask: Task | null }) {
  const { mutate } = useSWRConfig();
  const tid = initialTask?.id;
  const { data: live } = useSWR<Task>(tid ? `/api/me/tasks/${tid}` : null, fetcher, {
    fallbackData: initialTask ?? undefined,
    refreshInterval: (latest) => (!latest || latest.status === "open" ? 4000 : 0),
  });
  const task = live ?? initialTask;

  useEffect(() => {
    if (task?.status === "done") {
      void mutate("/api/venues");
      if (task.venue_id) void mutate(`/api/venues/${task.venue_id}`);
    }
  }, [task?.status, task?.venue_id, mutate]);

  if (!task) return <Done text="Dispatched task to Hermes." />;
  const open = task.status === "open";

  return (
    <div className="my-2 border border-black bg-[var(--sand-light)] p-3 text-[12.5px]">
      <div className="flex items-start gap-2.5">
        {open ? <AnimatedAvatar size={32} thinking /> : <Check className="mt-0.5 size-4 shrink-0 text-[var(--ok)]" />}
        <div className="min-w-0 flex-1">
          <div className="font-mono text-[10.5px] font-semibold uppercase tracking-wider text-[var(--bronze)]">
            Hermes background agent · {open ? "browsing official sources…" : task.status}
          </div>
          <div className="mt-0.5 font-semibold">
            {task.payload.name ? `${task.payload.name}: ` : ""}
            {task.payload.note || (task.kind === "research_venue" ? "Full venue curation" : "Official date check")}
          </div>
          {open ? (
            <div className="mt-1 text-[11.5px] text-muted-foreground">
              Hermes picks up new tasks every ~15 seconds. This card updates automatically when it finishes.
            </div>
          ) : (
            task.result && <div className="mt-1.5 border-t border-border pt-1.5 leading-relaxed text-black/85">{task.result}</div>
          )}
          {task.venue_id && (
            <Link href={`/venues/${task.venue_id}`} className="mt-1.5 inline-flex items-center gap-1 font-semibold underline">
              Open venue page <ArrowRight className="size-3" />
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}
