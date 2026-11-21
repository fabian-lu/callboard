---
name: venue-tracker
description: Keep the conference/journal tracker at venues.cafe-ai.de up to date — confirm projected dates and deadlines from official sites and write them through its API. Weekly job; works only through the app's review queue.
version: 1.1.0
metadata:
  hermes:
    tags: [research, academia, conferences, deadlines]
required_environment_variables:
  - name: VENUES_API_TOKEN
    prompt: "Bearer token for the venues API (the hermes:<token> entry in the app's VENUES_API_TOKENS)"
    help: "It is in the venues app's .env on the server (line VENUES_API_TOKENS=hermes:<token>,...)."
    required_for: "writing changes"
---

# Venue tracker

`https://venues.cafe-ai.de` lists ~30 publication venues (NLP, ML/AI, data mining, statistics) with their
editions (year, location, start/end) and key dates (abstract, paper, ARR, commitment, rebuttal, notification,
camera-ready).

**How the data stays current (division of labour):**
- The **app** rolls every conference forward by itself: as soon as a venue's last known deadline has passed, it
  creates next year's edition with all dates projected (same weekday, one year later), marked *estimated*,
  author `auto`. So there is always a next cycle on record.
- **You** turn estimates into facts. The app's **review queue** tells you exactly which editions are due for a
  look; you never re-check everything. Estimated items come back weekly until confirmed; confirmed ones monthly
  (deadline extensions happen); anything more than ~13 months away waits.

## When to Use

- The weekly scheduled job ("run the weekly venue check").
- Fabian or Christoph ask you to update, add, or correct a venue or a date.

## Quick Reference

`BASE=${VENUES_API_URL:-https://venues.cafe-ai.de}`. Reads are public; writes need
`-H "Authorization: Bearer $VENUES_API_TOKEN"`. Full schema: `$BASE/api/openapi.json` (docs at `/api/docs`).

| What | Call |
|---|---|
| What is due for a check (most urgent first) | `GET /api/review-queue` |
| A venue with all editions + derived next/last | `GET /api/venues/{id}` |
| Change parts of an edition | `PATCH /api/venues/{id}/editions/{year}` |
| Create / fully replace an edition | `PUT /api/venues/{id}/editions/{year}` |
| Checked, nothing new | `POST /api/venues/{id}/editions/{year}/verify` with `{"source": "<url>"}` |
| Update venue metadata (h5, acceptance, url…) | `PATCH /api/venues/{id}` |
| Recent changes | `GET /api/changes?limit=30` |

Date kinds: `abstract`, `paper`, `arr` (ARR cycle deadline), `commitment` (ARR), `rebuttal`, `notification`,
`camera`, `other`. Inside an edition a date is identified by **(kind, label)**; `label` is only for telling two
dates of the same kind apart (`"Cycle 2"`, `"Round 1"`, `"Phase 1 rejections"`) — reuse existing labels exactly.
`kind: other` + label is for side deadlines (e.g. a demo track without its own venue); it never counts as the
"next deadline". `tz` defaults to `AoE`; `time` is `HH:MM` (omit = 23:59).

```bash
BASE=${VENUES_API_URL:-https://venues.cafe-ai.de}
# The ICML 2027 CFP is out: confirm two dates, keep everything else as is
curl -sS -X PATCH "$BASE/api/venues/icml/editions/2027" \
  -H "Authorization: Bearer $VENUES_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"source": "https://icml.cc/Conferences/2027/CallForPapers", "reason": "CFP published",
       "location": "Rio de Janeiro, Brazil", "status": "confirmed", "start": "2027-07-31", "end": "2027-08-06",
       "url": "https://icml.cc/Conferences/2027",
       "dates": [{"kind": "abstract", "date": "2027-01-14", "status": "confirmed"},
                 {"kind": "paper", "date": "2027-01-21", "status": "confirmed"}]}'
# Nothing new on the official page
curl -sS -X POST "$BASE/api/venues/icml/editions/2027/verify" \
  -H "Authorization: Bearer $VENUES_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"source": "https://icml.cc/"}'
```

Only the dates you send are touched. Remove one with `{"kind": "...", "label": ..., "remove": true}`.

## Procedure (weekly check)

1. `GET $BASE/api/review-queue`. Handle **at most 15 entries** per run, top-down (the queue is sorted by the
   soonest upcoming date). If the queue is empty, you are done.
2. For each entry, open the **official** site: the edition `url`, the conference homepage, its Call for Papers,
   `aclrollingreview.org` for ACL-family venues, the OpenReview group. Use web search only to *find* the official
   page (query like "ICML 2027 call for papers").
3. Then exactly one of:
   - **Official info found** → `PATCH` what is announced (dates, location, start/end, url) with
     `status: confirmed` and `source` = the page you read. Leave dates that aren't announced yet untouched.
   - **Only partial / unofficial hints** (e.g. city announced but no dates) → update what is announced; keep the
     rest estimated; explain in `notes`.
   - **Nothing new** → `POST .../verify` with the page you checked (keeps it out of the queue for a week).
4. Entries with `year: null` ("no upcoming submission deadline") are venues the app does not project
   automatically because they skip years (NAACL, EACL, COLING). Find out from ACL / ACL Rolling Review
   announcements whether and when the next edition happens, then `PUT` it (estimated if needed, with notes).
5. Final answer (sent to Telegram): if you **changed** anything, one line per change —
   `ICML 2027: paper deadline confirmed 21 Jan (was ≈22 Jan); location Rio confirmed` — plus anything odd you
   noticed but did not change. If you only verified, reply with only `[SILENT]`.

## Rules

- Never downgrade `confirmed` to `estimated`; never replace an official date with a guess.
- Deadline **extensions**: store the new date (same kind/label) and say "extended from …" in `reason`.
- `source` must be a page you actually read. Aggregators (wikicfp, conference listing sites) never justify
  `confirmed` — at most an estimate.
- Use the venue's own time zone; NeurIPS, ICML, ICLR, ACL/ARR use AoE.
- Projected editions (author `auto`, notes "Projected automatically…") are normal: replace their dates and set the
  real `url`, `location` and `notes` when the venue announces them.
- Journals have rolling submission — nothing to track except metadata.
- Don't edit `summary`, `scope`, `examples`, `tier` unless a human asked. Don't create or delete venues on your
  own; suggest it in your final answer.

## Pitfalls

- Multi-cycle venues (KDD cycles, ICDE rounds, AAAI phases): `GET` the edition first and reuse its labels, or the
  second cycle's date overwrites the first.
- Tracks (`neurips-ed`, `acl-demo`, `emnlp-demo`) have their own deadlines; the E&D track usually shares NeurIPS's.
- Multi-site conferences (NeurIPS satellites): `location` = main site, others in `notes`.
- `PATCH` on a missing edition returns 404 → use `PUT`.

## Verification

After writing, `GET /api/venues/{id}` and check `next_deadline`. Your writes appear in `GET /api/changes`
attributed to `hermes`, and in the site's Changes tab with your `source` link.
