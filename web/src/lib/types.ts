// Shapes returned by the Callboard API (see docs/api-v2.md).

export type Status = "confirmed" | "estimated";
export type Field = "nlp" | "ml" | "dm" | "stats" | "bench";
export type Tier = "A*" | "A" | "B" | "C" | "unranked";
export type VenueKind = "conference" | "journal" | "track";

export interface KeyDate {
  kind: "abstract" | "paper" | "arr" | "commitment" | "rebuttal" | "notification" | "camera" | "other";
  label: string;
  date: string;
  time?: string | null;
  tz?: string | null;
  status: Status;
  submission: boolean;
  due_utc: string;
}

export interface Edition {
  year: number;
  location?: string | null;
  start?: string | null;
  end?: string | null;
  status: Status;
  url?: string | null;
  source?: string | null;
  notes?: string | null;
  dates: KeyDate[];
  checked_at?: string | null;
  checked_by?: string | null;
}

export interface EditionBrief {
  year: number;
  start?: string | null;
  end?: string | null;
  location?: string | null;
  status: Status;
  url?: string | null;
}

export interface Paper {
  title: string;
  authors?: string | null;
  year?: number | null;
  url?: string | null;
  note?: string | null;
}

export interface MyVenue {
  status: "following" | "hidden";
  priority: 1 | 2 | 3 | null;
  note: string | null;
}

export interface Venue {
  id: string;
  short: string;
  name: string;
  kind: VenueKind;
  areas: Field[];
  tier: Tier;
  rank_note?: string | null;
  parent?: string | null;
  summary: string;
  scope: string;
  submission: string;
  cadence?: string | null;
  publisher?: string | null;
  url: string;
  open_access?: boolean | null;
  acceptance?: { rate: number; year: number; source?: string | null; note?: string | null } | null;
  h5?: number | null;
  h5_source?: string | null;
  examples: Paper[];
  links: { label: string; url: string }[];
  notes?: string | null;
  openalex_id?: string | null;
  review_status?: "curated" | "proposed";
  editions: Edition[];
  last_event: EditionBrief | null;
  next_event: EditionBrief | null;
  next_deadline: (KeyDate & { year: number }) | null;
  my?: MyVenue | null;
}

export type CheckDays = 1 | 3 | 7;

export interface User {
  id: string;
  email: string;
  name: string;
  role: "user" | "admin";
  created_at: string;
  calendar_url: string;
  /** how often the venues this user follows are checked for updates, in days */
  check_days: CheckDays;
  /** a temporary demo account (showcase mode) */
  demo?: boolean;
}

export interface BoardItem {
  venue_id: string;
  status: "following" | "hidden";
  priority: 1 | 2 | 3 | null;
  note: string | null;
  added_by: "user" | "assistant";
  created_at: string;
  updated_at: string;
}

export interface Publication {
  title: string;
  year?: number | null;
  venue?: string | null;
  venue_openalex_id?: string | null;
  url?: string | null;
  source: "openalex" | "semantic_scholar" | "manual";
}

export interface Profile {
  summary: string | null;
  role: string | null;
  current_work: string | null;
  onboarded_at: string | null;
  assistant_model: string | null;
  fields: string[];
  keywords: string[];
  methods: string[];
  career_stage: "phd" | "postdoc" | "professor" | "other" | null;
  preferences: {
    open_access: "required" | "preferred" | "indifferent" | null;
    speed: "fast" | "normal" | null;
    prestige: "top" | "solid" | "any" | null;
    venue_types: ("conference" | "journal")[];
  };
  links: {
    orcid: string | null;
    semantic_scholar: string | null;
    openalex: string | null;
    google_scholar: string | null;
    homepage: string | null;
  };
  publications: Publication[];
  derived: {
    topics: { name: string; count: number }[];
    venues: { name: string; openalex_id: string | null; venue_id: string | null; count: number }[];
  };
  assistant_notes: { id: string; text: string; created_at: string }[];
  updated_at: string | null;
}

export interface Candidate {
  key: string;
  openalex_id: string | null;
  name: string;
  type: "journal" | "conference" | "repository" | "other";
  venue_id: string | null;
  venue: Venue | null;
  score: number;
  hits: number;
  evidence: { title: string; year: number | null; cited_by: number | null; url: string | null }[];
  metrics: {
    h_index?: number | null;
    works_count?: number | null;
    two_yr_mean_citedness?: number | null;
    is_oa?: boolean | null;
    apc_usd?: number | null;
  };
  homepage: string | null;
}

export interface Change {
  id: number;
  ts: string;
  actor: string;
  action: string;
  target: string;
  lines: string[];
  source?: string | null;
  reason?: string | null;
}

export interface Task {
  id: string | number;
  kind: "research_venue" | "check_dates";
  venue_id: string;
  payload: Record<string, string | null>;
  status: "open" | "done" | "failed";
  result: string | null;
  created_at: string;
  updated_at: string;
}
