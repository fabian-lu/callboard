"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CalendarPlus, Check, Copy, MessageSquareText, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ButtonLink } from "@/components/button-link";
import { Container, Loading, PageHeader, SectionTitle } from "@/components/page-header";
import { DepartureBoard } from "@/components/departure-board";
import { Approx, CountPill, TierBadge } from "@/components/badges";
import { useAssistant } from "@/components/assistant/assistant-context";
import { useBoardActions, useProfile, useSession, useVenues } from "@/hooks/data";
import { fDay, fRange } from "@/lib/dates";
import { FIELDS } from "@/lib/fields";
import type { Venue } from "@/lib/types";
import { EmptyState } from "@/components/character";
import { TourFromUrl } from "@/components/tour";

function NoteField({ v }: { v: Venue }) {
  const actions = useBoardActions();
  const [val, setVal] = useState(v.my?.note ?? "");
  return (
    <input
      value={val}
      onChange={(e) => setVal(e.target.value)}
      onBlur={() => val !== (v.my?.note ?? "") && actions.update(v.id, { note: val || null, priority: v.my?.priority ?? null })}
      placeholder="Add a note, e.g. 'aim for the 2027 round'"
      className="w-full border-0 border-b border-transparent bg-transparent py-1 text-[13.5px] placeholder:text-muted-foreground/70 focus:border-black focus:outline-none"
    />
  );
}

function CalendarCard({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="border border-black p-5" data-tour="calendar">
      <div className="flex items-center gap-2 text-[17px] font-bold">
        <CalendarPlus className="size-5" /> Your calendar feed
      </div>
      <p className="mt-2 text-[14px] leading-relaxed text-black/70">
        Subscribe once and every deadline of the venues you follow shows up in your calendar, with reminders a week and a day before. It updates when dates are confirmed or extended.
      </p>
      <div className="mt-4 flex gap-2">
        <code className="min-w-0 flex-1 truncate border border-border bg-[var(--sand-light)] px-3 py-2 font-mono text-[12px]">{url}</code>
        <Button
          variant="outline"
          onClick={async () => {
            await navigator.clipboard.writeText(url);
            setCopied(true);
            toast("Link copied");
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? <Check /> : <Copy />} Copy
        </Button>
      </div>
      <p className="mt-3 text-[12.5px] text-muted-foreground">
        Google Calendar: Other calendars → From URL. Outlook: Add calendar → Subscribe from web. Apple: File → New calendar subscription.
      </p>
    </div>
  );
}

function Board() {
  const { user, isLoading } = useSession();
  const { venues, isLoading: vLoading } = useVenues();
  const { profile } = useProfile(!!user);
  const actions = useBoardActions();
  const assistant = useAssistant();
  const router = useRouter();
  const params = useSearchParams();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/login?next=/board");
  }, [isLoading, user, router]);
  // first visit: the welcome interview builds the profile and the board
  useEffect(() => {
    if (profile && !profile.onboarded_at) router.replace("/welcome");
  }, [profile, router]);

  // one-time import of stars from the old single-user site (stored in this browser)
  useEffect(() => {
    if (!user) return;
    try {
      const raw = localStorage.getItem("venues:picked");
      if (raw && !localStorage.getItem("callboard:imported")) {
        const ids = JSON.parse(raw) as string[];
        if (ids.length)
          fetch("/api/me/board/import", { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ venue_ids: ids }) }).then(() => {
            localStorage.setItem("callboard:imported", "1");
            actions.refresh();
            toast(`Imported ${ids.length} starred venues from your browser`);
          });
      }
    } catch {
      /* no storage */
    }
  }, [user]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading || !user || vLoading) return <Loading />;
  const mine = venues.filter((v) => v.my?.status === "following");
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Good morning" : hour < 18 ? "Hello" : "Good evening";
  const first = (user.name || "").split(" ")[0];
  const profileThin = !profile?.summary && !(profile?.keywords?.length);

  return (
    <Container>
      <PageHeader
        kicker={params.get("welcome") ? "Welcome to Callboard" : "My board"}
        title={`${hello}${first ? `, ${first}` : ""}.`}
        intro={
          mine.length
            ? `You follow ${mine.length} ${mine.length === 1 ? "venue" : "venues"}. Here is what's due next.`
            : "Your board is empty. Tell the assistant what you work on, or browse the catalogue and follow a few venues."
        }
        actions={
          <>
            {assistant && (
              <Button size="lg" onClick={() => assistant.setOpen(true)}>
                <MessageSquareText /> Find venues for my paper
              </Button>
            )}
            <ButtonLink size="lg" variant="outline" href="/venues">
              Browse venues
            </ButtonLink>
          </>
        }
      />

      {profileThin && (
        <div className="mb-8 flex flex-col gap-3 border-l-4 border-[var(--bronze)] bg-[var(--sand-light)] p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="font-bold">Your research profile is still empty</div>
            <div className="text-[14px] text-black/70">With a few lines about your work, or your ORCID, the suggestions get much better.</div>
          </div>
          <ButtonLink href="/profile" variant="outline">
            Set up profile
          </ButtonLink>
        </div>
      )}

      <div data-tour="departures">
        <DepartureBoard venues={mine} limit={8} kicker="Your departures" title="Next deadlines on your board" empty="Follow a few venues and their deadlines will appear here." />
      </div>
      <TourFromUrl ready={!!profile?.onboarded_at} />

      <div className="mt-14 grid gap-12 lg:grid-cols-[1.6fr_1fr]">
        <section data-tour="following">
          <SectionTitle aside={`${mine.length} followed`}>Venues you follow</SectionTitle>
          {mine.length === 0 ? (
            <EmptyState title="No departures yet.">
              Tell the assistant what you work on and it suggests venues, or browse the catalogue and follow a few yourself.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-border">
              {mine
                .sort((a, b) => (a.next_deadline?.due_utc ?? "9").localeCompare(b.next_deadline?.due_utc ?? "9"))
                .map((v) => (
                  <li key={v.id} className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-4 gap-y-1 py-4">
                    <TierBadge tier={v.tier} />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="size-2" style={{ background: FIELDS[v.areas[0]].color }} />
                        <Link href={`/venues/${v.id}`} className="text-[17px] font-bold hover:underline">
                          {v.short}
                        </Link>
                        <span className="truncate text-[13px] text-muted-foreground">{v.name}</span>
                      </div>
                      <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-[13.5px]">
                        {v.kind === "journal" ? (
                          <span className="text-[var(--ok)]">Rolling submission</span>
                        ) : v.next_deadline ? (
                          <span className="flex items-center gap-2">
                            <span className="text-muted-foreground">{v.next_deadline.label}</span>
                            <span className="font-mono">
                              <Approx status={v.next_deadline.status} />
                              {fDay(v.next_deadline.date)}
                            </span>
                            <CountPill date={v.next_deadline} />
                          </span>
                        ) : (
                          <span className="text-muted-foreground">No deadline announced</span>
                        )}
                        {v.next_event && v.kind !== "journal" && (
                          <span className="text-muted-foreground">
                            Conference {fRange(v.next_event.start, v.next_event.end)} · {v.next_event.location ?? "location tba"}
                          </span>
                        )}
                      </div>
                      <NoteField v={v} />
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Unfollow ${v.short}`}
                      onClick={async () => {
                        await actions.remove(v.id);
                        toast(`${v.short} removed`, { action: { label: "Undo", onClick: () => actions.follow(v.id) } });
                      }}
                    >
                      <Trash2 className="text-muted-foreground" />
                    </Button>
                  </li>
                ))}
            </ul>
          )}
        </section>
        <aside className="space-y-6">
          <CalendarCard url={user.calendar_url} />
          <div className="bg-[var(--sand-light)] p-5">
            <div className="text-[17px] font-bold">Ideas for the assistant</div>
            <ul className="mt-3 space-y-2 text-[14px] text-black/75">
              <li>&quot;Here is my abstract. Which journals fit, and which is fastest?&quot;</li>
              <li>&quot;Compare EMNLP and TACL for a 12-page paper.&quot;</li>
              <li>&quot;Import my publications from ORCID 0000-0002-…&quot;</li>
              <li>&quot;Which venues on my board have a deadline before March?&quot;</li>
            </ul>
          </div>
        </aside>
      </div>
    </Container>
  );
}

export default function Page() {
  return (
    <Suspense>
      <Board />
    </Suspense>
  );
}
