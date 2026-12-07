"""Read a scholarly paper from a pasted link (arXiv abs/pdf, OpenReview, DOI, or public PDF/HTML page)."""
from __future__ import annotations

import html
import ipaddress
import re
import socket
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from . import extract
from .external import UpstreamError, openalex

ARXIV_RE = re.compile(
    r"(?:(?:arxiv\.org|ar5iv[^\s/]*)/(?:abs|pdf|html|e-print)/|arxiv:\s*)(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)",
    re.I,
)
DOI_RE = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
OPENREVIEW_RE = re.compile(r"openreview\.net/(?:forum|pdf)\?[^#]*\bid=([A-Za-z0-9_-]+)", re.I)
USER_AGENT = "Callboard/2.0 (+https://github.com/fabian-lu/callboard)"
MAX_REDIRECTS = 3  # followed by hand, so that every hop passes the SSRF check


def _check_public_url(url: str) -> str:
    """Validate http(s) URL and ensure all resolved IPs are global (prevents SSRF to internal services)."""
    s = url.strip()
    parts = urlsplit(s)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise HTTPException(400, "Please give a valid https:// paper URL, arXiv link or DOI.")
    host = parts.hostname
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise HTTPException(400, f"Could not resolve host '{host}'.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise HTTPException(400, "Private or local network URLs are not allowed.")
    return s


def _reconstruct_oa_abstract(inv: dict | None) -> str | None:
    if not isinstance(inv, dict) or not inv:
        return None
    words: dict[int, str] = {}
    for token, positions in inv.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int) and 0 <= pos < 20_000:
                    words[pos] = str(token)
    if not words:
        return None
    return " ".join(words[i] for i in sorted(words))


def _meta_all(body: str, name: str) -> list[str]:
    out: list[str] = []
    for pat in (
        rf'<meta[^>]+(?:name|property)=["\']{re.escape(name)}["\'][^>]+content=["\'](.*?)["\']',
        rf'<meta[^>]+content=["\'](.*?)["\'][^>]+(?:name|property)=["\']{re.escape(name)}["\']',
    ):
        for m in re.finditer(pat, body, re.I | re.S):
            val = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())
            if val and val not in out:
                out.append(val)
    return out


async def _fetch_arxiv(arxiv_id: str) -> dict:
    clean_id = re.sub(r"\.pdf$", "", arxiv_id, flags=re.I)
    api_url = f"https://export.arxiv.org/api/query?id_list={clean_id}"
    abs_url = f"https://arxiv.org/abs/{clean_id}"
    title, abstract, authors, year = None, None, [], None
    async with httpx.AsyncClient(timeout=6.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        # 1. Primary fast path: arxiv.org/abs HTML (served via Fastly CDN, reliable even when export.arxiv.org stalls)
        try:
            ar = await client.get(abs_url, timeout=6.0)
            if ar.status_code == 200:
                body = ar.text
                title = _meta_tag(body, ("citation_title", "og:title"))
                abstract = _meta_tag(body, ("citation_abstract", "og:description", "description"))
                if not abstract:
                    bm = re.search(r'<blockquote[^>]*class="[^"]*abstract[^"]*"[^>]*>(.*?)</blockquote>', body, re.I | re.S)
                    if bm:
                        raw_abs = re.sub(r'<span[^>]*class="descriptor"[^>]*>.*?</span>', " ", bm.group(1), flags=re.I | re.S)
                        abstract = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw_abs)).split())
                authors = _meta_all(body, "citation_author")
                cdate = _meta_tag(body, ("citation_date", "citation_online_date"))
                if cdate and len(cdate) >= 4 and cdate[:4].isdigit():
                    year = int(cdate[:4])
        except Exception:
            pass

        # 2. Fallback to export.arxiv.org Atom API if title or abstract is still missing
        if not title or not abstract:
            try:
                r = await client.get(api_url, timeout=5.0)
                if r.status_code == 200 and "<entry>" in r.text:
                    ns = {"a": "http://www.w3.org/2005/Atom"}
                    root = ET.fromstring(r.text)
                    entry = root.find("a:entry", ns)
                    if entry is not None:
                        t_el = entry.find("a:title", ns)
                        s_el = entry.find("a:summary", ns)
                        p_el = entry.find("a:published", ns)
                        if not title and t_el is not None and t_el.text:
                            title = " ".join(t_el.text.split())
                        if not abstract and s_el is not None and s_el.text:
                            abstract = " ".join(s_el.text.split())
                        if not year and p_el is not None and p_el.text and len(p_el.text) >= 4 and p_el.text[:4].isdigit():
                            year = int(p_el.text[:4])
                        if not authors:
                            authors = [" ".join((a.findtext("a:name", default="", namespaces=ns)).split())
                                       for a in entry.findall("a:author", ns)]
                            authors = [a for a in authors if a]
            except Exception:
                pass

        # 3. Also attempt to fetch the PDF text so full sections/methods are available
        pdf_text, pages = None, None
        try:
            pr = await client.get(f"https://arxiv.org/pdf/{clean_id}", timeout=12.0)
            if pr.status_code == 200 and pr.content[:5] == b"%PDF-" and len(pr.content) <= extract.MAX_BYTES:
                ext = await run_in_threadpool(extract.extract_bytes, f"{clean_id}.pdf", pr.content)
                pdf_text = ext["text"]
                pages = ext["pages"]
        except Exception:
            pass

    if not title and not pdf_text:
        raise HTTPException(404, f"Could not find arXiv paper '{clean_id}'.")

    header_parts = []
    if title:
        header_parts.append(f"Title: {title}")
    if authors:
        header_parts.append(f"Authors: {', '.join(authors[:12])}")
    if abstract:
        header_parts.append(f"Abstract: {abstract}")
    combined = "\n\n".join(header_parts)
    if pdf_text:
        combined = f"{combined}\n\nFull text excerpt:\n{pdf_text}" if combined else pdf_text

    return {
        "title": title or f"arXiv:{clean_id}",
        "abstract": abstract,
        "authors": authors[:12],
        "year": year,
        "pages": pages,
        "url": f"https://arxiv.org/abs/{clean_id}",
        "source": "arxiv",
        "text": combined[:extract.MAX_CHARS],
    }


async def _fetch_openreview(note_id: str) -> dict:
    async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        for base in ("https://api2.openreview.net/notes", "https://api.openreview.net/notes"):
            try:
                r = await client.get(base, params={"id": note_id})
                if r.status_code != 200:
                    continue
                notes = (r.json() or {}).get("notes") or []
                if not notes:
                    continue
                content = notes[0].get("content") or {}

                def _val(v):
                    return v.get("value") if isinstance(v, dict) else v

                title = _val(content.get("title"))
                abstract = _val(content.get("abstract"))
                authors = _val(content.get("authors")) or []
                if title or abstract:
                    text = "\n\n".join(x for x in [
                        f"Title: {title}" if title else None,
                        f"Authors: {', '.join(authors[:12])}" if isinstance(authors, list) and authors else None,
                        f"Abstract: {abstract}" if abstract else None,
                    ] if x)
                    return {
                        "title": str(title or note_id),
                        "abstract": str(abstract) if abstract else None,
                        "authors": [str(a) for a in authors[:12]] if isinstance(authors, list) else [],
                        "year": None,
                        "pages": None,
                        "url": f"https://openreview.net/forum?id={note_id}",
                        "source": "openreview",
                        "text": text[:extract.MAX_CHARS],
                    }
            except Exception:
                continue
    raise HTTPException(404, f"Could not read OpenReview submission '{note_id}'.")


async def _fetch_doi(doi: str) -> dict | None:
    clean_doi = doi.rstrip(".,;)")
    try:
        w = await openalex(f"/works/https://doi.org/{clean_doi}")
    except UpstreamError:
        return None
    except Exception:
        return None
    title = w.get("title") or w.get("display_name")
    abstract = _reconstruct_oa_abstract(w.get("abstract_inverted_index"))
    if not title and not abstract:
        return None
    authors = [
        (a.get("author") or {}).get("display_name")
        for a in (w.get("authorships") or [])
        if (a.get("author") or {}).get("display_name")
    ]
    text = "\n\n".join(x for x in [
        f"Title: {title}" if title else None,
        f"Authors: {', '.join(authors[:12])}" if authors else None,
        f"Abstract: {abstract}" if abstract else None,
    ] if x)
    return {
        "title": title,
        "abstract": abstract,
        "authors": authors[:12],
        "year": w.get("publication_year"),
        "pages": None,
        "url": f"https://doi.org/{clean_doi}",
        "source": "doi",
        "text": text[:extract.MAX_CHARS],
    }


def _meta_tag(body: str, names: tuple[str, ...]) -> str | None:
    for n in names:
        m = re.search(rf'<meta[^>]+(?:name|property)=["\']{re.escape(n)}["\'][^>]+content=["\'](.*?)["\']', body, re.I | re.S)
        if not m:
            m = re.search(rf'<meta[^>]+content=["\'](.*?)["\'][^>]+(?:name|property)=["\']{re.escape(n)}["\']', body, re.I | re.S)
        if m:
            val = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())
            if val:
                return val
    return None


async def fetch_paper(raw_url_or_id: str) -> dict:
    """Fetch paper metadata and text from an arXiv link/id, OpenReview URL, DOI, or public PDF/HTML URL.

    Parameters
    ----------
    raw_url_or_id : str
        What the user pasted: an arXiv link or id, an OpenReview URL, a DOI (link) or any public URL.

    Returns
    -------
    dict
        ``title``, ``abstract``, ``authors``, ``year``, ``pages``, ``url`` (where the text came from),
        ``source`` and ``text``.

    Raises
    ------
    fastapi.HTTPException
        400 for an unusable or non-public URL, 404 for an unknown arXiv/OpenReview id, 422 when the page
        cannot be fetched or read. Redirects of a generic URL are followed by hand (relative ``Location``
        headers included), at most `MAX_REDIRECTS`, and every hop must resolve to a public address.
    """
    s = raw_url_or_id.strip()
    if not s:
        raise HTTPException(400, "Give a paper URL, arXiv link or DOI.")

    m_arxiv = ARXIV_RE.search(s)
    if m_arxiv:
        return await _fetch_arxiv(m_arxiv.group(1))
    if re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", s):
        return await _fetch_arxiv(s)

    m_or = OPENREVIEW_RE.search(s)
    if m_or:
        return await _fetch_openreview(m_or.group(1))

    m_doi = DOI_RE.search(s)
    if m_doi and ("doi.org/" in s.lower() or s.startswith("10.")):
        hit = await _fetch_doi(m_doi.group(1))
        if hit:
            return hit

    url = await run_in_threadpool(_check_public_url, s if "://" in s else f"https://{s}")
    async with httpx.AsyncClient(timeout=14.0, headers={"User-Agent": USER_AGENT}, follow_redirects=False) as client:
        cur = url
        r = None
        try:
            for _ in range(MAX_REDIRECTS + 1):
                await run_in_threadpool(_check_public_url, cur)
                r = await client.get(cur)
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    cur = urljoin(cur, r.headers["location"])  # relative, root-relative or absolute
                    continue
                break
            else:  # still redirecting: `cur` was never fetched (nor checked), so there is nothing to read
                raise HTTPException(
                    422, "That link redirects too many times. Upload the PDF or paste the abstract instead.")
        except httpx.HTTPError as exc:
            raise HTTPException(
                422,
                f"Could not reach that link ({exc.__class__.__name__}). Upload the PDF or paste the abstract instead.",
            )

    if r is None or r.status_code >= 400:
        raise HTTPException(422, f"Could not fetch that link (HTTP {r.status_code if r else 'timeout'}). Upload the PDF or paste the abstract instead.")

    ct = (r.headers.get("content-type") or "").lower()
    if "application/pdf" in ct or r.content[:5] == b"%PDF-":
        ext = await run_in_threadpool(extract.extract_bytes, cur.rsplit("/", 1)[-1] or "paper.pdf", r.content)
        first_line = next((ln.strip() for ln in ext["text"].splitlines() if len(ln.strip()) > 6), "Imported PDF paper")
        return {
            "title": first_line[:220],
            "abstract": None,
            "authors": [],
            "year": None,
            "pages": ext["pages"],
            "url": cur,
            "source": "pdf_url",
            "text": ext["text"],
        }

    body = r.text
    title = _meta_tag(body, ("citation_title", "dc.title", "og:title"))
    if not title:
        tm = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
        if tm:
            title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", tm.group(1))).split())
    abstract = _meta_tag(body, ("citation_abstract", "dc.description", "description", "og:description"))
    cleaned = re.sub(r"<(?:script|style|nav|header|footer|noscript)[^>]*>.*?</(?:script|style|nav|header|footer|noscript)>", " ", body, flags=re.I | re.S)
    plain = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cleaned)).split())
    if len(plain) < 60 and not abstract:
        raise HTTPException(422, "That page did not contain readable paper text. Try pasting the PDF link or abstract.")
    text = "\n\n".join(x for x in [
        f"Title: {title}" if title else None,
        f"Abstract: {abstract}" if abstract else None,
        plain[:extract.MAX_CHARS],
    ] if x)
    return {
        "title": (title or "Paper from link")[:240],
        "abstract": abstract,
        "authors": [],
        "year": None,
        "pages": None,
        "url": cur,
        "source": "web",
        "text": text[:extract.MAX_CHARS],
    }
