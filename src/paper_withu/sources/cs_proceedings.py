from __future__ import annotations

import json
import re
import warnings
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from ..http_utils import build_sync_client, request_with_retry
from ..models import PaperRecord

__all__ = [
    "CS_PROCEEDINGS_VENUES",
    "fetch_cs_proceedings_papers",
    "resolve_ndss_pdf_url",
]

CS_PROCEEDINGS_VENUES = frozenset({"pvldb", "rss", "popets", "ndss"})
_FRONT_MATTER_KEYWORDS = ("front matter", "editorial", "editors' introduction", "preface")


def fetch_cs_proceedings_papers(venue: str, year: int) -> list[PaperRecord]:
    """Fetch open-access CS proceedings from PVLDB, RSS, PoPETs, or NDSS."""
    if venue == "pvldb":
        return _fetch_pvldb_papers(year)
    if venue == "rss":
        return _fetch_rss_papers(year)
    if venue == "popets":
        return _fetch_popets_papers(year)
    if venue == "ndss":
        return _fetch_ndss_papers(year)
    return []


async def resolve_ndss_pdf_url(client: httpx.AsyncClient, paper_page_url: str) -> str | None:
    """Resolve the direct PDF link from an NDSS paper landing page."""
    try:
        resp = await request_with_retry(client, "GET", paper_page_url, max_retries=2)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "lxml")
    pdf_links = [
        urljoin(paper_page_url, str(a["href"]).strip())
        for a in soup.select('a[href$=".pdf"]')
        if a.get("href")
    ]
    if not pdf_links:
        return None
    for link in pdf_links:
        if "-paper.pdf" in link.lower():
            return link
    return pdf_links[0]


def _fetch_pvldb_papers(year: int) -> list[PaperRecord]:
    volume = year - 2007
    if volume < 1:
        return []
    url = f"https://www.vldb.org/pvldb/volumes/{volume}"
    with build_sync_client(timeout=60.0) as client:
        resp = client.get(url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_pvldb_html(resp.text, year=year, volume=volume)


def _parse_pvldb_html(html: str, *, year: int, volume: int) -> list[PaperRecord]:
    marker = f'"Paper ID":"vol{volume}/'
    idx = html.find(marker)
    if idx == -1:
        return []
    start = html.rfind("[", 0, idx)
    if start == -1:
        return []

    decoder = json.JSONDecoder()
    try:
        items, _ = decoder.raw_decode(html[start:])
    except ValueError:
        return []
    if not isinstance(items, list):
        return []

    records: list[PaperRecord] = []
    seen_ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("Paper Title") or "").strip()
        raw_pid = str(item.get("Paper ID") or "").strip()
        if not title or not raw_pid:
            continue
        if any(kw in title.lower() for kw in _FRONT_MATTER_KEYWORDS) or "frontmatter" in raw_pid.lower():
            continue

        clean_pid = raw_pid.replace("/", "_")
        if clean_pid in seen_ids:
            continue
        seen_ids.add(clean_pid)

        raw_authors = str(item.get("Author Names") or "")
        authors = _split_author_list(raw_authors)
        abstract = str(item.get("Abstract") or "").strip() or None
        pdf_url = f"https://www.vldb.org/pvldb/{raw_pid}.pdf"

        records.append(
            PaperRecord(
                paper_id=f"pvldb_{clean_pid}",
                title=title,
                venue="pvldb",
                year=year,
                source="cs_proc",
                authors=authors,
                track=f"vol{volume}",
                decision="Accept",
                pdf_url=pdf_url,
                abstract=abstract,
                extra={"volume": volume},
            )
        )
    return records


def _fetch_rss_papers(year: int) -> list[PaperRecord]:
    volume = year - 2004
    if volume < 1:
        return []
    url = f"https://www.roboticsproceedings.org/rss{volume:02d}/index.html"
    with build_sync_client(timeout=45.0) as client:
        resp = client.get(url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_rss_html(resp.text, year=year, volume=volume, base_url=url)


def _parse_rss_html(html: str, *, year: int, volume: int, base_url: str) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []
    seen_ids: set[str] = set()

    for idx, tr in enumerate(soup.select("tr"), start=1):
        pdf_anchor = tr.select_one('a[href$=".pdf"]')
        if pdf_anchor is None or not pdf_anchor.get("href"):
            continue
        pdf_url = urljoin(base_url, str(pdf_anchor["href"]).strip())

        title_anchor = next(
            (a for a in tr.select("a[href]") if not str(a["href"]).lower().endswith(".pdf") and a.get_text(" ", strip=True)),
            None,
        )
        if title_anchor is None:
            continue
        title = title_anchor.get_text(" ", strip=True)
        if not title:
            continue

        author_el = tr.find("i")
        authors_raw = author_el.get_text(" ", strip=True) if author_el is not None else ""
        authors = [a.strip() for a in authors_raw.split(",") if a.strip()]
        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = f"rss{volume:02d}_{stem}" if stem else f"rss{volume:02d}_{idx:03d}"
        if paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="rss",
                year=year,
                source="cs_proc",
                authors=authors,
                track=f"rss{volume:02d}",
                decision="Accept",
                pdf_url=pdf_url,
            )
        )
    return records


def _fetch_popets_papers(year: int) -> list[PaperRecord]:
    url = f"https://petsymposium.org/popets/{year}/"
    with build_sync_client(timeout=45.0) as client:
        resp = client.get(url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_popets_html(resp.text, year=year, base_url=url)


def _parse_popets_html(html: str, *, year: int, base_url: str) -> list[PaperRecord]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "lxml")

    records: list[PaperRecord] = []
    seen_ids: set[str] = set()
    for idx, li in enumerate(soup.select("li"), start=1):
        pdf_anchor = li.select_one('a[href$=".pdf"]')
        if pdf_anchor is None or not pdf_anchor.get("href"):
            continue
        bold = li.find("b")
        if bold is None:
            continue
        title = bold.get_text(" ", strip=True)
        if not title or any(kw in title.lower() for kw in _FRONT_MATTER_KEYWORDS):
            continue

        pdf_url = urljoin(base_url, str(pdf_anchor["href"]).strip())
        stem = pdf_url.rstrip("/").split("/")[-1].removesuffix(".pdf")
        paper_id = stem or f"popets_{year}_{idx:04d}"
        if paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)

        author_el = li.find("i")
        authors_raw = author_el.get_text(" ", strip=True) if author_el is not None else ""
        cleaned_authors = re.sub(r"\([^)]*\)", "", authors_raw)
        authors = [a.strip() for a in cleaned_authors.split(",") if a.strip()]

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="popets",
                year=year,
                source="cs_proc",
                authors=authors,
                track="journal",
                decision="Accept",
                pdf_url=pdf_url,
            )
        )
    return records


def _fetch_ndss_papers(year: int) -> list[PaperRecord]:
    url = f"https://www.ndss-symposium.org/ndss{year}/accepted-papers/"
    with build_sync_client(timeout=45.0) as client:
        resp = client.get(url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return _parse_ndss_html(resp.text, year=year, base_url=url)


def _parse_ndss_html(html: str, *, year: int, base_url: str) -> list[PaperRecord]:
    soup = BeautifulSoup(html, "lxml")
    records: list[PaperRecord] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(soup.select("div.pt-cv-content-item"), start=1):
        title_anchor = item.select_one("h2.pt-cv-title a[href]")
        if title_anchor is None:
            continue
        title = title_anchor.get_text(" ", strip=True)
        if not title:
            continue

        paper_url = urljoin(base_url, str(title_anchor["href"]).strip())
        data_pid = str(item.get("data-pid") or "").strip()
        slug = paper_url.rstrip("/").split("/")[-1][:48].strip("-")
        if data_pid:
            paper_id = f"ndss{year}_{data_pid}"
        elif slug:
            paper_id = f"ndss{year}_{slug}"
        else:
            paper_id = f"ndss{year}_{idx:04d}"
        if paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)

        author_div = item.select_one("div.pt-cv-ctf-display_authors")
        raw_authors = author_div.get_text(" ", strip=True) if author_div is not None else ""
        authors = _split_author_list(re.sub(r"\([^)]*\)", "", raw_authors))

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue="ndss",
                year=year,
                source="cs_proc",
                authors=authors,
                track="main",
                decision="Accept",
                pdf_url=None,
                extra={"resolve_url": paper_url, "resolve_kind": "ndss"},
            )
        )
    return records


def _split_author_list(raw: str) -> list[str]:
    normalized = re.sub(r"\s+and\s+", ", ", raw.strip())
    return [part.strip(" ,;") for part in normalized.split(",") if part.strip(" ,;")]
