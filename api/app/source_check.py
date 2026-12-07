"""Server-side verification of official source URLs for maintainer-confirmed dates."""
from __future__ import annotations

import html
import ipaddress
import re
import socket
from datetime import date
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException

from . import core, extract

USER_AGENT = "Callboard/2.0 (+https://github.com/fabian-lu/callboard)"
MAX_REDIRECTS = 5
TIMEOUT_S = 15.0

AGGREGATORS = (
    "wikicfp.",
    "aideadlin.",
    "conferenceindex.",
    "easychair.org/cfp",
    "ccfddl.",
    "github.com/ccfddl",
    "conference-service.",
    "allconferencealert.",
    "call4paper.",
    "10times.",
    "researchbib.",
    "waset.",
)

_MONTH_ALIASES = {
    1: "jan(?:uary)?",
    2: "feb(?:ruary)?",
    3: "mar(?:ch)?",
    4: "apr(?:il)?",
    5: "may",
    6: "jun(?:e)?",
    7: "jul(?:y)?",
    8: "aug(?:ust)?",
    9: "sep(?:t|tember)?",
    10: "oct(?:ober)?",
    11: "nov(?:ember)?",
    12: "dec(?:ember)?",
}


def date_patterns(iso: str) -> list[re.Pattern[str]]:
    """Compiled patterns matching common human and ISO representations of `YYYY-MM-DD`."""
    d = date.fromisoformat(str(iso)[:10])
    m = _MONTH_ALIASES[d.month]
    day = d.day
    pats = [
        rf"\b{d.year}[-/.]0?{d.month}[-/.]0?{day}\b",
        rf"\b0?{day}[./-]0?{d.month}[./-]{d.year}\b",
        rf"\b0?{d.month}[/-]0?{day}[/-]{d.year}\b",
        rf"\b(?:{m})\.?\s+0?{day}(?:st|nd|rd|th)?\b",
        rf"\b0?{day}(?:st|nd|rd|th)?(?:\s*[-–—]\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s+(?:of\s+)?(?:{m})\.?\b",
    ]
    return [re.compile(p, re.I) for p in pats]


def text_mentions_date(text: str, iso: str) -> bool:
    return any(p.search(text) for p in date_patterns(iso))


def _check_safe_public_url(url: str) -> str:
    s = (url or "").strip()
    parts = urlsplit(s)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise HTTPException(422, "Confirmed dates require a valid http(s) official source URL.")
    low = s.lower()
    if any(agg in low for agg in AGGREGATORS):
        raise HTTPException(
            422,
            "Confirmed dates must cite an official venue webpage rather than a third-party deadline aggregator.",
        )
    host = parts.hostname
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise HTTPException(
            422,
            f"Cited source host '{host}' does not resolve in DNS. Leave unannounced dates as 'estimated'.",
        )
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise HTTPException(422, "Cited source URL must resolve to a public internet host.")
    return s


def fetch_source_text(url: str) -> str:
    """Fetch a public webpage or PDF with SSRF-checked redirects and return normalized plain text."""
    current = _check_safe_public_url(url)
    with httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT}, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                r = client.get(current)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    422,
                    f"Could not reach cited source '{current}' ({exc.__class__.__name__}). Leave status as 'estimated'.",
                )
            if r.status_code in (301, 302, 303, 307, 308):
                loc = r.headers.get("location")
                if not loc:
                    break
                current = _check_safe_public_url(urljoin(current, loc))
                continue
            if r.status_code >= 400:
                raise HTTPException(
                    422,
                    f"Cited source '{current}' returned HTTP {r.status_code}. Cite a live official page or use 'estimated'.",
                )
            ctype = (r.headers.get("content-type") or "").lower()
            if "application/pdf" in ctype or r.content[:5] == b"%PDF-":
                return extract.extract_bytes("source.pdf", r.content[: extract.MAX_BYTES])["text"]
            raw = r.text
            cleaned = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S | re.I)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            cleaned = html.unescape(cleaned)
            return re.sub(r"\s+", " ", cleaned).strip()
    raise HTTPException(422, f"Cited source '{url}' exceeded redirect limit.")


def newly_confirmed_dates(old: dict | None, new: dict) -> list[str]:
    """ISO dates in `new` marked `confirmed` that were not already confirmed with the same date in `old`."""
    prev_confirmed: set[tuple[tuple[str, str], str]] = set()
    if old:
        for d in old.get("dates") or []:
            if d.get("status") == "confirmed" and d.get("date"):
                prev_confirmed.add((core.date_key(d), str(d["date"])[:10]))
    out: list[str] = []
    for d in new.get("dates") or []:
        if d.get("status") == "confirmed" and d.get("date"):
            iso = str(d["date"])[:10]
            if (core.date_key(d), iso) not in prev_confirmed and iso not in out:
                out.append(iso)
    return out


def verify_maintainer_confirmation(old: dict | None, new: dict, source: str | None) -> None:
    """Ensure any newly confirmed dates submitted via a maintainer token appear on a live official source URL."""
    to_verify = newly_confirmed_dates(old, new)
    if not to_verify:
        return
    if not source or not str(source).strip():
        raise HTTPException(
            422,
            "Confirmed dates require a `source` URL pointing to the official page where the dates appear.",
        )
    text = fetch_source_text(str(source))
    missing = [iso for iso in to_verify if not text_mentions_date(text, iso)]
    if missing:
        joined = ", ".join(missing)
        raise HTTPException(
            422,
            f"Confirmed date(s) {joined} were not found on cited source '{source}'. "
            "Cite the exact official subpage containing the date(s), or keep status as 'estimated'.",
        )
