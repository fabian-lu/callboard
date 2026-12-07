"""Paper projects: per-manuscript venue shortlists, Bayesian acceptance posteriors and strategy pathways."""
from __future__ import annotations

import re
import secrets
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from . import bayes, catalog, db, recommend as rec

MAX_PROJECTS = 50
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "into", "is", "it",
    "its", "of", "on", "or", "our", "paper", "present", "propose", "show", "study", "such", "than", "that",
    "the", "their", "these", "this", "through", "to", "towards", "using", "via", "we", "which", "with",
}


def derive_queries(title: str, abstract: str | None = None) -> list[str]:
    """Build 1-3 short OpenAlex search queries when none were explicitly supplied.

    Parameters
    ----------
    title : str
        The project title; its words (punctuation removed) are the first query.
    abstract : str, optional
        Up to two more queries are taken from its first sentences' content words.

    Returns
    -------
    list of str
        The queries, none of them blank. Falls back to the whitespace-normalised title when cleaning
        leaves nothing, and is empty only when the title is blank too.
    """
    clean_title = " ".join(re.sub(r"[^\w\s-]", " ", title).split())[:180].strip()
    queries = [clean_title] if clean_title else []
    if abstract:
        sentences = [s.strip() for s in re.split(r"[.!?\n]+", abstract) if len(s.strip()) > 25]
        for sent in sentences[:3]:
            words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", sent) if w.lower() not in _STOP]
            if len(words) >= 4:
                q = " ".join(words[:8])[:180]
                if q.lower() not in {x.lower() for x in queries}:
                    queries.append(q)
            if len(queries) >= 3:
                break
    fallback = " ".join(title.split())[:180]
    return queries or ([fallback] if fallback else [])


def canonical_key(venue_id: str | None, openalex_id: str | None, fallback: str | None = None) -> str:
    if venue_id:
        return f"venue:{venue_id}"
    if openalex_id:
        return f"openalex:{openalex_id}"
    return fallback or f"custom:{secrets.token_hex(4)}"


def _load_row(user_id: str, pid: str) -> dict:
    with db.engine.connect() as c:
        row = c.execute(select(db.projects).where(db.projects.c.id == pid, db.projects.c.user_id == user_id)).first()
    if not row:
        raise HTTPException(404, "Project not found.")
    return dict(row._mapping)


def enrich_project(row: dict, catalogue: list[dict]) -> dict:
    """Attach live catalogue data, Bayesian posteriors, Pareto frontier flags and sequential strategies."""
    data = dict(row["data"])
    by_id = {v["id"]: v for v in catalogue}
    rubric = data.get("rubric")
    stage = data.get("stage") or "draft"
    weights = data.get("weights") or {"prestige": 0.40, "acceptance": 0.35, "speed": 0.25}

    enriched_cands = []
    for raw in data.get("candidates") or []:
        vid = raw.get("venue_id")
        venue = by_id.get(vid) if vid else None
        key = canonical_key(vid, raw.get("openalex_id"), raw.get("key"))
        typ = ("journal" if venue["kind"] == "journal" else "conference") if venue else (raw.get("type") or "conference")
        metrics = raw.get("metrics") or {}
        posterior = bayes.posterior_estimate(
            venue=venue,
            metrics=metrics,
            typ=typ,
            raw_oa_score=raw.get("raw_score"),
            hits=raw.get("hits"),
            rubric=rubric,
            stage=stage,
            scope_fit=raw.get("scope_fit"),
        )
        rep = bayes.reputation_score(venue, metrics)
        turn_obj = (venue or {}).get("turnaround_resolved")
        turn_days = turn_obj["days"] if turn_obj else None
        cand = {
            "key": key,
            "venue_id": vid,
            "openalex_id": raw.get("openalex_id"),
            "name": (venue or {}).get("name") or raw.get("name") or vid or key,
            "short": (venue or {}).get("short") or raw.get("name") or vid or key,
            "type": typ,
            "venue": venue,
            "raw_score": raw.get("raw_score"),
            "hits": raw.get("hits") or 0,
            "evidence": raw.get("evidence") or [],
            "metrics": metrics,
            "homepage": raw.get("homepage") or (venue or {}).get("url"),
            "scope_fit": raw.get("scope_fit"),
            "strategy_role": raw.get("strategy_role"),
            "pinned": bool(raw.get("pinned", False)),
            "note": raw.get("note"),
            "posterior": posterior,
            "reputation": rep,
            "turnaround_days": turn_days,
            "speed": bayes.speed_score(turn_days),
        }
        cand["utility"] = bayes.candidate_utility(cand, weights)
        enriched_cands.append(cand)

    # Mark Pareto-optimal candidates on (acceptance posterior mean, reputation)
    for c in enriched_cands:
        p_c, r_c = c["posterior"]["mean"], c["reputation"]
        dominated = any(
            o["key"] != c["key"]
            and o["posterior"]["mean"] >= p_c
            and o["reputation"] >= r_c
            and (o["posterior"]["mean"] > p_c or o["reputation"] > r_c)
            for o in enriched_cands
        )
        c["pareto"] = not dominated

    role_rank = {"ambitious": 0, "target": 1, "fallback": 2}
    enriched_cands.sort(key=lambda c: (
        0 if c["pinned"] else 1,
        role_rank.get(c["strategy_role"], 3),
        -c["utility"],
        c["name"],
    ))

    pathways = bayes.build_strategy_pathways(enriched_cands, weights=weights, limit=4)
    return {
        "id": row["id"],
        "title": data["title"],
        "abstract": data.get("abstract"),
        "stage": stage,
        "queries": data.get("queries") or derive_queries(data["title"], data.get("abstract")),
        "rubric": rubric,
        "weights": weights,
        "open_access_only": bool(data.get("open_access_only", False)),
        "kinds": data.get("kinds"),
        "strategy_notes": data.get("strategy_notes"),
        "total_papers": data.get("total_papers") or 0,
        "candidates": enriched_cands,
        "pathways": pathways,
        "created_at": db.z(row["created_at"]),
        "updated_at": db.z(row["updated_at"]),
    }


def summary_of(enriched_proj: dict) -> dict:
    cands = enriched_proj["candidates"]
    deadlines = [
        c["venue"]["next_deadline"]
        for c in cands
        if c.get("venue") and c["venue"].get("next_deadline")
    ]
    deadlines.sort(key=lambda d: d["due_utc"])
    top = cands[:3]
    return {
        "id": enriched_proj["id"],
        "title": enriched_proj["title"],
        "stage": enriched_proj["stage"],
        "has_rubric": enriched_proj["rubric"] is not None,
        "candidate_count": len(cands),
        "top_venues": [{"short": c["short"], "mean": c["posterior"]["mean"], "ci80": c["posterior"]["ci80"],
                        "role": c["strategy_role"]} for c in top],
        "next_deadline": deadlines[0] if deadlines else None,
        "created_at": enriched_proj["created_at"],
        "updated_at": enriched_proj["updated_at"],
    }


def list_projects(user: dict) -> list[dict]:
    catalogue = catalog.enriched(None, user)
    with db.engine.connect() as c:
        rows = c.execute(select(db.projects).where(db.projects.c.user_id == user["id"])
                         .order_by(db.projects.c.updated_at.desc())).all()
    return [summary_of(enrich_project(dict(r._mapping), catalogue)) for r in rows]


def get_project(user: dict, pid: str) -> dict:
    row = _load_row(user["id"], pid)
    return enrich_project(row, catalog.enriched(None, user))


def create_project(user: dict, body: dict) -> dict:
    with db.engine.connect() as c:
        cnt = c.execute(select(func.count()).select_from(db.projects)
                        .where(db.projects.c.user_id == user["id"])).scalar_one()
    if cnt >= MAX_PROJECTS:
        raise HTTPException(400, f"You can store at most {MAX_PROJECTS} projects.")

    catalogue = catalog.enriched(None, user)
    by_id = {v["id"]: v for v in catalogue}
    queries = body.get("queries") or derive_queries(body["title"], body.get("abstract"))
    rubric = body.get("rubric")
    now = db.utcnow()
    if rubric:
        rubric = {**rubric, "updated_at": db.z(now)}

    cands = []
    seen = set()
    for vid in body.get("venue_ids") or []:
        v = by_id.get(vid)
        if not v:
            continue
        k = canonical_key(vid, v.get("openalex_id"))
        if k in seen:
            continue
        seen.add(k)
        cands.append({
            "key": k,
            "venue_id": vid,
            "openalex_id": v.get("openalex_id"),
            "name": v["name"],
            "type": "journal" if v["kind"] == "journal" else "conference",
            "raw_score": None,
            "hits": 0,
            "evidence": [],
            "metrics": {},
            "homepage": v.get("url"),
            "pinned": True,
        })

    pid = secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:12].lower() or secrets.token_hex(6)
    data = {
        "title": body["title"].strip(),
        "abstract": body.get("abstract"),
        "stage": body.get("stage") or "draft",
        "queries": queries,
        "rubric": rubric,
        "weights": body.get("weights") or {"prestige": 0.40, "acceptance": 0.35, "speed": 0.25},
        "open_access_only": bool(body.get("open_access_only", False)),
        "kinds": body.get("kinds"),
        "strategy_notes": body.get("strategy_notes"),
        "total_papers": 0,
        "candidates": cands,
    }
    with db.engine.begin() as c:
        c.execute(db.projects.insert().values(id=pid, user_id=user["id"], data=data, created_at=now, updated_at=now))
    return enrich_project({"id": pid, "user_id": user["id"], "data": data, "created_at": now, "updated_at": now}, catalogue)


def patch_project(user: dict, pid: str, patch: dict) -> dict:
    row = _load_row(user["id"], pid)
    data = dict(row["data"])
    now = db.utcnow()
    for field in ("title", "abstract", "stage", "queries", "weights", "open_access_only", "kinds", "strategy_notes"):
        if field in patch:
            val = patch[field]
            data[field] = val.strip() if field == "title" and isinstance(val, str) else val
    if "rubric" in patch:
        data["rubric"] = {**patch["rubric"], "updated_at": db.z(now)} if patch["rubric"] is not None else None
    with db.engine.begin() as c:
        c.execute(db.projects.update().where(db.projects.c.id == pid, db.projects.c.user_id == user["id"])
                  .values(data=data, updated_at=now))
    row["data"], row["updated_at"] = data, now
    return enrich_project(row, catalog.enriched(None, user))


def delete_project(user: dict, pid: str) -> None:
    _load_row(user["id"], pid)
    with db.engine.begin() as c:
        c.execute(delete(db.projects).where(db.projects.c.id == pid, db.projects.c.user_id == user["id"]))


def merge_discovered(existing: list[dict], discovered: list[dict]) -> list[dict]:
    """Merge OpenAlex candidate results into existing project candidates while preserving user/assistant annotations."""
    by_key = {}
    order = []
    for c in existing:
        k = canonical_key(c.get("venue_id"), c.get("openalex_id"), c.get("key"))
        by_key[k] = {**c, "key": k}
        order.append(k)

    for d in discovered:
        k = canonical_key(d.get("venue_id"), d.get("openalex_id"), d.get("key"))
        prev = by_key.get(k, {})
        merged = {
            "key": k,
            "venue_id": d.get("venue_id") or prev.get("venue_id"),
            "openalex_id": d.get("openalex_id") or prev.get("openalex_id"),
            "name": d.get("name") or prev.get("name"),
            "type": d.get("type") or prev.get("type"),
            "raw_score": d.get("raw_score"),
            "hits": d.get("hits") or 0,
            "evidence": d.get("evidence") or prev.get("evidence") or [],
            "metrics": d.get("metrics") or prev.get("metrics") or {},
            "homepage": d.get("homepage") or prev.get("homepage"),
            "scope_fit": prev.get("scope_fit"),
            "strategy_role": prev.get("strategy_role"),
            "pinned": bool(prev.get("pinned", False)),
            "note": prev.get("note"),
        }
        by_key[k] = merged
        if k not in order:
            order.append(k)
    return [by_key[k] for k in order]


async def discover_candidates(user: dict, pid: str, body: dict) -> dict:
    from starlette.concurrency import run_in_threadpool

    row = await run_in_threadpool(_load_row, user["id"], pid)
    catalogue = await run_in_threadpool(catalog.enriched, None, user)
    data = dict(row["data"])
    queries = body.get("queries") or data.get("queries") or derive_queries(data["title"], data.get("abstract"))
    kinds = body["kinds"] if body.get("kinds") is not None else data.get("kinds")
    oa_only = body["open_access_only"] if body.get("open_access_only") is not None else bool(data.get("open_access_only", False))
    limit = body.get("limit") or 14

    res = await rec.recommend(queries, kinds, None, oa_only, limit, catalogue, persist_backlog=True, user=user)
    data["queries"] = queries
    data["kinds"] = kinds
    data["open_access_only"] = oa_only
    data["total_papers"] = res["total_papers"]
    data["candidates"] = merge_discovered(data.get("candidates") or [], res["candidates"])
    now = db.utcnow()

    def _save():
        with db.engine.begin() as c:
            c.execute(db.projects.update().where(db.projects.c.id == pid, db.projects.c.user_id == user["id"])
                      .values(data=data, updated_at=now))

    await run_in_threadpool(_save)
    row["data"], row["updated_at"] = data, now
    return enrich_project(row, catalogue)


def upsert_candidate(user: dict, pid: str, key_or_vid: str, patch: dict) -> dict:
    row = _load_row(user["id"], pid)
    catalogue = catalog.enriched(None, user)
    by_id = {v["id"]: v for v in catalogue}
    data = dict(row["data"])
    cands = list(data.get("candidates") or [])

    vid = patch.get("venue_id") or (key_or_vid.removeprefix("venue:") if key_or_vid.startswith("venue:") else
                                    (key_or_vid if key_or_vid in by_id else None))
    target_key = canonical_key(vid, None, key_or_vid)
    idx = next((i for i, c in enumerate(cands)
                if canonical_key(c.get("venue_id"), c.get("openalex_id"), c.get("key")) in (target_key, key_or_vid)), None)

    if idx is None:
        if not vid or vid not in by_id:
            raise HTTPException(404, f"Unknown candidate or catalogue venue '{key_or_vid}'.")
        v = by_id[vid]
        entry = {
            "key": canonical_key(vid, v.get("openalex_id")),
            "venue_id": vid,
            "openalex_id": v.get("openalex_id"),
            "name": v["name"],
            "type": "journal" if v["kind"] == "journal" else "conference",
            "raw_score": None,
            "hits": 0,
            "evidence": [],
            "metrics": {},
            "homepage": v.get("url"),
            "pinned": True,
        }
        cands.append(entry)
        idx = len(cands) - 1

    cur = dict(cands[idx])
    for f in ("scope_fit", "strategy_role", "pinned", "note"):
        if f in patch:
            cur[f] = patch[f]
    cands[idx] = cur
    data["candidates"] = cands
    now = db.utcnow()
    with db.engine.begin() as c:
        c.execute(db.projects.update().where(db.projects.c.id == pid, db.projects.c.user_id == user["id"])
                  .values(data=data, updated_at=now))
    row["data"], row["updated_at"] = data, now
    return enrich_project(row, catalogue)


def remove_candidate(user: dict, pid: str, key_or_vid: str) -> dict:
    row = _load_row(user["id"], pid)
    catalogue = catalog.enriched(None, user)
    data = dict(row["data"])
    before = data.get("candidates") or []
    kept = [
        c for c in before
        if canonical_key(c.get("venue_id"), c.get("openalex_id"), c.get("key")) != key_or_vid
        and c.get("venue_id") != key_or_vid
        and c.get("key") != key_or_vid
    ]
    data["candidates"] = kept
    now = db.utcnow()
    with db.engine.begin() as c:
        c.execute(db.projects.update().where(db.projects.c.id == pid, db.projects.c.user_id == user["id"])
                  .values(data=data, updated_at=now))
    row["data"], row["updated_at"] = data, now
    return enrich_project(row, catalogue)
