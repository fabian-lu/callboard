# Callboard API v2 — contract

The backend (`api/`, FastAPI + PostgreSQL) and the frontend (`web/`, Next.js) both follow this document.
All bodies are JSON. Dates are ISO `YYYY-MM-DD`, timestamps ISO-8601 UTC with `Z`.
Errors: `{"detail": "<human readable message>"}` (FastAPI style; validation errors may be a list).

The web app proxies `/api/*` and `/cal/*` to the API (same origin), so the browser sends the session cookie.

## Auth model

| Caller | How | Can |
|---|---|---|
| anonymous | – | read catalogue, `GET /calendar.ics`, register/login |
| user | cookie `cb_session` (httpOnly, SameSite=Lax, Secure when `PUBLIC_URL` is https) | own board, profile, calendar, recommend, propose venues |
| admin | user with `role=admin` (emails in `ADMIN_EMAILS` get it at registration/login) | everything a maintainer can + `/api/admin/*` |
| maintainer | `Authorization: Bearer <token>` from `MAINTAINER_TOKENS="hermes:<tok>,..."` | write the shared catalogue, work the task queue. **Never** user data. |

State-changing requests with a cookie must send `Content-Type: application/json` and, if an `Origin` header is
present, it must match `PUBLIC_URL` (CSRF guard). Bearer-token requests are exempt.

Registration only for addresses whose domain is in `ALLOWED_EMAIL_DOMAINS` (comma list, default `hsbi.de`;
subdomains match, e.g. `stud.hsbi.de`). Passwords: min 10 chars, argon2 hashed. Unverified users cannot log in.
Login/registration/forgot are rate-limited (e.g. 10/min per IP+email → 429).

### Endpoints

- `POST /api/auth/register {email, password, name}` → `201 {"ok": true}`; sends a verification mail with
  `{PUBLIC_URL}/verify?token=…` (token valid 48 h). Same response if the email already exists (no enumeration),
  but no second account. Domain not allowed → `400 {"detail": "Only hsbi.de addresses can register."}`.
- `POST /api/auth/verify {token}` → marks verified, **logs in** (sets cookie) → `200 User`.
- `POST /api/auth/resend {email}` → `200 {"ok": true}` always.
- `POST /api/auth/login {email, password}` → `200 User` + cookie. Wrong → `401`. Not verified → `403 {"detail": "Please confirm your email address first."}`.
- `POST /api/auth/logout` → `200`, clears cookie + session.
- `POST /api/auth/forgot {email}` → `200` always; mails `{PUBLIC_URL}/reset?token=…` (valid 2 h).
- `POST /api/auth/reset {token, password}` → `200 User` + cookie (all other sessions of that user revoked).
- `POST /api/auth/change-password {old_password, new_password}` (user) → `200`.
- `GET /api/me` → `200 User` or `401`.
- `PATCH /api/me {name?, check_days?: 1|3|7}` → `User`. Other `check_days` values → 422.
- `DELETE /api/me {password}` → deletes the account, board, profile, sessions → `200`.

`User = {id, email, name, role: "user"|"admin", created_at, calendar_url, check_days: 1|3|7, demo}` where
`check_days` (default 3) is how often the venues the user follows are checked for updates, and
`calendar_url = "{PUBLIC_URL}/cal/{calendar_token}.ics"`.

When `SMTP_HOST` is unset, mails are not sent but logged (`log.warning`) including the link, so local dev works.

## Catalogue (shared)

Unchanged from v1 (see `api/app/main.py` of tag `v1`), plus:

- Venue gets optional fields: `openalex_id` (e.g. `S4306420609`), `issn` (list of strings),
  `review_status: "curated"|"proposed"` (default `curated`), `added_by` (string, user id or `seed`),
  `turnaround: {days: int, source?: str, note?: str}` (journal time to first decision; enriched venues also carry
  `turnaround_resolved`, derived automatically from `paper`/`arr` → `notification` dates for conferences).
- `GET /api/venues` and `GET /api/venues/{id}`: when called with a user cookie, each venue also has
  `"my": {"status": "following"|"hidden", "priority": 1|2|3|null, "note": str|null} | null`.
- Writes (`POST/PATCH/DELETE /api/venues…`, editions, verify, roll-forward) need **admin cookie or maintainer
  token**. Actor in the change log = token name, or the user's email local part.
- `GET /api/changes`, `GET /api/review-queue`, `GET /calendar.ics` — as v1, public.
- `GET /api/review-queue?followed=true` (admin cookie or maintainer token): only venues at least one user follows,
  and only upcoming editions not checked within the shortest `check_days` among the venue's followers (less 3 hours,
  so a daily run at a fixed time always catches them); replaces `estimated_days`/`confirmed_days`. Same item shape as
  without the flag: venue ids, no user data.

### Proposing a venue (any verified user, used by the assistant)

`POST /api/venues/propose {name, url?, openalex_id?, kind?: "conference"|"journal", note?}` →
- If a venue with the same `openalex_id`, or a case-insensitive equal `short`/`name`, exists → `200 {"venue": <enriched venue>, "created": false}`.
  The id and name OpenAlex answers with count too (OpenAlex merges sources). An existing `backlog` venue is promoted to
  `proposed` and gets a `research_venue` task, as when it is followed.
- Else creates it with `review_status: "proposed"`, `tier: "unranked"`, `areas` guessed (default `["ml"]`),
  `summary/scope/submission` = short placeholders, metadata from OpenAlex when `openalex_id` is given
  (display name, homepage, ISSN, h-index → `h5` stays null; put h-index in `notes`), id = slug of the short name
  (dedupe with `-2`…). Creates a task `research_venue`. Rate limit: 20 proposals/day/user.
  → `201 {"venue": <enriched venue>, "created": true}`.
- `POST /api/venues/{id}/request-check` (user) → creates a `check_dates` task unless an open one exists → `200 {"task_id"}`.

## Board (per user)

- `GET /api/me/board` → `[{venue_id, status, priority, note, added_by: "user"|"assistant", created_at, updated_at}]`
- `PUT /api/me/board/{venue_id} {status: "following"|"hidden", priority?: 1|2|3|null, note?: str|null, added_by?: "user"|"assistant"}` → item. Unknown venue → 404.
- `DELETE /api/me/board/{venue_id}` → `200`.
- `POST /api/me/board/import {venue_ids: [..]}` → follows all existing ids not yet on the board → `{"imported": n}`.

## Profile (per user)

`Profile = {
  summary: str|null,                 // 2–5 sentences about the research, in the user's words or the assistant's
  fields: [str], keywords: [str], methods: [str],
  career_stage: "phd"|"postdoc"|"professor"|"other"|null,
  preferences: {open_access: "required"|"preferred"|"indifferent"|null, speed: "fast"|"normal"|null,
                prestige: "top"|"solid"|"any"|null, venue_types: ["conference"|"journal"]},
  links: {orcid, semantic_scholar, openalex, google_scholar, homepage},   // strings or null
  publications: [{title, year, venue, venue_openalex_id, url, source: "openalex"|"semantic_scholar"|"manual"}],
  derived: {topics: [{name, count}], venues: [{name, openalex_id, venue_id|null, count}]},
  assistant_notes: [{id, text, created_at}],
  updated_at
}`

- `GET /api/me/profile` → Profile (empty defaults if none).
- `PATCH /api/me/profile {any top-level field except assistant_notes/derived/publications}` → Profile.
- `POST /api/me/profile/notes {text}` (≤ 500 chars, ≤ 100 notes) → Profile. `DELETE /api/me/profile/notes/{id}` → Profile.
- `POST /api/me/profile/import {orcid?, semantic_scholar_id?}` →
  OpenAlex author by ORCID (`/authors/https://orcid.org/<id>`) + their works (≤ 200, newest first);
  Semantic Scholar author papers when an id is given. Merges into `publications` (dedupe by lower-cased title),
  recomputes `derived` (top topics from OpenAlex `topics`/`concepts`, top venues by count, matched to catalogue
  ids by openalex_id or name), stores the links → Profile.
- `GET /api/me/profile/s2-search?name=…` → `[{author_id, name, affiliations, paper_count, url}]` (≤ 8).

## Calendar (per user)

- `GET /cal/{calendar_token}.ics` → iCalendar of the venues the user follows (deadlines + conferences +
  estimated, reminders 7 and 1 days; same builder as v1 `ics.build`). Unknown token → 404.
- `POST /api/me/calendar/rotate` → `User` with a new `calendar_url`.

## Recommendations

`POST /api/recommend {queries: [str] (1–6, each ≤ 200 chars), kinds?: ["journal","conference"], since_year?: int (default now-6), open_access_only?: bool, limit?: int (default 12, ≤ 25)}` →

```json
{"candidates": [{
  "key": "openalex:S123" ,          // or "catalog:<id>" when there is no OpenAlex id
  "openalex_id": "S123"|null, "name": "…", "type": "journal"|"conference"|"repository"|"other",
  "venue_id": "acl"|null,           // catalogue match (openalex_id, then normalised name/short)
  "venue": <enriched venue incl. my>|null,
  "score": 0.0-1.0, "hits": 7,      // number of similar papers found there
  "evidence": [{"title", "year", "cited_by", "url"}],  // up to 3 most relevant similar papers
  "metrics": {"h_index", "works_count", "two_yr_mean_citedness", "is_oa", "apc_usd"},
  "homepage": "…"|null
}], "queries": [...], "total_papers": 143}
```

How: for each query, OpenAlex `GET /works?search=<q>&filter=from_publication_date:<since_year>-01-01,type:article|proceedings-article|preprint&per_page=50&select=id,title,publication_year,cited_by_count,primary_location,doi`
(`mailto`=`OPENALEX_MAILTO`, `api_key`=`OPENALEX_API_KEY` when set). Group by `primary_location.source.id`, skip
repositories (arXiv etc.) unless nothing else. Score = Σ over a source's papers of rank weight (1/(1+rank/10))
× recency (newer counts more) × (1 + log1p(cited_by)/10), normalised to the best = 1.0. Fetch source details for
the top ~25 in one call (`/sources?filter=openalex:S1|S2…`). Cache OpenAlex responses in memory/DB for 24 h.
Rate limit 30 recommend calls/hour/user. Requires a logged-in user.

## Task queue (Hermes)

`Task = {id, kind: "research_venue"|"check_dates", venue_id, payload: {name, url, openalex_id, note}, status: "open"|"done"|"failed", result: str|null, created_at, updated_at}`
— payload holds **only** structured, length-limited fields (each ≤ 300 chars, no free chat text).

- `GET /api/maint/tasks?status=open` (maintainer/admin) → `[Task]`, oldest first.
- `POST /api/maint/tasks/{id} {status: "done"|"failed", result: str ≤ 1000}` → Task.
- `GET /api/me/tasks` (user) → tasks the user caused (no other users').

## Admin

- `GET /api/admin/users` → `[{id, email, name, role, verified, created_at, last_login_at, following: n}]`
- `GET /api/admin/stats` → `{users, verified_users, venues, proposed_venues, open_tasks, follows}`

## Misc

- `GET /healthz` → `{"ok": true}`
- OpenAPI docs at `/api/docs`.

## Paper projects & Bayesian acceptance estimates (per user)

- `GET /api/me/projects` → `[ProjectSummary]`
- `POST /api/me/projects {title, abstract?, stage?: "idea"|"draft"|"submission_ready", queries?, rubric?, weights?, open_access_only?, kinds?, venue_ids?}` → `201 Project`
- `GET /api/me/projects/{id}` → `Project` (with enriched `candidates`, Beta `posterior` mean + 80%/95% credible intervals, Pareto flags, review turnaround, and two-step sequential `pathways`)
- `PATCH /api/me/projects/{id}` → `Project`
- `DELETE /api/me/projects/{id}` → `{"ok": true}`
- `POST /api/me/projects/{id}/discover {queries?, kinds?, open_access_only?, limit?}` → `Project` (merges OpenAlex pool while preserving per-venue `scope_fit`, `strategy_role` and notes)
- `PUT /api/me/projects/{id}/candidates/{key_or_venue_id} {venue_id?, scope_fit?, strategy_role?, pinned?, note?}` → `Project`
- `DELETE /api/me/projects/{id}/candidates/{key_or_venue_id}` → `Project`
