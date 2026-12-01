"""E2 test sets (fixed seed), written to results/e2_testsets.json.

Set A, catalogue fields: each catalogue venue is resolved to its OpenAlex sources with the production matcher
(api/app/catalog.py) on OpenAlex source search results; up to 15 works per venue published 2026-01-01..2026-10-31
(article or conference paper, with abstract) are sampled. Venues with fewer than 5 such works are reported and
dropped.

Set B, target group: works with an affiliation of Hochschule Bielefeld (HSBI), published 2025-01-01..2026-10-31,
whose primary source is a journal, conference or book series (no repositories); a random sample of at most 300.
Set B is reported in aggregate only.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import SEED, save, stamp  # noqa: E402
import oa  # noqa: E402

from app.catalog import Matcher, norm  # noqa: E402
from app.external import short_id  # noqa: E402

SEED_RNG = 7
PER_VENUE, MIN_PER_VENUE, SET_B_MAX = 15, 5, 300
A_FROM, A_TO = "2026-01-01", "2026-10-31"
B_FROM, B_TO = "2025-01-01", "2026-10-31"
SELECT = "id,title,publication_date,publication_year,type,primary_location,abstract_inverted_index"
HSBI_ROR = "https://ror.org/00edvg943"  # Hochschule Bielefeld (checked against OpenAlex below)


def abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def work_row(w: dict, **extra) -> dict:
    src = (w.get("primary_location") or {}).get("source") or {}
    return {"id": short_id(w["id"]), "title": (w.get("title") or "").strip(), "abstract": abstract(w.get("abstract_inverted_index")),
            "date": w.get("publication_date"), "type": w.get("type"), "source_id": short_id(src.get("id")),
            "source_name": src.get("display_name"), "source_type": src.get("type"), **extra}


async def resolve(venue: dict, matcher: Matcher) -> list[dict]:
    """OpenAlex sources that the production matcher links to this venue."""
    found = {}
    for q in {venue.get("short"), venue.get("name")} - {None}:
        res = await oa.get("/sources", {"search": q, "per_page": 50,
                                        "select": "id,display_name,abbreviated_title,alternate_titles,type,works_count"})
        for s in res.get("results") or []:
            sid = short_id(s["id"])
            names = [s.get("display_name"), s.get("abbreviated_title"), *(s.get("alternate_titles") or [])]
            if matcher.match(sid, names, conference=s.get("type") == "conference") == venue["id"]:
                found[sid] = {"id": sid, "name": s.get("display_name"), "type": s.get("type"),
                              "works_count": s.get("works_count")}
    return list(found.values())


async def set_a(catalogue: list[dict]) -> tuple[list[dict], dict, list[str]]:
    matcher = Matcher(catalogue)
    mapping = dict(zip([v["id"] for v in catalogue], await asyncio.gather(*[resolve(v, matcher) for v in catalogue])))
    works, dropped = [], []
    for v in catalogue:
        sids = [s["id"] for s in mapping[v["id"]]]
        if not sids:
            dropped.append(f"{v['id']} (no OpenAlex source matched)")
            continue
        res = await oa.get("/works", {
            "filter": f"primary_location.source.id:{'|'.join(sids[:100])},from_publication_date:{A_FROM},"
                      f"to_publication_date:{A_TO},type:article|conference-paper,has_abstract:true",
            "sample": PER_VENUE, "seed": SEED_RNG, "per_page": PER_VENUE, "select": SELECT})
        rows = [work_row(w, venue=v["id"]) for w in res.get("results") or [] if w.get("title")]
        if len(rows) < MIN_PER_VENUE:
            dropped.append(f"{v['id']} ({len(rows)} works)")
            continue
        works += rows
    return works, mapping, dropped


async def set_b() -> tuple[list[dict], dict]:
    inst = await oa.get("/institutions", {"filter": f"ror:{HSBI_ROR}", "select": "id,display_name,ror,country_code"})
    i = (inst.get("results") or [None])[0]
    if not i:
        raise SystemExit("HSBI not found in OpenAlex by ROR")
    iid = short_id(i["id"])
    flt = (f"authorships.institutions.lineage:{iid},from_publication_date:{B_FROM},to_publication_date:{B_TO},"
           f"type:article|conference-paper,primary_location.source.type:journal|conference|book-series")
    total = (await oa.get("/works", {"filter": flt, "per_page": 1, "select": "id"}))["meta"]["count"]
    res = await oa.get("/works", {"filter": flt, "sample": SET_B_MAX, "seed": SEED_RNG, "per_page": 100,
                                  "select": SELECT})
    pages = [res]
    for p in (2, 3):
        if len(pages) * 100 >= min(total, SET_B_MAX):
            break
        pages.append(await oa.get("/works", {"filter": flt, "sample": SET_B_MAX, "seed": SEED_RNG, "per_page": 100,
                                             "page": p, "select": SELECT}))
    seen, rows = set(), []
    for page in pages:
        for w in page.get("results") or []:
            key = norm(w.get("title"))
            if not w.get("title") or key in seen:
                continue
            seen.add(key)
            rows.append(work_row(w))
    return rows, {"institution": i["display_name"], "openalex_id": iid, "ror": i.get("ror"), "matching_works": total}


async def main() -> None:
    catalogue = yaml.safe_load((SEED / "venues.yaml").read_text())
    a, mapping, dropped = await set_a(catalogue)
    b, b_meta = await set_b()
    save("e2_testsets.json", {**stamp(), "set_a": {"works": a, "venues": len({w["venue"] for w in a}),
                                                     "dropped": dropped, "source_mapping": mapping},
                               "set_b": {"works": b, **b_meta}, "openalex_spent": oa.SPENT})
    print(f"Set A: {len(a)} works from {len({w['venue'] for w in a})} venues; dropped: {dropped}")
    print(f"Set B: {len(b)} works ({b_meta}); OpenAlex: {oa.SPENT}")


if __name__ == "__main__":
    asyncio.run(main())
