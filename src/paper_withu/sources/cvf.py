from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "CVF_BASE_URL",
    "CVF_VENUE_NAMES",
    "fetch_cvf_papers",
]

CVF_BASE_URL = "https://openaccess.thecvf.com/"

CVF_VENUE_NAMES: dict[str, str] = {
    "cvpr": "CVPR",
    "iccv": "ICCV",
    "wacv": "WACV",
}


def fetch_cvf_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch accepted papers and direct PDF links from CVF Open Access."""
    prefix = CVF_VENUE_NAMES.get(venue)
    if prefix is None:
        return []

    conf_path = f"{prefix}{year}"
    all_url = urljoin(CVF_BASE_URL, f"{conf_path}?day=all")

    with build_sync_client(timeout=30.0) as client:
        resp = client.get(all_url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        records = _parse_cvf_page(resp.text, venue=venue, year=year, base_url=all_url)
        if records:
            return records

        # Fallback for editions whose root page splits listings by conference day.
        root_url = urljoin(CVF_BASE_URL, conf_path)
        root_resp = client.get(root_url)
        if root_resp.status_code != 200:
            return []
        soup = BeautifulSoup(root_resp.text, "lxml")
        day_urls = [
            urljoin(root_url, a["href"])
            for a in soup.select("a[href*='?day=']")
            if a.get("href")
        ]
        seen: set[str] = set()
        merged: list[PaperRecord] = []
        for day_url in dict.fromkeys(day_urls):
            day_resp = client.get(day_url)
            if day_resp.status_code != 200:
                continue
            for item in _parse_cvf_page(day_resp.text, venue=venue, year=year, base_url=day_url):
                if item.paper_id not in seen:
                    seen.add(item.paper_id)
                    merged.append(item)
        return merged


def _parse_cvf_page(
    html: str,
    *,
    venue: str,
    year: int,
    base_url: str,
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []

    for idx, dt in enumerate(soup.select("dt.ptitle"), start=1):
        title = dt.get_text(" ", strip=True)
        if not title:
            continue
        authors_dd = dt.find_next_sibling("dd")
        links_dd = authors_dd.find_next_sibling("dd") if authors_dd is not None else None

        authors: list[str] = []
        if authors_dd is not None:
            raw_authors = authors_dd.get_text(" ", strip=True)
            authors = [part.strip() for part in raw_authors.split(",") if part.strip()]

        pdf_url: str | None = None
        supp_url: str | None = None
        if links_dd is not None:
            for anchor in links_dd.select("a"):
                label = anchor.get_text(" ", strip=True).lower()
                href = (anchor.get("href") or "").strip()
                if not href:
                    continue
                if label == "pdf" or (pdf_url is None and href.lower().endswith("_paper.pdf")):
                    pdf_url = urljoin(base_url, href)
                elif label == "supp" or "supplemental" in href.lower():
                    supp_url = urljoin(base_url, href)

        if not pdf_url:
            continue

        records.append(
            PaperRecord(
                paper_id=f"{venue}{year}_{idx:05d}",
                title=title,
                venue=venue,
                year=year,
                source="cvf",
                authors=authors,
                track="main",
                decision="Accept",
                pdf_url=pdf_url,
                supp_url=supp_url,
            )
        )
    return records
