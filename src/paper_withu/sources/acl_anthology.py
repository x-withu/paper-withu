from __future__ import annotations

import warnings

from acl_anthology import Anthology
from acl_anthology.exceptions import SchemaMismatchWarning

from ..filtering import parse_tracks, select_matching_tracks
from ..models import PaperRecord, TrackInfo

__all__ = [
    "ACL_VENUES",
    "list_acl_tracks",
    "fetch_acl_papers",
]

ACL_VENUES = frozenset({
    "acl",
    "emnlp",
    "naacl",
    "eacl",
    "coling",
    "aacl",
    "tacl",
    "cl",
    "findings",
    "conll",
    "semeval",
    "wmt",
    "lrec",
})

_PRIMARY_VOLUME_IDS = frozenset({"main", "long", "short", "1", "2"})


def list_acl_tracks(venue: str, year: int) -> list[TrackInfo]:
    """List available ACL Anthology volumes (including Findings) and paper counts."""
    if venue not in ACL_VENUES:
        return []

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SchemaMismatchWarning)
        anthology = Anthology.from_repo()

    tracks: list[TrackInfo] = []
    collection = anthology.get_collection(f"{year}.{venue}")
    if collection is not None:
        for volume in collection.volumes():
            count = sum(
                1
                for p in volume.papers()
                if not getattr(p, "is_frontmatter", False)
                and not getattr(p, "is_deleted", False)
                and getattr(p, "pdf", None) is not None
            )
            if count > 0:
                tracks.append(TrackInfo(name=volume.id, count=count, detail=f"{year}.{venue}-{volume.id}"))

    if venue != "findings":
        findings_collection = anthology.get_collection(f"{year}.findings")
        if findings_collection is not None and venue in findings_collection:
            fvol = findings_collection[venue]
            count = sum(
                1
                for p in fvol.papers()
                if not getattr(p, "is_frontmatter", False)
                and not getattr(p, "is_deleted", False)
                and getattr(p, "pdf", None) is not None
            )
            if count > 0:
                tracks.append(
                    TrackInfo(name=f"findings-{venue}", count=count, detail=f"{year}.findings-{venue}")
                )
    return tracks


def fetch_acl_papers(
    venue: str,
    year: int,
    *,
    include_findings: bool = True,
    all_tracks: bool = False,
    tracks: list[str] | None = None,
) -> list[PaperRecord]:
    """Fetch accepted papers and official PDF links via the acl-anthology repository."""
    if venue not in ACL_VENUES:
        return []

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SchemaMismatchWarning)
        anthology = Anthology.from_repo()

    parsed_tracks = parse_tracks(tracks)
    candidate_volumes: list[tuple[str, str, object]] = []

    collection_id = f"{year}.{venue}"
    collection = anthology.get_collection(collection_id)
    if collection is not None:
        volumes = list(collection.volumes())
        selected = volumes if (all_tracks or parsed_tracks) else _select_primary_volumes(volumes)
        for volume in selected:
            candidate_volumes.append((volume.id, "Accept", volume))

    if (include_findings or parsed_tracks) and venue != "findings":
        findings_collection = anthology.get_collection(f"{year}.findings")
        if findings_collection is not None and venue in findings_collection:
            candidate_volumes.append((f"findings-{venue}", "Findings", findings_collection[venue]))

    if parsed_tracks:
        available_names = [name for name, _, _ in candidate_volumes]
        matched = set(select_matching_tracks(available_names, parsed_tracks))
        if not matched:
            available = ", ".join(available_names)
            raise RuntimeError(
                f"No ACL Anthology tracks matched {parsed_tracks} for {venue.upper()} {year}. "
                f"Available tracks: {available}."
            )
        candidate_volumes = [item for item in candidate_volumes if item[0] in matched]

    records: list[PaperRecord] = []
    seen_ids: set[str] = set()
    for track_name, decision, volume in candidate_volumes:
        for paper in volume.papers():
            record = _to_paper_record(
                paper,
                venue=venue,
                year=year,
                track=track_name,
                decision=decision,
            )
            if record is not None and record.paper_id not in seen_ids:
                seen_ids.add(record.paper_id)
                records.append(record)

    return records


def _select_primary_volumes(volumes: list) -> list:
    primary = [vol for vol in volumes if vol.id.lower() in _PRIMARY_VOLUME_IDS]
    return primary if primary else volumes


def _to_paper_record(
    paper,
    *,
    venue: str,
    year: int,
    track: str,
    decision: str = "Accept",
) -> PaperRecord | None:
    if getattr(paper, "is_frontmatter", False) or getattr(paper, "is_deleted", False):
        return None
    pdf_ref = getattr(paper, "pdf", None)
    pdf_url = pdf_ref.url if pdf_ref is not None else None
    if not pdf_url:
        return None
    title_obj = getattr(paper, "title", None)
    title = title_obj.as_text().strip() if title_obj is not None else paper.full_id
    authors = [spec.name.as_full() for spec in (getattr(paper, "authors", None) or [])]
    abstract_obj = getattr(paper, "abstract", None)
    abstract = abstract_obj.as_text().strip() if abstract_obj is not None else None
    awards = [
        str(award.name).strip()
        for award in (getattr(paper, "awards", None) or [])
        if getattr(award, "name", None)
    ]

    return PaperRecord(
        paper_id=str(paper.full_id),
        title=title,
        venue=venue,
        year=year,
        source="acl",
        authors=authors,
        track=track,
        decision=decision,
        awards=awards,
        pdf_url=pdf_url,
        abstract=abstract,
        extra={"web_url": getattr(paper, "web_url", None), "doi": getattr(paper, "doi", None)},
    )
