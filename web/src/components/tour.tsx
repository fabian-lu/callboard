"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { driver, type DriveStep, type Driver } from "driver.js";
import "driver.js/dist/driver.css";

/*
 * The guided tour (Driver.js), in chapters across pages: board, venues, one venue,
 * dates, research profile, assistant. A page opened with ?tour=<chapter> runs that
 * chapter; "Next" on its last step opens the next chapter's page. Steps point at
 * elements marked data-tour="..."; a step whose element is missing (e.g. on a phone)
 * is skipped. `before` runs when the step is reached (e.g. switch the dates view).
 */

type Step = {
  target?: string; // data-tour value, or a function finding the element
  find?: () => Element | null;
  title: string;
  text: string;
  before?: () => void | Promise<void>;
};

type Chapter = {
  id: string;
  label: string;
  path: () => Promise<string>; // where the chapter runs
  on: (pathname: string) => boolean; // the chapter only starts on its own page
  steps: Step[];
};

const q = (sel: string) => document.querySelector(sel);
const click = (tour: string) => (q(`[data-tour="${tour}"]`) as HTMLElement | null)?.click();
const assistant = (open: boolean) => window.dispatchEvent(new CustomEvent("callboard:assistant", { detail: open }));
const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Switch to the calendar and move to the first month that has something on it. */
async function calendarWithEntries() {
  click("dates-mode-calendar");
  for (let i = 0; i < 12; i++) {
    await pause(200);
    const cal = q('[data-tour="dates-calendar"]') as HTMLElement | null;
    if (!cal || cal.dataset.entries !== "0") return;
    click("dates-next-month");
  }
}

/** The open assistant panel: the fixed container around its message box. */
function assistantPanel(): Element | null {
  let el: HTMLElement | null = q("[data-copilotkit] textarea, aside textarea, textarea") as HTMLElement | null;
  while (el && getComputedStyle(el).position !== "fixed") el = el.parentElement;
  return el;
}

/** A venue worth showing: the first one the user follows, otherwise ACL. */
async function showcaseVenue(): Promise<string> {
  try {
    const board = await (await fetch("/api/me/board", { credentials: "include" })).json();
    const items = Array.isArray(board) ? board : board?.items ?? [];
    const first = items.find((b: { status?: string }) => (b.status ?? "following") === "following");
    if (first?.venue_id) return `/venues/${first.venue_id}`;
  } catch {
    /* fall back */
  }
  return "/venues/acl";
}

const CHAPTERS: Chapter[] = [
  {
    id: "board",
    label: "Your board",
    path: async () => "/board",
    on: (p) => p === "/board",
    steps: [
      {
        title: "Welcome to Callboard",
        text: "Callboard helps researchers decide where and when to publish. This tour shows the whole site in six short chapters. You can leave it at any time with the × button.",
      },
      {
        target: "departures",
        title: "Your departure board",
        text: "The next submission deadlines of the venues you follow, with the time left, like a departure board at a station. Dates marked ≈ are estimated from earlier years until the official call confirms them.",
      },
      {
        target: "following",
        title: "Venues you follow",
        text: "Each venue shows its tier, its next deadline and why it fits your work. The assistant added these from your answers; you can unfollow a venue or hide a suggestion at any time.",
      },
      {
        target: "calendar",
        title: "Your calendar feed",
        text: "Subscribe once in Outlook, Apple or Google Calendar. Every deadline of the venues you follow appears there, with reminders a week and a day before, and it updates when dates are confirmed or extended.",
      },
    ],
  },
  {
    id: "venues",
    label: "Venues",
    path: async () => "/venues",
    on: (p) => p === "/venues",
    steps: [
      {
        target: "venues-columns",
        title: "The venue catalogue",
        text: "Conferences and journals in NLP, machine learning, AI, data science and statistics. Every row shows the tier, the field, the next deadline, the next conference and the h5-index (Google Scholar's measure of a venue's impact).",
      },
      {
        target: "venues-search",
        title: "Search",
        text: "Search by name, topic or even paper title. The search also looks into each venue's scope and its example papers.",
      },
      {
        target: "venues-filters",
        title: "Filter by field and tier",
        text: "Show only one field, only A* or A venues, or only the venues you follow. Tiers follow ICORE for conferences and field consensus for journals.",
      },
      {
        target: "venues-type",
        title: "Conferences, journals, tracks",
        text: "Switch between conferences, journals and special tracks (for example demo or findings tracks). The sort menu orders by deadline, tier, h5-index or name.",
      },
      {
        target: "venues-row",
        title: "One click for the details",
        text: "Each row opens the venue's page. Let's look at one of the venues on your board.",
      },
    ],
  },
  {
    id: "venue",
    label: "A venue up close",
    path: showcaseVenue,
    on: (p) => p.startsWith("/venues/"),
    steps: [
      {
        target: "venue-header",
        title: "Everything about one venue",
        text: "Its tier, its fields and a plain-language summary of what it is and who it is for.",
      },
      {
        target: "venue-next",
        title: "Time left",
        text: "The next submission deadline with the days left and the deadline in your own time zone. Estimated dates say so, until the venue publishes its call.",
      },
      {
        target: "venue-actions",
        title: "Follow, website, date check",
        text: "Follow puts the venue on your board and into your calendar. Website opens the official page and its call for papers. A date check asks the maintenance agent to verify the dates on the official site.",
      },
      {
        target: "venue-scope",
        title: "What it publishes, how submission works",
        text: "The scope in a few sentences, and the practical side: page limits, review process, anonymity, rolling or fixed deadlines.",
      },
      {
        target: "venue-papers",
        title: "Papers to get a feel for it",
        text: "Recent papers from the venue, with links, so you can judge in a minute whether your work fits.",
      },
      {
        target: "venue-dates",
        title: "Editions and key dates",
        text: "Past and upcoming editions with every date: abstract and paper deadlines, notification, camera-ready and the conference itself.",
      },
      {
        target: "venue-facts",
        title: "Facts",
        text: "The h5-index, acceptance rates where known, the publisher, open access and the source of the ranking.",
      },
    ],
  },
  {
    id: "dates",
    label: "Dates",
    path: async () => "/dates",
    on: (p) => p === "/dates",
    steps: [
      {
        target: "dates-toolbar",
        title: "All dates in one place",
        text: "Deadlines, conferences and notifications, for the venues you follow or for all of them. Estimated dates are marked ≈.",
      },
      {
        target: "dates-view",
        title: "As a list",
        text: "Sorted by date and grouped by month, with the time left for every deadline.",
        before: () => click("dates-mode-list"),
      },
      {
        target: "dates-view",
        title: "As a calendar",
        text: "The same dates on a month calendar, with the arrows to move between months. Conferences are bars, deadlines are marks on their day.",
        before: calendarWithEntries,
      },
      {
        target: "dates-view",
        title: "The whole year",
        text: "The year view shows when the busy months are, so you can plan which paper goes where and when.",
        before: () => click("dates-mode-year"),
      },
    ],
  },
  {
    id: "profile",
    label: "Research profile",
    path: async () => "/profile",
    on: (p) => p === "/profile",
    steps: [
      {
        target: "profile-about",
        title: "Your research profile",
        text: "What you work on in a few sentences, your fields, topics, methods and career stage. The assistant filled it from your answers; you can change every field here and save.",
      },
      {
        target: "profile-prefs",
        title: "Preferences",
        text: "How much open access, prestige and a fast review matter to you. The suggestions are weighed by these.",
      },
      {
        target: "profile-accounts",
        title: "Linked accounts",
        text: "Connect ORCID or Semantic Scholar and your publications are imported, so the suggestions know where you have published before. Google Scholar is kept as a link.",
      },
      {
        target: "profile-memory",
        title: "What the assistant remembers",
        text: "Notes the assistant keeps about you between conversations. You see all of them here and can delete any.",
      },
    ],
  },
  {
    id: "assistant",
    label: "The assistant",
    path: async () => "/board",
    on: (p) => p === "/board",
    steps: [
      {
        target: "assistant",
        title: "The assistant",
        text: "It knows the catalogue, your board and your profile, and it can act for you: follow venues, update your profile, add a missing venue or ask for a date check. It works only inside Callboard.",
      },
      {
        find: assistantPanel,
        before: () => void assistant(true),
        title: "Ask it anything about publishing",
        text: "For example: “Where should I submit this paper?” (paste the abstract or upload the PDF) · “Which deadlines on my board are in the next three months?” · “Is ACL or EMNLP the better fit for my paper?” · “Add LREC-COLING and follow it.” · “Import my publications from ORCID.”",
      },
      {
        title: "That's the tour",
        text: "Try the assistant now, or look around on your own. You can start the tour again from the menu under your initial.",
        before: () => void assistant(true),
      },
    ],
  },
];

let active: Driver | null = null;

export function startTour(chapterId: string, navigate: (url: string) => void, onClose: () => void) {
  const index = Math.max(0, CHAPTERS.findIndex((c) => c.id === chapterId));
  const chapter = CHAPTERS[index];
  const next = CHAPTERS[index + 1];
  const steps = chapter.steps.filter((s) => s.find || !s.target || s.before || q(`[data-tour="${s.target}"]`));
  let moving = false;

  const toDrive: DriveStep[] = steps.map((s) => ({
    element: s.find ? () => s.find?.() ?? (q("header") as Element) : s.target ? `[data-tour="${s.target}"]` : undefined,
    popover: { title: s.title, description: s.text },
  }));

  active?.destroy();
  const tour = driver({
    steps: toDrive,
    showProgress: true,
    progressText: `${chapter.label} · {{current}} of {{total}}`,
    nextBtnText: "Next",
    prevBtnText: "Back",
    doneBtnText: next ? `Next: ${next.label}` : "Done",
    popoverClass: "cb-tour",
    stagePadding: 6,
    overlayOpacity: 0.55,
    onNextClick: async (_el, _step, { driver: d }) => {
      const i = d.getActiveIndex() ?? 0;
      if (i + 1 < steps.length) {
        const upcoming = steps[i + 1];
        if (upcoming.before) {
          await upcoming.before();
          await pause(450); // let the page switch views / open the panel
        }
        d.moveNext();
        return;
      }
      if (next) {
        moving = true;
        d.destroy();
        navigate(`${await next.path()}?tour=${next.id}`);
      } else {
        d.destroy();
      }
    },
    onDestroyed: () => {
      active = null;
      if (!moving) onClose();
    },
  });
  active = tour;
  if (steps[0]?.before) void steps[0].before();
  tour.drive();
}

/** Runs the chapter named in ?tour= once its first element is on the page. Mounted once, in the header. */
export function TourFromUrl() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const chapterId = params.get("tour");
  useEffect(() => {
    if (!chapterId) return;
    const id = chapterId === "1" ? "board" : chapterId;
    const chapter = CHAPTERS.find((c) => c.id === id);
    if (!chapter || !chapter.on(pathname)) return; // e.g. the board redirected to the welcome interview
    const first = chapter.steps.find((s) => s.target)?.target;
    let tries = 0;
    const timer = setInterval(() => {
      tries++;
      // wait for the page's content (or give up after ~8 s and start anyway)
      if ((first && !q(`[data-tour="${first}"]`)) && tries < 40) return;
      clearInterval(timer);
      if (!chapter.on(window.location.pathname)) return; // left the page while waiting
      setTimeout(() => startTour(id, (url) => router.push(url), () => router.replace(pathname)), 400);
    }, 200);
    return () => clearInterval(timer);
  }, [chapterId, router, pathname]);
  return null;
}
