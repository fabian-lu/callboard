"""Bayesian paper-specific acceptance probability, uncertainty intervals and sequential submission strategies.

Model overview
--------------
For a manuscript m and candidate venue v, let theta_{m,v} in (0, 1) be the single-submission acceptance
probability. We place a Beta(alpha_0, beta_0) prior with mean mu_0 and concentration kappa_0 = alpha_0 + beta_0:
  - Curated historical acceptance rate r_hist -> mu_0 = r_hist, kappa_0 = 20 (tightest prior).
  - Curated tier without published acceptance rate -> tier base rate, kappa_0 = 10.
  - Uncurated OpenAlex source with h-index h -> monotone base rate in [0.12, 0.50], kappa_0 = 7 (widest prior).

Evidence shifts the prior mean on the log-odds scale so that neutral evidence (z_fit = 0, z_qual = 0) preserves
the historical base rate mu_0 rather than pulling selective venues toward 0.5:
  logit(mu) = logit(mu_0) + gamma_fit * z_fit + gamma_qual * m_stage * z_qual
Posterior precision grows with the amount and agreement of observed evidence:
  kappa = kappa_0 + delta_kappa_oa + delta_kappa_scope + delta_kappa_rubric
yielding Posterior = Beta(mu * kappa, (1 - mu) * kappa), from which exact credible intervals and density
ordinates are computed via the regularised incomplete beta function.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

TIER_PRIOR = {
    "A*": 0.18,
    "A": 0.24,
    "B": 0.32,
    "C": 0.40,
    "unranked": 0.35,
}
TIER_UTILITY = {
    "A*": 1.0,
    "A": 0.80,
    "B": 0.58,
    "C": 0.38,
    "unranked": 0.42,
}
STAGE_FACTOR = {
    "idea": 0.50,
    "draft": 0.80,
    "submission_ready": 1.00,
}
STAGE_KAPPA = {
    "idea": 3.0,
    "draft": 7.0,
    "submission_ready": 12.0,
}
GAMMA_FIT = 0.65
GAMMA_QUAL = 0.85


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _logit(p: float) -> float:
    p = _clip(p, 1e-6, 1.0 - 1e-6)
    return math.log(p / (1.0 - p))


def _sigmoid(eta: float) -> float:
    if eta >= 0:
        z = math.exp(-eta)
        return 1.0 / (1.0 + z)
    z = math.exp(eta)
    return z / (1.0 + z)


# ---------------------------------------------------------------- exact Beta CDF, quantiles & PDF (stdlib only)

def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for incomplete beta I_x(a, b) via modified Lentz's method."""
    tiny = 1e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def beta_cdf(x: float, a: float, b: float) -> float:
    """Regularised incomplete beta function I_x(a, b) for x in [0, 1], a > 0, b > 0."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    front = math.exp(a * math.log(x) + b * math.log(1.0 - x) - lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return _clip(front * _betacf(a, b, x) / a, 0.0, 1.0)
    return _clip(1.0 - front * _betacf(b, a, 1.0 - x) / b, 0.0, 1.0)


def beta_quantile(p: float, a: float, b: float) -> float:
    """Inverse CDF of Beta(a, b) via bisection to 1e-6 precision."""
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(42):
        mid = 0.5 * (lo + hi)
        if beta_cdf(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def beta_pdf(x: float, a: float, b: float) -> float:
    if x <= 0.0 or x >= 1.0:
        return 0.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    return math.exp((a - 1.0) * math.log(x) + (b - 1.0) * math.log(1.0 - x) - lbeta)


# ---------------------------------------------------------------- prior & posterior

def venue_prior(venue: dict | None, metrics: dict | None = None, typ: str | None = None) -> dict:
    """Construct the Beta(alpha_0, beta_0) prior from historical acceptance rate, tier or OpenAlex h-index."""
    acc = (venue or {}).get("acceptance")
    if acc and isinstance(acc.get("rate"), (int, float)) and 0.01 <= acc["rate"] <= 0.98:
        mu0 = _clip(float(acc["rate"]), 0.03, 0.92)
        kappa0 = 20.0
        yr = acc.get("year")
        label = f"{round(mu0 * 100, 1)}% ({yr})" if yr else f"{round(mu0 * 100, 1)}% historical"
        return {"mean": mu0, "kappa": kappa0, "source": "historical", "label": label}

    if venue:
        tier = venue.get("tier") or "unranked"
        mu0 = TIER_PRIOR.get(tier, 0.35)
        if (venue.get("kind") or typ) == "journal" and tier in ("A*", "A"):
            mu0 = max(0.14, mu0 - 0.02)
        kappa0 = 10.0
        label = f"Tier {tier} base rate" if tier != "unranked" else "Unranked catalogue base rate"
        return {"mean": mu0, "kappa": kappa0, "source": "tier_fallback", "label": label}

    h = float((metrics or {}).get("h_index") or 0)
    h_norm = min(1.0, math.log1p(max(0.0, h)) / math.log1p(250.0))
    mu0 = _clip(0.48 - 0.30 * h_norm, 0.12, 0.50)
    kappa0 = 7.0
    label = f"h-index {int(h)} base rate" if h > 0 else "Default base rate"
    return {"mean": mu0, "kappa": kappa0, "source": "openalex_h_index", "label": label}


def rubric_signal(rubric: dict | None) -> tuple[float, float]:
    """Return (z_qual in [-1, 1], dispersion in [0, 1]) from structured 1..5 rubric scores."""
    if not rubric:
        return 0.0, 0.0
    weights = [("rigour", 0.30), ("novelty", 0.25), ("empirical", 0.25), ("clarity", 0.20)]
    vals = []
    weighted = 0.0
    wsum = 0.0
    for key, w in weights:
        v = rubric.get(key)
        if isinstance(v, (int, float)):
            v = _clip(float(v), 1.0, 5.0)
            vals.append(v)
            weighted += w * v
            wsum += w
    if not vals or wsum <= 0:
        return 0.0, 0.0
    mean_r = weighted / wsum
    z_qual = _clip((mean_r - 3.0) / 2.0, -1.0, 1.0)
    if len(vals) >= 2:
        avg = sum(vals) / len(vals)
        var = sum((x - avg) ** 2 for x in vals) / len(vals)
        disp = _clip(var / 1.5, 0.0, 1.0)
    else:
        disp = 0.25
    return z_qual, disp


def posterior_estimate(
    venue: dict | None,
    metrics: dict | None = None,
    typ: str | None = None,
    raw_oa_score: float | None = None,
    hits: int | None = None,
    rubric: dict | None = None,
    stage: str = "draft",
    scope_fit: float | None = None,
) -> dict:
    """Compute the paper-specific Beta posterior, credible intervals and diagnostic signals."""
    prior = venue_prior(venue, metrics, typ)
    mu0, kappa0 = prior["mean"], prior["kappa"]

    # 1. Topical fit signal z_fit in [-1, 1]
    has_oa = raw_oa_score is not None
    if has_oa:
        u_oa = 1.0 - math.exp(-max(0.0, float(raw_oa_score)) / 2.5)
        z_oa = _clip((u_oa - 0.45) / 0.45, -1.0, 1.0)
    else:
        z_oa = 0.0

    has_scope = isinstance(scope_fit, (int, float))
    z_scope = _clip((float(scope_fit) - 3.0) / 2.0, -1.0, 1.0) if has_scope else 0.0

    if has_oa and has_scope:
        z_fit = 0.55 * z_oa + 0.45 * z_scope
    elif has_scope:
        z_fit = z_scope
    elif has_oa:
        z_fit = z_oa
    else:
        z_fit = 0.0

    # 2. Manuscript quality signal z_qual in [-1, 1]
    z_qual, disp = rubric_signal(rubric)
    m_stage = STAGE_FACTOR.get(stage, 0.80)

    # 3. Log-odds update -> posterior mean
    eta = _logit(mu0) + GAMMA_FIT * z_fit + GAMMA_QUAL * m_stage * z_qual
    mu = _clip(_sigmoid(eta), 0.015, 0.96)

    # 4. Posterior concentration (epistemic precision)
    dk_oa = 4.0 * min(1.0, max(0, int(hits or 0)) / 10.0) if has_oa else 0.0
    dk_scope = 3.0 if has_scope else 0.0
    dk_rubric = STAGE_KAPPA.get(stage, 7.0) * (1.0 - 0.40 * disp) if rubric else 0.0
    kappa = kappa0 + dk_oa + dk_scope + dk_rubric

    alpha = max(0.5, mu * kappa)
    beta = max(0.5, (1.0 - mu) * kappa)
    a0 = max(0.5, mu0 * kappa0)
    b0 = max(0.5, (1.0 - mu0) * kappa0)

    return {
        "mean": round(alpha / (alpha + beta), 4),
        "median": round(beta_quantile(0.50, alpha, beta), 4),
        "ci80": [round(beta_quantile(0.10, alpha, beta), 4), round(beta_quantile(0.90, alpha, beta), 4)],
        "ci95": [round(beta_quantile(0.025, alpha, beta), 4), round(beta_quantile(0.975, alpha, beta), 4)],
        "alpha": round(alpha, 3),
        "beta": round(beta, 3),
        "concentration": round(alpha + beta, 2),
        "prior_mean": round(mu0, 4),
        "prior_ci80": [round(beta_quantile(0.10, a0, b0), 4), round(beta_quantile(0.90, a0, b0), 4)],
        "prior_source": prior["source"],
        "prior_label": prior["label"],
        "fit_signal": round(z_fit, 3),
        "quality_signal": round(z_qual, 3),
    }


# ---------------------------------------------------------------- utility & sequential submission strategies

def reputation_score(venue: dict | None, metrics: dict | None) -> float:
    """0..1 reputation proxy combining curated tier and h5 / OpenAlex h-index."""
    h = float((venue or {}).get("h5") or (metrics or {}).get("h_index") or 0)
    h_norm = min(1.0, math.log1p(max(0.0, h)) / math.log1p(300.0))
    if venue and venue.get("tier") in TIER_UTILITY:
        return round(0.65 * TIER_UTILITY[venue["tier"]] + 0.35 * h_norm, 4)
    return round(0.85 * h_norm, 4)


def speed_score(turnaround_days: int | None) -> float:
    """0..1 speed score: 45 days -> ~0.86, 90 days -> ~0.67, 180 days -> ~0.43; unknown -> 0.50."""
    if not turnaround_days or turnaround_days <= 0:
        return 0.50
    return round(1.0 / (1.0 + turnaround_days / 135.0), 4)


def candidate_utility(cand: dict, weights: dict | None = None) -> float:
    w = weights or {}
    wp = float(w.get("prestige", 0.40))
    wa = float(w.get("acceptance", 0.35))
    ws = float(w.get("speed", 0.25))
    total = (wp + wa + ws) or 1.0
    wp, wa, ws = wp / total, wa / total, ws / total

    rep = reputation_score(cand.get("venue"), cand.get("metrics"))
    acc = (cand.get("posterior") or {}).get("mean", 0.25)
    turn = ((cand.get("venue") or {}).get("turnaround_resolved") or {}).get("days")
    spd = speed_score(turn)
    return round(wp * rep + wa * acc + ws * spd, 4)


def _decision_date(cand: dict) -> tuple[date | None, date | None, int | None]:
    """Return (submission_date, decision_date, review_days) for an upcoming venue option."""
    v = cand.get("venue") or {}
    turn = (v.get("turnaround_resolved") or {}).get("days")
    nd = v.get("next_deadline")
    if v.get("kind") == "journal" or cand.get("type") == "journal":
        return None, None, turn or 90
    if not nd or not nd.get("date"):
        return None, None, turn
    sub = date.fromisoformat(nd["date"])
    # Check if that edition has an explicit notification date after submission
    ed = next((e for e in v.get("editions", []) if e.get("year") == nd.get("year")), None)
    notif = None
    if ed:
        notifs = [date.fromisoformat(d["date"]) for d in ed.get("dates", [])
                  if d.get("kind") == "notification" and d.get("date") and date.fromisoformat(d["date"]) > sub]
        if notifs:
            notif = min(notifs)
    if notif is None and turn:
        notif = sub + timedelta(days=int(turn))
    elif notif is None:
        notif = sub + timedelta(days=75)
    return sub, notif, (notif - sub).days


def build_strategy_pathways(candidates: list[dict], weights: dict | None = None, limit: int = 4,
                            revision_buffer_days: int = 14) -> list[dict]:
    """Build feasible two-step sequential submission plans (Step 1 conference -> if rejected -> Step 2 fallback).

    Step 1 must be a conference with an upcoming deadline. Step 2 is either a later conference whose submission
    deadline lies at least `revision_buffer_days` after Step 1's expected notification date, or a rolling journal.
    """
    viable = [c for c in candidates if (c.get("posterior") or {}).get("fit_signal", 0) >= -0.6]
    if len(viable) < 2:
        viable = list(candidates)

    plans = []
    for a in viable:
        sub_a, dec_a, rev_a = _decision_date(a)
        if sub_a is None or dec_a is None:
            continue  # Step 1 should be a dated venue so a concrete timeline exists
        rep_a = reputation_score(a.get("venue"), a.get("metrics"))
        pa = a["posterior"]["mean"]
        pa_lo, pa_hi = a["posterior"]["ci80"]
        ua = candidate_utility(a, weights)

        for b in viable:
            if b["key"] == a["key"]:
                continue
            rep_b = reputation_score(b.get("venue"), b.get("metrics"))
            # Avoid suggesting a strictly harder, lower-acceptance venue as the fallback after rejection
            pb = b["posterior"]["mean"]
            if rep_b > rep_a + 0.12 and pb < pa:
                continue

            is_journal_b = (b.get("venue") or {}).get("kind") == "journal" or b.get("type") == "journal"
            sub_b, dec_b, rev_b = _decision_date(b)
            if is_journal_b:
                ready_b = dec_a + timedelta(days=revision_buffer_days)
                fin_b = ready_b + timedelta(days=int(rev_b or 90))
                gap_days = revision_buffer_days
            else:
                if sub_b is None or dec_b is None:
                    continue
                gap_days = (sub_b - dec_a).days
                if gap_days < revision_buffer_days or gap_days > 300:
                    continue
                ready_b, fin_b = sub_b, dec_b

            pb_lo, pb_hi = b["posterior"]["ci80"]
            cum_mean = 1.0 - (1.0 - pa) * (1.0 - pb)
            cum_lo = 1.0 - (1.0 - pa_lo) * (1.0 - pb_lo)
            cum_hi = 1.0 - (1.0 - pa_hi) * (1.0 - pb_hi)
            ub = candidate_utility(b, weights)
            # Expected utility of trying A first, and B if A rejects
            seq_score = pa * ua + (1.0 - pa) * 0.92 * ub
            name_a = (a.get("venue") or {}).get("short") or a["name"]
            name_b = (b.get("venue") or {}).get("short") or b["name"]
            if is_journal_b:
                summary = (f"Try {name_a} by {sub_a.isoformat()} (decision ~{dec_a.isoformat()}); "
                           f"if rejected, submit a revised version to {name_b} (rolling journal).")
            else:
                summary = (f"Try {name_a} by {sub_a.isoformat()} (decision ~{dec_a.isoformat()}); "
                           f"if rejected, {gap_days} days remain before {name_b} ({ready_b.isoformat()}).")

            plans.append({
                "step1_key": a["key"],
                "step1_name": name_a,
                "step1_submit": sub_a.isoformat(),
                "step1_decision": dec_a.isoformat(),
                "step1_prob": round(pa, 4),
                "step1_ci80": [round(pa_lo, 4), round(pa_hi, 4)],
                "step2_key": b["key"],
                "step2_name": name_b,
                "step2_is_journal": is_journal_b,
                "step2_submit": ready_b.isoformat(),
                "step2_decision": fin_b.isoformat(),
                "step2_prob": round(pb, 4),
                "step2_ci80": [round(pb_lo, 4), round(pb_hi, 4)],
                "revision_days": gap_days,
                "cumulative_prob": round(cum_mean, 4),
                "cumulative_ci80": [round(cum_lo, 4), round(cum_hi, 4)],
                "score": round(seq_score, 4),
                "summary": summary,
            })

    # Deduplicate so the top plans don't all repeat the exact same (step1, step2) or monopolise one pair
    plans.sort(key=lambda p: (-p["score"], -p["cumulative_prob"]))
    picked, seen_first = [], {}
    for p in plans:
        if seen_first.get(p["step1_key"], 0) >= 2:
            continue
        picked.append(p)
        seen_first[p["step1_key"]] = seen_first.get(p["step1_key"], 0) + 1
        if len(picked) >= limit:
            break
    return picked
