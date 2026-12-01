# E1: projection backtest

Run 2026-12-01T22:15:40+00:00, commit 59b052c, ccf-deadlines 509e9261bcae.

`_shift` side check: {'checked': 109575, 'weekday_kept': True, 'max_days_from_same_date': 3}

### Catalogue: 8 venue-year pairs, 8 venues (excluded, auto_roll false: naacl, eacl, coling)

| Condition | n | median abs. error (days) [95% CI] | P90 | exact | within 7 d [95% CI] | within 14 d | later than actual [95% CI] | later by > 7 d |
|---|---|---|---|---|---|---|---|---|
| Same calendar date | 14 | 5.5 [1.0, 7.0] | 9 | 0% | 79% [60%, 93%] | 100% | 93% [79%, 100%] | 21% |
| Callboard rule (same weekday) | 14 | 4.5 [2.0, 6.0] | 8 | 14% | 79% [60%, 93%] | 100% | 79% [45%, 100%] | 21% |
| Offset to conference start (reference) | 14 | 12.0 [3.5, 31.0] | 33 | 0% | 36% [7%, 71%] | 64% | 86% [57%, 100%] | 64% |

Submission dates: 14 actual, 14 with a projected counterpart; 10 projected dates had no actual counterpart.
Other: n = 4, median abs. error 5.5 days, within 7 days 75%, later than actual 25%.
Start: n = 8, median abs. error 6.0 days, within 7 days 62%, later than actual 12%.

### ccf-deadlines: 1182 venue-year pairs, 310 conferences, target years 2023+ (single-round editions only; {'conferences': 387, 'editions': 2376, 'multi_round_editions': 396, 'no_deadline_editions': 87})

| Condition | n | median abs. error (days) [95% CI] | P90 | exact | within 7 d [95% CI] | within 14 d | later than actual [95% CI] | later by > 7 d |
|---|---|---|---|---|---|---|---|---|
| Same calendar date | 1708 | 7.0 [6.0, 7.0] | 32 | 8% | 54% [50%, 58%] | 73% | 54% [51%, 56%] | 26% |
| Callboard rule (same weekday) | 1708 | 7.0 [6.0, 7.0] | 32 | 13% | 57% [53%, 61%] | 74% | 40% [38%, 42%] | 21% |
| Offset to conference start (reference) | 1663 | 8.0 [7.0, 9.0] | 31 | 8% | 47% [44%, 51%] | 69% | 50% [47%, 52%] | 29% |

Submission dates: 1779 actual, 1708 with a projected counterpart; 62 projected dates had no actual counterpart.
Start: n = 1147, median abs. error 7.0 days, within 7 days 50%, later than actual 38%.

### ccf-deadlines by target year (submission dates)

| Year | n | Callboard within 7 d | Callboard later | Same date within 7 d | Same date later |
|---|---|---|---|---|---|
| 2023 | 368 | 59% | 35% | 57% | 45% |
| 2024 | 367 | 51% | 41% | 51% | 54% |
| 2025 | 375 | 58% | 40% | 54% | 55% |
| 2026 | 394 | 57% | 42% | 54% | 57% |
| 2027 | 204 | 60% | 44% | 57% | 59% |
