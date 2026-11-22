"""Board, `my` on venues, profile, personal calendar feed."""
from __future__ import annotations

from conftest import JSON, signup
from fastapi.testclient import TestClient

from app.main import app


def test_board_crud(user_client):
    c = user_client
    assert c.get("/api/me/board").json() == []
    assert c.put("/api/me/board/nope", json={"status": "following"}).status_code == 404
    r = c.put("/api/me/board/acl", json={"status": "following", "priority": 1, "note": "main target"})
    assert r.status_code == 200
    item = r.json()
    assert item["venue_id"] == "acl" and item["added_by"] == "user" and item["priority"] == 1
    assert item["created_at"].endswith("Z")
    # omitted fields are kept, null clears
    r = c.put("/api/me/board/acl", json={"status": "hidden"}).json()
    assert r["status"] == "hidden" and r["priority"] == 1 and r["note"] == "main target"
    r = c.put("/api/me/board/acl", json={"status": "following", "note": None, "added_by": "assistant"}).json()
    assert r["note"] is None and r["priority"] == 1 and r["added_by"] == "assistant"
    assert c.put("/api/me/board/acl", json={"status": "following", "priority": 5}).status_code == 422
    assert len(c.get("/api/me/board").json()) == 1
    assert c.request("DELETE", "/api/me/board/acl", headers=JSON).status_code == 200
    assert c.get("/api/me/board").json() == []


def test_board_import(user_client):
    c = user_client
    c.put("/api/me/board/acl", json={"status": "hidden"})
    r = c.post("/api/me/board/import", json={"venue_ids": ["acl", "emnlp", "naacl", "ghost", "emnlp"]})
    assert r.json() == {"imported": 2}
    board = {i["venue_id"]: i["status"] for i in c.get("/api/me/board").json()}
    assert board == {"acl": "hidden", "emnlp": "following", "naacl": "following"}


def test_my_field(client):
    assert "my" not in client.get("/api/venues/acl").json()
    signup(client)
    client.put("/api/me/board/acl", json={"status": "following", "priority": 2, "note": "n"})
    venues = {v["id"]: v for v in client.get("/api/venues").json()}
    assert venues["acl"]["my"] == {"status": "following", "priority": 2, "note": "n"}
    assert venues["emnlp"]["my"] is None
    assert client.get("/api/venues/acl").json()["my"]["status"] == "following"
    # another user sees their own (empty) state
    other = TestClient(app)
    signup(other, email="bob@hsbi.de", name="Bob")
    assert other.get("/api/venues/acl").json()["my"] is None


def test_profile_patch_and_notes(user_client):
    c = user_client
    p = c.get("/api/me/profile").json()
    assert p["summary"] is None and p["fields"] == [] and p["preferences"]["venue_types"] == []
    assert p["links"]["orcid"] is None and p["derived"] == {"topics": [], "venues": []} and p["updated_at"] is None
    r = c.patch("/api/me/profile", json={"summary": "I work on RAG evaluation.", "keywords": ["RAG", "RAG", " evaluation "],
                                         "career_stage": "phd", "preferences": {"open_access": "preferred"},
                                         "links": {"homepage": "https://example.org"}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["keywords"] == ["RAG", "evaluation"] and p["career_stage"] == "phd" and p["updated_at"]
    p = c.patch("/api/me/profile", json={"preferences": {"speed": "fast"}, "links": {"orcid": "0000-0002-1825-0097"}}).json()
    assert p["preferences"]["open_access"] == "preferred" and p["preferences"]["speed"] == "fast"
    assert p["links"]["homepage"] == "https://example.org" and p["links"]["orcid"] == "0000-0002-1825-0097"
    for field in ("assistant_notes", "derived", "publications"):
        assert c.patch("/api/me/profile", json={field: []}).status_code == 422
    assert c.patch("/api/me/profile", json={"career_stage": "wizard"}).status_code == 422

    p = c.post("/api/me/profile/notes", json={"text": "Prefers journals with fast review."}).json()
    note = p["assistant_notes"][0]
    assert note["text"].startswith("Prefers") and note["id"] and note["created_at"].endswith("Z")
    assert c.post("/api/me/profile/notes", json={"text": "x" * 501}).status_code == 422
    p = c.request("DELETE", f"/api/me/profile/notes/{note['id']}", headers=JSON).json()
    assert p["assistant_notes"] == []
    assert c.request("DELETE", "/api/me/profile/notes/nope", headers=JSON).status_code == 404


def test_note_limit(user_client):
    for i in range(100):
        assert user_client.post("/api/me/profile/notes", json={"text": f"note {i}"}).status_code == 200
    assert user_client.post("/api/me/profile/notes", json={"text": "one too many"}).status_code == 400


def test_user_endpoints_need_login(client):
    for method, url in [("GET", "/api/me/board"), ("GET", "/api/me/profile"), ("GET", "/api/me/tasks"),
                        ("PUT", "/api/me/board/acl"), ("POST", "/api/recommend")]:
        assert client.request(method, url, json={"status": "following"}).status_code in (401, 422), url
    assert client.get("/api/me/board").status_code == 401


def test_personal_ics(user_client):
    c = user_client
    cal = c.get("/api/me").json()["calendar_url"]
    path = cal.removeprefix("http://localhost:3000")
    anon = TestClient(app)
    r = anon.get(path)
    assert r.status_code == 200 and "BEGIN:VCALENDAR" in r.text and "BEGIN:VEVENT" not in r.text
    c.put("/api/me/board/acl", json={"status": "following"})
    c.put("/api/me/board/emnlp", json={"status": "hidden"})
    c.put("/api/me/board/jmlr", json={"status": "following"})  # journals never appear
    body = anon.get(path).text
    assert "ACL 20" in body and "EMNLP" not in body and "TRIGGER:-P7D" in body and "TRIGGER:-P1D" in body
    assert anon.get("/cal/not-a-real-token-at-all.ics").status_code == 404
    c.post("/api/me/calendar/rotate", headers=JSON)
    assert anon.get(path).status_code == 404


def test_onboarding_fields(user_client):
    c = user_client
    p = c.get("/api/me/profile").json()
    assert p["onboarded_at"] is None and p["role"] is None
    r = c.patch("/api/me/profile", json={"role": "PhD student, Engineering", "current_work": "Paper on change points, submit by March", "onboarded": True})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["role"].startswith("PhD") and p["current_work"].startswith("Paper") and p["onboarded_at"]
    first = p["onboarded_at"]
    assert c.patch("/api/me/profile", json={"onboarded": True}).json()["onboarded_at"] == first  # idempotent
    assert c.patch("/api/me/profile", json={"onboarded": False}).json()["onboarded_at"] is None


def test_assistant_model_preference(user_client):
    c = user_client
    assert c.get("/api/me/profile").json()["assistant_model"] is None
    assert c.patch("/api/me/profile", json={"assistant_model": "glm-5.3"}).json()["assistant_model"] == "glm-5.3"
    assert c.patch("/api/me/profile", json={"assistant_model": "deepseek-v4-pro:0813"}).status_code == 200
    assert c.patch("/api/me/profile", json={"assistant_model": "bad model; rm -rf"}).status_code == 422


def _tiny_pdf(text: str) -> bytes:
    """A minimal one-page PDF with a line of Helvetica text (pypdf can extract it)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def test_extract_text(user_client):
    import base64
    c = user_client
    pdf = _tiny_pdf("Bayesian change point detection for energy time series, a study")
    r = c.post("/api/me/extract-text", json={"filename": "paper.pdf", "data_base64": base64.b64encode(pdf).decode()})
    assert r.status_code == 200, r.text
    assert "change point detection" in r.json()["text"] and r.json()["pages"] == 1
    md = base64.b64encode(("# Title\n\n" + "We study venue recommendation for researchers. " * 3).encode()).decode()
    assert "venue recommendation" in c.post("/api/me/extract-text", json={"filename": "abstract.md", "data_base64": md}).json()["text"]
    assert c.post("/api/me/extract-text", json={"filename": "x.exe", "data_base64": md}).status_code == 415
    assert c.post("/api/me/extract-text", json={"filename": "x.pdf", "data_base64": "%%%"}).status_code == 400


def test_extract_needs_login(client):
    assert client.post("/api/me/extract-text", json={"filename": "a.txt", "data_base64": "YQ=="}).status_code == 401
