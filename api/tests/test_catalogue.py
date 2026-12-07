"""Seeding, v1 catalogue reads/enrich, catalogue write permissions, v1 SQLite import."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

from conftest import HERMES, JSON, SEED_VENUES, signup
from fastapi.testclient import TestClient

from app import db, seed
from app.config import settings
from app.main import app


def test_seed_loaded(client):
    venues = client.get("/api/venues").json()
    assert len(venues) == SEED_VENUES
    acl = next(v for v in venues if v["id"] == "acl")
    # metrics.yaml merged, new v2 fields defaulted
    assert acl["h5"] and acl["acceptance"]["rate"] > 0
    assert acl["review_status"] == "curated" and acl["added_by"] == "seed" and acl["issn"] == []
    assert "openalex_id" in acl and "my" not in acl
    changes = client.get("/api/changes").json()
    assert changes[0]["action"] == "seed" and changes[0]["ts"].endswith("Z")


def test_enrich_shape(client):
    acl = client.get("/api/venues/acl").json()
    assert {"editions", "last_event", "next_event", "next_deadline"} <= set(acl)
    ed = acl["editions"][0]
    assert {"updated_at", "updated_by", "checked_at", "checked_by"} <= set(ed)
    d = ed["dates"][0]
    assert d["due_utc"].endswith("Z") and "submission" in d and d["label"]
    # AoE 23:59 -> next day 11:59 UTC
    arr = next(x for x in ed["dates"] if x["kind"] == "arr")
    assert arr["due_utc"].endswith("T11:59:00Z")
    assert client.get("/api/venues/nope").status_code == 404


def test_review_queue_and_calendar(client):
    q = client.get("/api/review-queue")
    assert q.status_code == 200 and isinstance(q.json(), list)
    r = client.get("/calendar.ics?venues=acl,emnlp")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "BEGIN:VCALENDAR" in r.text and "ACL 20" in r.text


def _conference(admin_c: TestClient, vid: str, status: str) -> int:
    """A test conference with one upcoming edition whose dates are all `status`; returns the edition's year."""
    soon = date.today() + timedelta(days=60)
    body = {"id": vid, "short": vid.upper(), "name": f"Conference {vid}", "kind": "conference", "areas": ["ml"],
            "tier": "B", "summary": "s", "scope": "s", "submission": "s", "url": "https://example.org"}
    assert admin_c.post("/api/venues", json=body).status_code == 201
    ed = {"start": (soon + timedelta(days=90)).isoformat(), "location": "Bielefeld, Germany", "status": status,
          "dates": [{"kind": "paper", "date": soon.isoformat(), "status": status}]}
    assert admin_c.put(f"/api/venues/{vid}/editions/{soon.year}", json=ed).status_code == 200
    return soon.year


def _checked_hours_ago(vid: str, year: int, hours: float) -> None:
    with db.engine.begin() as conn:
        conn.execute(db.editions.update().where(db.editions.c.venue_id == vid, db.editions.c.year == year)
                     .values(checked_at=db.utcnow() - timedelta(hours=hours)))


def test_review_queue_followed_only(client):
    every = {i["venue"] for i in client.get("/api/review-queue").json()}
    assert {"acl", "emnlp", "icml"} <= every  # conferences are always in the full queue (with or without a year)
    # which venues people follow is not public
    assert client.get("/api/review-queue", params={"followed": True}).status_code == 401
    assert client.get("/api/review-queue", params={"followed": True}, headers=HERMES).json() == []  # nobody follows

    ada = signup(client)
    client.put("/api/me/board/acl", json={"status": "following"})
    client.put("/api/me/board/emnlp", json={"status": "hidden"})
    client.put("/api/me/board/jmlr", json={"status": "following"})  # journals are never in the queue
    bob = TestClient(app)
    bob_user = signup(bob, email="bob@hsbi.de", name="Bob")
    bob.put("/api/me/board/acl", json={"status": "following"})
    bob.put("/api/me/board/icml", json={"status": "following"})
    assert client.get("/api/review-queue", params={"followed": True}).status_code == 403  # a plain user

    r = client.get("/api/review-queue", params={"followed": True}, headers=HERMES)
    assert r.status_code == 200
    items = r.json()
    assert {i["venue"] for i in items} == {"acl", "icml"}  # followed; emnlp (hidden) and the rest are not
    full = [i for i in client.get("/api/review-queue").json() if i["venue"] in ("acl", "icml")]
    assert items == full  # same entries as in the full queue, once each although two users follow ACL
    for u in (ada, bob_user):
        for secret in (u["id"], u["email"], u["name"]):
            assert secret not in r.text
    assert all(set(i) <= {"venue", "year", "soonest", "checked_at", "issues", "url", "source"} for i in items)


def test_review_queue_followed_due_rule(client, admin_client):
    """An edition of a followed venue is due when it wasn't checked within the shortest interval of its followers."""
    year = _conference(admin_client, "both", "confirmed")
    _conference(admin_client, "lonely", "estimated")  # followed by nobody
    ada = signup(client)
    assert client.patch("/api/me", json={"check_days": 7}).json()["check_days"] == 7
    client.put("/api/me/board/both", json={"status": "following"})
    bob = TestClient(app)
    bob_user = signup(bob, email="bob@hsbi.de", name="Bob")
    assert bob.patch("/api/me", json={"check_days": 1}).json()["check_days"] == 1
    bob.put("/api/me/board/both", json={"status": "following"})

    def due() -> set[str]:
        r = client.get("/api/review-queue", params={"followed": True}, headers=HERMES)
        assert r.status_code == 200, r.text
        for u in (ada, bob_user):
            for secret in (u["id"], u["email"], u["name"]):
                assert secret not in r.text
        assert all("check_days" not in i and "interval" not in i for i in r.json())
        return {i["venue"] for i in r.json() if i["year"] is not None}

    assert due() == set()  # checked just now (the PUT)
    _checked_hours_ago("both", year, 12)
    assert due() == set()
    _checked_hours_ago("both", year, 24)  # one day: due for Bob's interval, although Ada's is 7 days
    assert due() == {"both"}
    _checked_hours_ago("both", year, 22)  # a daily run that started a little earlier than yesterday's still sees it
    assert due() == {"both"}
    bob.put("/api/me/board/both", json={"status": "hidden"})  # now only Ada (7 days) follows it
    assert due() == set()
    _checked_hours_ago("both", year, 8 * 24)
    assert due() == {"both"}
    # the venue nobody follows is never in the followed queue, however long ago it was checked
    _checked_hours_ago("lonely", year, 400 * 24)
    assert "lonely" not in due()
    assert "lonely" in {i["venue"] for i in client.get("/api/review-queue").json()}


def test_lifespan_seeds_empty_db():
    db.truncate_all()
    with TestClient(app) as c:
        assert len(c.get("/api/venues").json()) == SEED_VENUES
        assert c.get("/healthz").json() == {"ok": True}


def test_writes_need_admin_or_maintainer(client):
    patch = {"summary": "New summary.", "reason": "test"}
    assert client.patch("/api/venues/acl", json=patch).status_code == 401
    assert client.patch("/api/venues/acl", json=patch, headers={"Authorization": "Bearer wrong"}).status_code == 401
    signup(client)
    assert client.patch("/api/venues/acl", json=patch).status_code == 403
    assert client.post("/api/roll-forward", json={}).status_code == 403
    r = client.patch("/api/venues/acl", json=patch, headers=HERMES)
    assert r.status_code == 200 and r.json()["summary"] == "New summary."
    assert client.get("/api/changes").json()[0]["actor"] == "hermes"


def test_admin_cookie_can_write(admin_client):
    body = {"id": "testconf", "short": "TC", "name": "Test Conference", "kind": "conference", "areas": ["ml"],
            "tier": "B", "summary": "s", "scope": "s", "submission": "s", "url": "https://example.org",
            "openalex_id": "https://openalex.org/S42"}
    r = admin_client.post("/api/venues", json=body)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["openalex_id"] == "S42" and v["review_status"] == "curated" and v["added_by"]
    assert admin_client.get("/api/changes").json()[0]["actor"] == "boss"
    ed = {"start": "2031-06-01", "end": "2031-06-03", "status": "estimated",
          "dates": [{"kind": "paper", "date": "2031-01-15", "status": "estimated"}]}
    r = admin_client.put("/api/venues/testconf/editions/2031", json=ed)
    assert r.status_code == 200 and r.json()["dates"][0]["submission"] is True
    r = admin_client.patch("/api/venues/testconf/editions/2031",
                           json={"dates": [{"kind": "paper", "date": "2031-01-20", "status": "confirmed"}]})
    assert r.status_code == 200 and r.json()["dates"][0]["date"] == "2031-01-20"
    assert "paper" in " ".join(admin_client.get("/api/changes").json()[0]["lines"]).lower()
    assert admin_client.post("/api/venues/testconf/editions/2031/verify", json={"source": "x"}).status_code == 200
    assert admin_client.delete("/api/venues/testconf/editions/2031", headers=JSON).status_code == 200
    assert admin_client.delete("/api/venues/testconf", headers=JSON).status_code == 200
    assert admin_client.get("/api/venues/testconf").status_code == 404


def test_maintainer_venue_patch_validation(client):
    r = client.patch("/api/venues/acl", json={"tier": "Z"}, headers=HERMES)
    assert r.status_code == 422
    r = client.patch("/api/venues/acl", json={"review_status": "proposed", "issn": ["1234-5678"]}, headers=HERMES)
    assert r.status_code == 200 and r.json()["issn"] == ["1234-5678"]


def test_roll_forward_endpoint(client):
    r = client.post("/api/roll-forward", headers=HERMES)
    assert r.status_code == 200 and isinstance(r.json()["projected"], list)


def test_projection_notes_name_the_years_shifted():
    from datetime import datetime, timezone

    from app import core
    eds = [{"year": 2022, "start": "2022-07-10", "dates": [{"kind": "paper", "date": "2022-01-20", "status": "confirmed"}]}]
    assert core.projection_source(eds)["year"] == 2022
    assert core.projection_source([{"year": 2023, "dates": [{"kind": "notification", "date": "2023-05-01"}]}]) is None
    cand = core.projection_needed({"id": "x", "kind": "conference"}, eds, datetime(2024, 3, 1, tzinfo=timezone.utc))
    assert cand["year"] == 2025  # 2023 and 2024 would already be past
    assert "from the 2022 edition (same weekday, three years later)" in cand["notes"]
    assert "(same weekday, one year later)" in core.project_edition(eds[0])["notes"]


def test_roll_forward_logs_the_real_source_edition(client):
    """Stale data is projected 2 years ahead; the change log must name the edition it came from (#4)."""
    deadline = date.today() + timedelta(days=10)
    src_year = deadline.year - 2
    src_date = date(src_year, deadline.month, min(deadline.day, 28))
    body = {"id": "stale", "short": "STALE", "name": "Conference stale", "kind": "conference", "areas": ["ml"],
            "tier": "B", "summary": "s", "scope": "s", "submission": "s", "url": "https://example.org"}
    assert client.post("/api/venues", json=body, headers=HERMES).status_code == 201
    ed = {"start": (src_date + timedelta(days=120)).isoformat(), "status": "estimated",
          "dates": [{"kind": "paper", "date": src_date.isoformat(), "status": "estimated"}]}
    assert client.put(f"/api/venues/stale/editions/{src_year}", json=ed, headers=HERMES).status_code == 200

    assert f"stale/{src_year + 2}" in client.post("/api/roll-forward", headers=HERMES).json()["projected"]
    log = next(c for c in client.get("/api/changes").json() if c["target"] == f"stale/{src_year + 2}")
    assert log["actor"] == "auto" and log["lines"][0] == f"projected from {src_year}"
    projected = next(e for e in client.get("/api/venues/stale").json()["editions"] if e["year"] == src_year + 2)
    assert f"from the {src_year} edition (same weekday, two years later)" in projected["notes"]


V1_SCHEMA = """
CREATE TABLE venues (id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL);
CREATE TABLE editions (venue_id TEXT NOT NULL, year INTEGER NOT NULL, data TEXT NOT NULL,
    updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, checked_at TEXT, checked_by TEXT, PRIMARY KEY (venue_id, year));
CREATE TABLE changes (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL, lines TEXT NOT NULL, source TEXT, reason TEXT);
"""


def test_import_v1_sqlite(tmp_path, client):
    path = tmp_path / "venues.db"
    con = sqlite3.connect(path)
    con.executescript(V1_SCHEMA)
    venue = {"id": "oldconf", "short": "OC", "name": "Old Conference", "kind": "conference", "areas": ["nlp"],
             "tier": "A", "summary": "s", "scope": "s", "submission": "s", "url": "https://old.example", "auto_roll": True}
    edition = {"year": 2030, "start": "2030-05-01", "end": "2030-05-03", "status": "confirmed", "location": None,
               "url": None, "source": None, "notes": None,
               "dates": [{"kind": "paper", "label": None, "date": "2030-01-10", "time": None, "tz": "AoE", "status": "confirmed"}]}
    con.execute("INSERT INTO venues VALUES (?,?,?,?)", ("oldconf", json.dumps(venue), "2026-01-01T10:00:00Z", "hermes"))
    con.execute("INSERT INTO editions VALUES (?,?,?,?,?,?,?)", ("oldconf", 2030, json.dumps(edition),
                "2026-01-02T10:00:00Z", "hermes", "2026-01-03T10:00:00Z", "hermes"))
    for i in range(3):
        con.execute("INSERT INTO changes (ts, actor, action, target, lines) VALUES (?,?,?,?,?)",
                    (f"2026-01-0{i + 1}T10:00:00Z", "hermes", "update", "oldconf", json.dumps([f"line {i}"])))
    con.commit()
    con.close()

    db.truncate_all()
    settings.import_v1_sqlite = str(path)
    assert seed.ensure_catalogue() == "import"
    assert seed.ensure_catalogue() is None  # not empty any more
    vs = client.get("/api/venues").json()
    assert [v["id"] for v in vs] == ["oldconf"]
    assert vs[0]["review_status"] == "curated" and vs[0]["issn"] == []
    ed = vs[0]["editions"][0]
    assert ed["checked_at"] == "2026-01-03T10:00:00Z" and ed["checked_by"] == "hermes"
    assert ed["updated_at"] == "2026-01-02T10:00:00Z"
    ch = client.get("/api/changes").json()
    assert ch[0]["id"] == 4 and ch[0]["action"] == "import"
    assert [c["id"] for c in ch[1:]] == [3, 2, 1] and ch[-1]["ts"] == "2026-01-01T10:00:00Z"


def test_matcher_real_openalex_names():
    from app.catalog import Matcher
    m = Matcher(db.store.venues())
    cases = {
        "International ACM SIGIR Conference on Research and Development in Information Retrieval (SIGIR)": "sigir",
        "Conference of the North American Chapter of the Association for Computational Linguistics: "
        "Human Language Technologies (NAACL-HLT)": "naacl",
        "Conference of the European Chapter of the Association for Computational Linguistics": "eacl",
        "Proceedings of the 62nd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers)": "acl",
        "Transactions of the Association for Computational Linguistics": "tacl",
        "SIAM International Conference on Data Mining": "sdm",
        "IEEE International Conference on Data Mining": "icdm",
        "Computational Statistics & Data Analysis": "csda",
        "Findings of the Association for Computational Linguistics: NAACL": None,
        "Lecture notes in computer science": None,
        "Machine Learning": None,
    }
    for name, want in cases.items():
        assert m.match(None, [name]) == want, name
    assert m.match(None, ["neural information processing systems"]) is None
    assert m.match(None, ["neural information processing systems"], conference=True) == "neurips"
    db.store.save_venue({**db.store.venue("kdd"), "openalex_id": "S1"}, "t", "update", [], log=False)
    assert Matcher(db.store.venues()).match("S1", ["whatever"]) == "kdd"


def test_maintainer_confirmed_dates_require_verified_source(client, monkeypatch):
    from app import source_check

    # 1. Estimated dates from Hermes do not require source date matching
    est = {"start": "2032-09-20", "status": "estimated",
           "dates": [{"kind": "paper", "date": "2032-05-10", "status": "estimated"}],
           "reason": "projected"}
    assert client.put("/api/venues/acl/editions/2032", json=est, headers=HERMES).status_code == 200

    # 2. Missing source URL on confirmed date -> 422
    bad_no_src = {"dates": [{"kind": "paper", "date": "2032-05-10", "status": "confirmed"}]}
    r = client.patch("/api/venues/acl/editions/2032", json=bad_no_src, headers=HERMES)
    assert r.status_code == 422 and "source" in r.text.lower()

    # 3. Aggregator URL -> 422
    bad_agg = {"source": "http://www.wikicfp.com/cfp/servlet/event.showcfp?eventid=1",
               "dates": [{"kind": "paper", "date": "2032-05-10", "status": "confirmed"}]}
    r = client.patch("/api/venues/acl/editions/2032", json=bad_agg, headers=HERMES)
    assert r.status_code == 422 and "aggregator" in r.text.lower()

    # 4. Non-existent domain (like icdm2027.org) -> 422
    bad_dns = {"source": "https://icdm2032-nonexistent-domain.invalid/cfp",
               "dates": [{"kind": "paper", "date": "2032-05-10", "status": "confirmed"}]}
    r = client.patch("/api/venues/acl/editions/2032", json=bad_dns, headers=HERMES)
    assert r.status_code == 422 and "resolve" in r.text.lower()

    # 5. Live official page that does NOT contain the submitted date -> 422
    monkeypatch.setattr(source_check, "fetch_source_text",
                        lambda url: "ACL 2032 Call for Papers. Important dates: Full paper deadline May 18, 2032.")
    wrong_date = {"source": "https://2032.aclweb.org/calls/main",
                  "dates": [{"kind": "paper", "date": "2032-05-10", "status": "confirmed"}]}
    r = client.patch("/api/venues/acl/editions/2032", json=wrong_date, headers=HERMES)
    assert r.status_code == 422 and "2032-05-10" in r.text

    # 6. Live official page that DOES contain the submitted date (human format) -> 200
    right_date = {"source": "https://2032.aclweb.org/calls/main",
                  "dates": [{"kind": "paper", "date": "2032-05-18", "status": "confirmed"}],
                  "reason": "Official CFP"}
    r = client.patch("/api/venues/acl/editions/2032", json=right_date, headers=HERMES)
    assert r.status_code == 200 and r.json()["dates"][0]["status"] == "confirmed"
    assert source_check.text_mentions_date("Camera-ready due Sept. 9, 2027", "2027-09-09")
    assert source_check.text_mentions_date("Conference: 17-22 August 2027", "2027-08-17")
