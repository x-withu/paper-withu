from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from ..http_utils import build_sync_client, normalize_title, request_with_retry
from ..models import PaperRecord

__all__ = [
    "VIRTUAL_SITE_JSON_TEMPLATES",
    "PAPERCOPILOT_DIR_MAP",
    "load_virtual_site_tier_map",
    "fetch_catalog_papers",
    "resolve_preprint_pdf_url",
]

VIRTUAL_SITE_JSON_TEMPLATES: dict[str, str] = {
    "neurips": "https://neurips.cc/static/virtual/data/neurips-{year}-orals-posters.json",
    "icml": "https://icml.cc/static/virtual/data/icml-{year}-orals-posters.json",
    "iclr": "https://iclr.cc/static/virtual/data/iclr-{year}-orals-posters.json",
    "colm": "https://colm.eventhosts.cc/static/virtual/data/colm-{year}-orals-posters.json",
    "cvpr": "https://cvpr.thecvf.com/static/virtual/data/cvpr-{year}-orals-posters.json",
}

PAPERCOPILOT_DIR_MAP: dict[str, str] = {
    "neurips": "nips",
    "iclr": "iclr",
    "icml": "icml",
    "colm": "colm",
    "corl": "corl",
    "aaai": "aaai",
    "eccv": "eccv",
    "kdd": "kdd",
    "acmmm": "acmmm",
    "emnlp": "emnlp",
    "acl": "acl",
    "naacl": "naacl",
    "coling": "coling",
    "cvpr": "cvpr",
    "iccv": "iccv",
    "wacv": "wacv",
    "ijcai": "ijcai",
    "www": "www",
    "uai": "uai",
    "aistats": "aistats",
    "colt": "colt",
}

_EXCLUDED_STATUS_TOKENS = ("reject", "withdraw", "active", "retract")
_OPENREVIEW_ID_RE = re.compile(r"[?&]id=([A-Za-z0-9_-]+)")
_ARXIV_ID_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+(?:v\d+)?|[a-z-]+/\d+)")
_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


_TIER_RANK: dict[str, int] = {"oral": 3, "spotlight": 2, "highlight": 1}


def load_virtual_site_tier_map(
    venue: str,
    year: int,
) -> tuple[dict[str, str], dict[str, str]]:
    """Load official virtual-site oral/spotlight/highlight tags keyed by OpenReview id and title."""
    template = VIRTUAL_SITE_JSON_TEMPLATES.get(venue)
    if template is None:
        return {}, {}

    url = template.format(year=year)
    try:
        with build_sync_client(timeout=30.0) as client:
            resp = client.get(url)
        if resp.status_code != 200 or len(resp.content) < 200:
            return {}, {}
        payload = resp.json()
    except Exception:
        return {}, {}

    items = payload.get("results", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        return {}, {}

    by_id: dict[str, str] = {}
    by_title: dict[str, str] = {}
    for item in items:
        tier = _detect_virtual_item_tier(item)
        if tier is None:
            continue
        paper_url = str(item.get("paper_url") or "")
        or_match = _OPENREVIEW_ID_RE.search(paper_url)
        if or_match:
            oid = or_match.group(1)
            if _TIER_RANK[tier] > _TIER_RANK.get(by_id.get(oid, ""), 0):
                by_id[oid] = tier
        title = str(item.get("name") or item.get("title") or "").strip()
        norm_title = normalize_title(title)
        if norm_title and _TIER_RANK[tier] > _TIER_RANK.get(by_title.get(norm_title, ""), 0):
            by_title[norm_title] = tier
    return by_id, by_title


def fetch_catalog_papers(
    venue: str,
    year: int,
    *,
    all_tracks: bool = False,
) -> list[PaperRecord]:
    """Fetch accepted paper metadata from official virtual-site JSON or papercopilot lists."""
    with build_sync_client(timeout=60.0) as client:
        records = _fetch_virtual_site_json(client, venue, year, all_tracks=all_tracks)
        if records:
            return records
        return _fetch_papercopilot_json(client, venue, year)


async def resolve_preprint_pdf_url(client: httpx.AsyncClient, title: str) -> str | None:
    """Resolve a direct OA or arXiv PDF URL by exact normalized title match."""
    target_norm = normalize_title(title)
    if not target_norm:
        return None

    oa_url = await _query_openalex_pdf(client, title, target_norm)
    if oa_url:
        return oa_url
    return await _query_arxiv_pdf(client, title, target_norm)


def _detect_virtual_item_tier(item: dict[str, Any]) -> str | None:
    combined = f"{item.get('eventtype') or ''} {item.get('decision') or ''}".lower()
    if "oral" in combined:
        return "oral"
    if "spotlight" in combined:
        return "spotlight"
    if "highlight" in combined:
        return "highlight"
    return None


def _fetch_virtual_site_json(
    client: httpx.Client,
    venue: str,
    year: int,
    *,
    all_tracks: bool,
) -> list[PaperRecord]:
    template = VIRTUAL_SITE_JSON_TEMPLATES.get(venue)
    if template is None:
        return []

    url = template.format(year=year)
    resp = client.get(url)
    if resp.status_code != 200 or len(resp.content) < 200:
        return []
    try:
        payload = resp.json()
    except ValueError:
        return []

    items = payload.get("results", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        return []

    records: list[PaperRecord] = []
    for item in items:
        title = str(item.get("name") or item.get("title") or "").strip()
        if not title:
            continue
        source_url = str(item.get("sourceurl") or "")
        track = source_url.rstrip("/").split("/")[-1] if source_url else "Conference"
        if not all_tracks and track and track.lower() not in {"conference", "main"}:
            continue

        paper_url = str(item.get("paper_url") or "")
        or_match = _OPENREVIEW_ID_RE.search(paper_url)
        openreview_id = or_match.group(1) if or_match else None
        raw_pdf = item.get("paper_pdf_url")
        pdf_url = str(raw_pdf).strip() if raw_pdf else None
        paper_id = openreview_id or str(item.get("id") or item.get("uid") or len(records) + 1)

        authors_raw = item.get("authors") or []
        authors = [
            str(a.get("fullname") if isinstance(a, dict) else a).strip()
            for a in authors_raw
            if a
        ]
        raw_decision = str(item.get("decision") or "").strip()
        event_type = str(item.get("eventtype") or "").strip()
        if raw_decision and event_type and event_type.lower() in {"oral", "spotlight", "highlight"}:
            decision = raw_decision if event_type.lower() in raw_decision.lower() else f"{raw_decision} ({event_type})"
        else:
            decision = raw_decision or event_type or "Accept"

        records.append(
            PaperRecord(
                paper_id=paper_id,
                title=title,
                venue=venue,
                year=year,
                source="catalog",
                authors=[a for a in authors if a],
                track=track,
                decision=decision,
                pdf_url=pdf_url,
                abstract=str(item.get("abstract") or "").strip() or None,
                openreview_id=openreview_id,
                extra={"paper_url": paper_url or None, "sourceurl": source_url or None},
            )
        )
    return records


def _fetch_papercopilot_json(client: httpx.Client, venue: str, year: int) -> list[PaperRecord]:
    folder = PAPERCOPILOT_DIR_MAP.get(venue)
    if folder is None:
        return []

    rel_path = f"{folder}/{folder}{year}.json"
    raw_url = f"https://raw.githubusercontent.com/papercopilot/paperlists/main/{rel_path}"
    resp = client.get(raw_url)
    if resp.status_code != 200:
        return []

    content = resp.content
    if content.startswith(b"version https://git-lfs.github.com/spec/v1"):
        media_url = f"https://media.githubusercontent.com/media/papercopilot/paperlists/main/{rel_path}"
        resp = client.get(media_url)
        if resp.status_code != 200:
            return []
        content = resp.content

    try:
        items = json.loads(content)
    except ValueError:
        return []
    if not isinstance(items, list):
        return []

    records: list[PaperRecord] = []
    for idx, item in enumerate(items, start=1):
        status = str(item.get("status") or "").strip()
        if status and any(tok in status.lower() for tok in _EXCLUDED_STATUS_TOKENS):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue

        raw_id = str(item.get("id") or f"{venue}{year}_{idx:05d}")
        site = str(item.get("site") or "")
        or_match = _OPENREVIEW_ID_RE.search(site)
        openreview_id = or_match.group(1) if or_match else None
        raw_pdf = str(item.get("pdf") or "").strip()
        pdf_url = raw_pdf if raw_pdf.startswith("http") and "openreview.net" not in raw_pdf else None

        raw_authors = item.get("author") or item.get("authors") or ""
        if isinstance(raw_authors, list):
            authors = [str(a).strip() for a in raw_authors if str(a).strip()]
        else:
            authors = [a.strip() for a in str(raw_authors).split(";") if a.strip()]

        records.append(
            PaperRecord(
                paper_id=raw_id,
                title=title,
                venue=venue,
                year=year,
                source="catalog",
                authors=authors,
                track=str(item.get("track") or "main"),
                decision=status or "Accept",
                pdf_url=pdf_url,
                abstract=str(item.get("abstract") or "").strip() or None,
                openreview_id=openreview_id,
                extra={"site": site or None, "arxiv": item.get("arxiv")},
            )
        )
    return records


async def _query_openalex_pdf(
    client: httpx.AsyncClient,
    title: str,
    target_norm: str,
) -> str | None:
    try:
        resp = await request_with_retry(
            client,
            "GET",
            "https://api.openalex.org/works",
            params={
                "search": title,
                "per-page": "3",
                "select": "title,best_oa_location,open_access,locations",
            },
            max_retries=2,
        )
        if resp.status_code != 200:
            return None
        data: dict[str, Any] = resp.json()
    except Exception:
        return None

    blocked_hosts = ("openreview.net", "ojs.aaai.org")
    for work in data.get("results") or []:
        cand_title = str(work.get("title") or "")
        if normalize_title(cand_title) != target_norm:
            continue
        candidates: list[str] = []
        for loc in [work.get("best_oa_location"), *(work.get("locations") or [])]:
            if not isinstance(loc, dict):
                continue
            url = loc.get("pdf_url") or loc.get("landing_page_url")
            if isinstance(url, str) and url.startswith("http"):
                if "arxiv.org/abs/" in url:
                    url = url.replace("arxiv.org/abs/", "arxiv.org/pdf/") + ".pdf"
                if loc.get("pdf_url") or "arxiv.org/pdf/" in url:
                    candidates.append(url)
        oa_url = (work.get("open_access") or {}).get("oa_url")
        if isinstance(oa_url, str) and oa_url.startswith("http"):
            candidates.append(oa_url)
        # Prefer arXiv PDFs first, then any non-blocked direct PDF URL.
        candidates.sort(key=lambda u: (0 if "arxiv.org/pdf/" in u else 1))
        for pdf_url in candidates:
            if not any(host in pdf_url for host in blocked_hosts):
                return pdf_url
    return None


async def _query_arxiv_pdf(
    client: httpx.AsyncClient,
    title: str,
    target_norm: str,
) -> str | None:
    clean_query = title.replace('"', " ").strip()
    try:
        resp = await request_with_retry(
            client,
            "GET",
            "https://export.arxiv.org/api/query",
            params={"search_query": f'ti:"{clean_query}"', "max_results": "3"},
            max_retries=2,
        )
        if resp.status_code != 200:
            return None
        root = ET.fromstring(resp.text)
    except Exception:
        return None

    for entry in root.findall("atom:entry", _ATOM_NS):
        entry_title = entry.findtext("atom:title", default="", namespaces=_ATOM_NS)
        if normalize_title(entry_title) != target_norm:
            continue
        entry_id = entry.findtext("atom:id", default="", namespaces=_ATOM_NS)
        match = _ARXIV_ID_RE.search(entry_id)
        if match:
            return f"https://arxiv.org/pdf/{match.group(1)}.pdf"
    return None
