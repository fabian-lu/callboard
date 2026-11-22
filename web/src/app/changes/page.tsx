"use client";

import useSWR from "swr";
import Link from "next/link";
import { Container, Loading, PageHeader } from "@/components/page-header";
import { fetcher } from "@/lib/api";
import { ago, fmtDate } from "@/lib/dates";
import type { Change } from "@/lib/types";

const ACTION: Record<string, string> = { create: "added", update: "updated", verified: "checked", delete: "deleted", projected: "projected the next edition of", seed: "loaded" };

export default function ChangesPage() {
  const { data } = useSWR<Change[]>("/api/changes?limit=200", fetcher);
  return (
    <Container className="max-w-[1000px]">
      <PageHeader
        kicker="Transparency"
        title="Change log"
        intro="Every edit to the shared catalogue, with who made it and where the information came from. Most of these come from the maintenance agent checking official sites."
      />
      {!data ? (
        <Loading />
      ) : (
        <ul className="divide-y divide-border border-t-2 border-black">
          {data.map((c) => {
            const [id, year] = c.target.split("/");
            return (
              <li key={c.id} className="grid gap-2 py-4 sm:grid-cols-[150px_1fr]">
                <time className="font-mono text-[12.5px] text-muted-foreground" title={c.ts}>
                  {fmtDate(new Date(c.ts), { day: "numeric", month: "short", year: "numeric" })}
                  <br />
                  {ago(c.ts)}
                </time>
                <div>
                  <div>
                    <b>{c.actor}</b> <span className="text-muted-foreground">{ACTION[c.action] ?? c.action}</span>{" "}
                    {c.target === "*" ? "the catalogue" : <Link href={`/venues/${id}`} className="font-semibold hover:underline">{id}{year ? ` ${year}` : ""}</Link>}
                  </div>
                  {c.action !== "verified" && c.lines.length > 0 && (
                    <ul className="mt-1.5 bg-[var(--sand-light)] px-3 py-2 font-mono text-[12.5px] leading-relaxed">
                      {c.lines.map((l, i) => <li key={i}>{l}</li>)}
                    </ul>
                  )}
                  {c.reason && <div className="mt-1 text-[13px] text-muted-foreground">{c.reason}</div>}
                  {c.source && <a href={c.source} target="_blank" rel="noreferrer" className="link-u mt-1 inline-block text-[13px] break-all text-muted-foreground">{c.source}</a>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Container>
  );
}
