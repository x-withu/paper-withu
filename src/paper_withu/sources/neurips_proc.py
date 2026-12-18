from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "NEURIPS_PROCEEDINGS_BASE",
    "fetch_neurips_proceedings_papers",
]

NEURIPS_PROCEEDINGS_BASE = "https://proceedings.neurips.cc"
_HASH_TRACK_RE = re.compile(
    r"/paper_files/paper/\d+/hash/([0-9a-f]+)-Abstract(?:-([^.]+))?\.html$"
)


def fetch_neurips_proceedings_papers(
    venue: str,
    year: int,
    *,
    all_tracks: bool = False,
) -> list[PaperRecord]:
    """Fetch accepted NeurIPS papers and direct PDF links from proceedings.neurips.cc."""
    if venue != "neurips":
        return []

    index_url = f"{NEURIPS_PROCEEDINGS_BASE}/paper_files/paper/{year}"
    with build_sync_client(timeout=30.0) as client:
        resp = client.get(index_url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_neurips_proceedings_html(resp.text, year=year, all_tracks=all_tracks)


def _parse_neurips_proceedings_html(
    html: str,
    *,
    year: int,
    all_tracks: bool = False,
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []

    for anchor in soup.select("a[href*='-Abstract']"):
        href = (anchor.get("href") or "").strip()
        match = _HASH_TRACK_RE.search(href)
        if not match:
            continue
        paper_hash, raw_track = match.groups()
        track = raw_track or "Conference"
        if not all_tracks and raw_track and raw_track.lower() not in {"conference", "main"}:
            continue

        pdf_href = href.replace("/hash/", "/file/").replace("-Abstract", "-Paper").replace(".html", ".pdf")
        pdf_url = urljoin(NEURIPS_PROCEEDINGS_BASE, pdf_href)
        title = anchor.get_text(" ", strip=True)
        if not title:
            continue

        authors: list[str] = []
        parent = anchor.parent
        if parent is not None:
            author_el = parent.find("i")
            if author_el is not None:
                authors = [a.strip() for a in author_el.get_text(" ", strip=True).split(",") if a.strip()]

        records.append(
            PaperRecord(
                paper_id=f"neurips{year}_{paper_hash[:12]}",
                title=title,
                venue="neurips",
                year=year,
                source="neurips_proc",
                authors=authors,
                track=track,
                decision="Accept",
                pdf_url=pdf_url,
                extra={"hash": paper_hash},
            )
        )
    return records
