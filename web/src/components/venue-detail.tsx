"use client";

import Link from "next/link";
import { ArrowUpRight, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Container, Loading } from "./page-header";
import { Flaps } from "./flaps";
import { Approx, CountPill, FieldBadge, TierBadge, UrgencyBadge } from "./badges";
import { FollowButton } from "./follow-button";
import { useSession, useVenue, useVenues } from "@/hooks/data";
import { ago, fDay, fRange, LOCAL_TZ, localDue, nowIso, timeLeft, todayIso } from "@/lib/dates";
import { FIELDS } from "@/lib/fields";
import { api } from "@/lib/api";
import type { Edition, Venue } from "@/lib/types";
import { cn } from "@/lib/utils";

function editionStatus(e: Edition): [string, string] {
  const now = todayIso();
  const fin = e.end || e.start;
  if (fin && fin < now) return ["Last held", "text-muted-foreground border border-border"];
  if (e.start && e.start <= now && fin && fin >= now) return ["Happening now", "bg-black text-white"];
  if (e.dates.some((d) => d.submission && d.due_utc >= nowIso())) return ["Accepting submissions", "bg-[#e6efe8] text-[var(--ok)]"];
  return [e.dates.some((d) => d.submission) ? "Submissions closed" : "Upcoming", "border border-border"];
}

function EditionBlock({ v, e }: { v: Venue; e: Edition }) {
  const [label, cls] = editionStatus(e);
  const now = nowIso();
  return (
    <div className="border border-border">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 bg-[var(--sand-light)] px-4 py-3">
        <span className="text-[17px] font-bold">
          {v.short} {e.year}
        </span>
        <span className="font-mono text-[13px] text-muted-foreground">
          <Approx status={e.status} />
          {fRange(e.start, e.end)}
        </span>
        <span className="text-[13px] text-muted-foreground">· {e.location ?? "location not announced"}</span>
        <span className={cn("ml-auto px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase", cls)}>{label}</span>
      </div>
      {e.dates.length > 0 && (
        <ul className="divide-y divide-dashed divide-border px-4">
          {e.dates.map((d) => {
            const gone = d.due_utc < now;
            return (
              <li key={d.kind + d.label} className={cn("grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-0.5 py-2.5 sm:grid-cols-[minmax(0,1fr)_auto_90px]", gone && "text-muted-foreground")} title={`Your time: ${localDue(d.due_utc)} (${LOCAL_TZ})`}>
                <span className={cn("text-[14px]", d.submission && !gone && "font-semibold")}>{d.label}</span>
                <span className={cn("font-mono text-[13px]", gone && "line-through decoration-border")}>
                  <Approx status={d.status} />
                  {fDay(d.date, { wd: true })} <span className="text-muted-foreground">{d.time || "23:59"} {d.tz || "AoE"}</span>
                </span>
                <span className="col-span-2 sm:col-span-1 sm:text-right">{gone ? <span className="font-mono text-[12px]">passed</span> : <CountPill date={d} />}</span>
              </li>
            );
          })}
        </ul>
      )}
      <div className="px-4 py-3 text-[12.5px] leading-relaxed text-muted-foreground">
        {e.notes && <span>{e.notes} </span>}
        {e.url && (
          <a href={e.url} target="_blank" rel="noreferrer" className="link-u">
            Website
          </a>
        )}
        {e.source && e.source !== e.url && (
          <>
            {" · "}
            <a href={e.source} target="_blank" rel="noreferrer" className="link-u">
              Source
            </a>
          </>
        )}
        {" · "}
        {e.checked_at ? `Checked ${ago(e.checked_at)}` : "Not checked yet"}
      </div>
    </div>
  );
}

function Fact({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[130px_1fr] gap-3 border-b border-border py-2.5 text-[14px] last:border-b-0">
      <dt className="text-muted-foreground">{k}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export function VenueDetail({ id }: { id: string }) {
  const { venue: v, isLoading, error } = useVenue(id);
  const { venues } = useVenues();
  const { user } = useSession();
  if (isLoading) return <Loading />;
  if (error || !v) return <Container className="py-20">This venue does not exist (anymore). <Link href="/venues" className="link-u">Back to all venues</Link></Container>;

  const d = v.next_deadline;
  const t = d ? timeLeft(d) : null;
  const now = todayIso();
  const eds = v.editions.filter((e) => e.year === v.last_event?.year || (e.end || e.start || `${e.year}-12-31`) >= now).reverse();
  const parent = v.parent ? venues.find((x) => x.id === v.parent) : null;

  return (
    <>
      <div className="border-b border-border bg-[var(--sand-light)]">
        <Container className="grid gap-8 py-10 lg:grid-cols-[1fr_auto] lg:py-14">
          <div data-tour="venue-header">
            <Link href="/venues" className="kicker hover:underline">
              ← {FIELDS[v.areas[0]].label}
            </Link>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <TierBadge tier={v.tier} className="h-7 min-w-10 text-[13px]" />
              {v.areas.map((a) => (
                <FieldBadge key={a} field={a} />
              ))}
              {v.kind !== "conference" && <span className="border border-black px-2 text-[11px] font-semibold uppercase">{v.kind}</span>}
              {v.review_status === "proposed" && <span className="border border-dashed border-[var(--bronze)] px-2 text-[11px] text-[var(--bronze)]">researching in background</span>}
              {v.review_status === "backlog" && <span className="border border-dashed border-[var(--input)] px-2 text-[11px] text-muted-foreground">shared backlog · follow to trigger curation</span>}
            </div>
            <h1 className="mt-3 text-[48px] leading-none font-extrabold tracking-[-0.03em] sm:text-[64px]">{v.short}</h1>
            <p className="mt-2 text-[18px] text-black/70">{v.name}</p>
            <p className="mt-5 max-w-2xl text-[17px] leading-relaxed">{v.summary}</p>
            <div className="mt-6 flex flex-wrap gap-2" data-tour="venue-actions">
              <FollowButton venue={v} size="default" />
              <Button variant="outline" render={<a href={v.url} target="_blank" rel="noreferrer" />} nativeButton={false}>
                Website <ArrowUpRight />
              </Button>
              {user && v.kind !== "journal" && (
                <Button
                  variant="ghost"
                  onClick={async () => {
                    try {
                      await api(`/api/venues/${v.id}/request-check`, { method: "POST" });
                      toast("Asked for a date check", { description: "The maintenance agent will look at the official site." });
                    } catch (e) {
                      toast.error(e instanceof Error ? e.message : "Could not request a check");
                    }
                  }}
                >
                  <RefreshCw /> Request a date check
                </Button>
              )}
            </div>
          </div>
          {v.kind === "journal" ? (
            <div className="self-end bg-black p-6 text-white lg:min-w-[340px]" data-tour="venue-next">
              <div className="text-[11px] tracking-[0.14em] text-[var(--sand)] uppercase">Submission</div>
              <div className="mt-2 text-[30px] font-bold">Rolling</div>
              <div className="mt-1 text-white/70">No deadlines. Submit when the paper is ready.</div>
            </div>
          ) : d && t ? (
            <div className="self-end bg-black p-6 text-white lg:min-w-[380px]" data-tour="venue-next">
              <div className="flex items-center justify-between gap-4">
                <span className="text-[11px] tracking-[0.14em] text-[var(--sand)] uppercase">Time left</span>
                <UrgencyBadge date={d} className={cn(d.status === "estimated" && "border-[var(--sand)] text-[var(--sand)]")} />
              </div>
              <div className="mt-3 flex items-end gap-3">
                <Flaps value={t.num} size="lg" tone={t.n < 14 ? "urgent" : d.status === "estimated" ? "estimated" : "default"} />
                <span className="pb-1 font-mono text-sm text-white/60 uppercase">{t.unit}</span>
              </div>
              <div className="mt-4 text-[15px] font-semibold">
                {v.short} {d.year} · {d.label}
              </div>
              <div className="font-mono text-[13px] text-white/70">
                {d.status === "estimated" ? "≈ " : ""}
                {fDay(d.date, { wd: true })} · {d.time || "23:59"} {d.tz || "AoE"}
              </div>
            </div>
          ) : (
            <div className="self-end border border-black p-6 lg:min-w-[340px]">No upcoming deadline is known yet.</div>
          )}
        </Container>
      </div>

      <Container className="grid gap-12 py-12 lg:grid-cols-[1.15fr_1fr]">
        <div className="space-y-10">
          <section data-tour="venue-scope">
            <h2 className="mb-3 border-b-2 border-black pb-2 text-[22px] font-bold">What gets published</h2>
            <p className="text-[16px] leading-relaxed text-black/80">{v.scope}</p>
          </section>
          <section>
            <h2 className="mb-3 border-b-2 border-black pb-2 text-[22px] font-bold">How submission works</h2>
            <p className="text-[16px] leading-relaxed text-black/80">{v.submission}</p>
          </section>
          {v.examples.length > 0 && (
            <section data-tour="venue-papers">
              <h2 className="mb-1 border-b-2 border-black pb-2 text-[22px] font-bold">Papers to get a feel for it</h2>
              <ol className="divide-y divide-border">
                {v.examples.map((p, i) => (
                  <li key={p.title} className="grid grid-cols-[34px_1fr] py-3.5">
                    <span className="font-mono text-sm text-[var(--bronze)]">{String(i + 1).padStart(2, "0")}</span>
                    <span>
                      {p.url ? (
                        <a href={p.url} target="_blank" rel="noreferrer" className="font-semibold hover:underline">
                          {p.title}
                        </a>
                      ) : (
                        <span className="font-semibold">{p.title}</span>
                      )}
                      <span className="mt-0.5 block text-[13px] text-muted-foreground">
                        {p.authors}
                        {p.year ? ` · ${p.year}` : ""}
                        {p.note ? ` · ${p.note}` : ""}
                      </span>
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
        <div className="space-y-10">
          <section data-tour="venue-dates">
            <h2 className="mb-3 border-b-2 border-black pb-2 text-[22px] font-bold">{v.kind === "journal" ? "Facts" : "Editions and key dates"}</h2>
            {v.kind !== "journal" && (
              <div className="space-y-4">
                {eds.length ? eds.map((e) => <EditionBlock key={e.year} v={v} e={e} />) : <p className="text-muted-foreground">No editions on record yet.</p>}
              </div>
            )}
          </section>
          <section data-tour="venue-facts">
            {v.kind !== "journal" && <h2 className="mb-1 border-b-2 border-black pb-2 text-[22px] font-bold">Facts</h2>}
            <dl>
              {v.cadence && <Fact k="Cadence">{v.cadence}</Fact>}
              {v.publisher && <Fact k="Publisher">{v.publisher}{v.open_access ? " · open access" : ""}</Fact>}
              {v.acceptance && (
                <Fact k="Acceptance">
                  {(v.acceptance.rate * 100).toFixed(1)}% ({v.acceptance.year})
                  {v.acceptance.source && (
                    <>
                      {" "}
                      <a href={v.acceptance.source} target="_blank" rel="noreferrer" className="link-u text-muted-foreground">
                        source
                      </a>
                    </>
                  )}
                </Fact>
              )}
              {v.turnaround_resolved && (
                <Fact k="Review time">
                  <Approx status={v.turnaround_resolved.status} />
                  {Math.round(v.turnaround_resolved.days / 7)} weeks ({v.turnaround_resolved.days} days
                  {v.turnaround_resolved.year ? `, ${v.turnaround_resolved.year} cycle` : ""})
                  {v.turnaround?.source && (
                    <>
                      {" "}
                      <a href={v.turnaround.source} target="_blank" rel="noreferrer" className="link-u text-muted-foreground">
                        source
                      </a>
                    </>
                  )}
                </Fact>
              )}
              {v.h5 && <Fact k="h5-index">{v.h5} <span className="text-muted-foreground">{v.h5_source}</span></Fact>}
              {v.rank_note && <Fact k="Ranking">{v.rank_note}</Fact>}
              {parent && (
                <Fact k="Part of">
                  <Link href={`/venues/${parent.id}`} className="link-u">
                    {parent.short}
                  </Link>
                </Fact>
              )}
              {v.links.length > 0 && (
                <Fact k="Links">
                  <span className="flex flex-wrap gap-x-4 gap-y-1">
                    {v.links.map((l) => (
                      <a key={l.url} href={l.url} target="_blank" rel="noreferrer" className="link-u">
                        {l.label}
                      </a>
                    ))}
                  </span>
                </Fact>
              )}
            </dl>
          </section>
        </div>
      </Container>
    </>
  );
}
