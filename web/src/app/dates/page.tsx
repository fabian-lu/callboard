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
import { EmptyState } from "@/components/character";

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

function CalendarView({ items }: { items: Item[] }) {
  const [month, setMonth] = useState(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(1);
    return d;
  });
  const startOff = (month.getDay() + 6) % 7; // weeks start on Monday
  const gridStart = new Date(month);
  gridStart.setDate(1 - startOff);
  const last = new Date(month.getFullYear(), month.getMonth() + 1, 0);
  const weeks = Math.ceil((startOff + last.getDate()) / 7);
  const now = todayIso();
  const agenda = items.filter((it) => it.start <= iso(last) && it.end >= iso(month));
  const shift = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));

  return (
    <div className="mt-4" data-tour="dates-calendar" data-entries={agenda.length}>
      <div className="flex items-center gap-2 pb-3">
        <h2 className="mr-auto flex items-baseline gap-3">
          <span className="text-[26px] font-bold">{fmtDate(month, { month: "long" })}</span>
          <span className="font-mono text-sm text-muted-foreground">{month.getFullYear()}</span>
        </h2>
        <Toggle on={false} onClick={() => shift(-1)}>‹</Toggle>
        <Toggle
          on={false}
          onClick={() => {
            const d = new Date();
            setMonth(new Date(d.getFullYear(), d.getMonth(), 1));
          }}
        >
          Today
        </Toggle>
        <Toggle tour="dates-next-month" on={false} onClick={() => shift(1)}>›</Toggle>
      </div>
      <div className="grid grid-cols-7 border-b-2 border-black pb-1.5 font-mono text-[10.5px] tracking-[0.08em] text-muted-foreground uppercase">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
          <span key={d} className="px-1.5">
            {d}
          </span>
        ))}
      </div>
      {Array.from({ length: weeks }, (_, w) => {
        const days = Array.from({ length: 7 }, (_, i) => {
          const d = new Date(gridStart);
          d.setDate(gridStart.getDate() + w * 7 + i);
          return d;
        });
        const a = iso(days[0]);
        const b = iso(days[6]);
        const col = (s: string) => Math.round((pday(s).getTime() - days[0].getTime()) / DAY);
        const lanes: number[] = [];
        const bars = items
          .filter((it) => it.type === "event" && it.start <= b && it.end >= a)
          .map((it) => {
            const s = Math.max(0, col(it.start));
            const e = Math.min(6, col(it.end));
            let lane = lanes.findIndex((end) => end < s);
            if (lane < 0) {
              lane = lanes.length;
              lanes.push(-1);
            }
            lanes[lane] = e;
            return { it, s, e, lane };
          });
        const chips = items.filter((it) => it.type !== "event" && it.start >= a && it.start <= b);
        return (
          <div key={w} className="relative min-h-[60px] border-b border-border md:min-h-[116px]">
            <div className="absolute inset-0 grid grid-cols-7">
              {days.map((d, i) => (
                <div
                  key={i}
                  className={cn(i > 0 && "border-l border-border", d.getMonth() !== month.getMonth() && "bg-[var(--sand-light)]", iso(d) === now && "bg-[#fbf3d9]")}
                />
              ))}
            </div>
            <div className="relative grid auto-rows-min grid-cols-7 gap-y-[3px] pt-1 pb-2">
              {days.map((d, i) => (
                <span
                  key={i}
                  style={{ gridColumn: i + 1, gridRow: 1 }}
                  className={cn("px-1.5 font-mono text-[11.5px]", d.getMonth() !== month.getMonth() && "text-muted-foreground/60")}
                >
                  {iso(d) === now ? <b className="bg-black px-1.5 text-white">{d.getDate()}</b> : d.getDate()}
                </span>
              ))}
              {bars.map(({ it, s, e, lane }, i) => {
                const c = FIELDS[it.v.areas[0]].color;
                return (
                  <Link
                    key={`b${i}`}
                    href={`/venues/${it.v.id}`}
                    title={`${it.v.short} ${it.e.year} · ${fRange(it.start, it.end)} · ${it.e.location ?? ""}${it.est ? " (estimated)" : ""}`}
                    style={{ gridColumn: `${s + 1} / ${e + 2}`, gridRow: lane + 2, ...(it.est ? { border: `1.5px dashed ${c}`, color: c } : { background: c }) }}
                    className={cn(
                      "mx-0.5 truncate px-1.5 text-[11px] leading-[18px] font-semibold max-md:h-1.5 max-md:text-[0px] max-md:leading-none",
                      !it.est && "text-white",
                    )}
                  >
                    {it.v.short} {it.e.year}
                    {it.e.location ? ` · ${it.e.location}` : ""}
                  </Link>
                );
              })}
              {chips.map((it, i) => {
                const c = FIELDS[it.v.areas[0]].color;
                return (
                  <Link
                    key={`c${i}`}
                    href={`/venues/${it.v.id}`}
                    title={`${it.v.short} ${it.e.year} · ${it.d!.label} · ${it.d!.time || "23:59"} ${it.d!.tz || "AoE"}${it.est ? " (estimated)" : ""}`}
                    style={{ gridColumn: col(it.start) + 1 }}
                    className={cn(
                      "mx-0.5 flex items-center gap-1.5 truncate border bg-white px-1 text-[11px] leading-[18px] hover:border-black",
                      it.est ? "border-dashed border-[var(--input)]" : "border-border",
                    )}
                  >
                    <span
                      className={cn("size-2 shrink-0", it.type === "deadline" ? "rotate-45" : "rounded-full")}
                      style={it.type === "deadline" && !it.est ? { background: c } : { boxShadow: `inset 0 0 0 1.5px ${c}` }}
                    />
                    <span className="hidden truncate md:inline">
                      {it.v.short} · {it.d!.label}
                    </span>
                  </Link>
                );
              })}
            </div>
          </div>
        );
      })}
      <div className="mt-8 md:hidden">
        <ListView items={agenda} showPast />
      </div>
    </div>
  );
}

function Toggle({ on, onClick, children, tour }: { on: boolean; onClick: () => void; children: React.ReactNode; tour?: string }) {
  return (
    <button data-tour={tour} onClick={onClick} className={cn("h-9 border px-3 text-[13.5px] font-medium", on ? "border-black bg-black text-white" : "border-[var(--input)] hover:border-black")}>
      {children}
    </button>
  );
}

export default function DatesPage() {
  const { user } = useSession();
  const { venues } = useVenues();
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [mode, setMode] = useState<"list" | "calendar" | "year">("list");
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
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-4" data-tour="dates-toolbar">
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
          <Toggle tour="dates-mode-list" on={mode === "list"} onClick={() => setMode("list")}>
            List
          </Toggle>
          <Toggle tour="dates-mode-calendar" on={mode === "calendar"} onClick={() => setMode("calendar")}>
            Calendar
          </Toggle>
          <Toggle tour="dates-mode-year" on={mode === "year"} onClick={() => setMode("year")}>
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
      <div data-tour="dates-view">
        {effective === "mine" && pool.length === 0 ? (
          <EmptyState title="No departures yet.">
            You don&apos;t follow any venues yet. <Link href="/venues" className="link-u">Browse venues</Link> or switch to all venues.
          </EmptyState>
        ) : mode === "calendar" ? (
          <CalendarView items={items} />
        ) : mode === "list" ? (
          <ListView items={items} showPast={past} />
        ) : (
          <YearView items={items} />
        )}
      </div>
    </Container>
  );
}
