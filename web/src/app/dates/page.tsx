"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Container, PageHeader } from "@/components/page-header";
import { CountPill } from "@/components/badges";
import { useSession, useVenues } from "@/hooks/data";
import { DAY, daysTo, fDay, fmtDate, fRange, iso, localDue, nowIso, pday, relDays, todayIso } from "@/lib/dates";
import { FIELDS } from "@/lib/fields";
import type { Edition, KeyDate, Venue } from "@/lib/types";
import { cn } from "@/lib/utils";

type Item = { type: "deadline" | "event" | "milestone"; v: Venue; e: Edition; d?: KeyDate; start: string; end: string; est: boolean };

function collect(venues: Venue[], show: { deadlines: boolean; events: boolean; milestones: boolean }): Item[] {
  const ids = new Set(venues.map((v) => v.id));
  const out: Item[] = [];
  for (const v of venues) {
    if (v.kind === "journal") continue;
    const sameAsParent = !!v.parent && ids.has(v.parent);
    for (const e of v.editions) {
      if (show.events && e.start && !sameAsParent) out.push({ type: "event", v, e, start: e.start, end: e.end || e.start, est: e.status === "estimated" });
      for (const d of e.dates) {
        const type = d.submission ? "deadline" : "milestone";
        if ((type === "deadline" && show.deadlines) || (type === "milestone" && show.milestones)) out.push({ type, v, e, d, start: d.date, end: d.date, est: d.status === "estimated" });
      }
    }
  }
  return out.sort((a, b) => a.start.localeCompare(b.start) || (a.type === "event" ? 1 : -1));
}

function Marker({ it }: { it: Item }) {
  const c = FIELDS[it.v.areas[0]].color;
  if (it.type === "event") return <span className="h-2 w-4" style={it.est ? { border: `1.5px dashed ${c}` } : { background: c }} />;
  if (it.type === "milestone") return <span className="size-2.5 rounded-full" style={{ border: `2px solid ${c}` }} />;
  return <span className="size-2.5 rotate-45" style={it.est ? { boxShadow: `inset 0 0 0 2px ${c}` } : { background: c }} />;
}

function ListView({ items, showPast }: { items: Item[]; showPast: boolean }) {
  const now = todayIso();
  const nowZ = nowIso();
  const shown = items.filter((it) => showPast || it.end >= now || (it.d && it.d.due_utc >= nowZ));
  if (!shown.length) return <p className="py-16 text-center text-muted-foreground">No dates for this selection.</p>;
  const groups: { key: string; items: Item[] }[] = [];
  for (const it of shown) {
    const live = it.type === "event" && it.start < now && it.end >= now;
    const key = (live ? now : it.start).slice(0, 7);
    if (!groups.length || groups[groups.length - 1].key !== key) groups.push({ key, items: [] });
    groups[groups.length - 1].items.push(it);
  }
  return (
    <div>
      {groups.map((g) => {
        const m = pday(g.key + "-01");
        return (
          <section key={g.key} className="mt-10 first:mt-4">
            <h2 className="flex items-baseline gap-3 border-b-2 border-black pb-2">
              <span className="text-[26px] font-bold">{fmtDate(m, { month: "long" })}</span>
              <span className="font-mono text-sm text-muted-foreground">{m.getFullYear()}</span>
            </h2>
            <ul className="divide-y divide-border">
              {g.items.map((it, i) => {
                const live = it.type === "event" && it.start < now && it.end >= now;
                const day = pday(live ? now : it.start);
                const past = it.type === "event" ? it.end < now : it.d!.due_utc < nowZ;
                const what = it.type === "event" ? "Conference" : `${it.d!.label}${it.type === "deadline" ? " deadline" : ""}`;
                return (
                  <li key={i}>
                    <Link href={`/venues/${it.v.id}`} className={cn("grid grid-cols-[52px_14px_minmax(0,1fr)_auto] items-center gap-4 py-3.5 transition-colors hover:bg-[var(--sand-light)] sm:px-2", past && "opacity-50")}>
                      <span className="bg-black py-1.5 text-center text-white">
                        <span className="block font-mono text-[10px] tracking-wider text-white/60 uppercase">{fmtDate(day, { weekday: "short" })}</span>
                        <span className="block font-mono text-[19px] font-bold">{day.getDate()}</span>
                      </span>
                      <Marker it={it} />
                      <span className="min-w-0">
                        <span className="block truncate">
                          <b className="text-[16px]">
                            {it.v.short} {it.e.year}
                          </b>{" "}
                          <span className="text-black/75">· {what}</span>
                          {it.est && <span className="ml-2 border border-dashed border-[var(--bronze)] px-1.5 text-[11px] text-[var(--bronze)]">≈ estimated</span>}
                        </span>
                        <span className="block truncate text-[13px] text-muted-foreground">
                          {it.type === "event"
                            ? `${fRange(it.start, it.end)} · ${it.e.location ?? "location not announced"}`
                            : `${it.d!.time || "23:59"} ${it.d!.tz || "AoE"} · your time ${localDue(it.d!.due_utc)}`}
                        </span>
                      </span>
                      {it.type === "deadline" ? (
                        <CountPill date={it.d!} />
                      ) : (
                        <span className="font-mono text-[12px] whitespace-nowrap text-muted-foreground">{live ? "now" : relDays(daysTo(it.start))}</span>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function YearView({ items }: { items: Item[] }) {
  const from = new Date();
  from.setHours(0, 0, 0, 0);
  from.setDate(1);
  from.setMonth(from.getMonth() - 1);
  const to = new Date(from);
  to.setMonth(to.getMonth() + 14);
  const span = to.getTime() - from.getTime();
  const pct = (s: string) => ((pday(s).getTime() - from.getTime()) / span) * 100;
  const fIso = iso(from);
  const tIso = iso(to);
  const rows = new Map<string, Item[]>();
  for (const it of items) {
    if (it.end < fIso || it.start >= tIso) continue;
    if (!rows.has(it.v.id)) rows.set(it.v.id, []);
    rows.get(it.v.id)!.push(it);
  }
  const months: Date[] = [];
  for (let d = new Date(from); d < to; d.setMonth(d.getMonth() + 1)) months.push(new Date(d));
  const venues = [...rows.values()].map((r) => r[0].v).sort((a, b) => (a.next_deadline?.date ?? "9").localeCompare(b.next_deadline?.date ?? "9"));
  if (!venues.length) return <p className="py-16 text-center text-muted-foreground">No dates in the next year for this selection.</p>;
  return (
    <div className="mt-4 overflow-x-auto">
      <div className="min-w-[860px]">
        <div className="grid grid-cols-[150px_1fr] border-b-2 border-black">
          <span />
          <div className="relative h-8">
            {months.map((m) => (
              <span key={m.toISOString()} className={cn("absolute top-2 pl-1.5 font-mono text-[11px] uppercase", m.getMonth() === 0 ? "font-bold" : "text-muted-foreground")} style={{ left: `${pct(iso(m))}%` }}>
                {m.getMonth() === 0 ? m.getFullYear() : fmtDate(m, { month: "short" })}
              </span>
            ))}
          </div>
        </div>
        <div className="relative">
          <div className="pointer-events-none absolute inset-y-0 right-0 left-[150px]">
            {months.map((m) => (
              <span key={m.toISOString()} className="absolute inset-y-0 border-l border-border" style={{ left: `${pct(iso(m))}%` }} />
            ))}
            <span className="absolute inset-y-0 z-10 border-l-2 border-[var(--urgent)]" style={{ left: `${pct(todayIso())}%` }} />
          </div>
          {venues.map((v) => {
            const c = FIELDS[v.areas[0]].color;
            return (
              <div key={v.id} className="grid h-10 grid-cols-[150px_1fr] items-center border-b border-border hover:bg-[var(--sand-light)]">
                <Link href={`/venues/${v.id}`} className="sticky left-0 flex items-center gap-2 truncate bg-inherit pr-2 text-[14px] font-bold hover:underline">
                  <span className="size-2 shrink-0" style={{ background: c }} />
                  {v.short}
                </Link>
                <div className="relative h-full">
                  {rows.get(v.id)!.map((it, i) => {
                    const title = `${it.v.short} ${it.e.year} · ${it.type === "event" ? `conference ${fRange(it.start, it.end)}` : `${it.d!.label} ${fDay(it.start)}`}${it.est ? " (estimated)" : ""}`;
                    if (it.type === "event") {
                      const l = Math.max(0, pct(it.start));
                      const r = Math.min(100, pct(iso(new Date(pday(it.end).getTime() + DAY))));
                      return <span key={i} title={title} className="absolute top-3.5 h-3" style={{ left: `${l}%`, width: `${Math.max(0.5, r - l)}%`, ...(it.est ? { border: `1px dashed ${c}`, background: "white" } : { background: c }) }} />;
                    }
                    return (
                      <span
                        key={i}
                        title={title}
                        className={cn("absolute top-3.5 -ml-1.5 size-3", it.type === "deadline" ? "rotate-45" : "rounded-full bg-white")}
                        style={{ left: `${pct(it.start)}%`, ...(it.type === "deadline" ? (it.est ? { boxShadow: `inset 0 0 0 2px ${c}`, background: "white" } : { background: c }) : { border: `2px solid ${c}` }) }}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className={cn("h-9 border px-3 text-[13.5px] font-medium", on ? "border-black bg-black text-white" : "border-[var(--input)] hover:border-black")}>
      {children}
    </button>
  );
}

export default function DatesPage() {
  const { user } = useSession();
  const { venues } = useVenues();
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [mode, setMode] = useState<"list" | "year">("list");
  const [show, setShow] = useState({ deadlines: true, events: true, milestones: false });
  const [past, setPast] = useState(false);
  const effective = user ? scope : "all";
  const pool = effective === "mine" ? venues.filter((v) => v.my?.status === "following") : venues.filter((v) => v.my?.status !== "hidden");
  const items = useMemo(() => collect(pool, show), [pool, show]);

  return (
    <Container>
      <PageHeader
        kicker="Calendar"
        title="Dates"
        intro="Every deadline and conference in one place. Dates marked ≈ are estimated from earlier years until the venue announces them."
      />
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-4">
        {user && (
          <div className="mr-2 flex">
            <Toggle on={effective === "mine"} onClick={() => setScope("mine")}>
              Venues I follow
            </Toggle>
            <Toggle on={effective === "all"} onClick={() => setScope("all")}>
              All venues
            </Toggle>
          </div>
        )}
        <div className="mr-2 flex">
          <Toggle on={mode === "list"} onClick={() => setMode("list")}>
            List
          </Toggle>
          <Toggle on={mode === "year"} onClick={() => setMode("year")}>
            Year
          </Toggle>
        </div>
        <Toggle on={show.deadlines} onClick={() => setShow({ ...show, deadlines: !show.deadlines })}>
          Deadlines
        </Toggle>
        <Toggle on={show.events} onClick={() => setShow({ ...show, events: !show.events })}>
          Conferences
        </Toggle>
        <Toggle on={show.milestones} onClick={() => setShow({ ...show, milestones: !show.milestones })}>
          Notifications & more
        </Toggle>
        {mode === "list" && (
          <Toggle on={past} onClick={() => setPast(!past)}>
            Show past
          </Toggle>
        )}
      </div>
      {effective === "mine" && pool.length === 0 ? (
        <p className="py-16 text-center text-muted-foreground">
          You don&apos;t follow any venues yet. <Link href="/venues" className="link-u">Browse venues</Link> or switch to all venues.
        </p>
      ) : mode === "list" ? (
        <ListView items={items} showPast={past} />
      ) : (
        <YearView items={items} />
      )}
    </Container>
  );
}
