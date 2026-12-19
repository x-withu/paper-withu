from __future__ import annotations

import os
import re
from typing import Any

from ..http_utils import DEFAULT_USER_AGENT, build_sync_client, load_dotenv
from ..models import PaperRecord

__all__ = [
    "CROSSREF_API_BASE",
    "CROSSREF_JOURNAL_ISSNS",
    "fetch_crossref_papers",
]

CROSSREF_API_BASE = "https://api.crossref.org/journals"

CROSSREF_JOURNAL_ISSNS: dict[str, tuple[str, str]] = {
    "tpami": ("IEEE TPAMI", "0162-8828"),
    "ijcv": ("IJCV", "0920-5691"),
    "jacm": ("JACM", "0004-5411"),
    "cacm": ("CACM", "0001-0782"),
    "csur": ("ACM Computing Surveys", "0360-0300"),
    "tse": ("IEEE TSE", "0098-5589"),
    "tosem": ("ACM TOSEM", "1049-331X"),
    "tods": ("ACM TODS", "0362-5915"),
    "tkde": ("IEEE TKDE", "1041-4347"),
    "tog": ("ACM TOG", "0730-0301"),
    "tochi": ("ACM TOCHI", "1073-0516"),
    "tit": ("IEEE TIT", "0018-9448"),
    "tc": ("IEEE TC", "0018-9340"),
    "tpds": ("IEEE TPDS", "1045-9219"),
    "tmc": ("IEEE TMC", "1536-1233"),
    "tnnls": ("IEEE TNNLS", "2162-237X"),
    "taslp": ("IEEE/ACM TASLP", "2329-9290"),
    "vldbj": ("VLDB Journal", "1066-8888"),
    "aij": ("Artificial Intelligence", "0004-3702"),
    "jair": ("JAIR", "1076-9757"),
    "pacmpl": ("PACMPL", "2475-1421"),
    "pacmmod": ("PACMMOD", "2836-6573"),
    "tcs": ("Theoretical Computer Science", "0304-3975"),
    "pr": ("Pattern Recognition", "0031-3203"),
}

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def fetch_crossref_papers(
    venue: str,
    year: int,
    *,
    rows: int = 200,
    max_pages: int = 25,
) -> list[PaperRecord]:
    """Fetch journal article metadata (and direct OA PDF links when exposed) via Crossref."""
    meta = CROSSREF_JOURNAL_ISSNS.get(venue)
    if meta is None:
        return []

    _, issn = meta
    load_dotenv()
    mailto = os.environ.get("CROSSREF_MAILTO", "").strip()
    user_agent = f"{DEFAULT_USER_AGENT} (mailto:{mailto})" if mailto else DEFAULT_USER_AGENT
    endpoint = f"{CROSSREF_API_BASE}/{issn}/works"

    records: list[PaperRecord] = []
    seen_ids: set[str] = set()
    cursor = "*"

    with build_sync_client(timeout=45.0, headers={"User-Agent": user_agent}) as client:
        for _ in range(max_pages):
            params = {
                "filter": f"from-pub-date:{year}-01-01,until-pub-date:{year}-12-31,type:journal-article",
                "rows": str(rows),
                "cursor": cursor,
            }
            resp = client.get(endpoint, params=params)
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            message = resp.json().get("message") or {}
            items = message.get("items") or []
            if not items:
                break

            for idx, item in enumerate(items, start=1):
                record = _to_paper_record(item, venue=venue, year=year, fallback_idx=len(records) + idx)
                if record is not None and record.paper_id not in seen_ids:
                    seen_ids.add(record.paper_id)
                    records.append(record)

            next_cursor = message.get("next-cursor")
            if not next_cursor or next_cursor == cursor or len(items) < rows:
                break
            cursor = str(next_cursor)

    return records


def _to_paper_record(
    item: dict[str, Any],
    *,
    venue: str,
    year: int,
    fallback_idx: int,
) -> PaperRecord | None:
    titles = item.get("title") or []
    title = str(titles[0]).strip() if titles else ""
    if not title:
        return None

    doi = str(item.get("DOI") or "").strip() or None
    paper_id = doi.replace("/", "_") if doi else f"{venue}{year}_{fallback_idx:05d}"
    authors = _extract_authors(item.get("author") or [])
    volume = str(item.get("volume") or "").strip()
    issue = str(item.get("issue") or "").strip()
    track = f"vol{volume}" if volume else "journal"
    if volume and issue:
        track = f"vol{volume}_no{issue}"

    raw_abstract = item.get("abstract")
    abstract = _clean_abstract(raw_abstract) if isinstance(raw_abstract, str) else None
    pdf_url = _extract_pdf_url(item.get("link") or [])

    return PaperRecord(
        paper_id=paper_id,
        title=title,
        venue=venue,
        year=year,
        source="crossref",
        authors=authors,
        track=track,
        decision="Accept",
        pdf_url=pdf_url,
        abstract=abstract,
        extra={"doi": doi, "url": item.get("URL")},
    )


def _extract_authors(raw_authors: list[dict[str, Any]]) -> list[str]:
    authors: list[str] = []
    for entry in raw_authors:
        if not isinstance(entry, dict):
            continue
        given = str(entry.get("given") or "").strip()
        family = str(entry.get("family") or "").strip()
        name = f"{given} {family}".strip() or str(entry.get("name") or "").strip()
        if name:
            authors.append(name)
    return authors


def _extract_pdf_url(links: list[dict[str, Any]]) -> str | None:
    for entry in links:
        if not isinstance(entry, dict):
            continue
        content_type = str(entry.get("content-type") or "").lower()
        url = str(entry.get("URL") or "").strip()
        if content_type == "application/pdf" and url.startswith("http"):
            return url
    return None


def _clean_abstract(raw: str) -> str | None:
    stripped = _SPACE_RE.sub(" ", _TAG_RE.sub(" ", raw)).strip()
    stripped = re.sub(r"\s+([.,;:!?])", r"\1", stripped)
    return stripped or None
