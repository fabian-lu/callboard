import Link from "next/link";
import { IfRegistrationOpen } from "./if-registration-open";

export function SiteFooter() {
  return (
    <footer className="mt-24 bg-[var(--sand-light)]">
      <div className="mx-auto grid max-w-[1320px] gap-10 px-5 py-12 sm:px-8 md:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <div className="text-lg font-bold">Callboard</div>
          <p className="mt-2 max-w-md text-sm text-muted-foreground">
            A venue finder for researchers at Hochschule Bielefeld. Conference and journal data comes from official
            calls for papers, ICORE, Google Scholar Metrics and OpenAlex. Dates marked ≈ are estimates until the venue
            announces them.
          </p>
        </div>
        <div className="text-sm">
          <div className="kicker mb-3">Use it</div>
          <ul className="space-y-2">
            <li><Link className="link-u" href="/venues">Browse venues</Link></li>
            <li><Link className="link-u" href="/dates">Deadline calendar</Link></li>
            <IfRegistrationOpen>
              <li><Link className="link-u" href="/register">Create an account</Link></li>
            </IfRegistrationOpen>
          </ul>
        </div>
        <div className="text-sm">
          <div className="kicker mb-3">Behind it</div>
          <ul className="space-y-2">
            <li><Link className="link-u" href="/changes">Change log</Link></li>
            <li><a className="link-u" href="/api/docs">API</a></li>
            <li><a className="link-u" href="https://www.hsbi.de/" target="_blank" rel="noreferrer">hsbi.de</a></li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
