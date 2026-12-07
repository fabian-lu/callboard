"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { TierBadge, Approx } from "@/components/badges";
import { fDay } from "@/lib/dates";
import type { AcceptancePosterior, ProjectCandidate, StrategyPathway } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Lanczos log-gamma approximation for exact smooth Beta(alpha, beta) density curves in SVG. */
function logGamma(z: number): number {
  const c = [
    76.18009172947146,
    -86.50532032941677,
    24.01409824083091,
    -1.231739572450155,
    0.001208650973866179,
    -0.000005395239384953,
  ];
  const x = z;
  let y = z;
  let tmp = x + 5.5;
  tmp -= (x + 0.5) * Math.log(tmp);
  let ser = 1.000000000190015;
  for (let j = 0; j < 6; j += 1) {
    y += 1;
    ser += c[j] / y;
  }
  return -tmp + Math.log((2.5066282746310005 * ser) / x);
}

function betaPdf(x: number, a: number, b: number): number {
  if (x <= 0.001 || x >= 0.999) return 0;
  const lb = logGamma(a) + logGamma(b) - logGamma(a + b);
  const val = Math.exp((a - 1) * Math.log(x) + (b - 1) * Math.log(1 - x) - lb);
  return Number.isFinite(val) ? val : 0;
}

export function fmtPct(p: number, digits = 0): string {
  return `${(p * 100).toFixed(digits)}%`;
}

/** Compact Beta(alpha, beta) posterior density sparkline with shaded 80% credible interval and prior tick. */
export function PosteriorSparkline({
  posterior,
  maxX = 0.85,
  className,
}: {
  posterior: AcceptancePosterior;
  maxX?: number;
  className?: string;
}) {
  const W = 148;
  const H = 34;
  const steps = 44;
  const upper = Math.max(maxX, Math.min(1, posterior.ci95[1] + 0.08));
  const xs = Array.from({ length: steps + 1 }, (_, i) => (i / steps) * upper);
  const ys = xs.map((x) => betaPdf(x, posterior.alpha, posterior.beta));
  const peak = Math.max(...ys, 1e-3);

  const sx = (p: number) => Math.max(0, Math.min(W, (p / upper) * W));
  const sy = (d: number) => H - 3 - (d / peak) * (H - 7);

  const linePts = xs.map((x, i) => `${sx(x).toFixed(1)},${sy(ys[i]).toFixed(1)}`).join(" ");

  // Shaded 80% credible interval polygon
  const [lo, hi] = posterior.ci80;
  const ciSteps = 20;
  const ciXs = Array.from({ length: ciSteps + 1 }, (_, i) => lo + (i / ciSteps) * (hi - lo));
  const ciPoly = [
    `${sx(lo).toFixed(1)},${H - 3}`,
    ...ciXs.map((x) => `${sx(x).toFixed(1)},${sy(betaPdf(x, posterior.alpha, posterior.beta)).toFixed(1)}`),
    `${sx(hi).toFixed(1)},${H - 3}`,
  ].join(" ");

  const meanX = sx(posterior.mean);
  const priorX = sx(posterior.prior_mean);

  return (
    <div className={cn("inline-flex flex-col gap-0.5", className)}>
      <svg
        width={W}
        height={H}
        viewBox={`0 0 ${W} ${H}`}
        className="overflow-visible"
        aria-label={`Posterior mean ${fmtPct(posterior.mean)}, 80% credible interval ${fmtPct(lo)} to ${fmtPct(hi)}`}
      >
        <line x1={0} y1={H - 3} x2={W} y2={H - 3} stroke="#e4dfd6" strokeWidth={1} />
        <polygon points={ciPoly} fill="#d7d2c3" fillOpacity={0.75} />
        <polyline points={linePts} fill="none" stroke="#000000" strokeWidth={1.5} />
        {/* Historical / base-rate prior reference tick */}
        <line
          x1={priorX}
          y1={4}
          x2={priorX}
          y2={H - 1}
          stroke="#856b47"
          strokeWidth={1.2}
          strokeDasharray="2,2"
        />
        {/* Posterior mean marker */}
        <line x1={meanX} y1={3} x2={meanX} y2={H - 3} stroke="#000000" strokeWidth={1.8} />
      </svg>
      <div className="flex items-baseline justify-between gap-2 font-mono text-[11.5px] tnum">
        <span className="font-bold text-black">
          {fmtPct(posterior.mean)}{" "}
          <span className="font-normal text-muted-foreground">
            [{fmtPct(lo)}–{fmtPct(hi)}]
          </span>
        </span>
        <span className="text-[10.5px] text-[var(--bronze)]" title={`Prior: ${posterior.prior_label}`}>
          prior {fmtPct(posterior.prior_mean, posterior.prior_source === "historical" ? 1 : 0)}
        </span>
      </div>
    </div>
  );
}

/** Interactive Pareto scatter plot: Acceptance Probability (+ 80% CI whiskers) vs. Venue Reputation. */
export function ProjectTradeoffChart({
  candidates,
  selectedKey,
  onSelect,
}: {
  candidates: ProjectCandidate[];
  selectedKey: string | null;
  onSelect: (key: string | null) => void;
}) {
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);
  if (!candidates.length) return null;

  const W = 720;
  const H = 340;
  const pad = { l: 68, r: 28, t: 24, b: 44 };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;

  const maxProb = Math.min(1.0, Math.max(0.65, ...candidates.map((c) => c.posterior.ci80[1] + 0.06)));
  const x = (p: number) => pad.l + (Math.max(0, Math.min(maxProb, p)) / maxProb) * plotW;
  const y = (rep: number) => pad.t + (1 - Math.max(0, Math.min(1.05, rep)) / 1.05) * plotH;

  // Build Pareto frontier polyline sorted by acceptance probability
  const paretoPts = candidates
    .filter((c) => c.pareto)
    .sort((a, b) => a.posterior.mean - b.posterior.mean);

  const active = candidates.find((c) => c.key === (hoveredKey ?? selectedKey)) ?? paretoPts[0] ?? candidates[0];

  const xTicks = [0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9].filter((t) => t <= maxProb + 0.01);
  const yTicks = [
    { val: 0.35, label: "Tier B" },
    { val: 0.68, label: "Tier A" },
    { val: 0.92, label: "Tier A*" },
  ];

  // Alternate label placement above/below when two nearby points share similar Y so labels never touch
  const placedLabels: Array<{ x: number; y: number; below: boolean }> = [];
  const labelBelowByKey = new Map<string, boolean>();
  for (const c of [...candidates].sort((a, b) => a.posterior.mean - b.posterior.mean)) {
    const cx = x(c.posterior.mean);
    const cy = y(c.reputation);
    const clashAbove = placedLabels.some((p) => !p.below && Math.abs(p.x - cx) < 54 && Math.abs(p.y - cy) < 18);
    const below = clashAbove;
    placedLabels.push({ x: cx, y: cy, below });
    labelBelowByKey.set(c.key, below);
  }

  return (
    <div className="border border-black bg-white p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <div className="kicker">Project trade-off map</div>
          <h3 className="mt-0.5 text-[19px] font-bold">Acceptance probability vs. venue reputation</h3>
        </div>
        <div className="flex flex-wrap items-center gap-4 text-[12px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-full bg-black" /> Conference
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block size-2.5 bg-black" /> Journal
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 bg-[var(--bronze)]" /> 80% credible interval &amp; Pareto frontier
          </span>
        </div>
      </div>

      <div className="mt-4 grid gap-6 lg:grid-cols-[1fr_250px]">
        <div className="w-full overflow-x-auto">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="h-auto w-full min-w-[520px] select-none"
            role="img"
            aria-label="Scatter plot of venue acceptance probability with 80% credible intervals against venue reputation"
          >
            {/* Gridlines */}
            {yTicks.map((t) => (
              <g key={t.label}>
                <line x1={pad.l} y1={y(t.val)} x2={W - pad.r} y2={y(t.val)} stroke="#efeae1" strokeWidth={1} />
                <text x={pad.l - 8} y={y(t.val) + 4} textAnchor="end" className="fill-[#5f5850] font-mono text-[10px]">
                  {t.label}
                </text>
              </g>
            ))}
            {xTicks.map((t) => (
              <g key={t}>
                <line x1={x(t)} y1={pad.t} x2={x(t)} y2={H - pad.b} stroke="#f3efe8" strokeWidth={1} />
                <text x={x(t)} y={H - pad.b + 16} textAnchor="middle" className="fill-[#5f5850] font-mono text-[10.5px]">
                  {Math.round(t * 100)}%
                </text>
              </g>
            ))}

            {/* Axes */}
            <line x1={pad.l} y1={H - pad.b} x2={W - pad.r} y2={H - pad.b} stroke="#000" strokeWidth={1.2} />
            <line x1={pad.l} y1={pad.t} x2={pad.l} y2={H - pad.b} stroke="#000" strokeWidth={1.2} />
            <text x={pad.l + plotW / 2} y={H - 6} textAnchor="middle" className="fill-black text-[11.5px] font-semibold">
              Estimated acceptance probability (posterior mean &amp; 80% credible interval)
            </text>

            {/* Pareto frontier */}
            {paretoPts.length >= 2 && (
              <polyline
                points={paretoPts.map((c) => `${x(c.posterior.mean).toFixed(1)},${y(c.reputation).toFixed(1)}`).join(" ")}
                fill="none"
                stroke="#856b47"
                strokeWidth={1.5}
                strokeDasharray="4,3"
              />
            )}

            {/* Candidate whiskers & markers */}
            {candidates.map((c) => {
              const cx = x(c.posterior.mean);
              const cy = y(c.reputation);
              const xLo = x(c.posterior.ci80[0]);
              const xHi = x(c.posterior.ci80[1]);
              const xPrior = x(c.posterior.prior_mean);
              const isSel = active?.key === c.key;
              const isJournal = c.type === "journal";

              return (
                <g
                  key={c.key}
                  className="cursor-pointer"
                  onMouseEnter={() => setHoveredKey(c.key)}
                  onMouseLeave={() => setHoveredKey(null)}
                  onClick={() => onSelect(selectedKey === c.key ? null : c.key)}
                >
                  {/* 80% credible interval whisker */}
                  <line
                    x1={xLo}
                    y1={cy}
                    x2={xHi}
                    y2={cy}
                    stroke={isSel ? "#000000" : c.pareto ? "#856b47" : "#c9c1b4"}
                    strokeWidth={isSel ? 2.2 : 1.5}
                  />
                  <line x1={xLo} y1={cy - 3.5} x2={xLo} y2={cy + 3.5} stroke={isSel ? "#000" : "#856b47"} strokeWidth={1.2} />
                  <line x1={xHi} y1={cy - 3.5} x2={xHi} y2={cy + 3.5} stroke={isSel ? "#000" : "#856b47"} strokeWidth={1.2} />
                  {/* Prior tick */}
                  <line x1={xPrior} y1={cy - 2.5} x2={xPrior} y2={cy + 2.5} stroke="#856b47" strokeWidth={1} opacity={0.7} />

                  {/* Point marker */}
                  {isJournal ? (
                    <rect
                      x={cx - (isSel ? 6 : 4.5)}
                      y={cy - (isSel ? 6 : 4.5)}
                      width={isSel ? 12 : 9}
                      height={isSel ? 12 : 9}
                      fill={c.pareto || isSel ? "#000000" : "#ffffff"}
                      stroke="#000000"
                      strokeWidth={1.6}
                    />
                  ) : (
                    <circle
                      cx={cx}
                      cy={cy}
                      r={isSel ? 6 : 4.8}
                      fill={c.pareto || isSel ? "#000000" : "#ffffff"}
                      stroke="#000000"
                      strokeWidth={1.6}
                    />
                  )}

                  {/* Label */}
                  <text
                    x={cx}
                    y={labelBelowByKey.get(c.key) ? cy + 17 : cy - 9}
                    textAnchor="middle"
                    className={cn(
                      "text-[11px]",
                      isSel ? "fill-black font-bold" : c.pareto ? "fill-black font-semibold" : "fill-[#5f5850]",
                    )}
                  >
                    {c.short.length > 16 ? `${c.short.slice(0, 15)}…` : c.short}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        {/* Inspector card for the hovered/selected venue */}
        {active && (
          <div className="flex flex-col justify-between border border-border bg-[var(--sand-light)] p-4 text-[13px]">
            <div>
              <div className="flex items-center gap-2">
                {active.venue && <TierBadge tier={active.venue.tier} />}
                <span className="font-bold text-[15px]">
                  {active.venue_id ? (
                    <Link href={`/venues/${active.venue_id}`} className="hover:underline">
                      {active.short}
                    </Link>
                  ) : (
                    active.short
                  )}
                </span>
                {active.pareto && (
                  <span className="ml-auto border border-[var(--bronze)] px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-[var(--bronze)]">
                    Pareto
                  </span>
                )}
              </div>
              <div className="mt-1 text-[12px] text-muted-foreground">{active.name}</div>

              <div className="mt-3 border-t border-border pt-3">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Posterior distribution
                </div>
                <PosteriorSparkline posterior={active.posterior} className="mt-1.5 w-full" />
                <div className="mt-1.5 text-[11.5px] text-muted-foreground">
                  95% CI: {fmtPct(active.posterior.ci95[0])}–{fmtPct(active.posterior.ci95[1])} · Beta(
                  {active.posterior.alpha.toFixed(1)}, {active.posterior.beta.toFixed(1)})
                </div>
              </div>

              <dl className="mt-3 space-y-1 border-t border-border pt-2.5 text-[12px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Prior source</dt>
                  <dd className="font-mono">{active.posterior.prior_label}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Similar papers</dt>
                  <dd className="font-mono">{active.hits}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Next deadline</dt>
                  <dd className="font-mono">
                    {active.type === "journal" ? (
                      "Rolling"
                    ) : active.venue?.next_deadline ? (
                      <>
                        <Approx status={active.venue.next_deadline.status} />
                        {fDay(active.venue.next_deadline.date)}
                      </>
                    ) : (
                      "TBA"
                    )}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Review time</dt>
                  <dd className="font-mono">
                    {active.turnaround_days ? `~${Math.round(active.turnaround_days / 7)} wks (${active.turnaround_days}d)` : "Unknown"}
                  </dd>
                </div>
              </dl>
            </div>
            <div className="mt-3 pt-2 text-[11px] text-muted-foreground">
              Click any marker to highlight it in the table below.
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/** Sequential two-step submission pathways (Conference A -> Notification -> Revision window -> Fallback B). */
export function StrategyPathwaysPanel({ pathways }: { pathways: StrategyPathway[] }) {
  if (!pathways.length) {
    return (
      <div className="border border-border bg-[var(--sand-light)] p-5 text-[14px] text-muted-foreground">
        Add at least one conference with an upcoming deadline and a follow-up conference or journal to see sequential submission pathways.
      </div>
    );
  }
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {pathways.map((p, idx) => (
        <div key={`${p.step1_key}-${p.step2_key}`} className="flex flex-col justify-between border border-border bg-white p-4">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--bronze)]">
                Pathway 0{idx + 1}
              </span>
              <span className="bg-[var(--sand-light)] px-2 py-0.5 font-mono text-[12px] font-bold tnum">
                Cumulative {fmtPct(p.cumulative_prob)}{" "}
                <span className="font-normal text-muted-foreground">
                  [{fmtPct(p.cumulative_ci80[0])}–{fmtPct(p.cumulative_ci80[1])}]
                </span>
              </span>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2 text-[14.5px]">
              <div className="border border-black px-2.5 py-1.5">
                <div className="font-bold">{p.step1_name}</div>
                <div className="font-mono text-[11.5px] text-muted-foreground">
                  Submit {fDay(p.step1_submit)} · {fmtPct(p.step1_prob)}
                </div>
              </div>
              <div className="flex flex-col items-center px-1 text-[11px] text-muted-foreground">
                <span>if rejected</span>
                <ArrowRight className="size-4 text-black" />
                <span className="font-mono">{p.step2_is_journal ? "rolling" : `+${p.revision_days}d`}</span>
              </div>
              <div className="border border-border bg-[var(--sand-light)] px-2.5 py-1.5">
                <div className="font-bold">{p.step2_name}</div>
                <div className="font-mono text-[11.5px] text-muted-foreground">
                  {p.step2_is_journal ? "Rolling journal" : `Submit ${fDay(p.step2_submit)}`} · {fmtPct(p.step2_prob)}
                </div>
              </div>
            </div>
          </div>

          <p className="mt-3 border-t border-dashed border-border pt-2.5 text-[12.5px] leading-relaxed text-black/75">
            First decision expected around <span className="font-mono">{fDay(p.step1_decision)}</span>.{" "}
            {p.step2_is_journal
              ? `If rejected, revise and submit to ${p.step2_name} without waiting for a fixed call.`
              : `Leaves ${p.revision_days} days to revise before ${p.step2_name} closes on ${fDay(p.step2_submit)}.`}
          </p>
        </div>
      ))}
    </div>
  );
}
