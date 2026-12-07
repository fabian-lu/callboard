"""Pydantic schemas. These are also what the API docs (/api/docs) show to Hermes."""
from __future__ import annotations

from datetime import date as Date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["confirmed", "estimated"]
Kind = Literal["conference", "journal", "track"]
Area = Literal["nlp", "ml", "dm", "stats", "bench"]
Tier = Literal["A*", "A", "B", "C", "unranked"]
DateKind = Literal["abstract", "paper", "arr", "commitment", "rebuttal", "notification", "camera", "other"]
ReviewStatus = Literal["curated", "proposed", "backlog"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def short_openalex_id(v: object) -> object:
    """'https://openalex.org/S123' / 's123' -> 'S123'; anything else is passed through for validation."""
    if isinstance(v, str):
        v = v.strip().rstrip("/").rsplit("/", 1)[-1]
        return (v[:1].upper() + v[1:]) or None
    return v


OPENALEX_SOURCE = r"^S\d+$"


# ---------------------------------------------------------------- editions

class KeyDate(Strict):
    """One dated milestone of an edition. Identified inside its edition by (kind, label)."""
    kind: DateKind = Field(description="abstract | paper | arr (ARR cycle deadline) | commitment (ARR) | rebuttal | notification | camera | other")
    label: Optional[str] = Field(None, description="Human label. Required for kind=other, and to tell apart two dates of the same kind (e.g. 'Cycle 2 paper').")
    date: Date
    time: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$", description="HH:MM in `tz`; omitted means 23:59")
    tz: str = Field("AoE", description="AoE, UTC, UTC-12, PT, ET, CET, or an IANA zone name")
    status: Status = "estimated"


class Edition(Strict):
    year: Optional[int] = Field(None, description="Taken from the URL; may be omitted in request bodies.")
    location: Optional[str] = Field(None, description="'City, Country'")
    start: Optional[Date] = None
    end: Optional[Date] = None
    status: Status = Field("estimated", description="Applies to start/end/location.")
    url: Optional[str] = None
    source: Optional[str] = Field(None, description="Where the information comes from (URL).")
    notes: Optional[str] = Field(None, description="Short. Required in spirit when anything is estimated: say what the estimate is based on.")
    dates: list[KeyDate] = Field([], description="No two dates may share kind and label (labels compared trimmed, case-insensitively).")

    @field_validator("dates")
    @classmethod
    def _unique_dates(cls, v: list[KeyDate]) -> list[KeyDate]:
        """Reject an edition in which two dates share their (kind, label) identity.

        The pair identifies a date inside its edition: PATCH merges by it, the change log diffs by it
        and the calendar feed builds event UIDs from it, so a repeated pair would lose a date.

        Parameters
        ----------
        v : list of KeyDate
            The edition's dates.

        Returns
        -------
        list of KeyDate
            `v`, unchanged.

        Raises
        ------
        ValueError
            If two dates have the same kind and the same label, labels compared trimmed and
            case-insensitively (the rule of ``core.date_key``).
        """
        seen: set[tuple[str, str]] = set()
        for d in v:
            label = (d.label or "").strip()
            key = (d.kind, label.lower())
            if key in seen:
                which = f"the label {label!r}" if label else "no label"
                raise ValueError(f"two {d.kind!r} dates with {which}; give each one its own label (e.g. 'Cycle 2')")
            seen.add(key)
        return v


class EditionWrite(Edition):
    reason: Optional[str] = Field(None, description="Why you are making this change (shown in the change log).")


class KeyDatePatch(Strict):
    kind: DateKind
    label: Optional[str] = None
    date: Optional[Date] = None
    time: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")
    tz: Optional[str] = None
    status: Optional[Status] = None
    remove: bool = Field(False, description="Delete the date with this (kind, label).")


class EditionPatch(Strict):
    location: Optional[str] = None
    start: Optional[Date] = None
    end: Optional[Date] = None
    status: Optional[Status] = None
    url: Optional[str] = None
    source: Optional[str] = None
    notes: Optional[str] = None
    dates: Optional[list[KeyDatePatch]] = Field(None, description="Merged into the existing dates by (kind, label); others stay untouched.")
    reason: Optional[str] = None


class Verify(Strict):
    source: Optional[str] = Field(None, description="Page you checked.")
    reason: Optional[str] = None


# ---------------------------------------------------------------- venues

class Paper(Strict):
    title: str
    authors: Optional[str] = None
    year: Optional[int] = None
    url: Optional[str] = None
    note: Optional[str] = None


class Link(Strict):
    label: str
    url: str


class Acceptance(Strict):
    rate: float = Field(ge=0, le=1)
    year: int
    source: Optional[str] = None
    note: Optional[str] = None


class Turnaround(Strict):
    days: int = Field(ge=1, le=1000, description="Typical days from submission to first decision.")
    source: Optional[str] = None
    note: Optional[str] = None


class Venue(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    short: str
    name: str
    kind: Kind
    areas: list[Area] = Field(min_length=1, description="First entry is the primary field.")
    tier: Tier
    rank_note: Optional[str] = None
    parent: Optional[str] = Field(None, description="For tracks: id of the parent conference.")
    summary: str
    scope: str
    submission: str
    cadence: Optional[str] = None
    publisher: Optional[str] = None
    url: str
    open_access: Optional[bool] = None
    acceptance: Optional[Acceptance] = None
    turnaround: Optional[Turnaround] = None
    h5: Optional[int] = None
    h5_source: Optional[str] = None
    examples: list[Paper] = []
    links: list[Link] = []
    notes: Optional[str] = None
    auto_roll: bool = Field(True, description="Project the next edition automatically when no deadline is left. Off for venues that skip years (NAACL, EACL, COLING).")
    openalex_id: Optional[str] = Field(None, pattern=OPENALEX_SOURCE, description="OpenAlex source id, e.g. S4306420609.")
    issn: list[str] = []
    review_status: ReviewStatus = Field("curated", description="'proposed' = added by a user/assistant and not yet researched.")
    added_by: Optional[str] = Field(None, description="User id, maintainer name, or 'seed'.")

    _oa = field_validator("openalex_id", mode="before")(short_openalex_id)


class VenueCreate(Venue):
    reason: Optional[str] = None


class VenuePatch(Strict):
    short: Optional[str] = None
    name: Optional[str] = None
    kind: Optional[Kind] = None
    areas: Optional[list[Area]] = None
    tier: Optional[Tier] = None
    rank_note: Optional[str] = None
    parent: Optional[str] = None
    summary: Optional[str] = None
    scope: Optional[str] = None
    submission: Optional[str] = None
    cadence: Optional[str] = None
    publisher: Optional[str] = None
    url: Optional[str] = None
    open_access: Optional[bool] = None
    acceptance: Optional[Acceptance] = None
    turnaround: Optional[Turnaround] = None
    h5: Optional[int] = None
    h5_source: Optional[str] = None
    examples: Optional[list[Paper]] = None
    links: Optional[list[Link]] = None
    notes: Optional[str] = None
    auto_roll: Optional[bool] = None
    openalex_id: Optional[str] = Field(None, pattern=OPENALEX_SOURCE)
    issn: Optional[list[str]] = None
    review_status: Optional[ReviewStatus] = None
    reason: Optional[str] = None

    _oa = field_validator("openalex_id", mode="before")(short_openalex_id)


# ================================================================ v2: accounts, board, profile, tasks, recommend

class RegisterIn(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)
    name: str = Field(min_length=1, max_length=100)


class LoginIn(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class EmailIn(Strict):
    email: str = Field(max_length=254)


class TokenIn(Strict):
    token: str = Field(min_length=10, max_length=200)


class ResetIn(Strict):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=1024)


class ChangePasswordIn(Strict):
    old_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class PasswordIn(Strict):
    password: str = Field(max_length=1024)


CheckDays = Literal[1, 3, 7]
DEFAULT_CHECK_DAYS = 3


def _no_bool(v: object) -> object:
    if isinstance(v, bool):  # JSON true would otherwise pass as 1
        raise ValueError("must be 1, 3 or 7")
    return v


class MePatch(Strict):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    check_days: Optional[CheckDays] = Field(None, description="How often the venues you follow are checked for updates: every 1, 3 or 7 days")

    _cd = field_validator("check_days", mode="before")(_no_bool)


class User(Strict):
    id: str
    email: str
    name: str
    role: Literal["user", "admin"]
    created_at: str
    calendar_url: str
    check_days: CheckDays = DEFAULT_CHECK_DAYS  # the maintainer re-checks followed venues at least this often
    demo: bool = False  # a temporary demo account (showcase mode)


# ---------------------------------------------------------------- board

BoardStatus = Literal["following", "hidden"]
AddedBy = Literal["user", "assistant"]


class BoardPut(Strict):
    status: BoardStatus
    priority: Optional[Literal[1, 2, 3]] = None
    note: Optional[str] = Field(None, max_length=2000)
    added_by: Optional[AddedBy] = None


class BoardItem(Strict):
    venue_id: str
    status: BoardStatus
    priority: Optional[int] = None
    note: Optional[str] = None
    added_by: AddedBy
    created_at: str
    updated_at: str


class BoardImport(Strict):
    venue_ids: list[str] = Field(max_length=1000)


# ---------------------------------------------------------------- profile

class Preferences(Strict):
    open_access: Optional[Literal["required", "preferred", "indifferent"]] = None
    speed: Optional[Literal["fast", "normal"]] = None
    prestige: Optional[Literal["top", "solid", "any"]] = None
    venue_types: list[Literal["conference", "journal"]] = []


class PreferencesPatch(Strict):
    open_access: Optional[Literal["required", "preferred", "indifferent"]] = None
    speed: Optional[Literal["fast", "normal"]] = None
    prestige: Optional[Literal["top", "solid", "any"]] = None
    venue_types: Optional[list[Literal["conference", "journal"]]] = None


class ProfileLinks(Strict):
    orcid: Optional[str] = Field(None, max_length=300)
    semantic_scholar: Optional[str] = Field(None, max_length=300)
    openalex: Optional[str] = Field(None, max_length=300)
    google_scholar: Optional[str] = Field(None, max_length=300)
    homepage: Optional[str] = Field(None, max_length=300)


class Publication(Strict):
    title: str
    year: Optional[int] = None
    venue: Optional[str] = None
    venue_openalex_id: Optional[str] = None
    url: Optional[str] = None
    source: Literal["openalex", "semantic_scholar", "manual"]


class TopicCount(Strict):
    name: str
    count: int


class VenueCount(Strict):
    name: str
    openalex_id: Optional[str] = None
    venue_id: Optional[str] = None
    count: int


class Derived(Strict):
    topics: list[TopicCount] = []
    venues: list[VenueCount] = []


class AssistantNote(Strict):
    id: str
    text: str
    created_at: str


class Profile(Strict):
    summary: Optional[str] = None
    role: Optional[str] = None             # e.g. "PhD student, Faculty of Engineering and Mathematics"
    current_work: Optional[str] = None     # what they want to publish next, and by when
    onboarded_at: Optional[str] = None     # set when the welcome interview was finished or skipped
    assistant_model: Optional[str] = None  # chosen model for the in-app assistant (validated by the web app)
    fields: list[str] = []
    keywords: list[str] = []
    methods: list[str] = []
    career_stage: Optional[Literal["phd", "postdoc", "professor", "other"]] = None
    preferences: Preferences = Preferences()
    links: ProfileLinks = ProfileLinks()
    publications: list[Publication] = []
    derived: Derived = Derived()
    assistant_notes: list[AssistantNote] = []
    updated_at: Optional[str] = None


class ProfilePatch(Strict):
    """Any top-level profile field except assistant_notes / derived / publications. Nested objects are merged."""
    summary: Optional[str] = Field(None, max_length=3000)
    role: Optional[str] = Field(None, max_length=300)
    current_work: Optional[str] = Field(None, max_length=2000)
    onboarded: Optional[bool] = Field(None, description="true marks the welcome interview as done, false resets it")
    assistant_model: Optional[str] = Field(None, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
    fields: Optional[list[str]] = Field(None, max_length=50)
    keywords: Optional[list[str]] = Field(None, max_length=100)
    methods: Optional[list[str]] = Field(None, max_length=50)
    career_stage: Optional[Literal["phd", "postdoc", "professor", "other"]] = None
    preferences: Optional[PreferencesPatch] = None
    links: Optional[ProfileLinks] = None

    @field_validator("fields", "keywords", "methods")
    @classmethod
    def _short_items(cls, v):
        if v is None:
            return v
        out = []
        for x in v:
            x = " ".join(str(x).split())
            if len(x) > 100:
                raise ValueError("each entry must be at most 100 characters")
            if x and x not in out:
                out.append(x)
        return out


class NoteIn(Strict):
    text: str = Field(min_length=1, max_length=500)


class ProfileImport(Strict):
    orcid: Optional[str] = Field(None, max_length=200)
    openalex_id: Optional[str] = Field(None, max_length=200)
    semantic_scholar_id: Optional[str] = Field(None, max_length=200)
    google_scholar_url: Optional[str] = Field(None, max_length=300)
    homepage: Optional[str] = Field(None, max_length=300)


class AuthorResolveIn(Strict):
    query: Optional[str] = Field(None, max_length=200)
    google_scholar_url: Optional[str] = Field(None, max_length=400)
    orcid: Optional[str] = Field(None, max_length=200)
    semantic_scholar_url: Optional[str] = Field(None, max_length=300)
    affiliation: Optional[str] = Field(None, max_length=200)


class AuthorCandidateLinks(Strict):
    orcid: Optional[str] = None
    openalex: Optional[str] = None
    semantic_scholar: Optional[str] = None
    google_scholar: Optional[str] = None


class AuthorCandidate(Strict):
    name: str
    affiliations: list[str] = []
    works_count: int = 0
    cited_by_count: Optional[int] = None
    sample_papers: list[str] = []
    links: AuthorCandidateLinks = AuthorCandidateLinks()
    confidence: Literal["high", "medium", "low"] = "medium"


class S2Author(Strict):
    author_id: str
    name: str
    affiliations: list[str] = []
    paper_count: Optional[int] = None
    url: Optional[str] = None


# ---------------------------------------------------------------- proposals & tasks

class ProposeIn(Strict):
    name: str = Field(min_length=2, max_length=200)
    url: Optional[str] = Field(None, max_length=300)
    openalex_id: Optional[str] = Field(None, pattern=OPENALEX_SOURCE)
    kind: Optional[Literal["conference", "journal"]] = None
    note: Optional[str] = Field(None, max_length=300)

    _oa = field_validator("openalex_id", mode="before")(short_openalex_id)


TaskKind = Literal["research_venue", "check_dates", "web_research"]
TaskStatus = Literal["open", "done", "failed"]


class HermesDelegateIn(Strict):
    venue_id: Optional[str] = Field(None, max_length=80)
    name: Optional[str] = Field(None, max_length=200)
    url: Optional[str] = Field(None, max_length=400)
    question: str = Field(min_length=4, max_length=500)


class TaskPayload(Strict):
    name: Optional[str] = None
    url: Optional[str] = None
    openalex_id: Optional[str] = None
    note: Optional[str] = None


class Task(Strict):
    id: int
    kind: TaskKind
    venue_id: Optional[str] = None
    payload: TaskPayload
    status: TaskStatus
    result: Optional[str] = None
    created_at: str
    updated_at: str


class TaskUpdate(Strict):
    status: Literal["done", "failed"]
    result: Optional[str] = Field(None, max_length=1000)


# ---------------------------------------------------------------- recommendations

class RecommendIn(Strict):
    queries: list[str] = Field(min_length=1, max_length=6)
    kinds: Optional[list[Literal["journal", "conference"]]] = None
    since_year: Optional[int] = Field(None, ge=1900, le=2100)
    open_access_only: bool = False
    limit: int = Field(12, ge=1, le=25)

    @field_validator("queries")
    @classmethod
    def _queries(cls, v):
        out = []
        for q in v:
            q = " ".join(q.split())
            if not q:
                raise ValueError("queries must not be empty")
            if len(q) > 200:
                raise ValueError("each query must be at most 200 characters")
            out.append(q)
        return out


# ---------------------------------------------------------------- paper projects & Bayesian assessment

ProjectStage = Literal["idea", "draft", "submission_ready"]
StrategyRole = Literal["ambitious", "target", "fallback"]


class RubricIn(Strict):
    rigour: float = Field(ge=1.0, le=5.0, description="Methodological and theoretical soundness (1..5)")
    novelty: float = Field(ge=1.0, le=5.0, description="Originality of the contribution (1..5)")
    empirical: float = Field(ge=1.0, le=5.0, description="Depth of empirical evaluation or evidence (1..5)")
    clarity: float = Field(ge=1.0, le=5.0, description="Presentation clarity and structure (1..5)")
    note: Optional[str] = Field(None, max_length=1500)
    assessed_by: Literal["user", "assistant"] = "user"


class StrategyWeights(Strict):
    prestige: float = Field(0.40, ge=0.0, le=1.0)
    acceptance: float = Field(0.35, ge=0.0, le=1.0)
    speed: float = Field(0.25, ge=0.0, le=1.0)


def _clean_queries(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out = []
    for q in v:
        q = " ".join(str(q).split())
        if not q:
            continue
        if len(q) > 200:
            raise ValueError("each query must be at most 200 characters")
        if q not in out:
            out.append(q)
    return out[:6]


class ProjectCreate(Strict):
    title: str = Field(min_length=2, max_length=300)
    abstract: Optional[str] = Field(None, max_length=20000)
    stage: ProjectStage = "draft"
    queries: Optional[list[str]] = Field(None, max_length=6)
    rubric: Optional[RubricIn] = None
    weights: Optional[StrategyWeights] = None
    open_access_only: bool = False
    kinds: Optional[list[Literal["journal", "conference"]]] = None
    strategy_notes: Optional[str] = Field(None, max_length=6000)
    venue_ids: list[str] = Field(default_factory=list, max_length=30)

    _q = field_validator("queries")(_clean_queries)


class ProjectPatch(Strict):
    title: Optional[str] = Field(None, min_length=2, max_length=300)
    abstract: Optional[str] = Field(None, max_length=20000)
    stage: Optional[ProjectStage] = None
    queries: Optional[list[str]] = Field(None, max_length=6)
    rubric: Optional[RubricIn] = None
    weights: Optional[StrategyWeights] = None
    open_access_only: Optional[bool] = None
    kinds: Optional[list[Literal["journal", "conference"]]] = None
    strategy_notes: Optional[str] = Field(None, max_length=6000)

    _q = field_validator("queries")(_clean_queries)


class ProjectDiscoverIn(Strict):
    queries: Optional[list[str]] = Field(None, max_length=6)
    kinds: Optional[list[Literal["journal", "conference"]]] = None
    open_access_only: Optional[bool] = None
    limit: int = Field(14, ge=1, le=25)

    _q = field_validator("queries")(_clean_queries)


class ProjectCandidatePatch(Strict):
    venue_id: Optional[str] = Field(None, max_length=80)
    scope_fit: Optional[float] = Field(None, ge=1.0, le=5.0)
    strategy_role: Optional[StrategyRole] = None
    pinned: Optional[bool] = None
    note: Optional[str] = Field(None, max_length=600)
