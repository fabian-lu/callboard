"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ButtonLink } from "@/components/button-link";
import { Container } from "@/components/page-header";
import { DepartureBoard } from "@/components/departure-board";
import { useMeta, useSession, useVenues } from "@/hooks/data";
import { FIELDS, FIELD_ORDER } from "@/lib/fields";
import { useAssistant } from "@/components/assistant/assistant-context";
import { Character } from "@/components/character";
import { IfRegistrationOpen } from "@/components/if-registration-open";

const STEPS = [
  {
    n: "01",
    title: "Describe your work",
    text: "Type a few sentences, paste an abstract, or connect ORCID or Semantic Scholar. The assistant keeps a short research profile you can read and edit.",
  },
  {
    n: "02",
    title: "See where similar papers went",
    text: "Suggestions are based on where comparable recent papers were published. Each one comes with a reason, its ranking and the next deadline.",
  },
  {
    n: "03",
    title: "Follow and subscribe",
    text: "Follow the venues you care about. Their deadlines land in a personal calendar feed that updates itself when dates are confirmed or extended.",
  },
];

export default function Home() {
  const { user } = useSession();
  const { signInHref, demo } = useMeta();
  const { venues } = useVenues();
  const assistant = useAssistant();
  const counts = FIELD_ORDER.map((f) => ({ f, n: venues.filter((v) => v.areas[0] === f).length, ex: venues.filter((v) => v.areas[0] === f).slice(0, 4).map((v) => v.short) }));

  return (
    <>
      <Container className="grid items-center gap-10 pt-12 pb-16 lg:grid-cols-[1fr_1.05fr] lg:pt-20">
        <div>
          <div className="kicker mb-4">Research at HSBI</div>
          <h1 className="text-[48px] leading-[0.98] font-extrabold tracking-[-0.035em] sm:text-[76px]">
            Where and when
            <br />
            to publish.
          </h1>
          <p className="mt-6 max-w-xl text-[19px] leading-relaxed text-black/75">
            Describe your research and Callboard shows the conferences and journals where similar work gets published.
            Each comes with a short reason, and their deadlines go into a calendar you can subscribe to.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            {user ? (
              <>
                <ButtonLink size="lg" href="/board">
                  Go to my board <ArrowRight />
                </ButtonLink>
                {assistant && (
                  <Button size="lg" variant="outline" onClick={() => assistant.setOpen(true)}>
                    Ask the assistant
                  </Button>
                )}
              </>
            ) : demo ? (
              <>
                <ButtonLink size="lg" href="/start">
                  Start the demo <ArrowRight />
                </ButtonLink>
                <ButtonLink size="lg" variant="outline" href="/venues">
                  Browse venues
                </ButtonLink>
              </>
            ) : (
              <>
                <IfRegistrationOpen
                  otherwise={
                    <ButtonLink size="lg" href={signInHref}>
                      Sign in <ArrowRight />
                    </ButtonLink>
                  }
                >
                  <ButtonLink size="lg" href="/register">
                    Create an account <ArrowRight />
                  </ButtonLink>
                </IfRegistrationOpen>
                <ButtonLink size="lg" variant="outline" href="/venues">
                  Browse venues
                </ButtonLink>
              </>
            )}
          </div>
          {!user && (
            <IfRegistrationOpen>
              <p className="mt-4 text-sm text-muted-foreground">Free for everyone with an @hsbi.de address.</p>
            </IfRegistrationOpen>
          )}
        </div>
        <div className="relative">
          <div className="absolute -top-5 -right-5 hidden h-full w-full bg-[var(--sand)] lg:block" aria-hidden />
          <DepartureBoard venues={venues} limit={5} className="relative" />
        </div>
      </Container>

      <section id="how" className="bg-[var(--sand-light)] py-16 sm:py-20">
        <Container>
          <div className="flex items-end justify-between gap-8">
            <div>
              <div className="kicker mb-3">How it works</div>
              <h2 className="max-w-2xl text-[34px] leading-tight font-bold sm:text-[44px]">From a paragraph about your work to a calendar of deadlines.</h2>
            </div>
            <Character pose="presenting" size={190} className="-mb-6 hidden md:block" />
          </div>
          <div className="mt-12 grid gap-10 md:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.n} className="border-t-2 border-black pt-5">
                <div className="font-mono text-sm font-bold text-[var(--bronze)]">{s.n}</div>
                <h3 className="mt-2 text-[22px] font-bold">{s.title}</h3>
                <p className="mt-3 leading-relaxed text-black/70">{s.text}</p>
              </div>
            ))}
          </div>
        </Container>
      </section>

      <Container className="py-16 sm:py-20">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
          <div>
            <div className="kicker mb-3">The catalogue</div>
            <h2 className="text-[34px] leading-tight font-bold sm:text-[44px]">{venues.length || "30+"} venues tracked so far.</h2>
            <p className="mt-3 max-w-2xl text-black/70">
              Every venue someone adds through the assistant joins the shared catalogue, and its dates are checked from
              then on.
            </p>
          </div>
          <Link href="/venues" className="link-u text-[17px] font-semibold">
            See all venues
          </Link>
        </div>
        <div className="mt-10 grid gap-px bg-border sm:grid-cols-2 lg:grid-cols-5">
          {counts.map(({ f, n, ex }) => (
            <Link key={f} href={`/venues?field=${f}`} className="group bg-white p-5 transition-colors hover:bg-[var(--sand-light)]">
              <span className="block size-3" style={{ background: FIELDS[f].color }} />
              <div className="mt-4 text-[17px] leading-snug font-bold">{FIELDS[f].label}</div>
              <div className="mt-1 font-mono text-sm text-muted-foreground">{n} venues</div>
              <div className="mt-3 text-sm text-black/70">{ex.join(" · ")}</div>
            </Link>
          ))}
        </div>
      </Container>
    </>
  );
}
