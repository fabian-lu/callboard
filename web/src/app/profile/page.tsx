"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Check, Copy, Loader2, RefreshCw, Search, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Container, Loading, PageHeader, SectionTitle } from "@/components/page-header";
import { useProfile, useSession } from "@/hooks/data";
import { api } from "@/lib/api";
import { ago } from "@/lib/dates";
import { useSWRConfig } from "swr";
import type { AuthorCandidate, CheckDays, Profile, User } from "@/lib/types";
import { cn } from "@/lib/utils";
import { LlmSettingsSection } from "@/components/llm-settings";

const inputCls = "h-10 rounded-none border-[var(--input)]";
const CHECK_OPTIONS: [CheckDays, string][] = [
  [1, "every day"],
  [3, "every 3 days"],
  [7, "every week"],
];

function Tags({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const t = draft.trim().replace(/,$/, "");
    if (t && !value.includes(t)) onChange([...value, t]);
    setDraft("");
  };
  return (
    <div className="flex min-h-10 flex-wrap items-center gap-1.5 border border-[var(--input)] px-2 py-1.5">
      {value.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 bg-[var(--sand-light)] px-2 py-0.5 text-[13px]">
          {t}
          <button onClick={() => onChange(value.filter((x) => x !== t))} aria-label={`Remove ${t}`}>
            <X className="size-3" />
          </button>
        </span>
      ))}
      <input
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            add();
          }
        }}
        onBlur={add}
        placeholder={value.length ? "" : placeholder}
        className="min-w-[160px] flex-1 bg-transparent py-1 text-[14px] outline-none"
      />
    </div>
  );
}

function Choice<T extends string>({ value, options, onChange }: { value: T | null; options: [T, string][]; onChange: (v: T | null) => void }) {
  return (
    <div className="flex flex-wrap">
      {options.map(([k, l]) => (
        <button
          key={k}
          type="button"
          onClick={() => onChange(value === k ? null : k)}
          className={cn("-ml-px h-9 border px-3 text-[13.5px] first:ml-0", value === k ? "relative z-10 border-black bg-black text-white" : "border-[var(--input)] hover:border-black")}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

function Row({ label, hint, children, tour }: { label: string; hint?: string; children: React.ReactNode; tour?: string }) {
  return (
    <div data-tour={tour} className="grid gap-2 border-b border-border py-5 md:grid-cols-[220px_1fr] md:gap-8">
      <div>
        <div className="font-semibold">{label}</div>
        {hint && <div className="mt-1 text-[13px] text-muted-foreground">{hint}</div>}
      </div>
      <div>{children}</div>
    </div>
  );
}

function ProfileForm({ profile, onSaved }: { profile: Profile; onSaved: () => void }) {
  const [p, setP] = useState(profile);
  const [busy, setBusy] = useState(false);
  const dirty = JSON.stringify(p) !== JSON.stringify(profile);
  async function save() {
    setBusy(true);
    try {
      await api("/api/me/profile", {
        method: "PATCH",
        json: { summary: p.summary, fields: p.fields, keywords: p.keywords, methods: p.methods, career_stage: p.career_stage, preferences: p.preferences },
      });
      toast("Profile saved");
      onSaved();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }
  const pref = p.preferences;
  return (
    <section data-tour="profile-about">
      <SectionTitle>About your research</SectionTitle>
      <Row label="In a few sentences" hint="What you work on and how. The assistant uses this for suggestions.">
        <Textarea
          value={p.summary ?? ""}
          onChange={(e) => setP({ ...p, summary: e.target.value })}
          rows={5}
          className="rounded-none border-[var(--input)] text-[15px]"
          placeholder="e.g. I build methods for detecting structural breaks in economic time series, mostly Bayesian, with applications to energy markets."
        />
      </Row>
      <Row label="Fields">
        <Tags value={p.fields} onChange={(v) => setP({ ...p, fields: v })} placeholder="e.g. statistics, NLP" />
      </Row>
      <Row label="Topics and keywords">
        <Tags value={p.keywords} onChange={(v) => setP({ ...p, keywords: v })} placeholder="Type and press Enter" />
      </Row>
      <Row label="Methods">
        <Tags value={p.methods} onChange={(v) => setP({ ...p, methods: v })} placeholder="e.g. Bayesian inference, transformers" />
      </Row>
      <Row label="Career stage">
        <Choice value={p.career_stage} onChange={(v) => setP({ ...p, career_stage: v })} options={[["phd", "PhD"], ["postdoc", "Postdoc"], ["professor", "Professor"], ["other", "Other"]]} />
      </Row>
      <Row tour="profile-prefs" label="Preferences" hint="Used to weigh suggestions. Leave empty if you don't mind.">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <span className="w-28 text-[13.5px] text-muted-foreground">Open access</span>
            <Choice value={pref.open_access} onChange={(v) => setP({ ...p, preferences: { ...pref, open_access: v } })} options={[["required", "Required"], ["preferred", "Preferred"], ["indifferent", "Don't mind"]]} />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="w-28 text-[13.5px] text-muted-foreground">Prestige</span>
            <Choice value={pref.prestige} onChange={(v) => setP({ ...p, preferences: { ...pref, prestige: v } })} options={[["top", "Top venues"], ["solid", "Solid venues"], ["any", "Any"]]} />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="w-28 text-[13.5px] text-muted-foreground">Speed</span>
            <Choice value={pref.speed} onChange={(v) => setP({ ...p, preferences: { ...pref, speed: v } })} options={[["fast", "Fast decision"], ["normal", "No rush"]]} />
          </div>
        </div>
      </Row>
      <div className="sticky bottom-0 flex justify-end gap-2 bg-white/95 py-4 backdrop-blur">
        {dirty && (
          <Button variant="ghost" onClick={() => setP(profile)}>
            Discard
          </Button>
        )}
        <Button onClick={save} disabled={!dirty || busy}>
          {busy && <Loader2 className="animate-spin" />} Save profile
        </Button>
      </div>
    </section>
  );
}

function Accounts({ profile, onChanged }: { profile: Profile; onChanged: () => void }) {
  const { mutate } = useSWRConfig();
  const [orcid, setOrcid] = useState(profile.links.orcid ?? "");
  const [openalexId, setOpenalexId] = useState(profile.links.openalex ?? "");
  const [s2Id, setS2Id] = useState(profile.links.semantic_scholar ?? "");
  const [s2Name, setS2Name] = useState("");
  const [s2Hits, setS2Hits] = useState<{ author_id: string; name: string; affiliations: string[]; paper_count: number }[] | null>(null);
  const [scholar, setScholar] = useState(profile.links.google_scholar ?? "");
  const [homepage, setHomepage] = useState(profile.links.homepage ?? "");
  const [resolved, setResolved] = useState<AuthorCandidate[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function saveLinks(patch: Partial<Profile["links"]>) {
    setBusy("savelinks");
    try {
      await api("/api/me/profile", { method: "PATCH", json: { links: { ...profile.links, ...patch } } });
      toast("Profile links saved");
      onChanged();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save links");
    } finally {
      setBusy(null);
    }
  }

  async function importFrom(body: Record<string, string>, what: string) {
    setBusy(what);
    try {
      const p = await api<Profile>("/api/me/profile/import", { json: body });
      await mutate("/api/venues");
      toast(`Linked accounts & imported publications`, { description: `${p.publications.length} publications in your profile now.` });
      if (p.links.orcid) setOrcid(p.links.orcid);
      if (p.links.openalex) setOpenalexId(p.links.openalex);
      if (p.links.semantic_scholar) setS2Id(p.links.semantic_scholar);
      if (p.links.google_scholar) setScholar(p.links.google_scholar);
      if (p.links.homepage) setHomepage(p.links.homepage);
      onChanged();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Import failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="mt-14" data-tour="profile-accounts">
      <SectionTitle>Linked accounts</SectionTitle>
      <Row
        label="Google Scholar & auto-discovery"
        hint="Paste your Google Scholar URL (or enter your name) to find and link your ORCID, OpenAlex and Semantic Scholar profiles together."
      >
        <div className="flex flex-wrap gap-2">
          <Input
            value={scholar}
            onChange={(e) => setScholar(e.target.value)}
            placeholder="https://scholar.google.com/citations?user=… or your name"
            className={cn(inputCls, "max-w-md")}
          />
          <Button
            variant="default"
            disabled={!scholar.trim() || busy === "resolve"}
            onClick={async () => {
              setBusy("resolve");
              try {
                const isScholar = scholar.includes("scholar.google.");
                const r = await api<{ candidates: AuthorCandidate[] }>("/api/me/profile/resolve-author", {
                  json: isScholar ? { google_scholar_url: scholar.trim() } : { query: scholar.trim() },
                });
                setResolved(r.candidates);
              } catch (e) {
                toast.error(e instanceof Error ? e.message : "Profile lookup failed");
              } finally {
                setBusy(null);
              }
            }}
          >
            {busy === "resolve" ? <Loader2 className="animate-spin" /> : <Search />} Find &amp; link profiles
          </Button>
          <Button variant="outline" disabled={busy === "savelinks"} onClick={() => void saveLinks({ google_scholar: scholar.trim() || null })}>
            Save link
          </Button>
        </div>
        {profile.links.google_scholar && (
          <div className="mt-1.5 text-[12.5px]">
            Saved:{" "}
            <a href={profile.links.google_scholar} target="_blank" rel="noreferrer" className="link-u font-mono">
              {profile.links.google_scholar}
            </a>
          </div>
        )}
        {resolved && (
          <ul className="mt-3 divide-y divide-border border border-black bg-[var(--sand-light)]">
            {resolved.length === 0 && (
              <li className="p-3 text-sm text-muted-foreground">No matching OpenAlex, ORCID or Semantic Scholar profile found.</li>
            )}
            {resolved.map((c, idx) => {
              const badges = [
                c.links.orcid && `ORCID ${c.links.orcid}`,
                c.links.openalex && `OpenAlex ${c.links.openalex}`,
                c.links.semantic_scholar && `Semantic Scholar ${c.links.semantic_scholar}`,
                c.links.google_scholar && "Google Scholar",
              ].filter(Boolean);
              return (
                <li key={idx} className="flex flex-col gap-2 p-3.5 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <div className="font-bold">{c.name}</div>
                    <div className="text-[13px] text-muted-foreground">
                      {c.affiliations.join(" · ") || "Affiliation unlisted"} · {c.works_count} works
                    </div>
                    {badges.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {badges.map((b) => (
                          <span key={b} className="border border-border bg-white px-2 py-0.5 font-mono text-[11px]">
                            {b}
                          </span>
                        ))}
                      </div>
                    )}
                    {c.sample_papers.length > 0 && (
                      <div className="mt-1.5 text-[12px] text-muted-foreground">e.g. {c.sample_papers.slice(0, 2).join(" · ")}</div>
                    )}
                  </div>
                  <Button
                    size="sm"
                    disabled={busy === `res-${idx}` || (!c.links.orcid && !c.links.openalex && !c.links.semantic_scholar)}
                    onClick={async () => {
                      const body: Record<string, string> = {};
                      if (c.links.orcid) body.orcid = c.links.orcid;
                      if (c.links.openalex) body.openalex_id = c.links.openalex;
                      if (c.links.semantic_scholar) body.semantic_scholar_id = c.links.semantic_scholar;
                      if (c.links.google_scholar) body.google_scholar_url = c.links.google_scholar;
                      await importFrom(body, `res-${idx}`);
                      setResolved(null);
                    }}
                  >
                    {busy === `res-${idx}` ? <Loader2 className="animate-spin" /> : <Check />} Yes, link all &amp; import
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </Row>

      <Row label="ORCID iD" hint="Fetches your publications and topics through OpenAlex.">
        <div className="flex flex-wrap gap-2">
          <Input value={orcid} onChange={(e) => setOrcid(e.target.value)} placeholder="0000-0002-1825-0097" className={cn(inputCls, "max-w-xs font-mono")} />
          <Button variant="outline" disabled={!orcid.trim() || busy === "orcid"} onClick={() => void importFrom({ orcid: orcid.trim() }, "orcid")}>
            {busy === "orcid" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Save &amp; import
          </Button>
          {orcid !== (profile.links.orcid ?? "") && (
            <Button variant="ghost" onClick={() => void saveLinks({ orcid: orcid.trim() || null })}>
              Save ID only
            </Button>
          )}
        </div>
        {profile.links.orcid && (
          <div className="mt-1.5 text-[12.5px]">
            Saved:{" "}
            <a href={`https://orcid.org/${profile.links.orcid}`} target="_blank" rel="noreferrer" className="link-u font-mono">
              https://orcid.org/{profile.links.orcid}
            </a>
          </div>
        )}
      </Row>

      <Row label="OpenAlex Author ID" hint="Your OpenAlex author record (e.g. A5023888391 or full openalex.org URL).">
        <div className="flex flex-wrap gap-2">
          <Input value={openalexId} onChange={(e) => setOpenalexId(e.target.value)} placeholder="A5023888391" className={cn(inputCls, "max-w-xs font-mono")} />
          <Button
            variant="outline"
            disabled={!openalexId.trim() || busy === "oa"}
            onClick={() => void importFrom({ openalex_id: openalexId.trim() }, "oa")}
          >
            {busy === "oa" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Save &amp; import
          </Button>
          {openalexId !== (profile.links.openalex ?? "") && (
            <Button variant="ghost" onClick={() => void saveLinks({ openalex: openalexId.trim() || null })}>
              Save ID only
            </Button>
          )}
        </div>
        {profile.links.openalex && (
          <div className="mt-1.5 text-[12.5px]">
            Saved:{" "}
            <a href={`https://openalex.org/${profile.links.openalex}`} target="_blank" rel="noreferrer" className="link-u font-mono">
              https://openalex.org/{profile.links.openalex}
            </a>
          </div>
        )}
      </Row>

      <Row label="Semantic Scholar" hint="Your numeric Semantic Scholar author ID (or profile URL), or search by name.">
        <div className="flex flex-wrap gap-2">
          <Input value={s2Id} onChange={(e) => setS2Id(e.target.value)} placeholder="e.g. 2402719885 or profile URL" className={cn(inputCls, "max-w-xs font-mono")} />
          <Button variant="outline" disabled={!s2Id.trim() || busy === "s2id"} onClick={() => void importFrom({ semantic_scholar_id: s2Id.trim() }, "s2id")}>
            {busy === "s2id" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Save &amp; import
          </Button>
          <Input value={s2Name} onChange={(e) => setS2Name(e.target.value)} placeholder="Or search by name…" className={cn(inputCls, "max-w-[200px]")} />
          <Button
            variant="ghost"
            disabled={!s2Name.trim() || busy === "s2s"}
            onClick={async () => {
              setBusy("s2s");
              try {
                setS2Hits(await api(`/api/me/profile/s2-search?name=${encodeURIComponent(s2Name)}`));
              } catch (e) {
                toast.error(e instanceof Error ? e.message : "Search failed");
              } finally {
                setBusy(null);
              }
            }}
          >
            {busy === "s2s" ? <Loader2 className="animate-spin" /> : <Search />} Search
          </Button>
        </div>
        {profile.links.semantic_scholar && (
          <div className="mt-1.5 text-[12.5px]">
            Saved:{" "}
            <a
              href={`https://www.semanticscholar.org/author/${profile.links.semantic_scholar}`}
              target="_blank"
              rel="noreferrer"
              className="link-u font-mono"
            >
              https://www.semanticscholar.org/author/{profile.links.semantic_scholar}
            </a>
          </div>
        )}
        {s2Hits && (
          <ul className="mt-3 divide-y divide-border border border-border">
            {s2Hits.length === 0 && <li className="p-3 text-sm text-muted-foreground">No author found under that name.</li>}
            {s2Hits.map((h) => (
              <li key={h.author_id} className="flex items-center justify-between gap-3 p-3">
                <span>
                  <span className="font-semibold">{h.name}</span>{" "}
                  <span className="text-[13px] text-muted-foreground">
                    {h.affiliations?.join(", ") || "no affiliation listed"} · {h.paper_count} papers
                  </span>
                </span>
                <Button size="sm" disabled={busy === h.author_id} onClick={() => void importFrom({ semantic_scholar_id: h.author_id }, h.author_id)}>
                  {busy === h.author_id ? <Loader2 className="animate-spin" /> : null} This is me
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Row>

      <Row label="Personal homepage" hint="Optional academic homepage or lab page.">
        <div className="flex flex-wrap gap-2">
          <Input value={homepage} onChange={(e) => setHomepage(e.target.value)} placeholder="https://…" className={cn(inputCls, "max-w-md")} />
          <Button variant="outline" disabled={busy === "savelinks"} onClick={() => void saveLinks({ homepage: homepage.trim() || null })}>
            Save
          </Button>
        </div>
        {profile.links.homepage && (
          <div className="mt-1.5 text-[12.5px]">
            Saved:{" "}
            <a href={profile.links.homepage} target="_blank" rel="noreferrer" className="link-u font-mono">
              {profile.links.homepage}
            </a>
          </div>
        )}
      </Row>
      {profile.publications.length > 0 && (
        <Row label="Publications" hint={`${profile.publications.length} imported`}>
          {profile.derived.venues.length > 0 && (
            <p className="mb-3 text-[14px]">
              <span className="text-muted-foreground">You publish most in:</span> {profile.derived.venues.slice(0, 6).map((v) => `${v.name} (${v.count})`).join(", ")}
            </p>
          )}
          <ul className="max-h-72 divide-y divide-border overflow-y-auto border border-border">
            {profile.publications.slice(0, 60).map((p, i) => (
              <li key={i} className="px-3 py-2 text-[13.5px]">
                {p.url ? (
                  <a href={p.url} target="_blank" rel="noreferrer" className="font-medium hover:underline">
                    {p.title}
                  </a>
                ) : (
                  <span className="font-medium">{p.title}</span>
                )}
                <span className="text-muted-foreground">
                  {" "}
                  · {p.venue || "venue unknown"}
                  {p.year ? `, ${p.year}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </Row>
      )}
    </section>
  );
}

function Memory({ profile, onChanged }: { profile: Profile; onChanged: () => void }) {
  return (
    <section className="mt-14" data-tour="profile-memory">
      <SectionTitle aside="Delete anything you don't want it to keep">What the assistant remembers</SectionTitle>
      {profile.assistant_notes.length === 0 ? (
        <p className="py-4 text-muted-foreground">Nothing yet. When you tell the assistant something lasting, like a target venue or a budget limit, it shows up here.</p>
      ) : (
        <ul className="divide-y divide-border">
          {profile.assistant_notes.map((n) => (
            <li key={n.id} className="flex items-start justify-between gap-4 py-3">
              <span>
                {n.text}
                <span className="ml-2 text-[12.5px] text-muted-foreground">{ago(n.created_at)}</span>
              </span>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Forget this"
                onClick={async () => {
                  await api(`/api/me/profile/notes/${n.id}`, { method: "DELETE" });
                  onChanged();
                }}
              >
                <Trash2 className="text-muted-foreground" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Account({ user }: { user: User }) {
  const { mutate } = useSession();
  const router = useRouter();
  const [name, setName] = useState(user.name);
  const [copied, setCopied] = useState(false);
  return (
    <section id="account" className="mt-14 scroll-mt-6">
      <SectionTitle>Account and calendar</SectionTitle>
      <Row label="Calendar feed" hint="Private link. Anyone with it can see which venues you follow. Make a new one if it leaked.">
        <div className="flex flex-wrap gap-2">
          <code className="min-w-0 flex-1 truncate border border-border bg-[var(--sand-light)] px-3 py-2.5 font-mono text-[12px]">{user.calendar_url}</code>
          <Button
            variant="outline"
            onClick={async () => {
              await navigator.clipboard.writeText(user.calendar_url);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            }}
          >
            {copied ? <Check /> : <Copy />} Copy
          </Button>
          <Button
            variant="ghost"
            onClick={async () => {
              const u = await api<User>("/api/me/calendar/rotate", { method: "POST" });
              await mutate(u, { revalidate: false });
              toast("New calendar link created", { description: "Update the subscription in your calendar app." });
            }}
          >
            <RefreshCw /> New link
          </Button>
        </div>
      </Row>
      <Row
        label="Updates"
        hint="How often the maintainer looks for new dates of the venues you follow. When several people follow a venue, the most frequent choice counts."
      >
        <label className="inline-flex items-center gap-2 text-[13.5px]">
          <span className="text-muted-foreground">Check followed venues for updates</span>
          <select
            value={user.check_days}
            onChange={async (e) => {
              const check_days = Number(e.target.value) as CheckDays;
              try {
                const u = await api<User>("/api/me", { method: "PATCH", json: { check_days } });
                await mutate(u, { revalidate: false });
                toast("Saved");
              } catch (err) {
                toast.error(err instanceof Error ? err.message : "Could not save");
              }
            }}
            className="h-9 border border-[var(--input)] bg-white px-2 font-medium"
          >
            {CHECK_OPTIONS.map(([days, label]) => (
              <option key={days} value={days}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </Row>
      <Row label="Name">
        <div className="flex gap-2">
          <Input value={name} onChange={(e) => setName(e.target.value)} className={cn(inputCls, "max-w-xs")} />
          <Button
            variant="outline"
            disabled={name === user.name}
            onClick={async () => {
              const u = await api<User>("/api/me", { method: "PATCH", json: { name } });
              await mutate(u, { revalidate: false });
              toast("Saved");
            }}
          >
            Save
          </Button>
        </div>
      </Row>
      <Row label="Email">{user.email}</Row>
      <Row label="Password">
        <form
          className="flex flex-wrap gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget; // React sets currentTarget to null once the handler awaits
            const f = new FormData(form);
            try {
              await api("/api/auth/change-password", { json: { old_password: f.get("old"), new_password: f.get("new") } });
              toast("Password changed");
              form.reset();
            } catch (err) {
              toast.error(err instanceof Error ? err.message : "Could not change it");
            }
          }}
        >
          <Input name="old" type="password" placeholder="Current password" autoComplete="current-password" className={cn(inputCls, "max-w-[220px]")} required />
          <Input name="new" type="password" placeholder="New password (10+ characters)" autoComplete="new-password" minLength={10} className={cn(inputCls, "max-w-[260px]")} required />
          <Button variant="outline" type="submit">
            Change
          </Button>
        </form>
      </Row>
      <Row label="Delete account" hint="Removes your board, profile, notes and calendar link. The shared catalogue stays.">
        <form
          className="flex flex-wrap gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const pw = new FormData(e.currentTarget).get("pw");
            try {
              await api("/api/me", { method: "DELETE", json: { password: pw } });
              await mutate(null, { revalidate: false });
              router.push("/");
              toast("Your account was deleted");
            } catch (err) {
              toast.error(err instanceof Error ? err.message : "Could not delete it");
            }
          }}
        >
          <Input name="pw" type="password" placeholder="Confirm with your password" className={cn(inputCls, "max-w-[260px]")} required />
          <Button type="submit" variant="destructive">
            Delete my account
          </Button>
        </form>
      </Row>
    </section>
  );
}

export default function ProfilePage() {
  const { user, isLoading } = useSession();
  const { profile, mutate } = useProfile(!!user);
  const router = useRouter();
  useEffect(() => {
    if (!isLoading && !user) router.replace("/login?next=/profile");
  }, [isLoading, user, router]);
  if (!user || !profile) return <Loading />;
  return (
    <Container className="max-w-[1100px]">
      <PageHeader
        kicker="Research profile"
        title="What you work on."
        intro="The assistant reads this before it suggests anything. You can fill it in yourself, import your publications, or just talk to the assistant and let it take notes."
      />
      <ProfileForm key={profile.updated_at ?? "new"} profile={profile} onSaved={() => mutate()} />
      <Accounts key={JSON.stringify(profile.links)} profile={profile} onChanged={() => mutate()} />
      <Memory profile={profile} onChanged={() => mutate()} />
      <LlmSettingsSection />
      <Account user={user} />
    </Container>
  );
}
