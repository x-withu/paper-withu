from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "ConferenceQuery",
    "TrackInfo",
    "PaperRecord",
    "DownloadFailure",
    "DownloadSummary",
]


@dataclass(frozen=True, slots=True)
class ConferenceQuery:
    """Normalized conference identifier parsed from user input."""

    venue: str
    year: int
    raw: str
    openreview_venue_id: str | None = None

    @property
    def slug(self) -> str:
        return f"{self.venue}_{self.year}"


@dataclass(frozen=True, slots=True)
class TrackInfo:
    """Summary of an available track within a conference."""

    name: str
    count: int
    detail: str | None = None


@dataclass(slots=True)
class PaperRecord:
    """Metadata and PDF locator for a single accepted conference paper."""

    paper_id: str
    title: str
    venue: str
    year: int
    source: str
    authors: list[str] = field(default_factory=list)
    track: str = "main"
    decision: str = "Accept"
    awards: list[str] = field(default_factory=list)
    pdf_url: str | None = None
    supp_url: str | None = None
    abstract: str | None = None
    openreview_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PaperRecord:
        return cls(
            paper_id=str(data["paper_id"]),
            title=str(data["title"]),
            venue=str(data["venue"]),
            year=int(data["year"]),
            source=str(data["source"]),
            authors=list(data.get("authors") or []),
            track=str(data.get("track") or "main"),
            decision=str(data.get("decision") or "Accept"),
            awards=list(data.get("awards") or []),
            pdf_url=data.get("pdf_url"),
            supp_url=data.get("supp_url"),
            abstract=data.get("abstract"),
            openreview_id=data.get("openreview_id"),
            extra=dict(data.get("extra") or {}),
        )


@dataclass(frozen=True, slots=True)
class DownloadFailure:
    """Record of a failed PDF retrieval attempt."""

    paper_id: str
    title: str
    url: str | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DownloadSummary:
    """Aggregate statistics for a conference download run."""

    query: ConferenceQuery
    source: str
    output_dir: Path
    total_papers: int
    downloaded: int = 0
    skipped: int = 0
    missing_url: int = 0
    failed: int = 0
    elapsed_seconds: float = 0.0
    track_filter: list[str] = field(default_factory=list)
    tiers: list[str] = field(default_factory=list)
    failures: list[DownloadFailure] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "venue": self.query.venue,
            "year": self.query.year,
            "source": self.source,
            "output_dir": str(self.output_dir),
            "track_filter": list(self.track_filter),
            "tiers": list(self.tiers),
            "total_papers": self.total_papers,
            "downloaded": self.downloaded,
            "skipped": self.skipped,
            "missing_url": self.missing_url,
            "failed": self.failed,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
        }
