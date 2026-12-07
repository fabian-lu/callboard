"""E2 queries, written once per test work and cached (results/e2_queries.json).

title: the title as one query (at most 200 characters).
llm:   the queries the assistant's default model writes for the find_venues tool when the paper is uploaded:
       the production system prompt (read from the web app's route), the production tool description, the
       paper as an "[Uploaded file: ...]" message and "Where should I submit this paper?", temperature 0.
       A pattern check rejects queries that name a catalogue venue or the true source; the model is asked
       again (at most twice), after that the offending queries are dropped. Both counts are reported.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import CACHE, RESULTS, ROOT, SEED, env_value, save, stamp  # noqa: E402

ROUTE = ROOT / "web/src/app/api/copilotkit/[[...slug]]/route.ts"
TOOL_DESC = ROOT / "web/src/components/assistant/assistant.tsx"
BASE = env_value("OLLAMA_BASE_URL", ROOT / ".env") or "https://ollama.com/v1"
MODEL = env_value("ASSISTANT_MODEL", ROOT / ".env") or "kimi-k3"
CACHE_F = CACHE / "e2_llm_queries.json"


def production_prompt() -> str:
    m = re.search(r"const PROMPT = `(.*?)`;", ROUTE.read_text(), re.S)
    return m[1]


def tool_description() -> str:
    m = re.search(r'name: "find_venues",\s*description:\s*"(.*?)",', TOOL_DESC.read_text(), re.S)
    return m[1]


def tool() -> dict:
    return {"type": "function", "function": {
        "name": "find_venues", "description": tool_description(),
        "parameters": {"type": "object", "required": ["queries"], "properties": {
            "queries": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 6},
            "kinds": {"type": "array", "items": {"type": "string", "enum": ["journal", "conference"]}},
            "open_access_only": {"type": "boolean"}}}}}


def forbidden_terms(catalogue: list[dict]) -> list[str]:
    terms = set()
    for v in catalogue:
        for t in (v.get("short"), v.get("name")):
            if t and len(t) >= 3:
                terms.add(t.lower())
    return sorted(terms)


def leaks(q: str, terms: list[str], source_name: str | None) -> bool:
    ql = q.lower()
    if source_name and len(source_name) > 4 and source_name.lower() in ql:
        return True
    return any(re.search(rf"\b{re.escape(t)}\b", ql) for t in terms)


async def ask(c: httpx.AsyncClient, key: str, work: dict, note: str = "") -> list[str]:
    paper = f"[Uploaded file: paper.txt]\nTitle: {work['title']}\n\nAbstract: {work['abstract'] or '(no abstract)'}"
    msgs = [{"role": "system", "content": production_prompt()},
            {"role": "user", "content": f"{paper}\n\nWhere should I submit this paper?{note}"}]
    for attempt in range(4):
        try:
            r = await c.post(f"{BASE}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json={
                "model": MODEL, "messages": msgs, "tools": [tool()], "tool_choice": "required", "temperature": 0})
            if r.status_code == 429 or r.status_code >= 500:
                await asyncio.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            for call in msg.get("tool_calls") or []:
                if call["function"]["name"] == "find_venues":
                    args = json.loads(call["function"]["arguments"] or "{}")
                    return [q.strip() for q in args.get("queries") or [] if isinstance(q, str) and q.strip()][:6]
            return []
        except (httpx.HTTPError, ValueError, KeyError):
            await asyncio.sleep(5 * (attempt + 1))
    return []


async def llm_queries(works: list[dict], catalogue: list[dict]) -> dict:
    key = env_value("OLLAMA_API_KEY", ROOT / ".env")
    if not key:
        raise SystemExit("OLLAMA_API_KEY missing")
    cache = json.loads(CACHE_F.read_text()) if CACHE_F.exists() else {}
    terms = forbidden_terms(catalogue)
    sem = asyncio.Semaphore(4)
    stats = {"regenerated": 0, "dropped_queries": 0, "empty": 0}

    async def one(c, w):
        if w["id"] in cache:
            return
        async with sem:
            qs = await ask(c, key, w)
            tries = 0
            while qs and any(leaks(q, terms, w.get("source_name")) for q in qs) and tries < 2:
                tries += 1
                stats["regenerated"] += 1
                qs = await ask(c, key, w, "\n(Describe the work itself; do not name conferences or journals in the queries.)")
            bad = [q for q in qs if leaks(q, terms, w.get("source_name"))]
            stats["dropped_queries"] += len(bad)
            qs = [q for q in qs if q not in bad]
            if not qs:
                stats["empty"] += 1
            cache[w["id"]] = qs
            CACHE_F.write_text(json.dumps(cache, indent=1))

    async with httpx.AsyncClient(timeout=180) as c:
        await asyncio.gather(*[one(c, w) for w in works])
    return {"queries": cache, "stats": stats}


def project_queries(works: list[dict], catalogue: list[dict]) -> dict[str, list[str]]:
    from app.projects import derive_queries

    terms = forbidden_terms(catalogue)
    out: dict[str, list[str]] = {}
    for w in works:
        raw = derive_queries(w["title"], w.get("abstract"))
        qs = [q for q in raw if not leaks(q, terms, w.get("source_name"))]
        out[w["id"]] = qs or [w["title"][:200]]
    return out


def main() -> None:
    no_llm = "--no-llm" in sys.argv
    sets = json.loads((RESULTS / "e2_testsets.json").read_text())
    works = sets["set_a"]["works"] + sets["set_b"]["works"]
    catalogue = yaml.safe_load((SEED / "venues.yaml").read_text())
    title = {w["id"]: [w["title"][:200]] for w in works}
    project = project_queries(works, catalogue)
    if no_llm:
        existing_llm = json.loads(CACHE_F.read_text()) if CACHE_F.exists() else {}
        save("e2_queries.json", {**stamp(), "model": None, "temperature": 0, "stats": {"mode": "no-llm"},
                                 "mean_llm_queries": 0.0, "title": title, "project": project, "llm": existing_llm})
        print(f"{len(works)} works; saved deterministic title and project queries (--no-llm).")
        return
    res = asyncio.run(llm_queries(works, catalogue))
    n = [len(q) for q in res["queries"].values()]
    save("e2_queries.json", {**stamp(), "model": MODEL, "temperature": 0, "stats": res["stats"],
                             "mean_llm_queries": sum(n) / max(1, len(n)), "title": title, "project": project,
                             "llm": res["queries"]})
    print(f"{len(works)} works; LLM queries: {res['stats']}, mean {sum(n) / max(1, len(n)):.2f} per work")


if __name__ == "__main__":
    main()
