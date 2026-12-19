from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "PMLR_BASE_URL",
    "PMLR_VENUE_PATTERNS",
    "find_pmlr_volume",
    "fetch_pmlr_papers",
]

PMLR_BASE_URL = "https://proceedings.mlr.press/"

PMLR_VENUE_PATTERNS: dict[str, tuple[str, ...]] = {
    "icml": ("icml", "international conference on machine learning"),
    "aistats": ("aistats", "artificial intelligence and statistics"),
    "colt": ("colt", "conference on learning theory"),
    "uai": ("uai", "uncertainty in artificial intelligence"),
    "corl": ("corl", "conference on robot learning"),
    "alt": ("alt", "algorithmic learning theory"),
    "acml": ("acml", "asian conference on machine learning"),
    "midl": ("midl", "medical imaging with deep learning"),
    "chil": ("chil", "conference on health, inference, and learning"),
    "l4dc": ("l4dc", "learning for dynamics and control"),
    "cpal": ("cpal", "conference on parsimony and learning"),
    "automl": ("automl", "automated machine learning"),
}

_VOL_HREF_RE = re.compile(r"^v\d+$")


def find_pmlr_volume(index_html: str, venue: str, year: int) -> str | None:
    """Find the official PMLR volume id (e.g. 'v306') matching venue and year."""
    patterns = PMLR_VENUE_PATTERNS.get(venue)
    if not patterns:
        return None

    soup = BeautifulSoup(index_html, "lxml")
    year_token = str(year)
    candidates: list[tuple[int, str]] = []

    for item in soup.select("li"):
        anchor = item.find("a")
        if anchor is None:
            continue
        vol = (anchor.get("href") or "").strip().strip("/")
        if not _VOL_HREF_RE.match(vol):
            continue
        text = " ".join(item.get_text(" ", strip=True).split())
        lowered = text.lower()
        if year_token not in lowered:
            continue
        if not any(_contains_phrase(lowered, pat) for pat in patterns):
            continue
        # Exclude colocated workshops that reference the parent venue ("... at ICML 2025").
        if f" at {venue}" in lowered or "workshop" in lowered:
            continue
        priority = 0 if f"proceedings of {venue} {year_token}" in lowered else 1
        candidates.append((priority, vol))

    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0])
    return candidates[0][1]


def fetch_pmlr_papers(venue: str, year: int, *, volume: str | None = None) -> list[PaperRecord]:
    """Fetch all papers and direct PDF links from a PMLR proceedings volume."""
    if volume is None and venue not in PMLR_VENUE_PATTERNS:
        return []

    with build_sync_client(timeout=30.0) as client:
        vol = volume
        if vol is None:
            index_resp = client.get(PMLR_BASE_URL)
            index_resp.raise_for_status()
            vol = find_pmlr_volume(index_resp.text, venue, year)
        if not vol:
            return []

        vol_url = urljoin(PMLR_BASE_URL, f"{vol.strip('/')}/")
        vol_resp = client.get(vol_url)
        vol_resp.raise_for_status()
        return _parse_pmlr_volume_html(vol_resp.text, venue=venue, year=year, volume=vol, base_url=vol_url)


def _parse_pmlr_volume_html(
    html: str,
    *,
    venue: str,
    year: int,
    volume: str,
    base_url: str,
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []

    for idx, div in enumerate(soup.select("div.paper"), start=1):
        title_el = div.select_one("p.title")
        title = title_el.get_text(" ", strip=True) if title_el else ""
        if not title or title.lower().endswith(": preface") or title.lower() == "preface":
            continue

        pdf_url: str | None = None
        supp_url: str | None = None
        for link in div.select("p.links a"):
            label = link.get_text(" ", strip=True).lower()
            href = (link.get("href") or "").strip()
            if not href:
                continue
            full_href = urljoin(base_url, href)
            if "download pdf" in label or (pdf_url is None and href.lower().endswith(".pdf") and "supp" not in label):
                pdf_url = full_href
            elif "supplementary" in label:
                supp_url = full_href

        if not pdf_url:
            continue

        authors_el = div.select_one("span.authors")
        authors_raw = authors_el.get_text(" ", strip=True) if authors_el else ""
        authors = [a.strip() for a in authors_raw.replace("\xa0", " ").split(",") if a.strip()]
        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = f"{volume}_{stem}" if stem else f"{volume}_{idx:04d}"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue=venue,
                year=year,
                source="pmlr",
                authors=authors,
                track=volume,
                decision="Accept",
                pdf_url=pdf_url,
                supp_url=supp_url,
                extra={"volume": volume},
            )
        )
    return records


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"\b{re.escape(phrase)}\b", text) is not None
