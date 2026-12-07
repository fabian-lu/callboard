"""Unit and integration tests for Bayesian acceptance posteriors, review turnaround and paper projects."""
from __future__ import annotations

import math

import httpx
import respx
from conftest import JSON, signup
from fastapi.testclient import TestClient

from app import bayes
from app.main import app

OA = "api.openalex.org"


def test_beta_cdf_and_quantiles():
    # Beta(1, 1) is Uniform(0, 1)
    for p in (0.1, 0.25, 0.5, 0.8, 0.95):
        assert math.isclose(bayes.beta_cdf(p, 1.0, 1.0), p, abs_tol=1e-6)
        assert math.isclose(bayes.beta_quantile(p, 1.0, 1.0), p, abs_tol=1e-5)
    # Beta(2, 2) is symmetric around 0.5 with F(x) = 3x^2 - 2x^3
    for x in (0.2, 0.5, 0.7):
        assert math.isclose(bayes.beta_cdf(x, 2.0, 2.0), 3 * x**2 - 2 * x**3, abs_tol=1e-6)
    assert math.isclose(bayes.beta_quantile(0.5, 4.5, 4.5), 0.5, abs_tol=1e-5)
    # Asymmetric Beta(3, 9): q10 < mean (0.25) < q90
    q10 = bayes.beta_quantile(0.10, 3.0, 9.0)
    q90 = bayes.beta_quantile(0.90, 3.0, 9.0)
    assert 0.08 < q10 < 0.25 < q90 < 0.45


def test_prior_preservation_and_monotonicity():
    acl_like = {"id": "acl", "kind": "conference", "tier": "A*", "acceptance": {"rate": 0.189, "year": 2026}}
    neutral_rubric = {"rigour": 3.0, "novelty": 3.0, "empirical": 3.0, "clarity": 3.0}

    # Neutral fit (scope_fit=3.0, no OpenAlex bias) and neutral rubric must preserve the historical base rate 0.189
    neutral = bayes.posterior_estimate(acl_like, rubric=neutral_rubric, stage="submission_ready", scope_fit=3.0)
    assert neutral["prior_source"] == "historical"
    assert math.isclose(neutral["prior_mean"], 0.189, abs_tol=1e-4)
    assert math.isclose(neutral["mean"], 0.189, abs_tol=1e-3)

    # Strong manuscript + strong topical fit increases posterior mean; weak fit/quality lowers it
    strong_rubric = {"rigour": 4.7, "novelty": 4.5, "empirical": 4.6, "clarity": 4.5}
    weak_rubric = {"rigour": 2.0, "novelty": 2.0, "empirical": 1.8, "clarity": 2.2}
    strong = bayes.posterior_estimate(acl_like, raw_oa_score=7.0, hits=12, rubric=strong_rubric,
                                      stage="submission_ready", scope_fit=4.8)
    weak = bayes.posterior_estimate(acl_like, raw_oa_score=0.2, hits=1, rubric=weak_rubric,
                                    stage="draft", scope_fit=1.5)
    assert weak["mean"] < neutral["mean"] < strong["mean"] < 0.65


def test_epistemic_uncertainty_scaling():
    curated = {"id": "acl", "kind": "conference", "tier": "A*", "acceptance": {"rate": 0.20, "year": 2026}}
    uncurated_metrics = {"h_index": 210}

    p_curated = bayes.posterior_estimate(curated)
    p_uncurated = bayes.posterior_estimate(None, metrics=uncurated_metrics, typ="conference")
    width_curated = p_curated["ci80"][1] - p_curated["ci80"][0]
    width_uncurated = p_uncurated["ci80"][1] - p_uncurated["ci80"][0]
    assert p_uncurated["prior_source"] == "openalex_h_index"
    assert width_uncurated > width_curated

    # Idea stage with conflicting rubric scores has wider posterior interval than consistent submission-ready paper
    conflicted = {"rigour": 4.8, "novelty": 4.8, "empirical": 1.4, "clarity": 1.8}
    consistent = {"rigour": 3.3, "novelty": 3.2, "empirical": 3.3, "clarity": 3.2}
    p_idea = bayes.posterior_estimate(curated, rubric=conflicted, stage="idea")
    p_ready = bayes.posterior_estimate(curated, rubric=consistent, stage="submission_ready")
    assert (p_idea["ci80"][1] - p_idea["ci80"][0]) > (p_ready["ci80"][1] - p_ready["ci80"][0])


def test_turnaround_derived_on_venues(client):
    acl = client.get("/api/venues/acl").json()
    assert acl["turnaround_resolved"] is not None
    assert acl["turnaround_resolved"]["source"] == "edition"
    assert 40 <= acl["turnaround_resolved"]["days"] <= 140

    tacl = client.get("/api/venues/tacl").json()
    assert tacl["turnaround_resolved"] is not None
    assert tacl["turnaround_resolved"]["source"] == "venue"
    assert tacl["turnaround_resolved"]["days"] == 60


def test_projects_crud_discovery_and_isolation(user_client):
    c = user_client
    assert c.get("/api/me/projects").json() == []

    # Create project seeded with two catalogue venues
    r = c.post("/api/me/projects", json={
        "title": "Agent-Assisted Venue Recommendation from Scholarly Metadata",
        "abstract": "We present a web system that recommends academic publication venues from OpenAlex works and tracks conference deadlines.",
        "stage": "draft",
        "venue_ids": ["acl", "tacl"],
    })
    assert r.status_code == 201, r.text
    proj = r.json()
    pid = proj["id"]
    assert len(proj["queries"]) >= 1
    assert {x["venue_id"] for x in proj["candidates"]} == {"acl", "tacl"}
    assert all("posterior" in x and len(x["posterior"]["ci80"]) == 2 for x in proj["candidates"])
    # Sequential strategy: ACL (dated conference) -> TACL (rolling journal) should produce a valid pathway
    assert len(proj["pathways"]) >= 1
    plan = proj["pathways"][0]
    assert plan["cumulative_prob"] > plan["step1_prob"]

    # Another user cannot read or modify this project
    bob = TestClient(app)
    signup(bob, email="bob@hsbi.de", name="Bob")
    assert bob.get(f"/api/me/projects/{pid}").status_code == 404
    assert bob.patch(f"/api/me/projects/{pid}", json={"stage": "idea"}).status_code == 404
    assert bob.get("/api/me/projects").json() == []

    # Annotate ACL with assistant scope_fit + strategy_role, then run OpenAlex discovery and verify merge
    r = c.put(f"/api/me/projects/{pid}/candidates/acl", json={
        "scope_fit": 4.5,
        "strategy_role": "ambitious",
        "note": "Strong NLP tool paper fit",
    })
    assert r.status_code == 200

    acl_oa = {"id": "https://openalex.org/S100", "display_name": "Annual Meeting of the Association for Computational Linguistics",
              "type": "conference", "is_oa": True}
    emnlp_oa = {"id": "https://openalex.org/S101", "display_name": "Conference on Empirical Methods in Natural Language Processing",
                "type": "conference", "is_oa": True}
    works_body = {"results": [
        {"id": "https://openalex.org/W1", "title": "Scholarly Venue Recommender", "publication_year": 2025,
         "cited_by_count": 22, "doi": "https://doi.org/10.1/1", "primary_location": {"source": acl_oa}},
        {"id": "https://openalex.org/W2", "title": "Citation Metadata Search", "publication_year": 2025,
         "cited_by_count": 15, "doi": "https://doi.org/10.1/2", "primary_location": {"source": emnlp_oa}},
    ]}
    sources_body = {"results": [
        {**acl_oa, "works_count": 9000, "summary_stats": {"h_index": 290, "2yr_mean_citedness": 5.2}},
        {**emnlp_oa, "works_count": 8500, "summary_stats": {"h_index": 260, "2yr_mean_citedness": 4.9}},
    ]}
    with respx.mock:
        respx.get(host=OA, path="/works").mock(return_value=httpx.Response(200, json=works_body))
        respx.get(host=OA, path="/sources").mock(return_value=httpx.Response(200, json=sources_body))
        r = c.post(f"/api/me/projects/{pid}/discover", json={"queries": ["scholarly venue recommendation"]})
    assert r.status_code == 200, r.text
    proj = r.json()
    vids = [x["venue_id"] for x in proj["candidates"]]
    assert vids.count("acl") == 1  # merged cleanly, no duplicate ACL
    assert "emnlp" in vids and "tacl" in vids
    acl_cand = next(x for x in proj["candidates"] if x["venue_id"] == "acl")
    assert acl_cand["strategy_role"] == "ambitious" and acl_cand["scope_fit"] == 4.5 and acl_cand["hits"] == 1

    # Patch rubric + weights and verify posterior updates
    before_mean = acl_cand["posterior"]["mean"]
    r = c.patch(f"/api/me/projects/{pid}", json={
        "stage": "submission_ready",
        "rubric": {"rigour": 4.6, "novelty": 4.4, "empirical": 4.5, "clarity": 4.7,
                   "assessed_by": "assistant", "note": "Thorough evaluation."},
        "weights": {"prestige": 0.6, "acceptance": 0.25, "speed": 0.15},
    })
    assert r.status_code == 200
    after_cand = next(x for x in r.json()["candidates"] if x["venue_id"] == "acl")
    assert after_cand["posterior"]["mean"] > before_mean

    # Remove candidate and delete project
    r = c.request("DELETE", f"/api/me/projects/{pid}/candidates/emnlp", headers=JSON)
    assert r.status_code == 200 and "emnlp" not in [x["venue_id"] for x in r.json()["candidates"]]
    assert c.request("DELETE", f"/api/me/projects/{pid}", headers=JSON).status_code == 200
    assert c.get("/api/me/projects").json() == []


def test_no_catalogue_multiplier_and_backlog_lifecycle(user_client):
    """Equal topical fit + equal h-index gives identical score inside or outside the catalogue;
    discovered venues enter `backlog` without spending tasks until followed, then promote to `proposed` -> `curated`."""
    from conftest import HERMES

    c = user_client
    acl_src = {"id": "https://openalex.org/S100", "display_name": "Annual Meeting of the Association for Computational Linguistics",
               "type": "conference", "is_oa": True}
    ext_src = {"id": "https://openalex.org/S999", "display_name": "International Journal of Novel Retrieval Systems (IJNRS)",
               "type": "journal", "is_oa": True}
    # Give both sources the exact same rank/year/citation by putting them in two parallel queries at rank 0
    page_q1 = {"results": [{"id": "https://openalex.org/W10", "title": "P1", "publication_year": 2025,
                            "cited_by_count": 20, "doi": "https://doi.org/10.1/10", "primary_location": {"source": acl_src}}]}
    page_q2 = {"results": [{"id": "https://openalex.org/W20", "title": "P2", "publication_year": 2025,
                            "cited_by_count": 20, "doi": "https://doi.org/10.1/20", "primary_location": {"source": ext_src}}]}
    sources_res = {"results": [
        {**acl_src, "works_count": 5000, "summary_stats": {"h_index": 200, "2yr_mean_citedness": 4.0}},
        {**ext_src, "works_count": 5000, "summary_stats": {"h_index": 200, "2yr_mean_citedness": 4.0},
         "homepage_url": "https://ijnrs.example.org"},
    ]}
    with respx.mock:
        respx.get(host=OA, path="/works").mock(side_effect=[
            httpx.Response(200, json=page_q1),
            httpx.Response(200, json=page_q2),
        ])
        respx.get(host=OA, path="/sources").mock(return_value=httpx.Response(200, json=sources_res))
        r = c.post("/api/recommend", json={"queries": ["q one", "q two"]})
    assert r.status_code == 200, r.text
    cands = {x["openalex_id"]: x for x in r.json()["candidates"]}
    # Both got identical raw topical fit and identical h-index=200 -> exact same score 1.0 (no A* catalogue boost!)
    assert cands["S100"]["score"] == 1.0 and cands["S999"]["score"] == 1.0

    # S999 was passively added to the shared backlog with ZERO open Hermes tasks
    assert cands["S999"]["venue_id"] == "ijnrs"
    assert cands["S999"]["venue"]["review_status"] == "backlog"
    anon = TestClient(app)
    assert anon.get("/api/maint/tasks?status=open", headers=HERMES).json() == []

    # Following the backlog venue promotes it to `proposed` and queues `research_venue` for Hermes
    assert c.put("/api/me/board/ijnrs", json={"status": "following"}).status_code == 200
    assert c.get("/api/venues/ijnrs").json()["review_status"] == "proposed"
    open_tasks = anon.get("/api/maint/tasks?status=open", headers=HERMES).json()
    assert len(open_tasks) == 1 and open_tasks[0]["kind"] == "research_venue" and open_tasks[0]["venue_id"] == "ijnrs"

    # Once Hermes patches the researched scope, it transitions automatically to `curated`
    r = anon.patch("/api/venues/ijnrs", headers=HERMES, json={
        "summary": "Peer-reviewed journal on retrieval systems.",
        "scope": "Covers indexing, ranking and evaluation of retrieval systems.",
        "reason": "researched official homepage",
    })
    assert r.status_code == 200 and r.json()["review_status"] == "curated"


def test_scholar_and_cross_platform_author_resolver(user_client):
    c = user_client
    scholar_html = """
    <html><head><title>Fabian Lukassen - Google Scholar</title></head>
    <body>
      <div id="gsc_prf_in">Fabian Lukassen</div>
      <div class="gsc_prf_il">Georg-August-Universität Göttingen / HSBI</div>
      <a class="gsc_a_at">Callboard: Agent-Assisted Venue Recommendation</a>
    </body></html>
    """
    oa_works_match = {"results": [{
        "id": "https://openalex.org/W900",
        "title": "Callboard: Agent-Assisted Venue Recommendation",
        "publication_year": 2026,
        "authorships": [{
            "author": {"id": "https://openalex.org/A5099", "display_name": "Fabian Lukassen",
                       "orcid": "https://orcid.org/0009-0003-5073-5574"},
            "institutions": [{"display_name": "Hochschule Bielefeld"}],
        }],
    }]}
    oa_authors = {"results": [{
        "id": "https://openalex.org/A5099",
        "orcid": "https://orcid.org/0009-0003-5073-5574",
        "display_name": "Fabian Lukassen",
        "works_count": 6,
        "cited_by_count": 42,
        "last_known_institutions": [{"display_name": "Georg-August-Universität Göttingen"}],
    }]}
    s2_authors = {"data": [{
        "authorId": "22889900",
        "name": "Fabian Lukassen",
        "affiliations": ["HSBI"],
        "paperCount": 6,
        "citationCount": 44,
        "externalIds": {"ORCID": "0009-0003-5073-5574"},
        "papers": [{"title": "Callboard: Agent-Assisted Venue Recommendation", "year": 2026}],
    }]}

    with respx.mock:
        respx.get(host="scholar.google.com", path="/citations").mock(return_value=httpx.Response(200, text=scholar_html))
        respx.get(host="pub.orcid.org", path="/v3.0/expanded-search/").mock(
            return_value=httpx.Response(200, json={"expanded-result": []})
        )
        respx.get(host=OA, path="/works").mock(return_value=httpx.Response(200, json=oa_works_match))
        respx.get(host=OA, path="/authors").mock(return_value=httpx.Response(200, json=oa_authors))
        respx.get(host="api.semanticscholar.org", path="/graph/v1/author/search").mock(
            return_value=httpx.Response(200, json=s2_authors)
        )
        r = c.post("/api/me/profile/resolve-author", json={
            "google_scholar_url": "https://scholar.google.de/citations?user= TestUser1234 ".replace(" ", ""),
        })
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["scholar_parsed"] is True and len(res["candidates"]) >= 1
    top = res["candidates"][0]
    assert top["name"] == "Fabian Lukassen" and top["confidence"] == "high"
    assert top["links"] == {
        "orcid": "0009-0003-5073-5574",
        "openalex": "A5099",
        "semantic_scholar": "22889900",
        "google_scholar": "https://scholar.google.com/citations?user=TestUser1234",
    }

    # Confirming & importing links all four accounts and imports publications
    with respx.mock:
        respx.get(host=OA, path="/authors/A5099").mock(return_value=httpx.Response(200, json=oa_authors["results"][0]))
        respx.get(host=OA, path="/works").mock(return_value=httpx.Response(200, json={"results": [
            {"id": "https://openalex.org/W900", "title": "Callboard: Agent-Assisted Venue Recommendation",
             "publication_year": 2026, "doi": "https://doi.org/10.1/cb", "primary_location": None, "topics": []},
        ]}))
        respx.get(host="api.semanticscholar.org", path="/graph/v1/author/22889900/papers").mock(
            return_value=httpx.Response(200, json={"data": []})
        )
        imp = c.post("/api/me/profile/import", json={
            "openalex_id": top["links"]["openalex"],
            "orcid": top["links"]["orcid"],
            "semantic_scholar_id": top["links"]["semantic_scholar"],
            "google_scholar_url": top["links"]["google_scholar"],
        })
    assert imp.status_code == 200, imp.text
    prof = imp.json()
    assert prof["links"]["orcid"] == "0009-0003-5073-5574"
    assert prof["links"]["openalex"] == "A5099"
    assert prof["links"]["semantic_scholar"] == "22889900"
    assert prof["links"]["google_scholar"] == "https://scholar.google.com/citations?user=TestUser1234"
    assert len(prof["publications"]) == 1


def test_fetch_paper_arxiv_and_ssrf_guard(user_client):
    c = user_client
    # SSRF guard blocks localhost/internal hosts
    assert c.post("/api/me/fetch-paper", json={"url": "http://127.0.0.1:8000/healthz"}).status_code == 400

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Bayesian Venue Selection for Scholarly Publishing</title>
        <summary>We study decision-theoretic publication planning with open metadata.</summary>
        <published>2026-01-14T00:00:00Z</published>
        <author><name>Fabian Lukassen</name></author>
        <author><name>Christoph Weisser</name></author>
      </entry>
    </feed>"""
    with respx.mock:
        respx.get(host="export.arxiv.org", path="/api/query").mock(return_value=httpx.Response(200, text=atom_xml))
        respx.get(host="arxiv.org", path="/pdf/2601.02957.pdf").mock(return_value=httpx.Response(404))
        r = c.post("/api/me/fetch-paper", json={"url": "https://arxiv.org/pdf/2601.02957"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "arxiv"
    assert body["title"] == "Bayesian Venue Selection for Scholarly Publishing"
    assert body["year"] == 2026 and "Fabian Lukassen" in body["authors"]
    assert "decision-theoretic" in body["abstract"]


def test_hermes_web_research_delegation(user_client):
    from conftest import HERMES

    c = user_client
    r = c.post("/api/hermes/delegate", json={
        "venue_id": "acl",
        "question": "Check whether ACL 2027 has announced a system demonstrations page limit.",
    })
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert r.json()["kind"] == "web_research" and r.json()["status"] == "open"

    # Another user cannot view this task
    bob = TestClient(app)
    signup(bob, email="bob@hsbi.de", name="Bob")
    assert bob.get(f"/api/me/tasks/{tid}").status_code == 404

    # Hermes completes the task with a cited answer
    anon = TestClient(app)
    open_tasks = anon.get("/api/maint/tasks?status=open", headers=HERMES).json()
    assert any(t["id"] == tid and t["kind"] == "web_research" for t in open_tasks)
    fin = anon.post(f"/api/maint/tasks/{tid}", headers=HERMES, json={
        "status": "done",
        "result": "ACL 2027 demo papers allow 6 pages plus unlimited references (https://2027.aclweb.org/).",
    })
    assert fin.status_code == 200
    polled = c.get(f"/api/me/tasks/{tid}").json()
    assert polled["status"] == "done" and "6 pages" in polled["result"]


def test_user_and_hermes_llm_router(user_client, admin_client):
    from conftest import HERMES

    c = user_client
    fake_secret = "test-only-placeholder-1234"

    # Default state
    init = c.get("/api/me/llm").json()
    assert init["mode"] == "default" and init["has_key"] is False

    # Configure custom OpenRouter endpoint; verify secret is masked everywhere
    saved = c.put("/api/me/llm", json={
        "mode": "custom",
        "provider_label": "openrouter",
        "base_url": "https://openrouter.ai/api/v1/chat/completions",
        "api_key": fake_secret,
        "model": "anthropic/claude-sonnet-4.5",
    })
    assert saved.status_code == 200, saved.text
    sjson = saved.json()
    assert sjson["base_url"] == "https://openrouter.ai/api/v1"
    assert sjson["has_key"] is True and fake_secret not in saved.text
    assert fake_secret not in c.get("/api/me/llm").text
    assert fake_secret not in c.get("/api/me/profile").text

    # Proxy forwards to user's custom endpoint with forced model and Bearer header
    with respx.mock:
        route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={"id": "cmpl-1", "choices": [{"message": {"role": "assistant", "content": "hi"}}]})
        )
        pr = c.post("/api/me/llm-proxy/v1/chat/completions", json={"model": "ignored", "messages": [{"role": "user", "content": "hello"}]})
        assert pr.status_code == 200
        sent = __import__("json").loads(route.calls[0].request.content)
        assert sent["model"] == "anthropic/claude-sonnet-4.5"
        assert route.calls[0].request.headers["authorization"] == f"Bearer {fake_secret}"

    # Regular user cannot touch Hermes global LLM config; admin can switch Hermes live
    assert c.get("/api/admin/hermes-llm").status_code == 403
    assert c.put("/api/admin/hermes-llm", json={"mode": "default", "model": "glm-5.3"}).status_code == 403

    adm_set = admin_client.put("/api/admin/hermes-llm", json={
        "mode": "custom",
        "provider_label": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key": fake_secret,
        "model": "gemini-2.5-pro",
    })
    assert adm_set.status_code == 200 and fake_secret not in adm_set.text
    assert c.get("/api/hermes/llm-status").json()["model"] == "gemini-2.5-pro"

    anon = TestClient(app)
    assert anon.post("/api/maint/llm-proxy/v1/chat/completions", json={"messages": []}).status_code == 401
    with respx.mock:
        hroute = respx.post("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions").mock(
            return_value=httpx.Response(200, json={"id": "cmpl-2", "choices": [{"message": {"role": "assistant", "content": "[SILENT]"}}]})
        )
        hr = anon.post("/api/maint/llm-proxy/v1/chat/completions", headers=HERMES,
                       json={"model": "kimi-k3", "messages": [{"role": "user", "content": "work queue"}]})
        assert hr.status_code == 200
        hsent = __import__("json").loads(hroute.calls[0].request.content)
        assert hsent["model"] == "gemini-2.5-pro"


def test_saved_llm_keys_never_go_to_another_base_url(user_client, admin_client):
    """A saved key (or the deployment's OLLAMA_API_KEY) is only sent to the URL it belongs to (#7)."""
    from app.config import settings

    c = user_client
    r = c.put("/api/me/llm", json={"mode": "custom", "base_url": "https://api.openai.com/v1",
                                   "api_key": "sk-user-openai-1234", "model": "gpt-4.1"})
    assert r.status_code == 200 and r.json()["has_key"] is True
    # same endpoint (spelled differently): the saved key is kept
    r = c.put("/api/me/llm", json={"mode": "custom", "base_url": "https://API.openai.com/v1/", "model": "gpt-4.1-mini"})
    assert r.status_code == 200 and r.json()["has_key"] is True
    with respx.mock:
        same = respx.get("https://api.openai.com/v1/models").mock(return_value=httpx.Response(200, json={"data": []}))
        other = respx.get("https://other-gateway.example/v1/models").mock(return_value=httpx.Response(200, json={"data": []}))
        assert c.post("/api/me/llm/models", json={}).status_code == 200
        assert same.calls.last.request.headers["authorization"] == "Bearer sk-user-openai-1234"
        assert c.post("/api/me/llm/models", json={"base_url": "https://other-gateway.example/v1"}).status_code == 200
        assert "authorization" not in other.calls.last.request.headers
    # a new endpoint without a key is refused instead of inheriting the old key
    r = c.put("/api/me/llm", json={"mode": "custom", "base_url": "https://other-gateway.example/v1", "model": "m"})
    assert r.status_code == 400 and "API key" in r.json()["detail"]
    assert c.get("/api/me/llm").json()["base_url"].lower() == "https://api.openai.com/v1"  # unchanged
    # switching to the deployment models keeps the custom settings (and their key) for later
    assert c.put("/api/me/llm", json={"mode": "default"}).json()["has_key"] is True

    old_env_key = settings.ollama_api_key
    settings.ollama_api_key = "deployment-ollama-key"
    try:
        with respx.mock:
            own = respx.get(f"{settings.hermes_base_url.rstrip('/')}/models").mock(
                return_value=httpx.Response(200, json={"data": [{"id": "kimi-k3"}]}))
            third = respx.get("https://third-party.example/v1/models").mock(
                return_value=httpx.Response(200, json={"data": []}))
            assert admin_client.post("/api/admin/hermes-llm/models", json={}).status_code == 200
            assert own.calls.last.request.headers["authorization"] == "Bearer deployment-ollama-key"
            r = admin_client.post("/api/admin/hermes-llm/models", json={"base_url": "https://third-party.example/v1"})
            assert r.status_code == 200 and "authorization" not in third.calls.last.request.headers
    finally:
        settings.ollama_api_key = old_env_key

    r = admin_client.put("/api/admin/hermes-llm", json={"mode": "custom", "base_url": "https://openrouter.ai/api/v1",
                                                        "api_key": "sk-or-hermes-5678", "model": "x/y"})
    assert r.status_code == 200 and r.json()["has_key"] is True
    r = admin_client.put("/api/admin/hermes-llm", json={"mode": "custom", "base_url": "https://api.groq.com/openai/v1",
                                                        "model": "llama"})
    assert r.status_code == 400
    r = admin_client.put("/api/admin/hermes-llm", json={"mode": "custom", "base_url": "https://openrouter.ai/api/v1",
                                                        "model": "x/z"})
    assert r.status_code == 200 and r.json()["has_key"] is True and r.json()["model"] == "x/z"
