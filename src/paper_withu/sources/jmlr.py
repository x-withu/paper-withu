from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..http_utils import build_sync_client
from ..models import PaperRecord

__all__ = [
    "JMLR_PAPERS_URL",
    "TMLR_PAPERS_URL",
    "JMLR_VENUES",
    "fetch_jmlr_papers",
]

JMLR_PAPERS_URL = "https://www.jmlr.org/papers/"
TMLR_PAPERS_URL = "https://www.jmlr.org/tmlr/papers/"
JMLR_VENUES = frozenset({"jmlr", "tmlr"})

_YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})\b")
_VOL_HREF_RE = re.compile(r"^/?(?:papers/)?(v\d+)/?$")
_OPENREVIEW_ID_RE = re.compile(r"[?&]id=([A-Za-z0-9_-]+)")
_TMLR_AWARD_CLASSES = frozenset({"featured", "outstanding", "reproducibility", "survey", "j2c"})


def fetch_jmlr_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch papers from JMLR or TMLR static indexes for the given publication year."""
    if venue not in JMLR_VENUES:
        return []

    with build_sync_client(timeout=60.0) as client:
        if venue == "tmlr":
            resp = client.get(TMLR_PAPERS_URL)
            resp.raise_for_status()
            return _parse_tmlr_html(resp.text, year=year)

        idx_resp = client.get(JMLR_PAPERS_URL)
        idx_resp.raise_for_status()
        volume_ids = _find_jmlr_volumes(idx_resp.text, year)
        if not volume_ids:
            return []

        records: list[PaperRecord] = []
        seen_ids: set[str] = set()
        for vol in volume_ids:
            vol_url = urljoin(JMLR_PAPERS_URL, f"{vol}/")
            vol_resp = client.get(vol_url)
            if vol_resp.status_code == 404:
                continue
            vol_resp.raise_for_status()
            for item in _parse_jmlr_volume_html(vol_resp.text, year=year, volume=vol, base_url=vol_url):
                if item.paper_id not in seen_ids:
                    seen_ids.add(item.paper_id)
                    records.append(item)
        return records


def _find_jmlr_volumes(index_html: str, year: int) -> list[str]:
    soup = BeautifulSoup(index_html, "lxml")
    matched: list[str] = []
    for anchor in soup.select("a[href]"):
        href = (anchor.get("href") or "").strip()
        vol_match = _VOL_HREF_RE.match(href)
        if not vol_match:
            continue
        vol = vol_match.group(1)
        context = anchor.parent.get_text(" ", strip=True) if anchor.parent is not None else ""
        if _volume_covers_year(context, year):
            if vol not in matched:
                matched.append(vol)
    return matched


def _volume_covers_year(text: str, year: int) -> bool:
    years = [int(y) for y in _YEAR_RE.findall(text)]
    if not years:
        return False
    if len(years) >= 2:
        return years[0] <= year <= years[-1]
    if "present" in text.lower():
        return year >= years[0]
    return years[0] == year


def _parse_jmlr_volume_html(
    html: str,
    *,
    year: int,
    volume: str,
    base_url: str,
) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []

    for idx, dl in enumerate(soup.select("dl"), start=1):
        dt = dl.find("dt")
        dd = dl.find("dd")
        if dt is None or dd is None:
            continue

        title = dt.get_text(" ", strip=True)
        if not title:
            continue

        dd_text = dd.get_text(" ", strip=True)
        entry_years = [int(y) for y in _YEAR_RE.findall(dd_text)]
        if entry_years and entry_years[-1] != year:
            continue

        pdf_url: str | None = None
        for anchor in dd.select("a[href]"):
            label = anchor.get_text(" ", strip=True).lower()
            href = (anchor.get("href") or "").strip()
            if label == "pdf" or href.lower().endswith(".pdf"):
                pdf_url = urljoin(base_url, href)
                break
        if not pdf_url:
            continue

        author_el = dd.select_one("b i") or dd.find("i")
        authors_raw = author_el.get_text(" ", strip=True) if author_el is not None else ""
        authors = [a.strip() for a in authors_raw.split(",") if a.strip()]
        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = f"jmlr_{volume}_{stem}" if stem else f"jmlr_{volume}_{idx:04d}"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="jmlr",
                year=year,
                source="jmlr",
                authors=authors,
                track=volume,
                decision="Accept",
                pdf_url=pdf_url,
                extra={"volume": volume},
            )
        )
    return records


def _parse_tmlr_html(html: str, *, year: int) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    target_year = str(year)
    records: list[PaperRecord] = []

    for idx, li in enumerate(soup.select("li.item"), start=1):
        meta_p = li.find("p")
        if meta_p is None:
            continue
        meta_text = meta_p.get_text(" ", strip=True)
        years = _YEAR_RE.findall(meta_text)
        if not years or years[0] != target_year:
            continue

        title_el = li.select_one("a.paper-data-bs-title") or li.find("a")
        if title_el is None:
            continue
        title = title_el.get_text(" ", strip=True)
        if not title:
            continue

        pdf_url: str | None = None
        openreview_id: str | None = None
        for anchor in li.select("a[href]"):
            href = (anchor.get("href") or "").strip()
            label = anchor.get_text(" ", strip=True).lower()
            or_match = _OPENREVIEW_ID_RE.search(href)
            if or_match and openreview_id is None:
                openreview_id = or_match.group(1)
            if label == "pdf" or "openreview.net/pdf" in href:
                pdf_url = urljoin(TMLR_PAPERS_URL, href)
        if not pdf_url and openreview_id:
            pdf_url = f"https://openreview.net/pdf?id={openreview_id}"

        author_el = meta_p.find("i")
        authors_raw = author_el.get_text(" ", strip=True) if author_el is not None else ""
        authors = [a.strip() for a in authors_raw.split(",") if a.strip()]

        classes = {cls.lower() for cls in (li.get("class") or [])}
        awards = sorted(cls for cls in classes if cls in _TMLR_AWARD_CLASSES)
        decision = f"TMLR {' '.join(awards)}" if awards else "Accept"
        paper_id = openreview_id or f"tmlr{year}_{idx:04d}"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="tmlr",
                year=year,
                source="jmlr",
                authors=authors,
                track="journal",
                decision=decision,
                awards=awards,
                pdf_url=pdf_url,
                openreview_id=openreview_id,
            )
        )
    return records
