"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Flaps } from "./flaps";
import { UrgencyBadge } from "./badges";
import { FIELDS } from "@/lib/fields";
import { fDay, fmtDate, LOCAL_TZ, localDue, nowIso, timeLeft } from "@/lib/dates";
import type { Edition, KeyDate, Venue } from "@/lib/types";
import { cn } from "@/lib/utils";

type Row = { v: Venue; e: Edition; d: KeyDate };

export function upcomingDeadlines(venues: Venue[]): Row[] {
  const now = nowIso();
  const out: Row[] = [];
  for (const v of venues) {
    if (v.kind === "journal") continue;
    for (const e of v.editions) for (const d of e.dates) if (d.submission && d.due_utc >= now) out.push({ v, e, d });
  }
  return out.sort((a, b) => (a.d.due_utc < b.d.due_utc ? -1 : 1));
}

function Clock() {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date());
    const first = setTimeout(tick, 0);
    const t = setInterval(tick, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(t);
    };
  }, []);
  if (!now) return null;
  return (
    <div className="text-right font-mono">
      <div className="text-2xl font-bold tracking-wide text-white tnum">
        {fmtDate(now, { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })}
      </div>
      <div className="text-[11px] uppercase tracking-[0.1em] text-white/50">
        {fmtDate(now, { weekday: "short", day: "numeric", month: "short", year: "numeric" })} · {LOCAL_TZ}
      </div>
    </div>
  );
}

/** The signature element: a black departure board of the next submission deadlines. */
export function DepartureBoard({
  venues,
  limit = 6,
  title = "Next submission deadlines",
  kicker = "Departures",
  empty,
  className,
}: {
  venues: Venue[];
  limit?: number;
  title?: string;
  kicker?: string;
  empty?: React.ReactNode;
  className?: string;
}) {
  const rows = upcomingDeadlines(venues).slice(0, limit);
  return (
    <section className={cn("bg-black text-white", className)}>
      <div className="flex items-end justify-between gap-6 px-5 pt-5 pb-4 sm:px-7">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--sand)]">{kicker}</div>
          <h2 className="mt-1 text-2xl font-bold sm:text-3xl">{title}</h2>
        </div>
        <div className="hidden sm:block">
          <Clock />
        </div>
      </div>
      <div className="hidden grid-cols-[150px_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.1fr)_130px] gap-5 border-y border-white/15 px-7 py-2 font-mono text-[10.5px] uppercase tracking-[0.12em] text-white/45 md:grid">
        <span>Time left</span>
        <span>Venue</span>
        <span>Submission</span>
        <span>Due</span>
        <span>Status</span>
      </div>
      {rows.length === 0 ? (
        <div className="border-t border-white/15 px-7 py-8 text-white/60">{empty ?? "No upcoming deadlines."}</div>
      ) : (
        <ol>
          {rows.map(({ v, e, d }) => {
            const t = timeLeft(d);
            const tone = t.n < 14 ? "urgent" : d.status === "estimated" ? "estimated" : "default";
            return (
              <li key={v.id + d.due_utc + d.label} className="border-b border-white/10 last:border-b-0">
                <Link
                  href={`/venues/${v.id}`}
                  className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-5 py-3 transition-colors hover:bg-white/[0.06] sm:px-7 md:grid-cols-[150px_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.1fr)_130px] md:gap-5"
                >
                  <span className="row-span-2 flex items-center gap-2 md:row-span-1">
                    <Flaps value={t.num} tone={tone} />
                    <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-white/50">{t.unit}</span>
                  </span>
                  <span className="flex min-w-0 items-center gap-2.5 text-[17px] font-bold">
                    <span className="size-2 shrink-0" style={{ background: FIELDS[v.areas[0]].color }} />
                    <span className="truncate">
                      {v.short} {e.year}
                    </span>
                  </span>
                  <span className="hidden truncate text-[14px] text-white/75 md:block">{d.label}</span>
                  <span className="col-start-2 font-mono text-[12.5px] text-white md:col-start-auto">
                    {d.status === "estimated" ? "≈ " : ""}
                    {fDay(d.date, { wd: true })}
                    <span className="block text-[11px] text-white/45">
                      {d.time || "23:59"} {d.tz || "AoE"} · yours {localDue(d.due_utc).replace(/^\w+,? /, "")}
                    </span>
                  </span>
                  <span className="col-start-3 row-span-2 row-start-1 justify-self-end md:col-start-auto md:row-span-1 md:row-start-auto md:justify-self-start">
                    <UrgencyBadge date={d} className={cn(d.status === "estimated" && "border-[var(--sand)] text-[var(--sand)]")} />
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
