from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "ECVA_PAPERS_URL",
    "fetch_ecva_papers",
]

ECVA_PAPERS_URL = "https://www.ecva.net/papers.php"


def fetch_ecva_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch accepted ECCV papers and direct PDF links from ECVA."""
    if venue != "eccv":
        return []

    with build_sync_client(timeout=30.0) as client:
        resp = client.get(ECVA_PAPERS_URL)
        resp.raise_for_status()
        return _parse_ecva_html(resp.text, year=year)


def _parse_ecva_html(html: str, *, year: int) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    year_marker = f"eccv_{year}/"
    records: list[PaperRecord] = []

    for idx, dt in enumerate(soup.select("dt.ptitle"), start=1):
        authors_dd = dt.find_next_sibling("dd")
        links_dd = authors_dd.find_next_sibling("dd") if authors_dd is not None else None
        if links_dd is None:
            continue

        pdf_url: str | None = None
        supp_url: str | None = None
        for anchor in links_dd.select("a"):
            href = (anchor.get("href") or "").strip()
            if not href or year_marker not in href.lower():
                continue
            label = anchor.get_text(" ", strip=True).lower()
            full_url = urljoin(ECVA_PAPERS_URL, href)
            if label == "pdf" or (href.lower().endswith(".pdf") and "-supp" not in href.lower()):
                pdf_url = full_url
            elif "supplementary" in label or "-supp" in href.lower():
                supp_url = full_url

        if not pdf_url:
            continue

        title = dt.get_text(" ", strip=True)
        authors_raw = authors_dd.get_text(" ", strip=True) if authors_dd is not None else ""
        authors = [a.strip() for a in authors_raw.split(",") if a.strip()]
        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = f"eccv{year}_{stem}" if stem else f"eccv{year}_{idx:05d}"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="eccv",
                year=year,
                source="ecva",
                authors=authors,
                track="main",
                decision="Accept",
                pdf_url=pdf_url,
                supp_url=supp_url,
            )
        )
    return records
