import { cn } from "@/lib/utils";
import { FIELDS } from "@/lib/fields";
import { timeLeft, urgencyOf, URGENCY_LABEL } from "@/lib/dates";
import type { Field, KeyDate, Tier } from "@/lib/types";

export function FieldBadge({ field, className }: { field: Field; className?: string }) {
  const f = FIELDS[field];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[12.5px] text-muted-foreground", className)}>
      <span className="size-2 shrink-0" style={{ background: f.color }} />
      {f.short}
    </span>
  );
}

export function TierBadge({ tier, className }: { tier: Tier; className?: string }) {
  const top = tier === "A*";
  return (
    <span
      title={`Tier ${tier}`}
      className={cn(
        "inline-flex h-6 min-w-9 items-center justify-center px-1.5 font-mono text-[12px] font-bold",
        top ? "bg-black text-white" : tier === "A" ? "border border-black text-black" : "border border-dashed border-[var(--input)] text-muted-foreground",
        className,
      )}
    >
      {tier === "unranked" ? "–" : tier}
    </span>
  );
}

const URGENCY_STYLE = {
  final: "bg-[var(--urgent)] text-white",
  closing: "bg-[#f6e3d3] text-[#8a3b12]",
  scheduled: "bg-[#e6efe8] text-[var(--ok)]",
  estimated: "border border-dashed border-[var(--bronze)] text-[var(--bronze)]",
  passed: "text-muted-foreground",
} as const;

export function UrgencyBadge({ date, className }: { date: Pick<KeyDate, "due_utc" | "status">; className?: string }) {
  const u = urgencyOf(date);
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 px-2 text-[11px] font-semibold uppercase tracking-[0.08em] whitespace-nowrap",
        URGENCY_STYLE[u],
        className,
      )}
    >
      {u === "final" && <span className="size-1.5 animate-pulse rounded-full bg-white" />}
      {URGENCY_LABEL[u]}
    </span>
  );
}

export function CountPill({ date, className }: { date: Pick<KeyDate, "due_utc" | "status">; className?: string }) {
  const t = timeLeft(date);
  const tone = t.past ? "text-muted-foreground" : t.n < 14 ? "text-[var(--urgent)] font-semibold" : "text-foreground";
  return (
    <span className={cn("font-mono text-[12px] whitespace-nowrap tnum", tone, className)}>
      {t.past ? "passed" : t.unit === "hours" ? `in ${t.num} h` : `in ${t.num} ${t.unit}`}
    </span>
  );
}

export function Approx({ status }: { status: string }) {
  return status === "estimated" ? (
    <span className="text-[var(--bronze)]" title="Estimated from previous years">
      ≈{" "}
    </span>
  ) : null;
}
