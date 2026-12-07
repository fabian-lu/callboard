"use client";

import useSWR from "swr";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { LlmSettingsSection } from "@/components/llm-settings";
import { Container, Loading, PageHeader, SectionTitle } from "@/components/page-header";
import { useSession } from "@/hooks/data";
import { fetcher } from "@/lib/api";
import { ago } from "@/lib/dates";
import type { Task } from "@/lib/types";

type Stats = { users: number; verified_users: number; venues: number; proposed_venues: number; open_tasks: number; follows: number };
type AdminUser = { id: string; email: string; name: string; role: string; verified: boolean; created_at: string; last_login_at: string | null; following: number };
type QueueItem = { venue: string; year: number | null; soonest: string | null; issues: string[] };

export default function AdminPage() {
  const { user, isLoading } = useSession();
  const router = useRouter();
  const ok = user?.role === "admin";
  const { data: stats } = useSWR<Stats>(ok ? "/api/admin/stats" : null, fetcher);
  const { data: users } = useSWR<AdminUser[]>(ok ? "/api/admin/users" : null, fetcher);
  const { data: tasks } = useSWR<Task[]>(ok ? "/api/maint/tasks?status=open" : null, fetcher);
  const { data: queue } = useSWR<QueueItem[]>(ok ? "/api/review-queue" : null, fetcher);
  useEffect(() => {
    if (!isLoading && !ok) router.replace("/");
  }, [isLoading, ok, router]);
  if (!ok || !stats) return <Loading />;
  const tiles: [string, number][] = [["Users", stats.users], ["Verified", stats.verified_users], ["Venues", stats.venues], ["Added by users", stats.proposed_venues], ["Follows", stats.follows], ["Open tasks", stats.open_tasks]];
  return (
    <Container>
      <PageHeader kicker="Admin" title="Overview" intro="Who uses Callboard, what the maintenance agent has to do, and what is waiting for a check." />
      <div className="grid grid-cols-2 gap-px bg-border sm:grid-cols-3 lg:grid-cols-6">
        {tiles.map(([k, n]) => (
          <div key={k} className="bg-white p-5">
            <div className="font-mono text-[32px] font-bold">{n}</div>
            <div className="text-[13px] text-muted-foreground">{k}</div>
          </div>
        ))}
      </div>
      <div className="mt-14 grid gap-12 lg:grid-cols-2">
        <section>
          <SectionTitle aside="for the maintenance agent">Open tasks</SectionTitle>
          {!tasks?.length ? <p className="text-muted-foreground">Nothing open.</p> : (
            <ul className="divide-y divide-border">
              {tasks.map((t) => (
                <li key={t.id} className="py-3 text-[14px]">
                  <b>{t.kind === "research_venue" ? "Research" : t.kind === "web_research" ? "Web research" : "Check dates"}</b> ·{" "}
                  {t.venue_id ? (
                    <Link href={`/venues/${t.venue_id}`} className="link-u">
                      {t.payload.name ?? t.venue_id}
                    </Link>
                  ) : (
                    <span>{t.payload.name ?? t.payload.note ?? "Open query"}</span>
                  )}
                  <span className="text-muted-foreground"> · {ago(t.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <SectionTitle aside={`${queue?.length ?? 0} items`}>Review queue</SectionTitle>
          <ul className="max-h-[420px] divide-y divide-border overflow-y-auto">
            {(queue ?? []).map((q, i) => (
              <li key={i} className="py-2.5 text-[14px]">
                <Link href={`/venues/${q.venue}`} className="font-semibold hover:underline">{q.venue} {q.year ?? ""}</Link>
                <span className="text-muted-foreground"> · {q.soonest ?? "no date"} · {q.issues.slice(0, 2).join("; ")}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <section className="mt-14">
        <SectionTitle aside={`${users?.length ?? 0} accounts`}>Users</SectionTitle>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[14px]">
            <thead className="text-[12px] tracking-wide text-muted-foreground uppercase">
              <tr><th className="py-2">Name</th><th>Email</th><th>Role</th><th>Verified</th><th>Follows</th><th>Joined</th><th>Last login</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {(users ?? []).map((u) => (
                <tr key={u.id}>
                  <td className="py-2.5 font-semibold">{u.name}</td><td>{u.email}</td><td>{u.role}</td><td>{u.verified ? "yes" : "no"}</td>
                  <td className="font-mono">{u.following}</td><td>{ago(u.created_at)}</td><td>{u.last_login_at ? ago(u.last_login_at) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <LlmSettingsSection />
    </Container>
  );
}
