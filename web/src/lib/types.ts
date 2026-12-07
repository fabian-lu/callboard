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
  turnaround?: { days: number; source?: string | null; note?: string | null } | null;
  turnaround_resolved?: {
    days: number;
    status: Status;
    source: "edition" | "venue";
    year?: number | null;
    submission_date?: string | null;
    notification_date?: string | null;
    note?: string | null;
  } | null;
  h5?: number | null;
  h5_source?: string | null;
  examples: Paper[];
  links: { label: string; url: string }[];
  notes?: string | null;
  openalex_id?: string | null;
  review_status?: "curated" | "proposed" | "backlog";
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

export interface AcceptancePosterior {
  mean: number;
  median: number;
  ci80: [number, number];
  ci95: [number, number];
  alpha: number;
  beta: number;
  concentration: number;
  prior_mean: number;
  prior_ci80: [number, number];
  prior_source: "historical" | "tier_fallback" | "openalex_h_index";
  prior_label: string;
  fit_signal: number;
  quality_signal: number;
}

export interface Candidate {
  key: string;
  openalex_id: string | null;
  name: string;
  type: "journal" | "conference" | "repository" | "other";
  venue_id: string | null;
  venue: Venue | null;
  raw_score?: number;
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
  acceptance_estimate?: AcceptancePosterior;
}

export type ProjectStage = "idea" | "draft" | "submission_ready";
export type StrategyRole = "ambitious" | "target" | "fallback";

export interface Rubric {
  rigour: number;
  novelty: number;
  empirical: number;
  clarity: number;
  note?: string | null;
  assessed_by: "user" | "assistant";
  updated_at?: string | null;
}

export interface StrategyWeights {
  prestige: number;
  acceptance: number;
  speed: number;
}

export interface ProjectCandidate {
  key: string;
  venue_id: string | null;
  openalex_id: string | null;
  name: string;
  short: string;
  type: "journal" | "conference" | "repository" | "other";
  venue: Venue | null;
  raw_score: number | null;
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
  scope_fit: number | null;
  strategy_role: StrategyRole | null;
  pinned: boolean;
  note: string | null;
  posterior: AcceptancePosterior;
  reputation: number;
  turnaround_days: number | null;
  speed: number;
  utility: number;
  pareto: boolean;
}

export interface StrategyPathway {
  step1_key: string;
  step1_name: string;
  step1_submit: string;
  step1_decision: string;
  step1_prob: number;
  step1_ci80: [number, number];
  step2_key: string;
  step2_name: string;
  step2_is_journal: boolean;
  step2_submit: string;
  step2_decision: string;
  step2_prob: number;
  step2_ci80: [number, number];
  revision_days: number;
  cumulative_prob: number;
  cumulative_ci80: [number, number];
  score: number;
  summary: string;
}

export interface Project {
  id: string;
  title: string;
  abstract: string | null;
  stage: ProjectStage;
  queries: string[];
  rubric: Rubric | null;
  weights: StrategyWeights;
  open_access_only: boolean;
  kinds: ("journal" | "conference")[] | null;
  strategy_notes: string | null;
  total_papers: number;
  candidates: ProjectCandidate[];
  pathways: StrategyPathway[];
  created_at: string;
  updated_at: string;
}

export interface ProjectSummary {
  id: string;
  title: string;
  stage: ProjectStage;
  has_rubric: boolean;
  candidate_count: number;
  top_venues: { short: string; mean: number; ci80: [number, number]; role: StrategyRole | null }[];
  next_deadline: (KeyDate & { year: number }) | null;
  created_at: string;
  updated_at: string;
}

export interface AuthorCandidate {
  name: string;
  affiliations: string[];
  works_count: number;
  cited_by_count: number | null;
  sample_papers: string[];
  links: {
    orcid: string | null;
    openalex: string | null;
    semantic_scholar: string | null;
    google_scholar: string | null;
  };
  confidence: "high" | "medium" | "low";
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
  kind: "research_venue" | "check_dates" | "web_research";
  venue_id: string | null;
  payload: Record<string, string | null>;
  status: "open" | "done" | "failed";
  result: string | null;
  created_at: string;
  updated_at: string;
}

export interface LlmPreset {
  id: string;
  label: string;
  base_url: string;
  example_model: string;
}

export interface UserLlmConfig {
  mode: "default" | "custom";
  provider_label: string | null;
  base_url: string | null;
  model: string | null;
  has_key: boolean;
  key_hint: string | null;
  presets: LlmPreset[];
}

export interface HermesLlmConfig extends UserLlmConfig {
  env_default_model: string;
  env_models: string[];
}
