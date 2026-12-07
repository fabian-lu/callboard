"""Venue recommendations from OpenAlex: search similar papers, group by where they were published, score."""
from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone

from starlette.concurrency import run_in_threadpool

from . import backlog, bayes
from .catalog import Matcher
from .external import openalex, short_id

WORK_TYPES = "article|conference-paper|preprint"  # OpenAlex renamed Crossref's proceedings-article to conference-paper
WORK_FIELDS = "id,title,publication_year,cited_by_count,primary_location,doi"
SOURCE_FIELDS = ("id,display_name,abbreviated_title,alternate_titles,issn,type,is_oa,apc_usd,homepage_url,"
                 "works_count,summary_stats,host_organization_name")
PER_QUERY = 100
MIN_H_INDEX = 15  # unknown venues below this are left out (keeps out low-impact and predatory outlets)


def _kind(oa_type: str | None) -> str:
    return oa_type if oa_type in ("journal", "conference", "repository") else "other"


def _recency(year: int | None, this_year: int) -> float:
    age = max(0, this_year - (year or this_year))
    return 1.0 / (1.0 + 0.15 * age)


def _paper_url(w: dict) -> str | None:
    loc = w.get("primary_location") or {}
    return w.get("doi") or loc.get("landing_page_url") or w.get("id")


async def recommend(queries: list[str], kinds: list[str] | None, since_year: int | None, open_access_only: bool,
                    limit: int, catalogue: list[dict], *, persist_backlog: bool = False,
                    user: dict | None = None) -> dict:
    this_year = datetime.now(timezone.utc).year
    since = since_year or this_year - 6
    pages = await asyncio.gather(*[openalex("/works", {
        "search": q, "filter": f"from_publication_date:{since}-01-01,type:{WORK_TYPES}",
        "per_page": PER_QUERY, "select": WORK_FIELDS}) for q in queries])

    sources: dict[str, dict] = {}
    papers_seen: set[str] = set()
    for page in pages:
        for rank, w in enumerate(page.get("results") or []):
            wid = w.get("id")
            if not wid:
                continue
            papers_seen.add(wid)
            src = (w.get("primary_location") or {}).get("source") or {}
            sid = short_id(src.get("id"))
            if not sid:
                continue
            cited = max(0, w.get("cited_by_count") or 0)
            weight = (1 / (1 + rank / 15)) * _recency(w.get("publication_year"), this_year) * (1 + math.log1p(cited) / 3)
            s = sources.setdefault(sid, {"sid": sid, "name": src.get("display_name") or sid, "type": src.get("type"),
                                         "is_oa": src.get("is_oa"), "score": 0.0, "papers": {}})
            s["score"] += weight
            prev = s["papers"].get(wid)
            if prev is None or weight > prev["w"]:
                s["papers"][wid] = {"w": weight, "title": w.get("title"), "year": w.get("publication_year"),
                                    "cited_by": cited, "url": _paper_url(w)}

    pool = [s for s in sources.values() if s["type"] != "repository"] or list(sources.values())
    pool.sort(key=lambda s: (-s["score"], s["name"]))
    pool = pool[:60]

    details: dict[str, dict] = {}
    if pool:
        res = await openalex("/sources", {"filter": "openalex:" + "|".join(s["sid"] for s in pool),
                                          "per_page": len(pool), "select": SOURCE_FIELDS})
        for d in res.get("results") or []:
            details[short_id(d.get("id"))] = d

    matcher = Matcher(catalogue)
    by_id = {v["id"]: v for v in catalogue}
    candidates = []
    for s in pool:
        d = details.get(s["sid"], {})
        names = [d.get("display_name") or s["name"], d.get("abbreviated_title"), *(d.get("alternate_titles") or [])]
        vid = matcher.match(s["sid"], names, conference=(d.get("type") or s["type"]) == "conference")
        venue = by_id.get(vid)
        if venue:
            typ = "journal" if venue["kind"] == "journal" else "conference"
        else:
            typ = _kind(d.get("type") or s["type"])
        if kinds and typ not in kinds:
            continue
        is_oa = d.get("is_oa", s["is_oa"])
        if open_access_only and not (is_oa or (venue and venue.get("open_access"))):
            continue
        stats = d.get("summary_stats") or {}
        h = stats.get("h_index") or 0
        if not venue and h < MIN_H_INDEX:
            continue
        # Uniform quality weight across all venues (no catalogue or tier multiplier: best topical fit comes first)
        h_eff = h or ((venue or {}).get("h5") or 0)
        quality = 0.25 + 0.75 * min(1.0, math.log1p(h_eff) / math.log1p(250))
        if typ == "other":
            quality *= 0.6
        evidence = sorted(s["papers"].values(), key=lambda p: -p["w"])[:3]
        candidates.append({
            "key": f"openalex:{s['sid']}",
            "openalex_id": s["sid"],
            "name": d.get("display_name") or s["name"],
            "type": typ,
            "venue_id": vid,
            "venue": venue,
            "raw_score": round(s["score"], 4),
            "score": s["score"] * quality,
            "hits": len(s["papers"]),
            "evidence": [{k: p[k] for k in ("title", "year", "cited_by", "url")} for p in evidence],
            "metrics": {"h_index": stats.get("h_index"), "works_count": d.get("works_count"),
                        "two_yr_mean_citedness": stats.get("2yr_mean_citedness"), "is_oa": is_oa,
                        "apc_usd": d.get("apc_usd")},
            "homepage": d.get("homepage_url") or (venue or {}).get("url") or None,
            "acceptance_estimate": bayes.posterior_estimate(
                venue=venue,
                metrics={"h_index": stats.get("h_index")},
                typ=typ,
                raw_oa_score=s["score"],
                hits=len(s["papers"]),
            ),
        })

    candidates.sort(key=lambda c: (-c["score"], c["name"]))
    candidates = candidates[:limit]

    if persist_backlog:
        to_ingest = []
        for c in candidates:
            if not c["venue_id"] and c["openalex_id"] and c["type"] in ("journal", "conference"):
                d = details.get(c["openalex_id"], {})
                to_ingest.append({
                    "openalex_id": c["openalex_id"],
                    "venue_id": c["venue_id"],
                    "name": c["name"],
                    "alt_names": [d.get("abbreviated_title"), *(d.get("alternate_titles") or [])],
                    "type": c["type"],
                    "h_index": c["metrics"].get("h_index"),
                    "homepage": c["homepage"],
                    "publisher": d.get("host_organization_name"),
                    "is_oa": c["metrics"].get("is_oa"),
                    "issn": d.get("issn") or [],
                    "queries": queries,
                })
        if to_ingest:
            ingested = await run_in_threadpool(backlog.ingest_discovered, to_ingest, user)
            for c in candidates:
                v = ingested.get(c["openalex_id"])
                if v and not c["venue_id"]:
                    c["venue_id"] = v["id"]
                    c["venue"] = v

    best = max((c["score"] for c in candidates), default=0) or 1.0
    for c in candidates:
        c["score"] = round(c["score"] / best, 3)
    return {"candidates": candidates, "queries": queries, "total_papers": len(papers_seen)}
