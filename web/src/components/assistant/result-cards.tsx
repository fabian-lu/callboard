"use client";

import Link from "next/link";
import { useState } from "react";
import { Check, ExternalLink, Plus } from "lucide-react";
import { Character } from "@/components/character";
import { Button } from "@/components/ui/button";
import { TierBadge, CountPill, Approx } from "@/components/badges";
import { FollowButton } from "@/components/follow-button";
import { api } from "@/lib/api";
import { fDay } from "@/lib/dates";
import type { Candidate, Venue } from "@/lib/types";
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
      <Character pose="thinking" size={30} motion="think" /> {text}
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
