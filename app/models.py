"""Pydantic schemas. These are also what the API docs (/api/docs) show to Hermes."""
from __future__ import annotations

from datetime import date as Date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["confirmed", "estimated"]
Kind = Literal["conference", "journal", "track"]
Area = Literal["nlp", "ml", "dm", "stats", "bench"]
Tier = Literal["A*", "A", "B", "C", "unranked"]
DateKind = Literal["abstract", "paper", "arr", "commitment", "rebuttal", "notification", "camera", "other"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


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
    dates: list[KeyDate] = []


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
    h5: Optional[int] = None
    h5_source: Optional[str] = None
    examples: list[Paper] = []
    links: list[Link] = []
    notes: Optional[str] = None
    auto_roll: bool = Field(True, description="Project the next edition automatically when no deadline is left. Off for venues that skip years (NAACL, EACL, COLING).")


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
    h5: Optional[int] = None
    h5_source: Optional[str] = None
    examples: Optional[list[Paper]] = None
    links: Optional[list[Link]] = None
    notes: Optional[str] = None
    auto_roll: Optional[bool] = None
    reason: Optional[str] = None
