"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, FileUp, Link2, Loader2, MessageSquareText, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Container, Loading, PageHeader, SectionTitle } from "@/components/page-header";
import { Approx, CountPill } from "@/components/badges";
import { EmptyState } from "@/components/character";
import { UPLOAD_ACCEPT } from "@/components/assistant/attachments";
import { useAssistant } from "@/components/assistant/assistant-context";
import { fmtPct } from "@/components/project-charts";
import { useProjects, useSession } from "@/hooks/data";
import { api } from "@/lib/api";
import { fDay } from "@/lib/dates";
import type { Project, ProjectStage } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGE_LABEL: Record<ProjectStage, string> = {
  idea: "Early idea",
  draft: "Working draft",
  submission_ready: "Submission-ready",
};

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => reject(new Error("Could not read file."));
    r.readAsDataURL(file);
  });
}

export default function ProjectsPage() {
  const { user, isLoading } = useSession();
  const { projects, isLoading: pLoading, mutate } = useProjects(!!user);
  const assistant = useAssistant();
  const router = useRouter();

  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [paperUrl, setPaperUrl] = useState("");
  const [fetchingUrl, setFetchingUrl] = useState(false);
  const [title, setTitle] = useState("");
  const [abstractText, setAbstractText] = useState("");
  const [stage, setStage] = useState<ProjectStage>("draft");
  const [oaOnly, setOaOnly] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) router.replace("/login?next=/projects");
  }, [isLoading, user, router]);

  if (isLoading || !user || pLoading) return <Loading />;

  async function handleFileUpload(file: File) {
    setUploading(true);
    try {
      const r = await api<{ text: string; pages: number | null }>("/api/me/extract-text", {
        json: { filename: file.name, data_base64: await fileToBase64(file) },
      });
      const lines = r.text
        .split(/\n+/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (!title && lines[0]) setTitle(lines[0].slice(0, 220));
      setAbstractText(r.text.slice(0, 12000));
      toast(`Extracted text from ${file.name}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not extract text");
    } finally {
      setUploading(false);
    }
  }

  async function handleFetchUrl() {
    if (!paperUrl.trim()) return;
    setFetchingUrl(true);
    try {
      const r = await api<{ title: string; abstract: string | null; text: string }>("/api/me/fetch-paper", {
        json: { url: paperUrl.trim() },
      });
      if (r.title) setTitle(r.title.slice(0, 250));
      setAbstractText((r.abstract || r.text || "").slice(0, 15000));
      toast(`Loaded "${r.title}"`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not read that paper link");
    } finally {
      setFetchingUrl(false);
    }
  }

  async function createProject(e: React.FormEvent) {
    e.preventDefault();
    if (title.trim().length < 2) return;
    setBusy(true);
    try {
      const created = await api<Project>("/api/me/projects", {
        json: {
          title: title.trim(),
          abstract: abstractText.trim() || null,
          stage,
          open_access_only: oaOnly,
        },
      });
      try {
        await api<Project>(`/api/me/projects/${created.id}/discover`, { json: {} });
      } catch {
        /* OpenAlex offline or rate-limited: user can still work with catalogue venues and retry search */
      }
      await mutate();
      router.push(`/projects/${created.id}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not create project");
      setBusy(false);
    }
  }

  return (
    <Container>
      <PageHeader
        kicker="Projects"
        title="Paper workspaces."
        intro="Compare candidate venues for a concrete manuscript: Bayesian acceptance probabilities with credible intervals, reputation, review duration, deadlines and sequential fallback plans."
        actions={
          <>
            <Button size="lg" onClick={() => setCreating((v) => !v)}>
              <Plus /> New paper project
            </Button>
            {assistant && (
              <Button size="lg" variant="outline" onClick={() => assistant.setOpen(true)}>
                <MessageSquareText /> Plan with assistant
              </Button>
            )}
          </>
        }
      />

      {creating && (
        <form onSubmit={createProject} className="mb-12 border-2 border-black bg-[var(--sand-light)] p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="kicker">New manuscript</div>
              <h2 className="text-[22px] font-bold">Start a project workspace</h2>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 border border-black bg-white px-3 py-1.5 text-[13.5px] font-semibold hover:bg-[var(--accent)]">
              <FileUp className="size-4" />
              {uploading ? "Extracting…" : "Upload manuscript (PDF, LaTeX, DOCX)"}
              <input
                type="file"
                accept={UPLOAD_ACCEPT}
                className="hidden"
                disabled={uploading}
                onChange={(ev) => {
                  const f = ev.target.files?.[0];
                  if (f) void handleFileUpload(f);
                }}
              />
            </label>
          </div>

          <div className="mt-5 grid gap-4">
            <div>
              <label className="block text-[13px] font-semibold">Import from arXiv, OpenReview, DOI or PDF link (optional)</label>
              <div className="mt-1 flex flex-wrap gap-2">
                <input
                  value={paperUrl}
                  onChange={(e) => setPaperUrl(e.target.value)}
                  placeholder="https://arxiv.org/pdf/2601.02957 or https://arxiv.org/abs/…"
                  className="min-w-[240px] flex-1 border border-input bg-white px-3 py-2 font-mono text-[13.5px] focus:border-black focus:outline-none"
                />
                <Button type="button" variant="outline" disabled={!paperUrl.trim() || fetchingUrl} onClick={() => void handleFetchUrl()}>
                  {fetchingUrl ? <Loader2 className="animate-spin" /> : <Link2 />} Fetch link
                </Button>
              </div>
            </div>

            <div>
              <label className="block text-[13px] font-semibold">Working title</label>
              <input
                required
                minLength={2}
                maxLength={300}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Bayesian Venue Selection and Metadata Curation for Scholarly Publishing"
                className="mt-1 w-full border border-input bg-white px-3 py-2 text-[15px] focus:border-black focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-[13px] font-semibold">Abstract or manuscript excerpt</label>
              <textarea
                rows={5}
                maxLength={20000}
                value={abstractText}
                onChange={(e) => setAbstractText(e.target.value)}
                placeholder="Paste your abstract or upload the draft above. Callboard uses this to retrieve similar papers on OpenAlex and let the assistant score manuscript readiness and scope fit."
                className="mt-1 w-full border border-input bg-white p-3 text-[14px] leading-relaxed focus:border-black focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
              <div className="flex flex-wrap items-center gap-4">
                <div className="flex items-center gap-1.5">
                  <span className="text-[13px] font-semibold">Stage:</span>
                  {(["idea", "draft", "submission_ready"] as ProjectStage[]).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => setStage(st)}
                      className={cn(
                        "border px-2.5 py-1 text-[12.5px] font-semibold transition-colors",
                        stage === st ? "border-black bg-black text-white" : "border-input bg-white hover:border-black",
                      )}
                    >
                      {STAGE_LABEL[st]}
                    </button>
                  ))}
                </div>

                <label className="inline-flex items-center gap-2 text-[13px]">
                  <input type="checkbox" checked={oaOnly} onChange={(e) => setOaOnly(e.target.checked)} className="accent-black" />
                  Open-access venues only
                </label>
              </div>

              <div className="flex gap-2">
                <Button type="button" variant="ghost" onClick={() => setCreating(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={busy || title.trim().length < 2}>
                  {busy ? "Creating & searching OpenAlex…" : "Create & find venues"}
                </Button>
              </div>
            </div>
          </div>
        </form>
      )}

      <SectionTitle aside={`${projects.length} ${projects.length === 1 ? "project" : "projects"}`}>Your manuscripts</SectionTitle>
      {projects.length === 0 ? (
        <EmptyState title="No paper projects yet.">
          Create a project above (or upload a PDF in the assistant chat and ask it to set up a project) to see paper-specific acceptance distributions, venue trade-offs and fallback strategies.
        </EmptyState>
      ) : (
        <div className="mb-16 grid gap-5 md:grid-cols-2">
          {projects.map((p) => (
            <div key={p.id} className="flex flex-col justify-between border border-border bg-white p-5 transition-colors hover:border-black">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="border border-border bg-[var(--sand-light)] px-2 py-0.5 font-mono text-[11px] font-semibold uppercase">
                    {STAGE_LABEL[p.stage]}
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11.5px] text-muted-foreground">
                      {p.candidate_count} {p.candidate_count === 1 ? "venue" : "venues"} · {p.has_rubric ? "AI/rubric scored" : "prior + fit"}
                    </span>
                    <button
                      type="button"
                      aria-label={`Delete ${p.title}`}
                      onClick={async () => {
                        await api(`/api/me/projects/${p.id}`, { method: "DELETE" });
                        await mutate();
                        toast("Project deleted");
                      }}
                      className="text-muted-foreground hover:text-[var(--urgent)]"
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                </div>

                <Link href={`/projects/${p.id}`} className="mt-2.5 block text-[20px] leading-snug font-bold hover:underline">
                  {p.title}
                </Link>

                {p.top_venues.length > 0 && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    {p.top_venues.map((v) => (
                      <span key={v.short} className="border border-border bg-[var(--sand-light)] px-2.5 py-1 font-mono text-[12px] tnum">
                        <strong className="font-bold">{v.short}</strong> {fmtPct(v.mean)}{" "}
                        <span className="text-muted-foreground">
                          [{fmtPct(v.ci80[0])}–{fmtPct(v.ci80[1])}]
                        </span>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-border pt-3 text-[13px]">
                {p.next_deadline ? (
                  <span className="flex items-center gap-2">
                    <span className="text-muted-foreground">Soonest:</span>
                    <span className="font-mono">
                      <Approx status={p.next_deadline.status} />
                      {fDay(p.next_deadline.date)}
                    </span>
                    <CountPill date={p.next_deadline} />
                  </span>
                ) : (
                  <span className="text-muted-foreground">No upcoming fixed deadline</span>
                )}
                <Link href={`/projects/${p.id}`} className="inline-flex items-center gap-1 font-semibold hover:underline">
                  Open workspace <ArrowRight className="size-3.5" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </Container>
  );
}
