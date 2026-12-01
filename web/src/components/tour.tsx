"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { driver, type DriveStep } from "driver.js";
import "driver.js/dist/driver.css";

/*
 * The guided tour of the board (Driver.js). Steps point at elements marked with
 * data-tour="..."; steps whose element is not on the page (e.g. the assistant
 * button on a phone) are left out.
 */

const STEPS: (DriveStep & { needs?: string })[] = [
  {
    popover: {
      title: "Welcome to Callboard",
      description:
        "Callboard helps you decide where and when to publish. The assistant has just built this board from your answers. Here is a short tour of what you can do with it.",
    },
  },
  {
    needs: "departures",
    popover: {
      title: "Your departure board",
      description:
        "The next submission deadlines of the venues you follow, with the time left. Estimated dates are marked until the official call confirms them.",
    },
  },
  {
    needs: "following",
    popover: {
      title: "Venues you follow",
      description:
        "Each venue shows its tier, its next deadline and why it fits your work. Unfollow a venue at any time, or hide suggestions you do not want.",
    },
  },
  {
    needs: "calendar",
    popover: {
      title: "Your calendar feed",
      description:
        "Subscribe once in Outlook, Apple or Google Calendar. Every deadline of the venues you follow appears there, with reminders, and updates when dates change.",
    },
  },
  {
    needs: "nav-venues",
    popover: {
      title: "All venues",
      description:
        "The catalogue: conferences and journals with tiers, scope, example papers and submission rules. Anyone can propose a venue that is missing.",
    },
  },
  {
    needs: "nav-dates",
    popover: {
      title: "Dates",
      description: "Every deadline as a list, a calendar or a year view, for the venues you follow or for all of them.",
    },
  },
  {
    needs: "nav-profile",
    popover: {
      title: "Research profile",
      description:
        "What you work on, your publications (imported from ORCID, OpenAlex or Semantic Scholar) and your preferences. The suggestions get better the more it knows.",
    },
  },
  {
    needs: "assistant",
    popover: {
      title: "The assistant",
      description:
        "Ask it where to submit a paper (paste the abstract or upload the PDF), which deadlines are coming up, or to add a venue. It only works inside Callboard, on your board and profile.",
    },
  },
  {
    popover: {
      title: "That's it",
      description: "Try the assistant now, or look around. In a demo, everything you do here is deleted after 24 hours.",
    },
  },
];

export function startTour(onDone?: () => void) {
  const steps = STEPS.filter((s) => !s.needs || document.querySelector(`[data-tour="${s.needs}"]`)).map(
    ({ needs, ...step }) => (needs ? { ...step, element: `[data-tour="${needs}"]` } : step),
  );
  const tour = driver({
    steps,
    showProgress: true,
    progressText: "{{current}} of {{total}}",
    nextBtnText: "Next",
    prevBtnText: "Back",
    doneBtnText: "Done",
    popoverClass: "cb-tour",
    stagePadding: 6,
    overlayOpacity: 0.55,
    onDestroyed: () => onDone?.(),
  });
  tour.drive();
}

/** Starts the tour once when the page is opened with ?tour=1, then removes the parameter. */
export function TourFromUrl({ ready }: { ready: boolean }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const wanted = params.get("tour") === "1";
  useEffect(() => {
    if (!wanted || !ready) return;
    // give the board a moment to render its sections
    const t = setTimeout(() => startTour(() => router.replace(pathname)), 600);
    return () => clearTimeout(t);
  }, [wanted, ready, router, pathname]);
  return null;
}
