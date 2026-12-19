from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "IJCAI_PROCEEDINGS_BASE",
    "fetch_ijcai_papers",
]

IJCAI_PROCEEDINGS_BASE = "https://www.ijcai.org/proceedings/"
_DOI_RE = re.compile(r"doi:([^\s]+)", re.IGNORECASE)


def fetch_ijcai_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch accepted IJCAI papers and direct PDF links from ijcai.org/proceedings."""
    if venue != "ijcai":
        return []

    index_url = f"{IJCAI_PROCEEDINGS_BASE}{year}/"
    with build_sync_client(timeout=60.0) as client:
        resp = client.get(index_url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_ijcai_html(resp.text, year=year, base_url=index_url)


def _parse_ijcai_html(html: str, *, year: int, base_url: str) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []
    seen_ids: set[str] = set()

    for idx, wrapper in enumerate(soup.select("div.paper_wrapper"), start=1):
        title_el = wrapper.select_one("a.title")
        if title_el is None:
            continue
        title = title_el.get_text(" ", strip=True)
        if not title:
            continue

        pdf_url: str | None = None
        for anchor in wrapper.select("a[href]"):
            href = (anchor.get("href") or "").strip()
            label = anchor.get_text(" ", strip=True).lower()
            if label == "pdf" or href.lower().endswith(".pdf"):
                pdf_url = urljoin(base_url, href)
                break
        if not pdf_url:
            continue

        author_links = wrapper.select("div.authors a")
        if author_links:
            authors = [a.get_text(" ", strip=True) for a in author_links if a.get_text(" ", strip=True)]
        else:
            authors_div = wrapper.select_one("div.authors")
            raw_authors = authors_div.get_text(" ", strip=True) if authors_div is not None else ""
            authors = [a.strip() for a in raw_authors.split(",") if a.strip()]

        track_el = wrapper.find_previous(["h2", "h3"])
        track = track_el.get_text(" ", strip=True) if track_el is not None else "Main Track"

        details_div = wrapper.select_one("div.details")
        details_text = details_div.get_text(" ", strip=True) if details_div is not None else ""
        doi_match = _DOI_RE.search(details_text)
        doi = doi_match.group(1) if doi_match else None

        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = f"ijcai{year}_{stem}" if stem else f"ijcai{year}_{idx:04d}"
        if paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="ijcai",
                year=year,
                source="ijcai",
                authors=authors,
                track=track,
                decision="Accept",
                pdf_url=pdf_url,
                extra={"doi": doi},
            )
        )
    return records
