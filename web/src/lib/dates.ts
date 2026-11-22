import type { KeyDate } from "./types";

export const DAY = 864e5;

export const pday = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
export const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const todayIso = () => iso(new Date());
export const nowIso = () => new Date().toISOString();

const fmt = (d: Date, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", o).format(d);
export const fmtDate = fmt;

export function fDay(s: string, { wd = false, yr = true }: { wd?: boolean; yr?: boolean } = {}) {
  return fmt(pday(s), { weekday: wd ? "short" : undefined, day: "numeric", month: "short", year: yr ? "numeric" : undefined });
}

export function fRange(s?: string | null, e?: string | null) {
  if (!s) return "Dates not announced";
  const a = pday(s);
  const b = pday(e || s);
  if (+a === +b) return fDay(s);
  if (a.getFullYear() !== b.getFullYear()) return `${fDay(s)} – ${fDay(e!)}`;
  if (a.getMonth() === b.getMonth()) return `${a.getDate()}–${fDay(e!)}`;
  return `${fDay(s, { yr: false })} – ${fDay(e!)}`;
}

export const daysTo = (s: string) => {
  const t = new Date();
  t.setHours(0, 0, 0, 0);
  return Math.round((pday(s).getTime() - t.getTime()) / DAY);
};

export function relDays(n: number) {
  if (n === 0) return "today";
  if (n === 1) return "tomorrow";
  if (n === -1) return "yesterday";
  return n > 0 ? `in ${n} days` : `${-n} days ago`;
}

/** Whole days (or hours, under a day) until a deadline. */
export function timeLeft(d: Pick<KeyDate, "due_utc">) {
  const ms = new Date(d.due_utc).getTime() - Date.now();
  if (ms < 0) return { num: 0, unit: "passed", n: Math.round(ms / DAY), past: true };
  const n = Math.floor(ms / DAY);
  return n >= 1
    ? { num: n, unit: n === 1 ? "day" : "days", n, past: false }
    : { num: Math.max(1, Math.floor(ms / 3.6e6)), unit: "hours", n: 0, past: false };
}

export type Urgency = "final" | "closing" | "scheduled" | "estimated" | "passed";

export function urgencyOf(d: Pick<KeyDate, "due_utc" | "status">): Urgency {
  const t = timeLeft(d);
  if (t.past) return "passed";
  if (t.n < 7) return "final";
  if (t.n < 14) return "closing";
  return d.status === "estimated" ? "estimated" : "scheduled";
}

export const URGENCY_LABEL: Record<Urgency, string> = {
  final: "Final call",
  closing: "Closing soon",
  scheduled: "Confirmed",
  estimated: "Estimated",
  passed: "Passed",
};

export const localDue = (utc: string) =>
  fmt(new Date(utc), { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const LOCAL_TZ = (() => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone;
  } catch {
    return "local time";
  }
})();

export function ago(ts: string) {
  const s = (Date.now() - new Date(ts).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
