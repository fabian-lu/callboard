"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { z } from "zod";
import { CopilotChat, useAgent, useAgentContext, useCopilotKit, useFrontendTool, UseAgentUpdate } from "@copilotkit/react-core/v2";
import { Check, Circle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Container, Loading } from "@/components/page-header";
import { TierBadge } from "@/components/badges";
import { Working } from "@/components/assistant/result-cards";
import { useAssistantModel, useProfile, useSession, useVenues } from "@/hooks/data";
import { ModelPicker } from "@/components/assistant/model-picker";
import { attachmentsConfig } from "@/components/assistant/attachments";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Character } from "@/components/character";
import { AnimatedAvatar } from "@/components/animated-avatar";

const STEPS = `You are running the welcome interview for a researcher who just created their Callboard account. Goal: a useful research profile and a first set of followed venues, in about five minutes.

Ask one topic per message, in this order, and skip anything you already know from the context or an uploaded file. Use plain words; explain any term a newcomer might not know (open access, ARR, AoE). When you offer choices, put them in a short bulleted list.

1. Role: "What is your role at HSBI (for example PhD student, postdoc, professor) and which faculty or department are you in?"
2. Research: "What do you work on? A few sentences are enough. You can also paste an arXiv link, paste an abstract, or upload a paper (PDF or Word)."
3. Next paper: "Is there a paper or project you want to publish soon? Tell me what it is about (or share its arXiv / PDF link), how far along it is, and when you'd like to submit."
4. Links: "Do you have a Google Scholar link, ORCID iD, Semantic Scholar profile, or personal homepage? Paste whichever one you have — I can automatically look up your other academic profiles and publications from it. Or tell me your full name and university, or say 'none'."
5. Preferences, worded like this:
   "Last question, so I can rank suggestions for you. All three are optional:
   - Journals, conferences, or both?
   - Open access: required (for example by your funder), nice to have, or no preference? Open-access journals often charge a publication fee.
   - Which matters more right now: a top-ranked venue even if review takes months, or a quick decision (for example because of a thesis deadline)?
   A short answer is enough, like 'journals, open access nice to have, quick decision'. You can also say 'skip'."

After every answer, save what you learned right away with update_my_profile (role, summary, current_work, fields, keywords, methods, career_stage, links, preferences) or remember_note. Don't announce each save; a short "Noted." is enough.
When they paste a Google Scholar link, Semantic Scholar link, ORCID iD, or give their name to look up: call resolve_researcher_profile right away! It cross-searches Google Scholar, OpenAlex, Semantic Scholar and ORCID. Present the top match clearly (name, institution, discovered ORCID / OpenAlex / Semantic Scholar profiles, and 1-2 sample papers) and ask: "I found this profile — is that you?" When they confirm (or if they clicked 'Yes, link & import' on the card), call import_publications with ALL discovered ids/links (orcid, openalex_id, semantic_scholar_id, google_scholar_url) so every profile link and all publications are saved together, then say in one sentence what you see (main topics and venues).
If they upload a paper or paste a paper link (such as https://arxiv.org/pdf/... or /abs/..., OpenReview, DOI or PDF URL), call read_paper_link (for links) to read it, save a short current_work note (title and one sentence), create a paper project workspace with save_paper_project so they have a ready project, and use it for the venue search.
If they ask something that requires live web browsing beyond OpenAlex (e.g. an unindexed CFP or special issue), use delegate_to_hermes so Hermes researches it in the background.
Then call find_venues with 2 to 5 queries built from their research and next paper. Present four to six options, one line each on why it fits and when the next deadline is, say where you would start, and ask which ones to follow. Follow the ones they pick.
Finally call finish_onboarding and tell them their board is ready. If they want to stop early, call finish_onboarding anyway.
Keep every message short.`;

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

/** The assistant next to the heading; it thinks while the interview runs. */
function WelcomeAvatar() {
  const { current } = useAssistantModel();
  const { agent } = useAgent({ agentId: current?.agent_id ?? "default", updates: [UseAgentUpdate.OnRunStatusChanged] });
  return <AnimatedAvatar size={96} thinking={agent.isRunning} className="hidden sm:block" />;
}

/** A plausible researcher for demos, answering every interview question in one message. */
const EXAMPLE_RESEARCHER =
  "I'm a PhD student in computer science at HSBI, in the Faculty of Engineering and Mathematics. " +
  "I work on retrieval-augmented generation for teaching: course chatbots that answer students' questions and cite the lecture material they used. " +
  "My next paper reports a field study of such a tutor in two university courses. The study is finished and I'd like to submit in spring 2027. " +
  "I don't have an ORCID iD or a Google Scholar profile yet. " +
  "I prefer conferences over journals, open access is a plus, and both NLP and education venues are fine.";

function ExampleResearcherButton() {
  const { current } = useAssistantModel();
  const { agent } = useAgent({ agentId: current?.agent_id ?? "default", updates: [UseAgentUpdate.OnRunStatusChanged] });
  const { copilotkit } = useCopilotKit();
  const [used, setUsed] = useState(false);
  return (
    <Button
      variant="outline"
      disabled={used || agent.isRunning}
      onClick={async () => {
        setUsed(true);
        agent.addMessage({ id: crypto.randomUUID(), role: "user", content: EXAMPLE_RESEARCHER });
        await copilotkit.runAgent({ agent });
      }}
    >
      Use an example researcher
    </Button>
  );
}

function Interview() {
  const router = useRouter();
  const { user } = useSession();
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
      setTimeout(() => router.push(user?.demo ? "/board?welcome=1&tour=board" : "/board?welcome=1"), 2500);
      return { ok: true };
    },
    render: ({ status }) =>
      status === "complete" ? (
        <div className="my-2 flex items-center gap-3 border-l-2 border-black bg-[var(--sand-light)] px-3 py-2 text-[14px]">
          <Character pose="happy" size={64} motion="pop" /> All set. Opening your board…
        </div>
      ) : (
        <Working text="Finishing…" />
      ),
  });
  return (
    <CopilotChat
      agentId={current?.agent_id ?? "default"}
      attachments={attachmentsConfig}
      inspectorTools={false}
      className="h-full"
      labels={{
        welcomeMessageText:
          "Welcome to Callboard. I'll ask a few short questions to set up your view; it takes about five minutes. First: what is your role at HSBI (for example PhD student, postdoc, professor), and which faculty or department are you in?",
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
    router.push(user?.demo ? "/board?tour=board" : "/board");
  }

  return (
    <Container className="py-8 md:py-12">
      <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div className="flex items-end gap-5">
          <WelcomeAvatar />
          <div>
          <div className="kicker mb-2">Welcome{user.name ? `, ${user.name.split(" ")[0]}` : ""}</div>
          <h1 className="text-[34px] leading-tight font-bold sm:text-[44px]">Let&apos;s set up your view.</h1>
          <p className="mt-2 max-w-2xl text-black/70">
            The assistant asks about your research and what you want to publish, then suggests venues. Everything it learns
            shows up on the right, and you can change it later under <Link href="/profile" className="link-u">Research profile</Link>.
          </p>
        </div>
        </div>
        <div className="flex items-center gap-3">
          {user.demo && <ExampleResearcherButton />}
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
