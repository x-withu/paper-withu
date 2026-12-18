from __future__ import annotations

import re
from collections.abc import Sequence

from .models import PaperRecord

__all__ = [
    "TIER_PRESETS",
    "TOP_TIER_EXPANSION",
    "parse_tiers",
    "matches_tiers",
    "filter_papers_by_tiers",
    "parse_tracks",
    "select_matching_tracks",
    "filter_papers_by_tracks",
]

TIER_PRESETS: dict[str, tuple[str, ...]] = {
    "oral": ("oral", "notable-top-5%", "notable top 5%"),
    "spotlight": ("spotlight", "notable-top-25%", "notable top 25%"),
    "highlight": ("highlight",),
    "award": (
        "best",
        "outstanding",
        "award",
        "runner-up",
        "honorable mention",
        "distinguished",
        "test of time",
    ),
    "poster": ("poster",),
    "findings": ("findings",),
}

TOP_TIER_EXPANSION: tuple[str, ...] = ("oral", "spotlight", "highlight", "award")
_TRACK_SEP_RE = re.compile(r"[^a-z0-9]+")


def parse_tiers(raw_tiers: Sequence[str] | str | None) -> list[str]:
    """Parse comma-separated or repeated tier tokens and expand 'top'."""
    if not raw_tiers:
        return []
    items = [raw_tiers] if isinstance(raw_tiers, str) else list(raw_tiers)
    normalized: list[str] = []
    seen: set[str] = set()

    for entry in items:
        for part in entry.split(","):
            token = " ".join(part.strip().lower().split())
            if not token:
                continue
            expanded = TOP_TIER_EXPANSION if token == "top" else (token,)
            for item in expanded:
                if item not in seen:
                    seen.add(item)
                    normalized.append(item)
    return normalized


def matches_tiers(paper: PaperRecord, tiers: Sequence[str]) -> bool:
    """Return True when a paper's decision or awards match any requested tier."""
    if not tiers:
        return True
    haystack = " ".join([paper.decision, *paper.awards]).lower()
    if not haystack.strip():
        return False

    for tier in tiers:
        keywords = TIER_PRESETS.get(tier)
        if keywords is not None:
            if any(_contains_keyword(haystack, kw) for kw in keywords):
                return True
        elif tier in haystack:
            return True
    return False


def filter_papers_by_tiers(
    papers: list[PaperRecord],
    tiers: Sequence[str] | None,
) -> list[PaperRecord]:
    """Filter paper records to those matching the normalized tier list."""
    parsed = parse_tiers(tiers)
    if not parsed:
        return papers
    return [paper for paper in papers if matches_tiers(paper, parsed)]


def parse_tracks(raw_tracks: Sequence[str] | str | None) -> list[str]:
    """Parse comma-separated or repeated track selectors preserving original labels."""
    if not raw_tracks:
        return []
    items = [raw_tracks] if isinstance(raw_tracks, str) else list(raw_tracks)
    parsed: list[str] = []
    seen: set[str] = set()
    for entry in items:
        for part in entry.split(","):
            cleaned = part.strip()
            if not cleaned:
                continue
            key = _normalize_track_key(cleaned)
            if key and key not in seen:
                seen.add(key)
                parsed.append(cleaned)
    return parsed


def select_matching_tracks(
    available_tracks: Sequence[str],
    requested_tracks: Sequence[str] | str | None,
) -> list[str]:
    """Match requested track selectors against available track names (exact first, then substring)."""
    parsed = parse_tracks(requested_tracks)
    if not parsed:
        return list(available_tracks)

    normalized_available = [(name, _normalize_track_key(name)) for name in available_tracks]
    matched_set: set[str] = set()

    for req in parsed:
        req_key = _normalize_track_key(req)
        exact = [name for name, norm in normalized_available if norm == req_key]
        if exact:
            matched_set.update(exact)
            continue
        partial = [name for name, norm in normalized_available if req_key in norm]
        matched_set.update(partial)

    return [name for name in available_tracks if name in matched_set]


def filter_papers_by_tracks(
    papers: list[PaperRecord],
    tracks: Sequence[str] | str | None,
) -> list[PaperRecord]:
    """Filter paper records to those belonging to any requested track."""
    parsed = parse_tracks(tracks)
    if not parsed:
        return papers
    available = list(dict.fromkeys(paper.track for paper in papers))
    matched = set(select_matching_tracks(available, parsed))
    if not matched:
        return []
    return [paper for paper in papers if paper.track in matched]


def _contains_keyword(text: str, keyword: str) -> bool:
    if keyword[-1].isalnum():
        return re.search(rf"\b{re.escape(keyword)}\b", text) is not None
    return re.search(rf"\b{re.escape(keyword)}", text) is not None


def _normalize_track_key(name: str) -> str:
    return _TRACK_SEP_RE.sub("_", name.strip().lower()).strip("_")
