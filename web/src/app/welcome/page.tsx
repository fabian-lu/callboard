"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { z } from "zod";
import { CopilotChat, useAgentContext, useFrontendTool } from "@copilotkit/react-core/v2";
import { Check, Circle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Container, Loading } from "@/components/page-header";
import { TierBadge } from "@/components/badges";
import { Done, Working } from "@/components/assistant/result-cards";
import { useAssistantModel, useProfile, useSession, useVenues } from "@/hooks/data";
import { ModelPicker } from "@/components/assistant/model-picker";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEPS = `You are running the welcome interview for a researcher who just created their Callboard account. Goal: a useful research profile and a first set of followed venues, in about five minutes.

Ask at most two short questions per message, in this order, and skip what you already know from the context:
1. Their role at HSBI (PhD student, postdoc, professor, other) and faculty or department.
2. What they research and how (a few sentences or a pasted abstract are both fine).
3. What they want to publish next: the paper or project, how far along it is, and when they want to submit.
4. Links: ORCID iD, Google Scholar profile, Semantic Scholar profile, homepage. Any subset is fine; "none" is fine.
5. Preferences: journals, conferences or both; open access required or not; prestige versus a fast decision.

After every answer, save what you learned right away with update_my_profile (role, summary, current_work, fields, keywords, methods, career_stage, links, preferences) or remember_note, without announcing each save at length.
If they give an ORCID iD or Semantic Scholar id, call import_publications, then mention in one sentence what you see (main topics, where they publish). If they only give their name, you may use find_semantic_scholar_author and ask which profile is theirs.
Then call find_venues with 2 to 5 queries built from their research and current paper. Present four to six options with one line each on why it fits and the next deadline, recommend where to start, and ask which ones to follow. Follow the ones they pick.
Finally call finish_onboarding and tell them their board is ready. If they want to stop early, call finish_onboarding anyway.
Keep every message short. No long introductions.`;

function Item({ done, children }: { done: boolean; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-2.5 py-1.5 text-[14px]">
      {done ? <Check className="mt-0.5 size-4 shrink-0" /> : <Circle className="mt-0.5 size-4 shrink-0 text-[var(--input)]" />}
      <span className={cn(!done && "text-muted-foreground")}>{children}</span>
    </li>
  );
}

function Preview() {
  const { profile } = useProfile();
  const { venues } = useVenues();
  if (!profile) return null;
  const following = venues.filter((v) => v.my?.status === "following");
  const links = Object.entries(profile.links).filter(([, v]) => v);
  const prefs = profile.preferences;
  return (
    <div className="space-y-8">
      <section>
        <div className="kicker mb-2">Your profile so far</div>
        <ul className="border-t border-black">
          <Item done={!!profile.role}>{profile.role ?? "Role and department"}</Item>
          <Item done={!!profile.summary}>{profile.summary ? <span className="line-clamp-4">{profile.summary}</span> : "What you research"}</Item>
          <Item done={!!profile.current_work}>{profile.current_work ? <span className="line-clamp-3">{profile.current_work}</span> : "What you want to publish next"}</Item>
          <Item done={links.length > 0}>{links.length ? links.map(([k]) => k.replace("_", " ")).join(", ") : "ORCID, Scholar, homepage"}</Item>
          <Item done={profile.publications.length > 0}>
            {profile.publications.length ? `${profile.publications.length} publications imported` : "Publications (imported from ORCID or Semantic Scholar)"}
          </Item>
          <Item done={!!(prefs.open_access || prefs.prestige || prefs.speed || prefs.venue_types.length)}>
            {[prefs.venue_types.join(" & "), prefs.open_access && `open access ${prefs.open_access}`, prefs.prestige && `${prefs.prestige} venues`, prefs.speed && `${prefs.speed} decisions`]
              .filter(Boolean)
              .join(" · ") || "Preferences"}
          </Item>
        </ul>
        {profile.keywords.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {profile.keywords.slice(0, 12).map((k) => (
              <span key={k} className="bg-[var(--sand-light)] px-2 py-0.5 text-[12.5px]">
                {k}
              </span>
            ))}
          </div>
        )}
      </section>
      <section>
        <div className="kicker mb-2">Your board</div>
        <div className="border-t border-black pt-2">
          {following.length === 0 ? (
            <p className="py-1.5 text-[14px] text-muted-foreground">Venues you pick in the conversation appear here.</p>
          ) : (
            <ul className="divide-y divide-border">
              {following.map((v) => (
                <li key={v.id} className="flex items-center gap-3 py-2 text-[14px]">
                  <TierBadge tier={v.tier} className="h-5 min-w-8 text-[11px]" />
                  <span className="font-semibold">{v.short}</span>
                  <span className="truncate text-muted-foreground">{v.name}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}

function Interview() {
  const router = useRouter();
  const { mutate } = useProfile();
  const { current } = useAssistantModel();
  useAgentContext({ description: "Onboarding interview: follow these instructions now", value: STEPS });
  useFrontendTool({
    name: "finish_onboarding",
    description: "Mark the welcome interview as finished and take the user to their board.",
    parameters: z.object({}),
    handler: async () => {
      await api("/api/me/profile", { method: "PATCH", json: { onboarded: true } });
      await mutate();
      setTimeout(() => router.push("/board?welcome=1"), 2500);
      return { ok: true };
    },
    render: ({ status }) => (status === "complete" ? <Done text="All set. Opening your board…" /> : <Working text="Finishing…" />),
  });
  return (
    <CopilotChat
      agentId={current?.agent_id ?? "default"}
      className="h-full"
      labels={{
        welcomeMessageText:
          "Welcome to Callboard. I'll ask a few questions to set up your view; it takes about five minutes. First: what is your role at HSBI, and what do you work on? A few sentences or a pasted abstract both work.",
        chatInputPlaceholder: "Type your answer…",
      }}
    />
  );
}

export default function WelcomePage() {
  const { user, isLoading } = useSession();
  const { mutate } = useProfile(!!user);
  const router = useRouter();
  useEffect(() => {
    if (!isLoading && !user) router.replace("/login?next=/welcome");
  }, [isLoading, user, router]);
  if (!user) return <Loading />;

  async function skip() {
    await api("/api/me/profile", { method: "PATCH", json: { onboarded: true } });
    await mutate();
    router.push("/board");
  }

  return (
    <Container className="py-8 md:py-12">
      <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="kicker mb-2">Welcome{user.name ? `, ${user.name.split(" ")[0]}` : ""}</div>
          <h1 className="text-[34px] leading-tight font-bold sm:text-[44px]">Let&apos;s set up your view.</h1>
          <p className="mt-2 max-w-2xl text-black/70">
            The assistant asks about your research and what you want to publish, then suggests venues. Everything it learns
            shows up on the right, and you can change it later under <Link href="/profile" className="link-u">Research profile</Link>.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <ModelPicker />
          <Button variant="ghost" onClick={skip}>
            Skip for now
          </Button>
        </div>
      </div>
      <div className="grid gap-8 lg:grid-cols-[1.5fr_1fr]">
        <div className="h-[68vh] min-h-[460px] border border-black">
          <Interview />
        </div>
        <aside className="lg:pt-1">
          <Preview />
        </aside>
      </div>
    </Container>
  );
}
