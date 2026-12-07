"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ExternalLink, MessageSquareText, Plus, RefreshCw, SlidersHorizontal, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Container, Loading, SectionTitle } from "@/components/page-header";
import { Approx, CountPill, TierBadge } from "@/components/badges";
import { FollowButton } from "@/components/follow-button";
import { PosteriorSparkline, ProjectTradeoffChart, StrategyPathwaysPanel } from "@/components/project-charts";
import { useAssistant } from "@/components/assistant/assistant-context";
import { useBoardActions, useProject, useProjects, useSession, useVenues } from "@/hooks/data";
import { api } from "@/lib/api";
import { fDay } from "@/lib/dates";
import type { Project, ProjectCandidate, ProjectStage, StrategyRole, Venue } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGE_LABEL: Record<ProjectStage, string> = {
  idea: "Early idea",
  draft: "Working draft",
  submission_ready: "Submission-ready",
};

const ROLE_STYLE: Record<StrategyRole, string> = {
  ambitious: "border-black bg-black text-white",
  target: "border-black bg-white text-black",
  fallback: "border-[var(--bronze)] bg-[var(--sand-light)] text-[var(--bronze)]",
};

function AddToCatalogueButton({ cand, onAdded }: { cand: ProjectCandidate; onAdded: (vid: string) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const board = useBoardActions();
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          const r = await api<{ venue: Venue }>("/api/venues/propose", {
            json: {
              name: cand.name,
              openalex_id: cand.openalex_id,
              url: cand.homepage,
              kind: cand.type === "conference" ? "conference" : "journal",
            },
          });
          await board.follow(r.venue.id, { added_by: "user" });
          await onAdded(r.venue.id);
          toast(`${r.venue.short} added to catalogue and followed`);
        } catch (e) {
          toast.error(e instanceof Error ? e.message : "Could not add venue");
        } finally {
          setBusy(false);
        }
      }}
    >
      <Plus /> Track
    </Button>
  );
}

export function ProjectDetail({ id }: { id: string }) {
  const { user, isLoading: sLoading } = useSession();
  const { project, error, isLoading, mutate } = useProject(id, !!user);
  const { mutate: mutateList } = useProjects(!!user);
  const { venues } = useVenues();
  const router = useRouter();

  useEffect(() => {
    if (!sLoading && !user) router.replace(`/login?next=/projects/${id}`);
  }, [sLoading, user, router, id]);

  if (sLoading || !user || isLoading) return <Loading />;
  if (error || !project) {
    return (
      <Container className="py-20">
        Project not found.{" "}
        <Link href="/projects" className="link-u">
          Back to projects
        </Link>
      </Container>
    );
  }

  return (
    <ProjectWorkspace
      key={`${project.id}:${project.updated_at}`}
      project={project}
      venues={venues}
      mutate={mutate}
      mutateList={mutateList}
    />
  );
}

function ProjectWorkspace({
  project: p,
  venues,
  mutate,
  mutateList,
}: {
  project: Project;
  venues: Venue[];
  mutate: ReturnType<typeof useProject>["mutate"];
  mutateList: ReturnType<typeof useProjects>["mutate"];
}) {
  const assistant = useAssistant();

  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [discovering, setDiscovering] = useState(false);
  const [showManuscript, setShowManuscript] = useState(false);
  const [showCalibrator, setShowCalibrator] = useState(false);
  const [addVid, setAddVid] = useState("");

  const [queriesText, setQueriesText] = useState(() => p.queries.join("\n"));
  const [abstractDraft, setAbstractDraft] = useState(() => p.abstract ?? "");
  const [rigour, setRigour] = useState(() => p.rubric?.rigour ?? 3.2);
  const [novelty, setNovelty] = useState(() => p.rubric?.novelty ?? 3.2);
  const [empirical, setEmpirical] = useState(() => p.rubric?.empirical ?? 3.2);
  const [clarity, setClarity] = useState(() => p.rubric?.clarity ?? 3.2);
  const [wPrestige, setWPrestige] = useState(() => p.weights.prestige);
  const [wAccept, setWAccept] = useState(() => p.weights.acceptance);
  const [wSpeed, setWSpeed] = useState(() => p.weights.speed);

  const existingVenueIds = new Set(p.candidates.map((c) => c.venue_id).filter(Boolean));
  const addableVenues = venues.filter((v) => !existingVenueIds.has(v.id));

  async function patchProject(body: Record<string, unknown>, msg?: string) {
    const updated = await api<Project>(`/api/me/projects/${p.id}`, { method: "PATCH", json: body });
    await mutate(updated, { revalidate: false });
    void mutateList();
    if (msg) toast(msg);
  }

  async function runDiscovery(customQueries?: string[]) {
    setDiscovering(true);
    try {
      const qs = (customQueries ?? queriesText.split("\n")).map((s) => s.trim()).filter(Boolean).slice(0, 6);
      const updated = await api<Project>(`/api/me/projects/${p.id}/discover`, {
        json: qs.length ? { queries: qs } : {},
      });
      await mutate(updated, { revalidate: false });
      void mutateList();
      toast(`Updated venue pool (${updated.total_papers} OpenAlex papers scanned)`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "OpenAlex search failed");
    } finally {
      setDiscovering(false);
    }
  }

  async function updateCandidate(keyOrVid: string, body: Record<string, unknown>) {
    const updated = await api<Project>(`/api/me/projects/${p.id}/candidates/${encodeURIComponent(keyOrVid)}`, {
      method: "PUT",
      json: body,
    });
    await mutate(updated, { revalidate: false });
    void mutateList();
  }

  async function removeCandidate(keyOrVid: string) {
    const updated = await api<Project>(`/api/me/projects/${p.id}/candidates/${encodeURIComponent(keyOrVid)}`, {
      method: "DELETE",
    });
    await mutate(updated, { revalidate: false });
    void mutateList();
  }

  return (
    <Container className="pb-20">
      {/* Header */}
      <div className="pt-10 pb-8 md:pt-12">
        <Link href="/projects" className="kicker hover:underline">
          ← All paper projects
        </Link>
        <div className="mt-3 flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
          <div className="max-w-3xl">
            <h1 className="text-[32px] leading-[1.1] font-bold sm:text-[42px]">{p.title}</h1>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
              {(["idea", "draft", "submission_ready"] as ProjectStage[]).map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => void patchProject({ stage: st }, `Stage set to ${STAGE_LABEL[st]}`)}
                  className={cn(
                    "border px-2.5 py-1 font-mono text-[11.5px] font-semibold uppercase transition-colors",
                    p.stage === st ? "border-black bg-black text-white" : "border-border bg-white text-muted-foreground hover:border-black",
                  )}
                >
                  {STAGE_LABEL[st]}
                </button>
              ))}
              <span className="ml-1 text-muted-foreground">
                · {p.candidates.length} candidate {p.candidates.length === 1 ? "venue" : "venues"}
                {p.total_papers ? ` · ${p.total_papers} similar OpenAlex works` : ""}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {assistant && (
              <Button
                onClick={() => {
                  assistant.setOpen(true);
                }}
              >
                <MessageSquareText /> Advise with assistant
              </Button>
            )}
            <Button variant="outline" disabled={discovering} onClick={() => void runDiscovery()}>
              <RefreshCw className={cn(discovering && "animate-spin")} />
              {discovering ? "Searching…" : "Refresh OpenAlex pool"}
            </Button>
            {p.candidates.some((c) => c.venue?.review_status === "backlog") && (
              <Button
                variant="outline"
                onClick={async () => {
                  const uncurated = p.candidates.filter((c) => c.venue_id && c.venue?.review_status === "backlog").slice(0, 5);
                  for (const c of uncurated) {
                    await api("/api/hermes/delegate", {
                      json: {
                        venue_id: c.venue_id,
                        name: c.name,
                        url: c.homepage,
                        question: "Research official homepage, scope, tier, acceptance rate, review turnaround and upcoming deadlines.",
                      },
                    });
                  }
                  toast(`Sent ${uncurated.length} backlog ${uncurated.length === 1 ? "venue" : "venues"} to Hermes for deep web research`);
                }}
              >
                Send backlog to Hermes
              </Button>
            )}
            <Button variant="outline" onClick={() => setShowCalibrator((v) => !v)}>
              <SlidersHorizontal /> Bayesian rubric &amp; goals
            </Button>
            <Button variant="ghost" onClick={() => setShowManuscript((v) => !v)}>
              {showManuscript ? "Hide manuscript" : "Manuscript & queries"}
            </Button>
          </div>
        </div>
      </div>

      {/* Collapsible Manuscript & Search Queries Editor */}
      {showManuscript && (
        <div className="mb-8 grid gap-5 border border-black bg-[var(--sand-light)] p-5 lg:grid-cols-[1.5fr_1fr]">
          <div>
            <div className="text-[13px] font-bold">Abstract / manuscript excerpt</div>
            <textarea
              rows={6}
              value={abstractDraft}
              onChange={(e) => setAbstractDraft(e.target.value)}
              placeholder="Paste the abstract or key sections so the assistant can assess scope fit and methodological maturity."
              className="mt-1.5 w-full border border-input bg-white p-3 text-[13.5px] leading-relaxed focus:border-black focus:outline-none"
            />
            <div className="mt-2 flex justify-end">
              <Button
                size="sm"
                variant="outline"
                onClick={() => void patchProject({ abstract: abstractDraft || null }, "Manuscript text saved")}
              >
                Save text
              </Button>
            </div>
          </div>
          <div>
            <div className="text-[13px] font-bold">OpenAlex search queries (one per line, up to 6)</div>
            <textarea
              rows={6}
              value={queriesText}
              onChange={(e) => setQueriesText(e.target.value)}
              className="mt-1.5 w-full border border-input bg-white p-3 font-mono text-[12.5px] leading-relaxed focus:border-black focus:outline-none"
            />
            <div className="mt-2 flex justify-end gap-2">
              <Button
                size="sm"
                disabled={discovering}
                onClick={() => void runDiscovery(queriesText.split("\n"))}
              >
                Save &amp; search OpenAlex
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Bayesian Rubric & Strategy Goal Weights Strip */}
      {(showCalibrator || p.rubric) && (
        <div className="mb-8 grid gap-6 border border-border bg-[var(--sand-light)] p-5 lg:grid-cols-[1.35fr_1fr]">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="kicker">Bayesian likelihood update</div>
                <div className="text-[16px] font-bold">
                  Manuscript readiness rubric{" "}
                  {p.rubric ? (
                    <span className="ml-1 border border-border bg-white px-2 py-0.5 font-mono text-[11px] font-normal text-muted-foreground">
                      {p.rubric.assessed_by === "assistant" ? "scored by assistant" : "manual / what-if"}
                    </span>
                  ) : (
                    <span className="ml-1 font-mono text-[11.5px] font-normal text-muted-foreground">
                      (not set — posteriors reflect prior + OpenAlex fit only)
                    </span>
                  )}
                </div>
              </div>
              <div className="flex gap-2">
                {p.rubric && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void patchProject({ rubric: null }, "Cleared rubric (using prior + topical fit only)")}
                  >
                    Reset to prior + fit
                  </Button>
                )}
                <Button
                  size="sm"
                  onClick={() =>
                    void patchProject(
                      {
                        rubric: {
                          rigour,
                          novelty,
                          empirical,
                          clarity,
                          assessed_by: "user",
                          note: p.rubric?.note ?? null,
                        },
                      },
                      "Updated Bayesian posteriors",
                    )
                  }
                >
                  Apply rubric
                </Button>
              </div>
            </div>

            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              {(
                [
                  ["Rigour & soundness", rigour, setRigour],
                  ["Novelty", novelty, setNovelty],
                  ["Empirical depth", empirical, setEmpirical],
                  ["Presentation clarity", clarity, setClarity],
                ] as const
              ).map(([label, val, setter]) => (
                <label key={label} className="block bg-white p-2.5 border border-border">
                  <div className="flex justify-between text-[12.5px]">
                    <span className="font-semibold">{label}</span>
                    <span className="font-mono font-bold">{val.toFixed(1)} / 5</span>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={5}
                    step={0.2}
                    value={val}
                    onChange={(e) => setter(Number(e.target.value))}
                    className="mt-1.5 w-full accent-black"
                  />
                </label>
              ))}
            </div>
            {p.rubric?.note && <p className="mt-2.5 text-[12.5px] text-black/75">{p.rubric.note}</p>}
          </div>

          <div className="flex flex-col justify-between border-t border-border pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
            <div>
              <div className="kicker">Decision preferences</div>
              <div className="text-[16px] font-bold">Strategy trade-off weights</div>
              <p className="mt-1 text-[12.5px] text-muted-foreground">
                Controls utility ranking and which sequential pathways come first.
              </p>
              <div className="mt-3 space-y-2.5">
                {(
                  [
                    ["Venue prestige & impact", wPrestige, setWPrestige],
                    ["Acceptance probability", wAccept, setWAccept],
                    ["Fast review turnaround", wSpeed, setWSpeed],
                  ] as const
                ).map(([label, val, setter]) => (
                  <label key={label} className="block">
                    <div className="flex justify-between text-[12.5px]">
                      <span>{label}</span>
                      <span className="font-mono">{Math.round(val * 100)}</span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.05}
                      value={val}
                      onChange={(e) => setter(Number(e.target.value))}
                      className="w-full accent-black"
                    />
                  </label>
                ))}
              </div>
            </div>
            <div className="mt-3 flex justify-end">
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  void patchProject(
                    { weights: { prestige: wPrestige, acceptance: wAccept, speed: wSpeed } },
                    "Re-ranked venues & pathways",
                  )
                }
              >
                Update ranking
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Visualisation 1: Trade-off Pareto Scatter Plot */}
      {p.candidates.length > 0 && (
        <div className="mb-12">
          <ProjectTradeoffChart candidates={p.candidates} selectedKey={selectedKey} onSelect={setSelectedKey} />
          <p className="mt-2 text-[12px] text-muted-foreground">
            Note: Posterior distributions combine each venue&apos;s historical acceptance rate (or tier/h-index base rate with wider prior dispersion) with OpenAlex topical similarity and optional rubric scores. They support publication planning rather than predicting peer-review outcomes with certainty.
          </p>
        </div>
      )}

      {/* Visualisation 2: Sequential Submission Pathways & Strategy Advice */}
      <section className="mb-12">
        <SectionTitle aside="Conference → fallback timeline">Sequential publication strategies</SectionTitle>
        {p.strategy_notes && (
          <div className="mb-5 border-l-4 border-black bg-[var(--sand-light)] p-4 text-[14px] leading-relaxed whitespace-pre-line">
            <div className="kicker mb-1">Saved strategy note</div>
            {p.strategy_notes}
          </div>
        )}
        <StrategyPathwaysPanel pathways={p.pathways} />
      </section>

      {/* Visualisation 3: Candidate Comparison Table */}
      <section>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3 border-b-2 border-black pb-2">
          <h2 className="text-[22px] font-bold">Candidate venues ({p.candidates.length})</h2>
          <div className="flex items-center gap-2">
            <select
              value={addVid}
              onChange={(e) => setAddVid(e.target.value)}
              aria-label="Add venue from catalogue"
              className="border border-input bg-white px-2.5 py-1.5 text-[13px] focus:border-black focus:outline-none"
            >
              <option value="">+ Add catalogue venue…</option>
              {addableVenues.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.short} — {v.name}
                </option>
              ))}
            </select>
            {addVid && (
              <Button
                size="sm"
                onClick={async () => {
                  const vid = addVid;
                  setAddVid("");
                  await updateCandidate(vid, { venue_id: vid, pinned: true });
                  toast("Added venue to project");
                }}
              >
                Add
              </Button>
            )}
          </div>
        </div>

        {p.candidates.length === 0 ? (
          <div className="border border-border bg-[var(--sand-light)] p-8 text-center text-[15px] text-muted-foreground">
            No candidate venues yet. Click <strong>Refresh OpenAlex pool</strong> above or add venues from the catalogue selector.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13.5px]">
              <thead>
                <tr className="border-b border-black bg-[var(--sand-light)] text-[11.5px] font-semibold uppercase tracking-wider text-muted-foreground">
                  <th className="py-2.5 pr-3 pl-3">Venue &amp; role</th>
                  <th className="px-3 py-2.5">Acceptance posterior (80% CI)</th>
                  <th className="px-3 py-2.5">Topical fit &amp; evidence</th>
                  <th className="px-3 py-2.5">Next deadline</th>
                  <th className="px-3 py-2.5">Review time</th>
                  <th className="py-2.5 pr-3 pl-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {p.candidates.map((c) => {
                  const v = c.venue;
                  const d = v?.next_deadline;
                  const highlighted = selectedKey === c.key;
                  return (
                    <tr
                      key={c.key}
                      className={cn("align-top transition-colors", highlighted ? "bg-[var(--accent)]" : "hover:bg-[var(--sand-light)]/60")}
                    >
                      {/* Venue & Strategy Role */}
                      <td className="py-3.5 pr-3 pl-3">
                        <div className="flex items-start gap-2.5">
                          {v ? (
                            <TierBadge tier={v.tier} />
                          ) : (
                            <span className="inline-flex h-6 min-w-9 items-center justify-center border border-dashed border-input px-1.5 font-mono text-[11px] text-muted-foreground">
                              OA
                            </span>
                          )}
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {c.venue_id ? (
                                <Link href={`/venues/${c.venue_id}`} className="text-[15.5px] font-bold hover:underline">
                                  {c.short}
                                </Link>
                              ) : (
                                <span className="text-[15px] font-bold">{c.name}</span>
                              )}
                              <span className="font-mono text-[11px] uppercase text-muted-foreground">{c.type}</span>
                              {c.pareto && (
                                <span className="border border-[var(--bronze)] px-1 text-[10px] font-mono uppercase text-[var(--bronze)]">
                                  Pareto
                                </span>
                              )}
                            </div>
                            {v && <div className="max-w-[260px] truncate text-[12px] text-muted-foreground">{v.name}</div>}
                            <div className="mt-1 text-[11.5px] text-muted-foreground font-mono">
                              {v?.h5 ? `h5 ${v.h5}` : c.metrics.h_index ? `h-index ${c.metrics.h_index}` : "unindexed"}
                              {(v?.open_access ?? c.metrics.is_oa) ? " · OA" : ""}
                              {c.metrics.apc_usd ? ` ($${c.metrics.apc_usd})` : ""}
                            </div>

                            {/* Strategy role pills */}
                            <div className="mt-2 flex flex-wrap gap-1">
                              {(["ambitious", "target", "fallback"] as StrategyRole[]).map((role) => {
                                const active = c.strategy_role === role;
                                return (
                                  <button
                                    key={role}
                                    type="button"
                                    onClick={() => void updateCandidate(c.key, { strategy_role: active ? null : role })}
                                    className={cn(
                                      "border px-1.5 py-0.5 font-mono text-[10px] uppercase transition-colors",
                                      active ? ROLE_STYLE[role] : "border-border bg-white text-muted-foreground hover:border-black",
                                    )}
                                  >
                                    {role}
                                  </button>
                                );
                              })}
                            </div>
                            {c.note && <div className="mt-1.5 max-w-[280px] text-[12px] italic text-black/75">{c.note}</div>}
                          </div>
                        </div>
                      </td>

                      {/* Bayesian Posterior Sparkline */}
                      <td className="px-3 py-3.5">
                        <PosteriorSparkline posterior={c.posterior} />
                      </td>

                      {/* Topical fit & evidence */}
                      <td className="max-w-[280px] px-3 py-3.5">
                        <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
                          <span className="font-mono font-semibold">{c.hits} similar</span>
                          {c.scope_fit != null && (
                            <span className="border border-border bg-[var(--sand-light)] px-1.5 py-0.5 font-mono text-[11px]">
                              AI fit {c.scope_fit.toFixed(1)}/5
                            </span>
                          )}
                        </div>
                        {c.evidence[0] && (
                          <div className="mt-1 text-[12px] leading-snug text-muted-foreground">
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
                      </td>

                      {/* Next deadline */}
                      <td className="px-3 py-3.5 whitespace-nowrap">
                        {c.type === "journal" ? (
                          <span className="text-[var(--ok)] font-medium">Rolling</span>
                        ) : d ? (
                          <div>
                            <div className="font-mono text-[13px]">
                              <Approx status={d.status} />
                              {fDay(d.date)}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-muted-foreground">
                              <span>{d.label}</span> · <CountPill date={d} />
                            </div>
                          </div>
                        ) : (
                          <span className="text-muted-foreground">Not in catalogue</span>
                        )}
                      </td>

                      {/* Review turnaround */}
                      <td className="px-3 py-3.5 font-mono text-[12.5px] whitespace-nowrap">
                        {c.turnaround_days ? (
                          <div>
                            <div>~{Math.round(c.turnaround_days / 7)} wks</div>
                            <div className="text-[11px] text-muted-foreground">{c.turnaround_days} days</div>
                          </div>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>

                      {/* Actions */}
                      <td className="py-3.5 pr-3 pl-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {v ? (
                            <FollowButton venue={v} />
                          ) : (
                            <AddToCatalogueButton
                              cand={c}
                              onAdded={async (newVid) => {
                                await updateCandidate(c.key, { venue_id: newVid, pinned: true });
                              }}
                            />
                          )}
                          {!v && c.homepage && (
                            <a
                              href={c.homepage}
                              target="_blank"
                              rel="noreferrer"
                              aria-label="Venue homepage"
                              className="inline-flex size-8 items-center justify-center border border-border hover:border-black"
                            >
                              <ExternalLink className="size-3.5" />
                            </a>
                          )}
                          <button
                            type="button"
                            aria-label={`Remove ${c.short} from project`}
                            onClick={() => void removeCandidate(c.key)}
                            className="inline-flex size-8 items-center justify-center text-muted-foreground hover:text-[var(--urgent)]"
                          >
                            <Trash2 className="size-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </Container>
  );
}
