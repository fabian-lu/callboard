# Evaluation

Automatic evaluations of Callboard for the TPDL 2027 demonstration paper. No study involves people: no user study,
no expert judgements, no usage data. Every script imports the production code from `api/app` (it does not copy
it), so the numbers describe what runs in Callboard. Results, with the commit and the run date, are in `results/`.

```sh
cd eval
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements.txt
```

## E1. Projection backtest (`projection_backtest.py`)

The rule that projects the next cycle of a conference (`core.project_edition`: same weekday, nearest to the same
calendar date one year later) gets only edition Y-1 and is compared with the actual dates of edition Y.

- **Data.** The seed catalogue (`api/seed/editions.yaml`; NAACL, EACL and COLING are excluded because they skip
  years and Callboard does not project them) and the open ccf-deadlines data
  ([ccfddl/ccf-deadlines](https://github.com/ccfddl/ccf-deadlines), MIT licence) pinned to commit `509e926`,
  target years 2023 to 2027. ccf-deadlines editions with several submission rounds are left out, because their
  rounds cannot be matched one to one.
- **Conditions.** The Callboard rule; the same calendar date one year later (baseline); and, as a reference, the
  offset between a date and the conference start in Y-1 applied to the actual start of Y.
- **Metrics.** Absolute error in days (median, 90th percentile), share within 7 and 14 days, and the share projected
  *later* than the actual date (the direction in which a user can miss a deadline). Intervals: 95% bootstrap over
  venues (2,000 resamples).
- **Side check.** `core._shift` keeps the weekday and stays within 3 days of the same calendar date for every day
  of 2000 to 2099 and steps of 1 to 3 years.

```sh
.venv/bin/python projection_backtest.py      # downloads ccf-deadlines into cache/ on the first run
```

## E2. Offline evaluation of venue recommendation (`recsys/`)

Does the venue where a paper actually appeared come up among the top candidates when the search sees only earlier
publications?

- **Test sets** (`recsys/build_testsets.py`, seed 7). Set A: up to 15 works per catalogue venue, published
  2026-01-01 to 2026-10-31, with an abstract; the venues are resolved to OpenAlex sources by the production matcher.
  Set B: up to 300 works with an affiliation of Hochschule Bielefeld (ROR 00edvg943), 2025-01-01 to 2026-10-31,
  from journals, conferences and book series. Set B is reported in aggregate only.
- **Leakage control** (`recsys/run.py`). Every OpenAlex search gets `to_publication_date` = publication date minus
  one day; the test work and works with the same normalised title are removed; "now" is the cut-off, so the
  publication window and the recency weight are relative to it.
- **Queries** (`recsys/queries.py`). *Title*: the title as one query. *LLM*: the `find_venues` queries that the
  assistant's default model writes when the paper is uploaded (production prompt and tool description,
  temperature 0); queries that name a catalogue venue or the true source are rejected.
- **Rankings.** Callboard score; score without the quality prior and tier boost; number of retrieved papers per
  source; popularity (OpenAlex h-index); Callboard score without the h-index floor. All rankings use the same
  cached candidate pool.
- **Metrics.** Hit@1, Hit@5, Hit@10, MRR@10, pool recall (upper bound for any ranking); Set A macro-averaged over
  venues. Every miss is classified as not retrieved, removed by the h-index floor, or ranked below 10.

OpenAlex needs an API key (`OPENALEX_API_KEY` in the environment or in the repository's `.env`). Searches cost
USD 0.001 each; every response is cached in `cache/openalex/`, so a re-run costs nothing.

```sh
.venv/bin/python recsys/build_testsets.py
.venv/bin/python recsys/queries.py           # needs OLLAMA_API_KEY (the assistant's model)
.venv/bin/python recsys/run.py title llm
```

## E3. Agent benchmark (`agent_benchmark/`)

Starting from projections only, does Hermes confirm what is announced, leave the rest estimated, and follow the
rules of its skill?

- **Isolated stacks.** `stack.sh <n>` starts db, api and hermes as compose project `cbeval<n>` with its own volumes,
  ports and tokens, and the Hermes image pinned by digest. Test writes never reach a real change log.
- **Blind catalogue** (`benchmark.py blind`). Every edition from 2027 on of the 21 conferences and tracks that still
  has a submission deadline ahead is deleted, and the production roll-forward runs. All upcoming editions are then
  estimates without source; NAACL and COLING (no projection) have no upcoming edition at all.
- **Runs** (`benchmark.py run`). The weekly job (tasks, then at most 15 review-queue entries) is triggered until the
  queue is empty or three runs are done. Three repetitions from the same starting point (`run_all.sh 3`).
- **Gold standard.** The dates of the deleted editions as the seed catalogue has them (researched on 2026-11-21 from
  official pages, with source URLs): a date marked confirmed there counts as announced. A confirmation of a date
  that the seed has as estimated counts as correct only when the date appears on the page that Hermes cited
  (automatic check, `benchmark.py score`).
- **Metrics.** Confirmation recall (announced dates confirmed with the right date) and precision, false
  confirmations, share of announced dates exactly right before and after the agent, writes with source and reason,
  writes citing an aggregator, deletions, downgrades, minutes per run.

```sh
agent_benchmark/run_all.sh 3                 # needs OLLAMA_API_KEY; about 1-2 h
.venv/bin/python agent_benchmark/benchmark.py score
for n in 1 2 3; do agent_benchmark/stack.sh $n down; done
```

Found on the first trial run: the Hermes image (v0.23.3) runs the agent's shell with `HOME=/opt/data/home`, so
the skill's `. ~/callboard.env` found no API token. Fixed in commit `08cef1c` (start.sh copies the file there) before
the benchmark runs. The skill also says now that scheduled runs block `python -c` and heredocs.

## Not run

The user study, the expert judgements, the usage data of the deployment, the adversarial task set (E4), the
assistant benchmark (E5) and the freshness snapshot (E7) of the evaluation plan were not run.

## Status of the runs

- E1: done (`results/e1_projection_backtest.*`).
- E3: three repetitions, all from the same blinded catalogue. Repetition 1 on 2026-12-01 (one weekly run, then the
  Ollama Cloud session limit), repetitions 2 and 3 on 2026-12-02, one after the other (2: three runs until the queue
  was empty; 3: one run, then the session limit). Snapshots in `results/e3_runs/`; the two repetitions that were cut
  off on 2026-12-01 are kept in `results/e3_runs/partial_2026-12-01/` and are not scored. Run repetitions one at a
  time: three in parallel reached the limit within minutes.
- E2: harness ready and tested with mocked responses. It needs an OpenAlex API key.

E3 measured Hermes as it was at commit 23e40a5: a weekly job (`callboard-weekly`) that worked the whole review queue.
Since commit 24e7a7b, Hermes checks only venues that users follow (daily job `callboard-tasks`, per-user interval),
and the weekly job no longer exists. A re-run needs two changes here: trigger `callboard-tasks`, and let a test user
follow the blinded venues before the run.
