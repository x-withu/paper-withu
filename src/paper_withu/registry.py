from __future__ import annotations

import re

from .models import ConferenceQuery

__all__ = [
    "VENUE_ALIASES",
    "VENUE_INFO",
    "SOURCE_PRIORITY",
    "OPENREVIEW_NATIVE_VENUES",
    "parse_conference",
    "resolve_source_order",
]

VENUE_ALIASES: dict[str, str] = {
    # AI / ML
    "neurips": "neurips",
    "nips": "neurips",
    "iclr": "iclr",
    "icml": "icml",
    "colm": "colm",
    "corl": "corl",
    "aaai": "aaai",
    "ijcai": "ijcai",
    "uai": "uai",
    "colt": "colt",
    "aistats": "aistats",
    "alt": "alt",
    "acml": "acml",
    "midl": "midl",
    "chil": "chil",
    "l4dc": "l4dc",
    "cpal": "cpal",
    "automl": "automl",
    "jmlr": "jmlr",
    "tmlr": "tmlr",
    "jair": "jair",
    "aij": "aij",
    "tnnls": "tnnls",
    # NLP
    "acl": "acl",
    "emnlp": "emnlp",
    "naacl": "naacl",
    "eacl": "eacl",
    "coling": "coling",
    "aacl": "aacl",
    "tacl": "tacl",
    "cl": "cl",
    "findings": "findings",
    "conll": "conll",
    "semeval": "semeval",
    "wmt": "wmt",
    "lrec": "lrec",
    "taslp": "taslp",
    # CV / Graphics / Multimedia / Robotics
    "cvpr": "cvpr",
    "iccv": "iccv",
    "wacv": "wacv",
    "eccv": "eccv",
    "acmmm": "acmmm",
    "mm": "acmmm",
    "rss": "rss",
    "tpami": "tpami",
    "ijcv": "ijcv",
    "tog": "tog",
    "pr": "pr",
    # Systems / Networking / Architecture / DB / Data
    "osdi": "osdi",
    "nsdi": "nsdi",
    "fast": "fast",
    "atc": "atc",
    "usenixatc": "atc",
    "pvldb": "pvldb",
    "vldb": "pvldb",
    "kdd": "kdd",
    "sigkdd": "kdd",
    "www": "www",
    "thewebconf": "www",
    "tc": "tc",
    "tpds": "tpds",
    "tmc": "tmc",
    "tods": "tods",
    "tkde": "tkde",
    "vldbj": "vldbj",
    "vldbjournal": "vldbj",
    "pacmmod": "pacmmod",
    # Security / Privacy
    "usenixsecurity": "usenixsecurity",
    "usenixsec": "usenixsecurity",
    "security": "usenixsecurity",
    "ndss": "ndss",
    "popets": "popets",
    "pets": "popets",
    # SE / PL / HCI / Theory / General CS
    "tse": "tse",
    "tosem": "tosem",
    "pacmpl": "pacmpl",
    "tochi": "tochi",
    "tit": "tit",
    "tcs": "tcs",
    "jacm": "jacm",
    "cacm": "cacm",
    "csur": "csur",
}

VENUE_INFO: dict[str, tuple[str, str]] = {
    "neurips": ("conf", "AI/ML"),
    "iclr": ("conf", "AI/ML"),
    "icml": ("conf", "AI/ML"),
    "colm": ("conf", "AI/ML"),
    "corl": ("conf", "Robotics/ML"),
    "aaai": ("conf", "AI/ML"),
    "ijcai": ("conf", "AI/ML"),
    "uai": ("conf", "AI/ML"),
    "colt": ("conf", "Theory/ML"),
    "aistats": ("conf", "AI/ML"),
    "alt": ("conf", "Theory/ML"),
    "acml": ("conf", "AI/ML"),
    "midl": ("conf", "AI/Medical"),
    "chil": ("conf", "AI/Health"),
    "l4dc": ("conf", "Control/ML"),
    "cpal": ("conf", "AI/ML"),
    "automl": ("conf", "AI/ML"),
    "jmlr": ("journal", "AI/ML"),
    "tmlr": ("journal", "AI/ML"),
    "jair": ("journal", "AI/ML"),
    "aij": ("journal", "AI/ML"),
    "tnnls": ("journal", "AI/ML"),
    "acl": ("conf", "NLP"),
    "emnlp": ("conf", "NLP"),
    "naacl": ("conf", "NLP"),
    "eacl": ("conf", "NLP"),
    "coling": ("conf", "NLP"),
    "aacl": ("conf", "NLP"),
    "findings": ("conf", "NLP"),
    "conll": ("conf", "NLP"),
    "semeval": ("conf", "NLP"),
    "wmt": ("conf", "NLP"),
    "lrec": ("conf", "NLP"),
    "tacl": ("journal", "NLP"),
    "cl": ("journal", "NLP"),
    "taslp": ("journal", "Speech/NLP"),
    "cvpr": ("conf", "CV"),
    "iccv": ("conf", "CV"),
    "wacv": ("conf", "CV"),
    "eccv": ("conf", "CV"),
    "acmmm": ("conf", "Multimedia"),
    "rss": ("conf", "Robotics"),
    "tpami": ("journal", "CV/ML"),
    "ijcv": ("journal", "CV"),
    "tog": ("journal", "Graphics"),
    "pr": ("journal", "CV/PR"),
    "osdi": ("conf", "Systems"),
    "nsdi": ("conf", "Networking/Systems"),
    "fast": ("conf", "Storage/Systems"),
    "atc": ("conf", "Systems"),
    "pvldb": ("journal/conf", "Databases"),
    "kdd": ("conf", "Data Mining"),
    "www": ("conf", "Web"),
    "tc": ("journal", "Architecture/CS"),
    "tpds": ("journal", "Systems/Parallel"),
    "tmc": ("journal", "Mobile/Networking"),
    "tods": ("journal", "Databases"),
    "tkde": ("journal", "Data/DB"),
    "vldbj": ("journal", "Databases"),
    "pacmmod": ("journal", "Databases"),
    "usenixsecurity": ("conf", "Security"),
    "ndss": ("conf", "Security"),
    "popets": ("journal/conf", "Privacy/Security"),
    "tse": ("journal", "SE"),
    "tosem": ("journal", "SE"),
    "pacmpl": ("journal", "PL"),
    "tochi": ("journal", "HCI"),
    "tit": ("journal", "Theory/Info"),
    "tcs": ("journal", "Theory"),
    "jacm": ("journal", "General CS"),
    "cacm": ("journal", "General CS"),
    "csur": ("journal", "Survey/CS"),
}

SOURCE_PRIORITY: dict[str, tuple[str, ...]] = {
    "acl": ("acl", "hf", "catalog"),
    "emnlp": ("acl", "hf", "catalog"),
    "naacl": ("acl", "hf", "catalog"),
    "eacl": ("acl", "hf", "catalog"),
    "coling": ("acl", "hf", "catalog"),
    "aacl": ("acl", "hf", "catalog"),
    "tacl": ("acl",),
    "cl": ("acl",),
    "findings": ("acl",),
    "conll": ("acl",),
    "semeval": ("acl",),
    "wmt": ("acl",),
    "lrec": ("acl",),
    "cvpr": ("cvf", "hf", "catalog"),
    "iccv": ("cvf", "hf", "catalog"),
    "wacv": ("cvf", "hf", "catalog"),
    "eccv": ("ecva", "hf", "catalog"),
    "icml": ("pmlr", "openreview", "hf", "catalog"),
    "aistats": ("pmlr", "openreview", "catalog"),
    "colt": ("pmlr", "openreview", "catalog"),
    "uai": ("pmlr", "openreview", "catalog"),
    "corl": ("pmlr", "openreview", "catalog"),
    "alt": ("pmlr",),
    "acml": ("pmlr",),
    "midl": ("pmlr",),
    "chil": ("pmlr",),
    "l4dc": ("pmlr",),
    "cpal": ("pmlr",),
    "automl": ("pmlr",),
    "jmlr": ("jmlr",),
    "tmlr": ("jmlr",),
    "neurips": ("openreview", "neurips_proc", "hf", "catalog"),
    "iclr": ("openreview", "hf", "catalog"),
    "colm": ("openreview", "catalog"),
    "aaai": ("hf", "openreview", "catalog"),
    "ijcai": ("ijcai", "hf", "catalog"),
    "kdd": ("catalog",),
    "acmmm": ("openreview", "catalog"),
    "www": ("catalog",),
    "osdi": ("usenix",),
    "nsdi": ("usenix",),
    "fast": ("usenix",),
    "atc": ("usenix",),
    "usenixsecurity": ("usenix",),
    "pvldb": ("cs_proc",),
    "rss": ("cs_proc",),
    "popets": ("cs_proc",),
    "ndss": ("cs_proc",),
    "tpami": ("crossref",),
    "ijcv": ("crossref",),
    "jacm": ("crossref",),
    "cacm": ("crossref",),
    "csur": ("crossref",),
    "tse": ("crossref",),
    "tosem": ("crossref",),
    "tods": ("crossref",),
    "tkde": ("crossref",),
    "tog": ("crossref",),
    "tochi": ("crossref",),
    "tit": ("crossref",),
    "tc": ("crossref",),
    "tpds": ("crossref",),
    "tmc": ("crossref",),
    "tnnls": ("crossref",),
    "taslp": ("crossref",),
    "vldbj": ("crossref",),
    "aij": ("crossref",),
    "jair": ("crossref",),
    "pacmpl": ("crossref",),
    "pacmmod": ("crossref",),
    "tcs": ("crossref",),
    "pr": ("crossref",),
}

OPENREVIEW_NATIVE_VENUES = frozenset({"neurips", "iclr", "icml", "colm", "corl"})

_SPEC_RE = re.compile(r"^\s*([A-Za-z][A-Za-z\s_-]*?)\s*[-_']?\s*(\d{2}|\d{4})\s*$")
_YEAR_IN_PATH_RE = re.compile(r"/(20\d{2})/")


def parse_conference(spec: str) -> ConferenceQuery:
    """Parse inputs like 'NeurIPS 26', 'JMLR 2025', 'OSDI 25', or an OpenReview venue id."""
    cleaned = spec.strip()
    if not cleaned:
        raise ValueError("Venue specification cannot be empty")

    if "/" in cleaned:
        year_match = _YEAR_IN_PATH_RE.search(cleaned)
        year = int(year_match.group(1)) if year_match else 0
        raw_head = cleaned.split("/")[0].split(".")[0].lower()
        venue = VENUE_ALIASES.get(raw_head, raw_head)
        return ConferenceQuery(venue=venue, year=year, raw=spec, openreview_venue_id=cleaned)

    match = _SPEC_RE.match(cleaned)
    if not match:
        raise ValueError(
            f"Cannot parse venue '{spec}'. Use format like 'NeurIPS 26', 'JMLR 2025', or 'OSDI 25'."
        )

    raw_venue, raw_year = match.groups()
    key = re.sub(r"[\s_-]+", "", raw_venue).lower()
    venue = VENUE_ALIASES.get(key)
    if venue is None:
        supported = ", ".join(sorted(set(VENUE_ALIASES.values())))
        raise ValueError(f"Unsupported venue '{raw_venue}'. Supported: {supported}")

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
    """Return ordered source identifiers for auto-routing a venue query."""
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
