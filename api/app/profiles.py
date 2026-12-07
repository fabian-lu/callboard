"""Research profile per user: storage, PATCH merge, assistant notes, publication import (OpenAlex / Semantic Scholar)."""
from __future__ import annotations

import asyncio
import html
import re
import secrets
import unicodedata
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from starlette.concurrency import run_in_threadpool

from . import backlog, db
from .catalog import Matcher, norm
from .db import store
from .external import UpstreamError, UpstreamNotFound, openalex, s2, short_id
from .models import Profile
from .recommend import MIN_H_INDEX, SOURCE_FIELDS

MAX_NOTES, MAX_PUBLICATIONS, TOP_N = 100, 500, 15
ORCID_RE = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", re.I)
OA_AUTHOR_RE = re.compile(r"(A\d{4,20})", re.I)
S2_URL_ID_RE = re.compile(r"/author/(?:[^/]+/)?(\d{4,20})")
# A best-effort lookup that fails (unreachable, rate limited, or 404 for an id the service does not know)
# only means "no candidates from that source".
LOOKUP_ERRORS = (UpstreamError, UpstreamNotFound)


def empty() -> dict:
    return Profile().model_dump(mode="json")


def load(uid: str) -> dict:
    with db.engine.connect() as c:
        r = c.execute(select(db.profiles.c.data).where(db.profiles.c.user_id == uid)).first()
    return {**empty(), **(r.data if r else {})}


def save(uid: str, data: dict) -> dict:
    now = db.utcnow()
    data = Profile.model_validate({**data, "updated_at": db.z(now)}).model_dump(mode="json")
    stmt = pg_insert(db.profiles).values(user_id=uid, data=data, updated_at=now)
    stmt = stmt.on_conflict_do_update(index_elements=[db.profiles.c.user_id],
                                      set_={"data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at})
    with db.engine.begin() as c:
        c.execute(stmt)
    return data


def patch(uid: str, changes: dict) -> dict:
    p = load(uid)
    for k, v in changes.items():
        if k == "onboarded":
            if v and not p.get("onboarded_at"):
                p["onboarded_at"] = db.z(db.utcnow())
            elif v is False:
                p["onboarded_at"] = None
        elif k in ("preferences", "links") and v is not None:
            p[k] = {**p[k], **v}
        elif k in ("preferences", "links"):
            p[k] = empty()[k]
        elif k in ("fields", "keywords", "methods") and v is None:
            p[k] = []
        else:
            p[k] = v
    return save(uid, p)


def add_note(uid: str, text: str) -> dict:
    text = " ".join(text.split())
    if not text:
        raise HTTPException(400, "The note is empty.")
    p = load(uid)
    if len(p["assistant_notes"]) >= MAX_NOTES:
        raise HTTPException(400, f"A profile can hold at most {MAX_NOTES} notes; delete some first.")
    p["assistant_notes"].append({"id": secrets.token_hex(6), "text": text, "created_at": db.z(db.utcnow())})
    return save(uid, p)


def delete_note(uid: str, note_id: str) -> dict:
    p = load(uid)
    keep = [n for n in p["assistant_notes"] if n["id"] != note_id]
    if len(keep) == len(p["assistant_notes"]):
        raise HTTPException(404, "No such note.")
    p["assistant_notes"] = keep
    return save(uid, p)


# ---------------------------------------------------------------- parsing & cross-platform author resolution

def parse_orcid(raw: str) -> str:
    m = ORCID_RE.search(raw.strip().rstrip("/").upper())
    if not m:
        raise HTTPException(400, "That does not look like an ORCID iD (expected 0000-0000-0000-0000).")
    return m.group(1).upper()


def parse_openalex_author(raw: str) -> str:
    m = OA_AUTHOR_RE.search(raw.strip().rstrip("/"))
    if not m:
        raise HTTPException(400, "That does not look like an OpenAlex author id (expected A123456789).")
    return m.group(1).upper()


def parse_s2_id(raw: str) -> str:
    s = raw.strip().rstrip("/")
    m = S2_URL_ID_RE.search(s)
    if m:
        return m.group(1)
    v = s.rsplit("/", 1)[-1]
    if not v.isdigit() or len(v) > 20:
        raise HTTPException(400, "A Semantic Scholar author id is a number (e.g. 1741101) or profile URL.")
    return v


def parse_scholar_url(raw: str | None) -> tuple[str, str] | None:
    """Extract (canonical_url, user_id) from a Google Scholar citations link, or None."""
    if not raw:
        return None
    s = raw.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", s):
        return f"https://scholar.google.com/citations?user={s}", s
    try:
        parts = urlsplit(s if "://" in s else f"https://{s}")
    except ValueError:
        return None
    if "scholar.google." not in (parts.hostname or "").lower():
        return None
    uid = (parse_qs(parts.query).get("user") or [None])[0]
    if not uid or not re.fullmatch(r"[A-Za-z0-9_-]{6,24}", uid):
        return None
    return f"https://scholar.google.com/citations?user={uid}", uid


def _norm_person(name: str | None) -> str:
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z]+", s))


def _same_person_name(a: str | None, b: str | None) -> bool:
    na, nb = _norm_person(a).split(), _norm_person(b).split()
    if not na or not nb:
        return False
    if na[-1] != nb[-1]:  # surname must match
        return False
    if len(na) == 1 or len(nb) == 1:
        return True
    return na[0][0] == nb[0][0]  # first initial or full given name matches


async def fetch_scholar_hints(scholar_uid: str) -> dict:
    """Politely read public title/affiliation/paper titles from a Google Scholar profile if reachable without challenge."""
    url = f"https://scholar.google.com/citations?hl=en&user={scholar_uid}&pagesize=10"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Callboard/2.0; +https://github.com/fabian-lu/callboard)",
               "Accept-Language": "en-US,en;q=0.9"}
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            r = await client.get(url, headers=headers)
    except httpx.HTTPError:
        return {}
    if r.status_code != 200:
        return {}
    body = r.text
    low = body.lower()
    if "gs_captcha" in low or "g-recaptcha" in low or "unusual traffic" in low:
        return {}

    def _strip(fragment: str) -> str:
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())

    name = None
    m = re.search(r'id="gsc_prf_in"[^>]*>(.*?)</div>', body, re.S)
    if m:
        name = _strip(m.group(1))
    if not name:
        m = re.search(r"<title>(.*?)</title>", body, re.S | re.I)
        if m:
            t = _strip(m.group(1))
            name = re.sub(r"\s*[-–—|]\s*Google Scholar.*$", "", t, flags=re.I).strip() or None
            if name and name.lower() == "google scholar":
                name = None

    aff = None
    m = re.search(r'class="gsc_prf_il"[^>]*>(.*?)</div>', body, re.S)
    if m:
        aff = _strip(m.group(1))

    papers = []
    for pm in re.finditer(r'class="gsc_a_at"[^>]*>(.*?)</a>', body, re.S):
        pt = _strip(pm.group(1))
        if len(pt) >= 8 and pt not in papers:
            papers.append(pt)
        if len(papers) >= 5:
            break
    return {"name": name, "affiliation": aff, "papers": papers}


async def resolve_author(body: dict, fallback_name: str | None = None) -> dict:
    """Discover matching researcher profiles across OpenAlex, Semantic Scholar and ORCID.

    Parameters
    ----------
    body : dict
        The `AuthorResolveIn` fields that were sent (``query``, ``google_scholar_url``, ``orcid``,
        ``semantic_scholar_url``, ``affiliation``).
    fallback_name : str or None, optional
        Name to search for when the body gives none (the account's name).

    Returns
    -------
    dict
        ``query_name``, ``scholar_url``, ``scholar_parsed`` and up to five ``candidates``. Every lookup is best
        effort: a source that fails or does not know a given id (HTTP 404) contributes no candidates instead of
        failing the request.
    """
    scholar_parsed = parse_scholar_url(body.get("google_scholar_url") or body.get("query"))
    scholar_url = scholar_parsed[0] if scholar_parsed else None
    scholar_hints: dict = {}
    if scholar_parsed:
        scholar_hints = await fetch_scholar_hints(scholar_parsed[1])

    explicit_orcid = None
    for candidate_str in (body.get("orcid"), body.get("query")):
        if candidate_str and ORCID_RE.search(candidate_str):
            explicit_orcid = ORCID_RE.search(candidate_str).group(1).upper()
            break

    explicit_s2 = None
    for candidate_str in (body.get("semantic_scholar_url"), body.get("query")):
        if candidate_str and ("semanticscholar.org/author" in candidate_str or candidate_str.strip().isdigit()):
            try:
                explicit_s2 = parse_s2_id(candidate_str)
                break
            except HTTPException:
                pass

    raw_q = (body.get("query") or "").strip()
    if scholar_parsed and raw_q == (body.get("google_scholar_url") or raw_q):
        raw_q = ""
    if explicit_orcid and raw_q.upper().endswith(explicit_orcid):
        raw_q = ""
    search_name = scholar_hints.get("name") or raw_q or (fallback_name or "").strip()
    aff_hint = (body.get("affiliation") or scholar_hints.get("affiliation") or "").strip()
    scholar_papers: list[str] = scholar_hints.get("papers") or []

    oa_authors: dict[str, dict] = {}
    exact_oa_from_papers: set[str] = set()

    async def _oa_by_orcid():
        if not explicit_orcid:
            return
        try:
            a = await openalex(f"/authors/https://orcid.org/{explicit_orcid}")
            aid = short_id(a.get("id"))
            if aid:
                oa_authors[aid] = a
                exact_oa_from_papers.add(aid)
        except LOOKUP_ERRORS:
            pass

    async def _oa_by_papers():
        for title in scholar_papers[:2]:
            try:
                res = await openalex("/works", {"search": title[:180], "per_page": 5,
                                                "select": "id,title,publication_year,authorships"})
            except LOOKUP_ERRORS:
                continue
            target_norm = norm(title)
            for w in res.get("results") or []:
                if not w.get("title") or (target_norm and target_norm not in norm(w["title"]) and norm(w["title"]) not in target_norm):
                    continue
                for auth_entry in w.get("authorships") or []:
                    au = auth_entry.get("author") or {}
                    aid = short_id(au.get("id"))
                    if not aid:
                        continue
                    if not search_name or _same_person_name(au.get("display_name"), search_name):
                        exact_oa_from_papers.add(aid)
                        if aid not in oa_authors:
                            insts = [i.get("display_name") for i in (auth_entry.get("institutions") or []) if i.get("display_name")]
                            oa_authors[aid] = {
                                "id": aid,
                                "display_name": au.get("display_name"),
                                "orcid": au.get("orcid"),
                                "last_known_institutions": [{"display_name": x} for x in insts],
                            }

    async def _oa_by_name():
        if not search_name:
            return
        try:
            res = await openalex("/authors", {
                "search": search_name[:120],
                "per_page": 8,
                "select": "id,orcid,display_name,works_count,cited_by_count,last_known_institutions",
            })
            for a in res.get("results") or []:
                aid = short_id(a.get("id"))
                if aid:
                    prev = oa_authors.get(aid, {})
                    oa_authors[aid] = {**prev, **a}
        except LOOKUP_ERRORS:
            pass

    s2_hits: list[dict] = []
    orcid_hits: list[dict] = []

    async def _orcid_registry():
        nonlocal orcid_hits
        if explicit_orcid or not search_name:
            return
        parts = [p for p in re.findall(r"[A-Za-zÀ-ÿ-]+", search_name) if len(p) >= 2]
        if len(parts) >= 2:
            q = f'given-names:"{parts[0]}" AND family-names:"{parts[-1]}"'
        else:
            q = f'"{search_name[:80]}"'
        try:
            async with httpx.AsyncClient(timeout=5.0, headers={"Accept": "application/json", "User-Agent": "Callboard/2.0"}) as client:
                r = await client.get("https://pub.orcid.org/v3.0/expanded-search/", params={"q": q, "rows": 6})
            if r.status_code == 200:
                for row in (r.json() or {}).get("expanded-result") or []:
                    oid = str(row.get("orcid-id") or "").upper()
                    if not ORCID_RE.fullmatch(oid):
                        continue
                    g = str(row.get("given-names") or "").strip()
                    f = str(row.get("family-names") or "").strip()
                    full = " ".join(x for x in (g, f) if x) or search_name
                    insts = [str(x) for x in (row.get("institution-name") or []) if x]
                    orcid_hits.append({"orcid": oid, "name": full, "institutions": insts[:4]})
        except Exception:
            pass

    async def _s2_lookup():
        nonlocal s2_hits
        if explicit_s2:
            try:
                a = await s2(f"/author/{explicit_s2}", {
                    "fields": "authorId,name,affiliations,paperCount,citationCount,externalIds,papers.title,papers.year",
                })
                if a.get("authorId"):
                    s2_hits.append(a)
            except LOOKUP_ERRORS:
                pass
        if search_name:
            try:
                res = await s2("/author/search", {
                    "query": search_name[:120],
                    "fields": "authorId,name,affiliations,paperCount,citationCount,externalIds,papers.title,papers.year",
                    "limit": 8,
                })
                seen_ids = {str(x.get("authorId")) for x in s2_hits}
                for a in res.get("data") or []:
                    if a.get("authorId") and str(a["authorId"]) not in seen_ids:
                        s2_hits.append(a)
            except LOOKUP_ERRORS:
                pass

    await asyncio.gather(_oa_by_orcid(), _oa_by_papers(), _oa_by_name(), _s2_lookup(), _orcid_registry())

    # If ORCID registry discovered a matching ORCID not yet in oa_authors, try fetching its OpenAlex author record too
    for oh in orcid_hits[:2]:
        oid = oh["orcid"]
        if not any(ORCID_RE.search(str(a.get("orcid") or "")) and ORCID_RE.search(str(a["orcid"])).group(1).upper() == oid
                   for a in oa_authors.values()):
            try:
                a = await openalex(f"/authors/https://orcid.org/{oid}")
                aid = short_id(a.get("id"))
                if aid:
                    oa_authors[aid] = {**oa_authors.get(aid, {}), **a}
            except LOOKUP_ERRORS:
                pass

    # Hydrate full OpenAlex author details for exact paper-matched ids that came from /works authorships
    missing_stats = [aid for aid in exact_oa_from_papers if "works_count" not in (oa_authors.get(aid) or {})]
    if missing_stats:
        try:
            res = await openalex("/authors", {
                "filter": "openalex:" + "|".join(missing_stats[:8]),
                "per_page": len(missing_stats[:8]),
                "select": "id,orcid,display_name,works_count,cited_by_count,last_known_institutions",
            })
            for a in res.get("results") or []:
                aid = short_id(a.get("id"))
                if aid:
                    oa_authors[aid] = {**oa_authors.get(aid, {}), **a}
        except LOOKUP_ERRORS:
            pass

    # Fetch 2-3 sample papers for the top OpenAlex authors so the user can recognize their profile
    top_oa_ids = list(exact_oa_from_papers) + [k for k in oa_authors if k not in exact_oa_from_papers]
    top_oa_ids = top_oa_ids[:5]
    oa_papers: dict[str, list[str]] = {}
    if top_oa_ids:
        try:
            res = await openalex("/works", {
                "filter": "author.id:" + "|".join(top_oa_ids),
                "sort": "publication_date:desc",
                "per_page": 25,
                "select": "title,publication_year,authorships",
            })
            for w in res.get("results") or []:
                t = (w.get("title") or "").strip()
                if not t:
                    continue
                yr = w.get("publication_year")
                label = f"{t} ({yr})" if yr else t
                for au in w.get("authorships") or []:
                    aid = short_id((au.get("author") or {}).get("id"))
                    if aid in top_oa_ids and len(oa_papers.setdefault(aid, [])) < 3 and label not in oa_papers[aid]:
                        oa_papers[aid].append(label)
        except LOOKUP_ERRORS:
            pass

    # Merge OpenAlex and Semantic Scholar author records into unified person candidates
    used_s2: set[str] = set()
    candidates: list[dict] = []
    aff_tokens = {w for w in _norm_person(aff_hint).split() if len(w) > 3}
    scholar_paper_norms = {norm(t) for t in scholar_papers if norm(t)}

    for aid, oa in oa_authors.items():
        oa_orcid = None
        if oa.get("orcid") and ORCID_RE.search(str(oa["orcid"])):
            oa_orcid = ORCID_RE.search(str(oa["orcid"])).group(1).upper()
        insts = [i.get("display_name") for i in (oa.get("last_known_institutions") or []) if i.get("display_name")]
        samples = list(oa_papers.get(aid) or [])

        # Match a Semantic Scholar record by ORCID, shared paper title, or name + affiliation
        matched_s2 = None
        for s in s2_hits:
            sid = str(s["authorId"])
            if sid in used_s2:
                continue
            s_orcid = ((s.get("externalIds") or {}).get("ORCID") or "").upper() or None
            if oa_orcid and s_orcid and oa_orcid == s_orcid:
                matched_s2 = s
                break
            if _same_person_name(oa.get("display_name"), s.get("name")):
                s_titles = {norm(p.get("title")) for p in (s.get("papers") or []) if p.get("title")}
                oa_titles = {norm(re.sub(r"\s*\(\d{4}\)$", "", p)) for p in samples}
                if (s_titles & (oa_titles | scholar_paper_norms)):
                    matched_s2 = s
                    break
                s_aff = " ".join(s.get("affiliations") or [])
                if aff_tokens and (aff_tokens & set(_norm_person(s_aff).split())):
                    matched_s2 = s
                    break
                if len(oa_authors) == 1 and len(s2_hits) == 1:
                    matched_s2 = s
                    break

        s2_id = None
        if matched_s2:
            s2_id = str(matched_s2["authorId"])
            used_s2.add(s2_id)
            if not oa_orcid:
                s_orcid = (matched_s2.get("externalIds") or {}).get("ORCID")
                if s_orcid and ORCID_RE.search(s_orcid):
                    oa_orcid = ORCID_RE.search(s_orcid).group(1).upper()
            for af in matched_s2.get("affiliations") or []:
                if af and af not in insts:
                    insts.append(af)
            if not samples:
                for p in (matched_s2.get("papers") or [])[:3]:
                    if p.get("title"):
                        samples.append(f"{p['title']} ({p['year']})" if p.get("year") else p["title"])

        if not samples and aid in exact_oa_from_papers:
            samples = scholar_papers[:3]

        # Attach ORCID from ORCID public registry if still missing and name (+ institution or unique hit) matches
        if not oa_orcid and orcid_hits:
            for oh in orcid_hits:
                if _same_person_name(oa.get("display_name"), oh["name"]):
                    oh_tokens = set(_norm_person(" ".join(oh["institutions"])).split())
                    inst_tokens = set(_norm_person(" ".join(insts)).split()) | aff_tokens
                    if (oh_tokens & inst_tokens) or len(orcid_hits) == 1:
                        oa_orcid = oh["orcid"]
                        for oi in oh["institutions"]:
                            if oi not in insts:
                                insts.append(oi)
                        break

        aff_match = bool(aff_tokens and (aff_tokens & set(_norm_person(" ".join(insts)).split())))
        high = (aid in exact_oa_from_papers) or bool(explicit_orcid and oa_orcid == explicit_orcid) or aff_match
        score = (100 if aid in exact_oa_from_papers else 0) + (60 if aff_match else 0) + (25 if oa_orcid else 0) + (15 if s2_id else 0) + min(30, int(oa.get("works_count") or 0))
        candidates.append({
            "_score": score,
            "name": oa.get("display_name") or search_name or "Researcher",
            "affiliations": insts[:4],
            "works_count": max(int(oa.get("works_count") or 0), int((matched_s2 or {}).get("paperCount") or 0)),
            "cited_by_count": oa.get("cited_by_count") if oa.get("cited_by_count") is not None else (matched_s2 or {}).get("citationCount"),
            "sample_papers": samples[:3],
            "links": {
                "orcid": oa_orcid,
                "openalex": aid,
                "semantic_scholar": s2_id,
                "google_scholar": scholar_url if (aid in exact_oa_from_papers or len(oa_authors) == 1 or high) else scholar_url,
            },
            "confidence": "high" if high else "medium",
        })

    # Include remaining Semantic Scholar authors that had no OpenAlex counterpart
    for s in s2_hits:
        sid = str(s["authorId"])
        if sid in used_s2:
            continue
        s_orcid = (s.get("externalIds") or {}).get("ORCID")
        if s_orcid and ORCID_RE.search(s_orcid):
            s_orcid = ORCID_RE.search(s_orcid).group(1).upper()
        else:
            s_orcid = None
        insts = [str(x) for x in (s.get("affiliations") or []) if x][:4]
        if not s_orcid and orcid_hits:
            for oh in orcid_hits:
                if _same_person_name(s.get("name"), oh["name"]):
                    oh_tokens = set(_norm_person(" ".join(oh["institutions"])).split())
                    inst_tokens = set(_norm_person(" ".join(insts)).split()) | aff_tokens
                    if (oh_tokens & inst_tokens) or len(orcid_hits) == 1:
                        s_orcid = oh["orcid"]
                        for oi in oh["institutions"]:
                            if oi not in insts:
                                insts.append(oi)
                        break
        s_papers = [f"{p['title']} ({p['year']})" if p.get("year") else p["title"]
                    for p in (s.get("papers") or [])[:3] if p.get("title")]
        s_norms = {norm(p.get("title")) for p in (s.get("papers") or []) if p.get("title")}
        paper_hit = bool(scholar_paper_norms and (scholar_paper_norms & s_norms))
        aff_match = bool(aff_tokens and (aff_tokens & set(_norm_person(" ".join(insts)).split())))
        high = paper_hit or (explicit_s2 == sid) or aff_match
        score = (90 if paper_hit or explicit_s2 == sid else 0) + (55 if aff_match else 0) + min(25, int(s.get("paperCount") or 0))
        candidates.append({
            "_score": score,
            "name": s.get("name") or search_name or "Researcher",
            "affiliations": insts,
            "works_count": int(s.get("paperCount") or 0),
            "cited_by_count": s.get("citationCount"),
            "sample_papers": s_papers,
            "links": {
                "orcid": s_orcid,
                "openalex": None,
                "semantic_scholar": sid,
                "google_scholar": scholar_url,
            },
            "confidence": "high" if high else "low",
        })

    candidates.sort(key=lambda c: (-c["_score"], -c["works_count"]))
    cleaned = [{k: v for k, v in c.items() if k != "_score"} for c in candidates[:5]]
    return {
        "query_name": search_name or None,
        "scholar_url": scholar_url,
        "scholar_parsed": bool(scholar_hints.get("name") or scholar_hints.get("papers")),
        "candidates": cleaned,
    }


def _pub_key(title: str) -> str:
    return " ".join(title.lower().split())


def _pub(title, year, venue, venue_oa, url, source) -> dict:
    """Coerce upstream values so odd data never breaks profile validation."""
    return {"title": " ".join(str(title).split())[:500], "year": year if isinstance(year, int) else None,
            "venue": str(venue)[:300] if venue else None, "venue_openalex_id": str(venue_oa) if venue_oa else None,
            "url": str(url)[:500] if url else None, "source": source}


async def _fetch_oa_works_for_author(aid: str) -> tuple[list[dict], Counter, dict[str, str]]:
    works = await openalex("/works", {"filter": f"author.id:{aid}", "sort": "publication_date:desc", "per_page": 200,
                                      "select": "id,title,publication_year,primary_location,doi,topics,concepts"})
    pubs, topics, unknown_sources = [], Counter(), {}
    matcher = Matcher(store.venues())
    for w in works.get("results") or []:
        title = str(w.get("title") or "").strip()
        if not title:
            continue
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        sid = short_id(src.get("id"))
        sname = src.get("display_name")
        if sid and not matcher.match(sid, [sname]):
            unknown_sources[sid] = sname or sid
        pubs.append(_pub(title, w.get("publication_year"), sname, sid,
                         w.get("doi") or loc.get("landing_page_url") or w.get("id"), "openalex"))
        names = [str(t["display_name"]) for t in (w.get("topics") or []) if t.get("display_name")]
        if not names:
            names = [str(c["display_name"]) for c in (w.get("concepts") or [])
                     if c.get("display_name") and (c.get("level") or 0) >= 1 and (c.get("score") or 0) >= 0.3]
        topics.update(set(names))
    return pubs, topics, unknown_sources


async def _ingest_author_sources_to_backlog(unknown_sources: dict[str, str], user: dict | None = None) -> None:
    """Passively add credible OpenAlex venues where the researcher has published into the shared backlog."""
    if not unknown_sources:
        return
    sids = sorted(unknown_sources)[:40]
    try:
        res = await openalex("/sources", {"filter": "openalex:" + "|".join(sids),
                                          "per_page": len(sids), "select": SOURCE_FIELDS})
    except Exception:
        return
    items = []
    for d in res.get("results") or []:
        sid = short_id(d.get("id"))
        typ = d.get("type")
        h = (d.get("summary_stats") or {}).get("h_index") or 0
        if sid and typ in ("journal", "conference") and h >= MIN_H_INDEX:
            items.append({
                "openalex_id": sid,
                "name": d.get("display_name"),
                "alt_names": [d.get("abbreviated_title"), *(d.get("alternate_titles") or [])],
                "type": typ,
                "h_index": h,
                "homepage": d.get("homepage_url"),
                "publisher": d.get("host_organization_name"),
                "is_oa": d.get("is_oa"),
                "issn": d.get("issn") or [],
            })
    if items:
        await run_in_threadpool(backlog.ingest_discovered, items, user)


async def fetch_openalex(orcid: str, user: dict | None = None) -> tuple[str, list[dict], Counter]:
    try:
        author = await openalex(f"/authors/https://orcid.org/{orcid}")
    except UpstreamNotFound:
        raise HTTPException(404, f"OpenAlex does not know an author with ORCID {orcid}.")
    aid = short_id(author.get("id"))
    if not aid:
        raise HTTPException(404, f"OpenAlex does not know an author with ORCID {orcid}.")
    pubs, topics, sids = await _fetch_oa_works_for_author(aid)
    await _ingest_author_sources_to_backlog(sids, user)
    return aid, pubs, topics


async def fetch_openalex_by_id(openalex_author_id: str, user: dict | None = None) -> tuple[str, str | None, list[dict], Counter]:
    aid = parse_openalex_author(openalex_author_id)
    try:
        author = await openalex(f"/authors/{aid}")
    except UpstreamNotFound:
        raise HTTPException(404, f"OpenAlex does not know an author with id {aid}.")
    found_orcid = None
    if author.get("orcid") and ORCID_RE.search(str(author["orcid"])):
        found_orcid = ORCID_RE.search(str(author["orcid"])).group(1).upper()
    pubs, topics, sids = await _fetch_oa_works_for_author(aid)
    await _ingest_author_sources_to_backlog(sids, user)
    return aid, found_orcid, pubs, topics


async def fetch_s2(author_id: str) -> list[dict]:
    try:
        data = await s2(f"/author/{author_id}/papers", {"fields": "title,year,venue,externalIds,url", "limit": 100})
    except UpstreamNotFound:
        raise HTTPException(404, f"Semantic Scholar does not know an author with id {author_id}.")
    pubs = []
    for p in data.get("data") or []:
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        doi = (p.get("externalIds") or {}).get("DOI")
        pubs.append(_pub(title, p.get("year"), p.get("venue"), None,
                         f"https://doi.org/{doi}" if doi else p.get("url"), "semantic_scholar"))
    return pubs


def merge_import(uid: str, pubs: list[dict], topics: Counter | None, links: dict) -> dict:
    p = load(uid)
    by_key = {_pub_key(x["title"]): x for x in p["publications"]}
    for x in pubs:
        k = _pub_key(x["title"])
        if k in by_key:
            old = by_key[k]
            for f in ("year", "venue", "venue_openalex_id", "url"):
                if not old.get(f) and x.get(f):
                    old[f] = x[f]
        else:
            by_key[k] = x
    merged = sorted(by_key.values(), key=lambda x: (-(x.get("year") or 0), x["title"].lower()))[:MAX_PUBLICATIONS]
    p["publications"] = merged
    if topics:
        p["derived"]["topics"] = [{"name": n, "count": c} for n, c in topics.most_common(TOP_N)]
    p["derived"]["venues"] = derive_venues(merged)
    p["links"] = {**p["links"], **{k: v for k, v in links.items() if v}}
    return save(uid, p)


def derive_venues(pubs: list[dict]) -> list[dict]:
    """Top venues by number of publications; the same venue with and without an OpenAlex id is counted once."""
    groups: dict[str, dict] = {}
    for x in pubs:
        key_id = x.get("venue_openalex_id")
        key_name = ("n:" + norm(x.get("venue"))) if norm(x.get("venue")) else None
        if not key_id and not key_name:
            continue
        g = (groups.get(key_id) if key_id else None) or (groups.get(key_name) if key_name else None)
        if g is None:
            g = {"name": x.get("venue") or key_id, "openalex_id": key_id, "count": 0}
        if key_id and not g["openalex_id"]:
            g["openalex_id"] = key_id
        for k in (key_id, key_name):
            if k:
                groups.setdefault(k, g)
        g["count"] += 1
    unique = list({id(g): g for g in groups.values()}.values())
    matcher = Matcher(store.venues())
    out = [{**g, "venue_id": matcher.match(g["openalex_id"], [g["name"]])} for g in unique]
    out.sort(key=lambda g: (-g["count"], g["name"].lower()))
    return out[:TOP_N]
