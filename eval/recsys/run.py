"""E2: offline evaluation of venue recommendation.

For every test work the production recommender (api/app/recommend.py) runs in-process with the evidence limited to
what existed before the work appeared:
  - every OpenAlex /works search gets `to_publication_date` = publication date minus one day;
  - the test work and any work with the same normalised title are removed from the results;
  - "now" is the cut-off date, so `since_year` (cut-off year - 6) and the recency weight are relative to it.
The harness asks for all candidates (limit 60, h-index floor 0, scores unrounded) and derives the rankings:
  callboard      production score with the floor of 15 for sources outside the catalogue
  no_prior       raw score (quality prior and tier boost = 1), same floor
  hits           number of retrieved papers per source, same floor
  popularity     OpenAlex h-index, same floor
  no_floor       production score without the floor
A hit is the true venue: in Set A the true catalogue venue (by matcher) or one of its OpenAlex sources; in Set B
the true source id, or a source with the same normalised name (proceedings change id every year), or the same
catalogue venue. Pool recall = the true venue is anywhere in the candidate pool.

Usage: .venv/bin/python recsys/run.py [title|llm ...]
"""
from __future__ import annotations

import asyncio
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import RESULTS, SEED, bootstrap, save, stamp  # noqa: E402
import oa  # noqa: E402

from app import recommend as rec  # noqa: E402
from app.catalog import Matcher, norm  # noqa: E402
from app.external import short_id  # noqa: E402

RANKINGS = ("popularity", "hits", "no_prior", "callboard", "no_floor")
K = (1, 5, 10)


class _Frozen(datetime):
    cutoff: datetime = datetime.now(timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.cutoff


def quality(c: dict) -> float:
    """The production prior (recommend.py), recomputed from a candidate."""
    h = (c.get("metrics") or {}).get("h_index") or 0
    q = 0.25 + 0.75 * min(1.0, math.log1p(h) / math.log1p(250))
    if c.get("venue"):
        q = max(0.9, q) * rec.TIER_BOOST.get(c["venue"].get("tier"), 1.0)
    elif c["type"] == "other":
        q *= 0.6
    return q


async def candidates(work: dict, queries: list[str], catalogue: list[dict]) -> dict:
    cutoff = date.fromisoformat(work["date"]) - timedelta(days=1)
    title_key = norm(work["title"])

    async def patched(path: str, params: dict | None = None) -> dict:
        params = dict(params or {})
        if path == "/works":
            params["filter"] = params["filter"] + f",to_publication_date:{cutoff.isoformat()}"
            data = await oa.get(path, params)
            data = dict(data)
            data["results"] = [w for w in data.get("results") or []
                               if short_id(w.get("id")) != work["id"] and norm(w.get("title")) != title_key]
            return data
        return await oa.get(path, params)

    rec.openalex = patched
    rec.MIN_H_INDEX = 0
    rec.round = lambda x, n=None: x  # unrounded scores (the module's round() is only used for the output)
    _Frozen.cutoff = datetime(cutoff.year, cutoff.month, cutoff.day, 12, tzinfo=timezone.utc)
    rec.datetime = _Frozen
    return await rec.recommend(queries, None, cutoff.year - 6, False, 60, catalogue)


def rankings(cands: list[dict]) -> dict[str, list[dict]]:
    floor = [c for c in cands if c.get("venue") or ((c.get("metrics") or {}).get("h_index") or 0) >= 15]
    raw = lambda c: c["score"] / quality(c)  # proportional to the raw score
    h = lambda c: (c.get("metrics") or {}).get("h_index") or 0
    return {
        "callboard": sorted(floor, key=lambda c: (-c["score"], c["name"])),
        "no_prior": sorted(floor, key=lambda c: (-raw(c), c["name"])),
        "hits": sorted(floor, key=lambda c: (-c["hits"], -raw(c), c["name"])),
        "popularity": sorted(floor, key=lambda c: (-h(c), c["name"])),
        "no_floor": sorted(cands, key=lambda c: (-c["score"], c["name"])),
    }


def is_hit(c: dict, work: dict, venue_sources: dict[str, set], matcher: Matcher) -> bool:
    if work.get("venue"):  # Set A
        return c.get("venue_id") == work["venue"] or c["openalex_id"] in venue_sources.get(work["venue"], set())
    if c["openalex_id"] == work["source_id"]:
        return True
    if norm(c["name"]) and norm(c["name"]) == norm(work["source_name"]):
        return True
    true_venue = matcher.match(work["source_id"], [work["source_name"]], conference=work.get("source_type") == "conference")
    return bool(true_venue and c.get("venue_id") == true_venue)


def evaluate(work: dict, res: dict, venue_sources, matcher) -> dict:
    cands = res["candidates"]
    out = {"id": work["id"], "venue": work.get("venue"), "source_id": work["source_id"],
           "papers": res["total_papers"], "pool": len(cands),
           "in_pool": any(is_hit(c, work, venue_sources, matcher) for c in cands)}
    for name, ranked in rankings(cands).items():
        rank = next((i + 1 for i, c in enumerate(ranked) if is_hit(c, work, venue_sources, matcher)), None)
        out[name] = rank
    # why a miss is a miss (production ranking)
    if out["callboard"] and out["callboard"] <= 10:
        out["miss"] = None
    elif not out["in_pool"]:
        out["miss"] = "not retrieved"
    elif out["callboard"] is None:
        out["miss"] = "removed by the h-index floor"
    else:
        out["miss"] = "ranked below 10"
    return out


def metrics(rows: list[dict], ranking: str, macro_key: str | None) -> dict:
    def stat(rs):
        if not rs:
            return {}
        r = [x[ranking] for x in rs]
        m = {f"hit@{k}": float(np.mean([x is not None and x <= k for x in r])) for k in K}
        m["mrr@10"] = float(np.mean([1 / x if x and x <= 10 else 0 for x in r]))
        return m

    if macro_key:  # mean over venues of the per-venue means
        groups = defaultdict(list)
        for x in rows:
            groups[x[macro_key]].append(x)
        units = list(groups.values())
        agg = lambda us: {k: float(np.mean([stat(u)[k] for u in us])) for k in stat(us[0])}
    else:
        units = [[x] for x in rows]
        agg = lambda us: stat([x for u in us for x in u])
    point = agg(units)
    ci = {k: bootstrap(units, lambda us, k=k: agg(us)[k]) for k in point}
    return {"point": point, "ci": ci}


async def run_condition(cond: str, sets: dict, queries: dict, catalogue: list[dict]) -> dict:
    matcher = Matcher(catalogue)
    venue_sources = {vid: {s["id"] for s in srcs} for vid, srcs in sets["set_a"]["source_mapping"].items()}
    out = {}
    for set_name in ("set_a", "set_b"):
        rows, skipped = [], 0
        for w in sets[set_name]["works"]:
            qs = queries[cond].get(w["id"]) or []
            if not qs:
                skipped += 1
                continue
            res = await candidates(w, qs, catalogue)
            rows.append(evaluate(w, res, venue_sources, matcher))
        macro = "venue" if set_name == "set_a" else None
        out[set_name] = {
            "n": len(rows), "skipped_no_queries": skipped,
            "pool_recall": float(np.mean([r["in_pool"] for r in rows])) if rows else None,
            "pool_recall_ci": bootstrap([[r] for r in rows], lambda us: float(np.mean([u[0]["in_pool"] for u in us]))),
            "rankings": {r: metrics(rows, r, macro) for r in RANKINGS},
            "misses": {m: sum(1 for r in rows if r["miss"] == m) for m in
                       ("not retrieved", "removed by the h-index floor", "ranked below 10")},
            "paired_callboard_vs_hits_mrr": bootstrap(
                [[r] for r in rows],
                lambda us: float(np.mean([(1 / u[0]["callboard"] if u[0]["callboard"] and u[0]["callboard"] <= 10 else 0)
                                          - (1 / u[0]["hits"] if u[0]["hits"] and u[0]["hits"] <= 10 else 0) for u in us]))),
            "rows": rows,
        }
        print(f"{cond} {set_name}: n={len(rows)} pool recall {out[set_name]['pool_recall']:.2f} "
              + " ".join(f"{r}: H@10 {out[set_name]['rankings'][r]['point']['hit@10']:.2f}" for r in RANKINGS), flush=True)
    return out


def table(res: dict) -> str:
    names = {"popularity": "Popularity (h-index)", "hits": "Hit count", "no_prior": "Score without prior",
             "callboard": "Callboard score", "no_floor": "Callboard score without h-index floor"}
    lines = []
    for cond, r in res.items():
        a, b = r["set_a"], r["set_b"]
        lines += [f"### Queries: {cond} (Set A n = {a['n']} works, macro over venues; Set B n = {b['n']})", "",
                  "| Ranking | A: Hit@1 | A: Hit@5 | A: Hit@10 | A: MRR@10 | B: Hit@1 | B: Hit@5 | B: Hit@10 | B: MRR@10 |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name in RANKINGS:
            pa, pb = a["rankings"][name]["point"], b["rankings"][name]["point"]
            lines.append(f"| {names[name]} | " + " | ".join(f"{p[k]:.2f}" for p in (pa, pb)
                                                             for k in ("hit@1", "hit@5", "hit@10", "mrr@10")) + " |")
        lines.append(f"| Pool recall (upper bound) | | | {a['pool_recall']:.2f} | | | | {b['pool_recall']:.2f} | |")
        lines += ["", f"Misses (Callboard top 10), A: {a['misses']}; B: {b['misses']}.", ""]
    return "\n".join(lines)


async def main(conds: list[str]) -> None:
    sets = json.loads((RESULTS / "e2_testsets.json").read_text())
    queries = json.loads((RESULTS / "e2_queries.json").read_text())
    catalogue = yaml.safe_load((SEED / "venues.yaml").read_text())
    res = {c: await run_condition(c, sets, queries, catalogue) for c in conds}
    save("e2_recommendation.json", {**stamp(), "conditions": res, "openalex_spent": oa.SPENT,
                                    "cached_responses": "eval/cache/openalex"})
    md = "# E2: offline evaluation of venue recommendation\n\n" + table(res)
    (RESULTS / "e2_recommendation.md").write_text(md)
    print(md)
    print("OpenAlex:", oa.SPENT)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["title", "llm"]))
