import { ProjectDetail } from "@/components/project-detail";

export default async function Page({ params }: PageProps<"/projects/[id]">) {
  const { id } = await params;
  return <ProjectDetail id={id} />;
}
