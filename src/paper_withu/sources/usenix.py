from __future__ import annotations

import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..http_utils import build_sync_client, request_with_retry
from ..models import PaperRecord

__all__ = [
    "USENIX_BASE_URL",
    "USENIX_VENUES",
    "fetch_usenix_papers",
    "resolve_usenix_pdf_url",
]

USENIX_BASE_URL = "https://www.usenix.org"
USENIX_VENUES = frozenset({"osdi", "nsdi", "fast", "atc", "usenixsecurity"})

_AWARD_RE = re.compile(
    r"(awarded\s+[^.!]+|best\s+paper[^.!]*|distinguished\s+artifact[^.!]*)",
    re.IGNORECASE,
)


def fetch_usenix_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch accepted papers metadata from a USENIX technical-sessions page."""
    if venue not in USENIX_VENUES:
        return []

    slug = f"{venue}{year % 100:02d}"
    sessions_url = f"{USENIX_BASE_URL}/conference/{slug}/technical-sessions"

    with build_sync_client(timeout=45.0) as client:
        resp = client.get(sessions_url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_usenix_sessions_html(resp.text, venue=venue, year=year, base_url=sessions_url)


async def resolve_usenix_pdf_url(client: httpx.AsyncClient, presentation_url: str) -> str | None:
    """Resolve the direct open-access PDF URL from a USENIX presentation page."""
    try:
        resp = await request_with_retry(client, "GET", presentation_url, max_retries=2)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "lxml")
    meta = soup.select_one('meta[name="citation_pdf_url"]')
    if meta and meta.get("content"):
        return urljoin(presentation_url, str(meta["content"]).strip())

    for anchor in soup.select('a[href$=".pdf"]'):
        href = (anchor.get("href") or "").strip()
        if href and "full_proceedings" not in href.lower():
            return urljoin(presentation_url, href)
    return None


def _parse_usenix_sessions_html(
    html: str,
    *,
    venue: str,
    year: int,
    base_url: str,
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []
    seen_ids: set[str] = set()

    for idx, article in enumerate(soup.select("article.node-paper"), start=1):
        people_div = article.select_one("div.field-name-field-paper-people-text")
        if people_div is None:
            continue
        title_anchor = article.select_one("h2 a[href]")
        if title_anchor is None:
            continue
        title = title_anchor.get_text(" ", strip=True)
        if not title:
            continue

        pres_url = urljoin(base_url, str(title_anchor["href"]).strip())
        stem = pres_url.rstrip("/").split("/")[-1]
        paper_id = f"{venue}{year}_{stem}" if stem else f"{venue}{year}_{idx:04d}"
        if paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)

        authors, awards = _extract_usenix_authors_and_awards(people_div)
        decision = awards[0] if awards else "Accept"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue=venue,
                year=year,
                source="usenix",
                authors=authors,
                track="main",
                decision=decision,
                awards=awards,
                pdf_url=None,
                extra={"resolve_url": pres_url, "resolve_kind": "usenix"},
            )
        )
    return records


def _extract_usenix_authors_and_awards(people_div) -> tuple[list[str], list[str]]:
    raw_text = people_div.get_text(" ", strip=True)
    awards = [match.group(1).strip() for match in _AWARD_RE.finditer(raw_text)]

    clone = BeautifulSoup(str(people_div), "lxml")
    for tag in clone.select("em, strong"):
        tag.decompose()
    cleaned = clone.get_text(" ", strip=True)
    cleaned = re.sub(r"\s*;\s*", ", ", cleaned)
    cleaned = re.sub(r"\band\b", ",", cleaned)
    authors = [part.strip(" ,;") for part in cleaned.split(",") if part.strip(" ,;")]
    return authors, awards
