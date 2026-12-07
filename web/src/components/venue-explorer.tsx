"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Flaps } from "./flaps";
import { Approx, FieldBadge, TierBadge } from "./badges";
import { FollowButton } from "./follow-button";
import { FIELDS, FIELD_ORDER, TIER_RANK } from "@/lib/fields";
import { fDay, fRange, timeLeft, todayIso } from "@/lib/dates";
import { useSession, useVenues } from "@/hooks/data";
import type { Field, Venue } from "@/lib/types";
import { cn } from "@/lib/utils";
import { EmptyState } from "./character";

const SORTS = {
  tier: { label: "Tier", cmp: (a: Venue, b: Venue) => TIER_RANK[a.tier] - TIER_RANK[b.tier] || (b.h5 ?? -1) - (a.h5 ?? -1) || a.short.localeCompare(b.short) },
  deadline: {
    label: "Next deadline",
    cmp: (a: Venue, b: Venue) => (a.next_deadline?.due_utc ?? "9999").localeCompare(b.next_deadline?.due_utc ?? "9999") || a.short.localeCompare(b.short),
  },
  h5: { label: "h5-index", cmp: (a: Venue, b: Venue) => (b.h5 ?? -1) - (a.h5 ?? -1) },
  selective: { label: "Most selective", cmp: (a: Venue, b: Venue) => (a.acceptance?.rate ?? 2) - (b.acceptance?.rate ?? 2) },
  name: { label: "Name", cmp: (a: Venue, b: Venue) => a.short.localeCompare(b.short) },
} as const;
type SortKey = keyof typeof SORTS;

function Chip({ on, onClick, children, color }: { on: boolean; onClick: () => void; children: React.ReactNode; color?: string }) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "inline-flex h-9 items-center gap-2 border px-3 text-[13.5px] font-medium whitespace-nowrap transition-colors",
        on ? "border-black bg-black text-white" : "border-[var(--input)] bg-white hover:border-black",
      )}
    >
      {color && <span className="size-2.5" style={{ background: color }} />}
      {children}
    </button>
  );
}

function DueCell({ v }: { v: Venue }) {
  if (v.kind === "journal")
    return (
      <div>
        <div className="font-semibold text-[var(--ok)]">Rolling</div>
        <div className="text-[12.5px] text-muted-foreground">Submit any time</div>
      </div>
    );
  const d = v.next_deadline;
  if (!d) return <span className="text-muted-foreground">Not announced</span>;
  const t = timeLeft(d);
  return (
    <div className="flex items-center gap-3">
      <span className="flex items-center gap-1.5">
        <Flaps value={t.num} size="sm" tone={t.n < 14 ? "urgent" : d.status === "estimated" ? "estimated" : "default"} />
        <span className="font-mono text-[10px] text-muted-foreground uppercase">{t.unit === "hours" ? "h" : "d"}</span>
      </span>
      <span className="min-w-0">
        <span className="block font-mono text-[13px] whitespace-nowrap">
          <Approx status={d.status} />
          {fDay(d.date)}
        </span>
        <span className="block truncate text-[12px] text-muted-foreground">{d.label}</span>
      </span>
    </div>
  );
}

function MeetCell({ v }: { v: Venue }) {
  if (v.kind === "journal") return <span className="text-[13px] text-muted-foreground">{v.publisher?.split("·")[0]}</span>;
  const e = v.next_event;
  if (!e) return <span className="text-muted-foreground">Dates not announced</span>;
  const now = todayIso();
  return (
    <div>
      <div className="font-mono text-[13px] whitespace-nowrap">
        <Approx status={e.status} />
        {fRange(e.start, e.end)}
      </div>
      <div className="truncate text-[12.5px] text-muted-foreground">
        {e.start && e.start <= now && (e.end ?? e.start) >= now ? "Happening now · " : ""}
        {e.location ?? "Location not announced"}
      </div>
    </div>
  );
}

function Row({ v }: { v: Venue }) {
  const router = useRouter();
  return (
    <div
      data-tour="venues-row"
      onClick={() => router.push(`/venues/${v.id}`)}
      className="group grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-3 border-b border-border px-1 py-4 transition-colors hover:bg-[var(--sand-light)] md:grid-cols-[48px_minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,1.5fr)_56px_120px] md:px-3"
    >
      <span className="hidden md:block">
        <TierBadge tier={v.tier} />
      </span>
      <span className="min-w-0">
        <span className="flex items-center gap-2">
          <span className="md:hidden">
            <TierBadge tier={v.tier} />
          </span>
          <Link href={`/venues/${v.id}`} onClick={(e) => e.stopPropagation()} className="text-[17px] font-bold group-hover:underline">
            {v.short}
          </Link>
          {v.kind !== "conference" && <span className="border border-border px-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-muted-foreground">{v.kind}</span>}
          {v.review_status === "proposed" && <span className="border border-dashed border-[var(--bronze)] px-1.5 text-[10.5px] text-[var(--bronze)]">researching</span>}
          {v.review_status === "backlog" && <span className="border border-dashed border-input px-1.5 text-[10.5px] text-muted-foreground">backlog</span>}
        </span>
        <span className="mt-0.5 block truncate text-[13px] text-muted-foreground">{v.name}</span>
      </span>
      <span className="hidden flex-col gap-1 md:flex">
        {v.areas.slice(0, 2).map((a) => (
          <FieldBadge key={a} field={a} />
        ))}
      </span>
      <span className="col-span-2 md:col-span-1">
        <DueCell v={v} />
      </span>
      <span className="col-span-2 md:col-span-1">
        <MeetCell v={v} />
      </span>
      <span className="hidden text-right font-mono text-[13px] md:block">{v.h5 ?? "–"}</span>
      <span className="col-start-2 row-start-1 justify-self-end md:col-start-auto md:row-start-auto">
        <FollowButton venue={v} />
      </span>
    </div>
  );
}

type VenueScope = "mine" | "catalogue" | "backlog" | "all";

export function VenueExplorer() {
  const { venues, isLoading } = useVenues();
  const { user } = useSession();
  const params = useSearchParams();
  const [q, setQ] = useState("");
  const [type, setType] = useState<"all" | "conference" | "journal" | "track">("all");
  const [fields, setFields] = useState<Set<Field>>(() => new Set(params.get("field") ? [params.get("field") as Field] : []));
  const [tiers, setTiers] = useState<Set<string>>(new Set());
  const [scopeChoice, setScopeChoice] = useState<VenueScope | null>(() => {
    const s = params.get("scope");
    return s === "catalogue" || s === "backlog" || s === "all" || s === "mine" ? s : null;
  });
  const [sort, setSort] = useState<SortKey>("tier");
  const [group, setGroup] = useState(true);

  // Signed-in users default to "Only venues I follow" unless a field link or explicit scope was clicked
  const scope: VenueScope = scopeChoice ?? (params.get("field") ? "all" : user ? "mine" : "catalogue");

  const counts = useMemo(() => {
    const visible = venues.filter((v) => v.my?.status !== "hidden");
    return {
      mine: venues.filter((v) => v.my?.status === "following").length,
      catalogue: visible.filter((v) => !v.review_status || v.review_status === "curated").length,
      backlog: visible.filter((v) => v.review_status === "backlog" || v.review_status === "proposed").length,
      all: visible.length,
    };
  }, [venues]);

  const list = useMemo(() => {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    return venues
      .filter((v) => {
        if (scope === "mine") return v.my?.status === "following";
        if (v.my?.status === "hidden") return false;
        if (scope === "catalogue") return !v.review_status || v.review_status === "curated";
        if (scope === "backlog") return v.review_status === "backlog" || v.review_status === "proposed";
        return true;
      })
      .filter((v) => type === "all" || v.kind === type)
      .filter((v) => !fields.size || v.areas.some((a) => fields.has(a)))
      .filter((v) => !tiers.size || tiers.has(v.tier))
      .filter((v) => {
        if (!terms.length) return true;
        const hay = `${v.short} ${v.name} ${v.summary} ${v.scope} ${v.examples.map((p) => p.title).join(" ")}`.toLowerCase();
        return terms.every((t) => hay.includes(t));
      })
      .sort(SORTS[sort].cmp);
  }, [venues, q, type, fields, tiers, scope, sort]);

  const toggle = <T,>(set: Set<T>, val: T, setter: (s: Set<T>) => void) => {
    const n = new Set(set);
    if (n.has(val)) n.delete(val);
    else n.add(val);
    setter(n);
  };

  return (
    <div>
      <div className="sticky top-0 z-10 -mx-5 space-y-3 border-b border-border bg-white/95 px-5 py-4 backdrop-blur sm:-mx-8 sm:px-8">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex flex-wrap border border-black" data-tour="venues-scope">
            {user && (
              <button
                onClick={() => setScopeChoice("mine")}
                className={cn("h-9 px-3 text-[13.5px] font-semibold", scope === "mine" ? "bg-black text-white" : "hover:bg-[var(--sand-light)]")}
              >
                Venues I follow <span className="ml-1 font-mono text-[11.5px] opacity-75">{counts.mine}</span>
              </button>
            )}
            <button
              onClick={() => setScopeChoice("catalogue")}
              className={cn("h-9 px-3 text-[13.5px] font-semibold", scope === "catalogue" ? "bg-black text-white" : "hover:bg-[var(--sand-light)]")}
            >
              Curated <span className="ml-1 font-mono text-[11.5px] opacity-75">{counts.catalogue}</span>
            </button>
            <button
              onClick={() => setScopeChoice("backlog")}
              className={cn("h-9 px-3 text-[13.5px] font-semibold", scope === "backlog" ? "bg-black text-white" : "hover:bg-[var(--sand-light)]")}
            >
              Shared backlog <span className="ml-1 font-mono text-[11.5px] opacity-75">{counts.backlog}</span>
            </button>
            <button
              onClick={() => setScopeChoice("all")}
              className={cn("h-9 px-3 text-[13.5px] font-semibold", scope === "all" ? "bg-black text-white" : "hover:bg-[var(--sand-light)]")}
            >
              All <span className="ml-1 font-mono text-[11.5px] opacity-75">{counts.all}</span>
            </button>
          </div>
          <div className="relative min-w-[220px] flex-1 md:max-w-sm" data-tour="venues-search">
            <Search className="absolute top-3 left-3 size-4 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search venues, topics, papers…" className="h-10 rounded-none border-[var(--input)] pl-9" />
          </div>
          <div className="flex border border-black" data-tour="venues-type">
            {(["all", "conference", "journal", "track"] as const).map((t) => (
              <button key={t} onClick={() => setType(t)} className={cn("h-9 px-3 text-[13.5px] font-semibold capitalize", type === t ? "bg-black text-white" : "hover:bg-[var(--sand-light)]")}>
                {t === "all" ? "All types" : t + "s"}
              </button>
            ))}
          </div>
          <label className="ml-auto flex items-center gap-2 text-[13.5px]">
            Sort
            <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="h-9 border border-[var(--input)] bg-white px-2 font-medium">
              {Object.entries(SORTS).map(([k, s]) => (
                <option key={k} value={k}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none]" data-tour="venues-filters">
          {FIELD_ORDER.map((f) => (
            <Chip key={f} on={fields.has(f)} onClick={() => toggle(fields, f, setFields)} color={FIELDS[f].color}>
              {FIELDS[f].short}
            </Chip>
          ))}
          <span className="mx-1 w-px shrink-0 bg-border" />
          {["A*", "A", "B"].map((t) => (
            <Chip key={t} on={tiers.has(t)} onClick={() => toggle(tiers, t, setTiers)}>
              {t}
            </Chip>
          ))}
          <span className="mx-1 w-px shrink-0 bg-border" />
          <Chip on={group} onClick={() => setGroup(!group)}>
            Group by field
          </Chip>
        </div>
      </div>

      {scope === "backlog" && (
        <div className="mt-4 border-l-4 border-[var(--bronze)] bg-[var(--sand-light)] px-4 py-3 text-[13.5px] text-black/80">
          <strong>Shared venue backlog:</strong> venues discovered automatically across user searches and imported publication histories. Follow any backlog venue and Hermes will research its official website, tier, scope and upcoming deadlines in the background.
        </div>
      )}

      <div data-tour="venues-columns" className="mt-2 hidden grid-cols-[48px_minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,1.5fr)_56px_120px] gap-x-4 border-b-2 border-black px-3 py-2 text-[11px] font-semibold tracking-[0.1em] text-muted-foreground uppercase md:grid">
        <span>Tier</span>
        <span>Venue</span>
        <span>Field</span>
        <span>Next deadline</span>
        <span>Next conference</span>
        <span className="text-right">h5</span>
        <span />
      </div>
      {isLoading ? (
        <div className="py-16 text-center text-muted-foreground">Loading venues…</div>
      ) : list.length === 0 ? (
        scope === "mine" && counts.mine === 0 ? (
          <EmptyState pose="thinking" title="You are not following any venues yet.">
            Ask the assistant to find venues for your research, or explore the{" "}
            <button type="button" onClick={() => setScopeChoice("catalogue")} className="link-u font-semibold">
              curated catalogue ({counts.catalogue})
            </button>{" "}
            and{" "}
            <button type="button" onClick={() => setScopeChoice("backlog")} className="link-u font-semibold">
              shared backlog ({counts.backlog})
            </button>
            .
          </EmptyState>
        ) : (
          <EmptyState pose="thinking" title="Nothing matches.">
            Try removing a filter, switching between Followed / Curated / Backlog above, or asking the assistant to search OpenAlex.
          </EmptyState>
        )
      ) : group ? (
        FIELD_ORDER.map((f) => {
          const rows = list.filter((v) => v.areas[0] === f);
          if (!rows.length) return null;
          return (
            <section key={f} className="mt-8">
              <h2 className="flex items-center gap-3 border-b border-black pb-2 text-[20px] font-bold">
                <span className="size-3" style={{ background: FIELDS[f].color }} />
                {FIELDS[f].label}
                <span className="font-mono text-sm font-normal text-muted-foreground">{rows.length}</span>
              </h2>
              {rows.map((v) => (
                <Row key={v.id} v={v} />
              ))}
            </section>
          );
        })
      ) : (
        list.map((v) => <Row key={v.id} v={v} />)
      )}
      <p className="mt-6 text-[13px] text-muted-foreground">
        {list.length} of {venues.length} venues. Tier A* is the top level (ICORE for conferences, field consensus for journals). h5 is the Google Scholar h5-index.
      </p>
    </div>
  );
}
