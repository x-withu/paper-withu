from __future__ import annotations

import re

from .models import ConferenceQuery

__all__ = [
    "VENUE_ALIASES",
    "SOURCE_PRIORITY",
    "OPENREVIEW_NATIVE_VENUES",
    "parse_conference",
    "resolve_source_order",
]

VENUE_ALIASES: dict[str, str] = {
    "neurips": "neurips",
    "nips": "neurips",
    "iclr": "iclr",
    "icml": "icml",
    "colm": "colm",
    "corl": "corl",
    "acl": "acl",
    "emnlp": "emnlp",
    "naacl": "naacl",
    "eacl": "eacl",
    "coling": "coling",
    "aacl": "aacl",
    "tacl": "tacl",
    "findings": "findings",
    "cvpr": "cvpr",
    "iccv": "iccv",
    "wacv": "wacv",
    "eccv": "eccv",
    "aaai": "aaai",
    "ijcai": "ijcai",
    "kdd": "kdd",
    "sigkdd": "kdd",
    "acmmm": "acmmm",
    "mm": "acmmm",
    "www": "www",
    "thewebconf": "www",
    "uai": "uai",
    "colt": "colt",
    "aistats": "aistats",
    "alt": "alt",
    "acml": "acml",
}

SOURCE_PRIORITY: dict[str, tuple[str, ...]] = {
    "acl": ("acl", "hf", "catalog"),
    "emnlp": ("acl", "hf", "catalog"),
    "naacl": ("acl", "hf", "catalog"),
    "eacl": ("acl", "hf", "catalog"),
    "coling": ("acl", "hf", "catalog"),
    "aacl": ("acl", "hf", "catalog"),
    "tacl": ("acl",),
    "findings": ("acl",),
    "cvpr": ("cvf", "hf", "catalog"),
    "iccv": ("cvf", "hf", "catalog"),
    "wacv": ("cvf", "hf", "catalog"),
    "eccv": ("ecva", "hf", "catalog"),
    "icml": ("pmlr", "openreview", "hf", "catalog"),
    "aistats": ("pmlr", "openreview", "catalog"),
    "colt": ("pmlr", "openreview", "catalog"),
    "uai": ("pmlr", "openreview", "catalog"),
    "alt": ("pmlr",),
    "acml": ("pmlr",),
    "neurips": ("openreview", "neurips_proc", "hf", "catalog"),
    "iclr": ("openreview", "hf", "catalog"),
    "colm": ("openreview", "catalog"),
    "corl": ("pmlr", "openreview", "catalog"),
    "aaai": ("hf", "openreview", "catalog"),
    "ijcai": ("hf", "catalog"),
    "kdd": ("catalog",),
    "acmmm": ("openreview", "catalog"),
    "www": ("catalog",),
}

OPENREVIEW_NATIVE_VENUES = frozenset({"neurips", "iclr", "icml", "colm", "corl"})

_SPEC_RE = re.compile(r"^\s*([A-Za-z][A-Za-z\s_-]*?)\s*[-_']?\s*(\d{2}|\d{4})\s*$")
_YEAR_IN_PATH_RE = re.compile(r"/(20\d{2})/")


def parse_conference(spec: str) -> ConferenceQuery:
    """Parse inputs like 'NeurIPS 26', 'ICLR 2027', 'ACM MM 26', or an OpenReview venue id."""
    cleaned = spec.strip()
    if not cleaned:
        raise ValueError("Conference specification cannot be empty")

    if "/" in cleaned:
        year_match = _YEAR_IN_PATH_RE.search(cleaned)
        year = int(year_match.group(1)) if year_match else 0
        raw_head = cleaned.split("/")[0].split(".")[0].lower()
        venue = VENUE_ALIASES.get(raw_head, raw_head)
        return ConferenceQuery(venue=venue, year=year, raw=spec, openreview_venue_id=cleaned)

    match = _SPEC_RE.match(cleaned)
    if not match:
        raise ValueError(
            f"Cannot parse conference '{spec}'. Use format like 'NeurIPS 26', 'ICLR 2027', or 'EMNLP 2026'."
        )

    raw_venue, raw_year = match.groups()
    key = re.sub(r"[\s_-]+", "", raw_venue).lower()
    venue = VENUE_ALIASES.get(key)
    if venue is None:
        supported = ", ".join(sorted(set(VENUE_ALIASES.values())))
        raise ValueError(f"Unsupported conference '{raw_venue}'. Supported: {supported}")

    year = int(raw_year)
    if year < 100:
        year += 2000
    return ConferenceQuery(venue=venue, year=year, raw=spec)


def resolve_source_order(
    query: ConferenceQuery,
    *,
    has_openreview_auth: bool,
    prefer_tier_metadata: bool = False,
) -> list[str]:
    """Return ordered source identifiers for auto-routing a conference query."""
    if query.openreview_venue_id:
        return ["openreview"]

    base = list(SOURCE_PRIORITY.get(query.venue, ("catalog",)))
    if not has_openreview_auth and "openreview" in base:
        # Try credential-free official proceedings/mirrors first when OpenReview auth is absent.
        return [s for s in base if s != "openreview"]
    if prefer_tier_metadata and has_openreview_auth and "openreview" in base:
        # Static proceedings (e.g. PMLR) omit oral/spotlight tiers; prefer OpenReview when filtering.
        return ["openreview", *[s for s in base if s != "openreview"]]
    return base
