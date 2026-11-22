import { Suspense } from "react";
import { Container, PageHeader } from "@/components/page-header";
import { VenueExplorer } from "@/components/venue-explorer";

export const metadata = { title: "Venues" };

export default function Page() {
  return (
    <Container>
      <PageHeader
        kicker="Catalogue"
        title="Venues"
        intro="Conferences and journals with their tier, what they publish, and the next deadline. Follow the ones you care about to put them on your board and into your calendar."
      />
      <Suspense>
        <VenueExplorer />
      </Suspense>
    </Container>
  );
}
