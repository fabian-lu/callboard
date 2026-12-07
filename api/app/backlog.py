"""Shared self-filling venue backlog: passively store credible OpenAlex sources discovered across users,
and promote them to `proposed` (queuing Hermes research) once any user follows them.
"""
from __future__ import annotations

import re
import unicodedata
from sqlalchemy.exc import IntegrityError

from . import catalog, tasks
from .db import store
from .models import Venue

_STOP = {"of", "on", "the", "and", "for", "in", "to", "a", "an", "at", "with", "de", "la", "und", "fur", "fuer", "des"}
_AREAS = [
    ("nlp", r"language|linguistic|\bnlp\b|text|speech|translation|dialog"),
    ("dm", r"data mining|knowledge discovery|retrieval|\bweb\b|database|recommend|data engineering|\bkdd\b|\bsigir\b"),
    ("stats", r"statistic|probabil|bayes|biometr|econometr"),
    ("bench", r"benchmark|dataset"),
    ("ml", r"learning|neural|intelligen|\bai\b|pattern|vision"),
]
_JOURNALISH = re.compile(r"journal|transactions|letters|review|magazine|annals", re.I)


def derive_short(name: str) -> str:
    m = re.search(r"\(([A-Za-z][A-Za-z0-9&-]{1,15})\)", name)
    if m:
        return m.group(1)
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", plain)
    if len(name) <= 16 or len(words) <= 1:
        return name.strip()[:16] or "Venue"
    sig = [w for w in words if w.lower() not in _STOP and not re.fullmatch(r"(19|20)\d\d", w)]
    return "".join(w[0].upper() for w in sig)[:10] or name[:16].strip()


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40].strip("-") or "venue"


def guess_areas(text: str) -> list[str]:
    hits = [a for a, rx in _AREAS if re.search(rx, text, re.I)]
    return hits or ["ml"]


def infer_kind(name: str, oa_type: str | None = None, explicit: str | None = None) -> str:
    if explicit in ("journal", "conference"):
        return explicit
    if oa_type in ("journal", "conference"):
        return oa_type
    return "journal" if _JOURNALISH.search(name) else "conference"


def ingest_discovered(items: list[dict], user: dict | None = None) -> dict[str, dict]:
    """Persist newly discovered OpenAlex venues (journal/conference) into the shared backlog (`review_status='backlog'`).

    Does NOT create Hermes tasks yet (zero LLM quota spent until someone follows the venue) and does not spam `/changes`.
    Returns {openalex_id -> enriched_venue}.
    """
    if not items:
        return {}
    existing = store.venues()
    matcher = catalog.Matcher(existing)
    created_ids: dict[str, str] = {}

    for it in items:
        sid = it.get("openalex_id")
        if not sid or it.get("venue_id"):
            continue
        typ = it.get("type")
        if typ not in ("journal", "conference"):
            continue
        raw_name = " ".join(str(it.get("name") or "").split())
        if len(raw_name) < 2:
            continue
        names = [raw_name, *(it.get("alt_names") or [])]
        hit = matcher.match(sid, names, conference=(typ == "conference"))
        if hit:
            created_ids[sid] = hit
            continue

        short = derive_short(raw_name)
        h_index = it.get("h_index")
        venue_doc = {
            "short": short,
            "name": raw_name[:200],
            "kind": infer_kind(raw_name, typ),
            "areas": guess_areas(f"{raw_name} {' '.join(it.get('queries') or [])}"),
            "tier": "unranked",
            "summary": "Discovered via OpenAlex search; follow to trigger full curation and deadline checks.",
            "scope": "Not researched yet.",
            "submission": "Not researched yet.",
            "url": (it.get("homepage") or f"https://openalex.org/{sid}")[:300],
            "publisher": it.get("publisher"),
            "open_access": it.get("is_oa"),
            "notes": f"OpenAlex h-index: {h_index} (all-time, not h5)." if h_index is not None else None,
            "openalex_id": sid,
            "issn": [i for i in (it.get("issn") or []) if isinstance(i, str)][:8],
            "review_status": "backlog",
            "added_by": "backlog",
        }
        base = slugify(short)
        for n in range(1, 100):
            vid = base if n == 1 else f"{base}-{n}"
            if store.venue(vid):
                continue
            try:
                validated = Venue.model_validate({**venue_doc, "id": vid}).model_dump(mode="json")
                store.save_venue(validated, "backlog", "backlog", ["discovered via OpenAlex"], log=False)
                created_ids[sid] = vid
                existing.append(validated)
                matcher = catalog.Matcher(existing)
                break
            except (IntegrityError, ValueError):
                continue

    if not created_ids:
        return {}
    all_enriched = {v["id"]: v for v in catalog.enriched(None, user)}
    return {sid: all_enriched[vid] for sid, vid in created_ids.items() if vid in all_enriched}


def promote_on_follow(vid: str, user_id: str) -> None:
    """When a user follows a `backlog` venue, promote it to `proposed` and queue a `research_venue` task for Hermes."""
    v = store.venue(vid)
    if not v or v.get("review_status") != "backlog":
        return
    updated = {**v, "review_status": "proposed"}
    store.save_venue(updated, "proposal", "update", ["review_status: backlog → proposed"],
                     reason="followed by a user; queued for research", log=True)
    if not tasks.open_task("research_venue", vid):
        tasks.create("research_venue", vid, {
            "name": v["name"],
            "url": v.get("url") or None,
            "openalex_id": v.get("openalex_id"),
            "note": None,
        }, user_id)
