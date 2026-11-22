import { VenueDetail } from "@/components/venue-detail";

export default async function Page({ params }: PageProps<"/venues/[id]">) {
  const { id } = await params;
  return <VenueDetail id={id} />;
}
