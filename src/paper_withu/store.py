from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .filtering import TIER_PRESETS, matches_tiers, parse_tiers, parse_tracks
from .http_utils import is_valid_pdf, safe_filename
from .models import PaperRecord
from .registry import parse_conference

__all__ = [
    "DEFAULT_LIBRARY_ROOT",
    "SubscriptionRecord",
    "CollectionRule",
    "ExportResult",
    "PaperLibraryStore",
    "classify_tier_bucket",
    "format_bibtex_entry",
]

DEFAULT_LIBRARY_ROOT = Path("papers")
_DB_FILENAME = ".paper-withu.db"
_FTS_TOKEN_RE = re.compile(r'"[^"]+"|\S+')
_BIB_KEY_CLEAN_RE = re.compile(r"[^a-z0-9]+")

DEFAULT_SETTINGS: dict[str, Any] = {
    "concurrency": 8,
    "group_by_track": True,
    "group_by_decision": True,
    "fallback_arxiv": False,
    "include_supp": False,
    "theme": "system",
}

_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS subscriptions (
    slug TEXT PRIMARY KEY,
    venue TEXT NOT NULL,
    year INTEGER NOT NULL,
    raw_spec TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'auto',
    resolved_source TEXT NOT NULL DEFAULT '',
    all_tracks INTEGER NOT NULL DEFAULT 1,
    tracks_json TEXT NOT NULL DEFAULT '[]',
    tiers_json TEXT NOT NULL DEFAULT '[]',
    group_by_track INTEGER NOT NULL DEFAULT 1,
    group_by_decision INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'idle',
    last_synced_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS papers (
    uid TEXT PRIMARY KEY,
    subscription_slug TEXT NOT NULL,
    paper_id TEXT NOT NULL,
    title TEXT NOT NULL,
    venue TEXT NOT NULL,
    year INTEGER NOT NULL,
    source TEXT NOT NULL,
    authors_json TEXT NOT NULL DEFAULT '[]',
    authors_text TEXT NOT NULL DEFAULT '',
    track TEXT NOT NULL DEFAULT 'main',
    decision TEXT NOT NULL DEFAULT 'Accept',
    tier_bucket TEXT NOT NULL DEFAULT 'accept',
    awards_json TEXT NOT NULL DEFAULT '[]',
    awards_text TEXT NOT NULL DEFAULT '',
    pdf_url TEXT,
    supp_url TEXT,
    abstract TEXT,
    openreview_id TEXT,
    extra_json TEXT NOT NULL DEFAULT '{}',
    local_pdf_path TEXT,
    pdf_size_bytes INTEGER NOT NULL DEFAULT 0,
    download_status TEXT NOT NULL DEFAULT 'pending',
    download_error TEXT,
    starred INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_papers_sub ON papers(subscription_slug);
CREATE INDEX IF NOT EXISTS idx_papers_venue_year ON papers(venue, year);
CREATE INDEX IF NOT EXISTS idx_papers_tier ON papers(tier_bucket);
CREATE INDEX IF NOT EXISTS idx_papers_status ON papers(download_status);
CREATE INDEX IF NOT EXISTS idx_papers_starred ON papers(starred);

CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(
    uid UNINDEXED,
    title,
    abstract,
    authors_text,
    track,
    decision,
    awards_text,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS collections (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#E47C56',
    query_text TEXT NOT NULL DEFAULT '',
    venues_json TEXT NOT NULL DEFAULT '[]',
    tracks_json TEXT NOT NULL DEFAULT '[]',
    tiers_json TEXT NOT NULL DEFAULT '[]',
    starred_only INTEGER NOT NULL DEFAULT 0,
    pinned_uids_json TEXT NOT NULL DEFAULT '[]',
    excluded_uids_json TEXT NOT NULL DEFAULT '[]',
    export_dir TEXT,
    last_exported_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
"""


@dataclass(frozen=True, slots=True)
class SubscriptionRecord:
    slug: str
    venue: str
    year: int
    raw_spec: str
    source: str = "auto"
    resolved_source: str = ""
    all_tracks: bool = True
    tracks: list[str] = field(default_factory=list)
    tiers: list[str] = field(default_factory=list)
    group_by_track: bool = True
    group_by_decision: bool = True
    status: str = "idle"
    last_synced_at: str | None = None
    last_error: str | None = None
    created_at: str = ""


@dataclass(frozen=True, slots=True)
class CollectionRule:
    id: str
    name: str
    description: str = ""
    color: str = "#E47C56"
    query_text: str = ""
    venues: list[str] = field(default_factory=list)
    tracks: list[str] = field(default_factory=list)
    tiers: list[str] = field(default_factory=list)
    starred_only: bool = False
    pinned_uids: list[str] = field(default_factory=list)
    excluded_uids: list[str] = field(default_factory=list)
    export_dir: str | None = None
    last_exported_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class ExportResult:
    name: str
    output_dir: Path
    manifest_path: Path
    metadata_path: Path
    bibtex_path: Path
    pdfs_dir: Path
    total_papers: int
    copied_pdfs: int
    missing_pdfs: int
    agent_context: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "output_dir": str(self.output_dir),
            "manifest_path": str(self.manifest_path),
            "metadata_path": str(self.metadata_path),
            "bibtex_path": str(self.bibtex_path),
            "pdfs_dir": str(self.pdfs_dir),
            "total_papers": self.total_papers,
            "copied_pdfs": self.copied_pdfs,
            "missing_pdfs": self.missing_pdfs,
            "agent_context": self.agent_context,
        }


class PaperLibraryStore:
    """Thread-safe local SQLite + FTS5 paper index, subscription registry, and corpus exporter."""

    def __init__(self, library_root: Path = DEFAULT_LIBRARY_ROOT) -> None:
        self.library_root = library_root.resolve()
        self.library_root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.library_root / _DB_FILENAME
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value_json FROM settings").fetchall()
        merged = dict(DEFAULT_SETTINGS)
        for row in rows:
            try:
                merged[row["key"]] = json.loads(row["value_json"])
            except json.JSONDecodeError:
                continue
        merged["library_root"] = str(self.library_root)
        return merged

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = set(DEFAULT_SETTINGS.keys())
        with self._lock:
            for key, value in updates.items():
                if key not in allowed:
                    continue
                self._conn.execute(
                    "INSERT INTO settings(key, value_json) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (key, json.dumps(value)),
                )
            self._conn.commit()
        return self.get_settings()

    def scan_local_archives(self) -> dict[str, int]:
        """Discover existing <venue>_<year> directories with metadata.jsonl and index them."""
        discovered_venues = 0
        indexed_papers = 0
        matched_pdfs = 0

        if not self.library_root.is_dir():
            return {"venues": 0, "papers": 0, "pdfs": 0}

        for entry in sorted(self.library_root.iterdir()):
            if not entry.is_dir() or entry.name.startswith(".") or entry.name == "collections":
                continue
            metadata_file = entry / "metadata.jsonl"
            manifest_file = entry / "manifest.json"
            if not metadata_file.is_file():
                continue

            manifest: dict[str, Any] = {}
            if manifest_file.is_file():
                try:
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    manifest = {}

            papers: list[PaperRecord] = []
            for raw_line in metadata_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    papers.append(PaperRecord.from_dict(json.loads(line)))
                except (KeyError, ValueError, json.JSONDecodeError):
                    continue

            if not papers:
                continue

            first = papers[0]
            venue = str(manifest.get("venue") or first.venue).lower()
            year = int(manifest.get("year") or first.year)
            slug = entry.name
            resolved_source = str(manifest.get("source") or first.source or "auto")
            raw_spec = f"{venue.upper()} {year}"
            tracks = list(manifest.get("track_filter") or [])
            tiers = list(manifest.get("tiers") or [])
            synced_at = datetime.fromtimestamp(
                metadata_file.stat().st_mtime, tz=timezone.utc
            ).isoformat()

            self.upsert_subscription(
                slug=slug,
                venue=venue,
                year=year,
                raw_spec=raw_spec,
                source="auto",
                resolved_source=resolved_source,
                all_tracks=not tracks,
                tracks=tracks,
                tiers=tiers,
                status="synced",
                last_synced_at=synced_at,
                preserve_existing_config=True,
            )
            pdf_map = _index_existing_pdfs(entry / "pdfs", self.library_root)
            count, pdf_hits = self.upsert_papers(slug, papers, existing_pdfs=pdf_map)
            discovered_venues += 1
            indexed_papers += count
            matched_pdfs += pdf_hits

        return {"venues": discovered_venues, "papers": indexed_papers, "pdfs": matched_pdfs}

    def upsert_subscription(
        self,
        *,
        slug: str,
        venue: str,
        year: int,
        raw_spec: str,
        source: str = "auto",
        resolved_source: str = "",
        all_tracks: bool = True,
        tracks: list[str] | None = None,
        tiers: list[str] | None = None,
        group_by_track: bool = True,
        group_by_decision: bool = True,
        status: str = "idle",
        last_synced_at: str | None = None,
        last_error: str | None = None,
        preserve_existing_config: bool = False,
    ) -> SubscriptionRecord:
        now = _utc_now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM subscriptions WHERE slug = ?", (slug,)
            ).fetchone()
            if existing and preserve_existing_config:
                self._conn.execute(
                    "UPDATE subscriptions SET resolved_source = CASE WHEN resolved_source = '' THEN ? ELSE resolved_source END, "
                    "status = CASE WHEN status = 'idle' THEN ? ELSE status END, "
                    "last_synced_at = COALESCE(last_synced_at, ?) "
                    "WHERE slug = ?",
                    (resolved_source, status, last_synced_at, slug),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO subscriptions(
                        slug, venue, year, raw_spec, source, resolved_source,
                        all_tracks, tracks_json, tiers_json, group_by_track, group_by_decision,
                        status, last_synced_at, last_error, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(slug) DO UPDATE SET
                        venue = excluded.venue,
                        year = excluded.year,
                        raw_spec = excluded.raw_spec,
                        source = excluded.source,
                        resolved_source = CASE WHEN excluded.resolved_source != '' THEN excluded.resolved_source ELSE subscriptions.resolved_source END,
                        all_tracks = excluded.all_tracks,
                        tracks_json = excluded.tracks_json,
                        tiers_json = excluded.tiers_json,
                        group_by_track = excluded.group_by_track,
                        group_by_decision = excluded.group_by_decision,
                        status = excluded.status,
                        last_synced_at = COALESCE(excluded.last_synced_at, subscriptions.last_synced_at),
                        last_error = excluded.last_error
                    """,
                    (
                        slug,
                        venue.lower(),
                        year,
                        raw_spec,
                        source,
                        resolved_source,
                        int(all_tracks),
                        json.dumps(tracks or []),
                        json.dumps(tiers or []),
                        int(group_by_track),
                        int(group_by_decision),
                        status,
                        last_synced_at,
                        last_error,
                        now,
                    ),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM subscriptions WHERE slug = ?", (slug,)
            ).fetchone()
        assert row is not None
        return _row_to_subscription(row)

    def create_subscription_from_spec(
        self,
        spec: str,
        *,
        source: str = "auto",
        all_tracks: bool = True,
        tracks: list[str] | None = None,
        tiers: list[str] | None = None,
        group_by_track: bool = True,
        group_by_decision: bool = True,
    ) -> SubscriptionRecord:
        query = parse_conference(spec)
        return self.upsert_subscription(
            slug=query.slug,
            venue=query.venue,
            year=query.year,
            raw_spec=spec.strip(),
            source=source,
            all_tracks=all_tracks,
            tracks=parse_tracks(tracks),
            tiers=parse_tiers(tiers),
            group_by_track=group_by_track,
            group_by_decision=group_by_decision,
            status="idle",
        )

    def update_subscription_status(
        self,
        slug: str,
        *,
        status: str,
        resolved_source: str | None = None,
        last_synced_at: str | None = None,
        last_error: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE subscriptions
                SET status = ?,
                    resolved_source = COALESCE(?, resolved_source),
                    last_synced_at = COALESCE(?, last_synced_at),
                    last_error = ?
                WHERE slug = ?
                """,
                (status, resolved_source, last_synced_at, last_error, slug),
            )
            self._conn.commit()

    def get_subscription(self, slug: str) -> SubscriptionRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM subscriptions WHERE slug = ?", (slug,)
            ).fetchone()
        return _row_to_subscription(row) if row is not None else None

    def delete_subscription(self, slug: str, *, delete_files: bool = False) -> bool:
        with self._lock:
            existing = self._conn.execute(
                "SELECT slug FROM subscriptions WHERE slug = ?", (slug,)
            ).fetchone()
            if existing is None:
                return False
            self._conn.execute(
                "DELETE FROM papers_fts WHERE uid IN (SELECT uid FROM papers WHERE subscription_slug = ?)",
                (slug,),
            )
            self._conn.execute("DELETE FROM papers WHERE subscription_slug = ?", (slug,))
            self._conn.execute("DELETE FROM subscriptions WHERE slug = ?", (slug,))
            self._conn.commit()

        if delete_files:
            target = (self.library_root / slug).resolve()
            if target.parent == self.library_root and target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
        return True

    def list_subscriptions_summary(self) -> list[dict[str, Any]]:
        with self._lock:
            subs = self._conn.execute(
                "SELECT * FROM subscriptions ORDER BY year DESC, venue ASC"
            ).fetchall()
            stats_rows = self._conn.execute(
                """
                SELECT
                    subscription_slug,
                    COUNT(*) AS total_papers,
                    SUM(CASE WHEN download_status = 'downloaded' THEN 1 ELSE 0 END) AS downloaded_papers,
                    SUM(CASE WHEN download_status = 'failed' THEN 1 ELSE 0 END) AS failed_papers,
                    SUM(CASE WHEN tier_bucket IN ('oral', 'spotlight', 'highlight', 'award') THEN 1 ELSE 0 END) AS top_tier_papers,
                    SUM(CASE WHEN starred = 1 THEN 1 ELSE 0 END) AS starred_papers,
                    SUM(pdf_size_bytes) AS disk_bytes
                FROM papers
                GROUP BY subscription_slug
                """
            ).fetchall()
            tier_rows = self._conn.execute(
                """
                SELECT subscription_slug, tier_bucket, COUNT(*) AS cnt
                FROM papers
                GROUP BY subscription_slug, tier_bucket
                """
            ).fetchall()

        stats_by_slug = {row["subscription_slug"]: dict(row) for row in stats_rows}
        tiers_by_slug: dict[str, dict[str, int]] = {}
        for row in tier_rows:
            tiers_by_slug.setdefault(row["subscription_slug"], {})[row["tier_bucket"]] = int(row["cnt"])

        items: list[dict[str, Any]] = []
        for row in subs:
            sub = _row_to_subscription(row)
            stat = stats_by_slug.get(sub.slug, {})
            total = int(stat.get("total_papers") or 0)
            downloaded = int(stat.get("downloaded_papers") or 0)
            items.append(
                {
                    "slug": sub.slug,
                    "venue": sub.venue,
                    "year": sub.year,
                    "raw_spec": sub.raw_spec,
                    "source": sub.source,
                    "resolved_source": sub.resolved_source or sub.source,
                    "all_tracks": sub.all_tracks,
                    "tracks": sub.tracks,
                    "tiers": sub.tiers,
                    "group_by_track": sub.group_by_track,
                    "group_by_decision": sub.group_by_decision,
                    "status": sub.status,
                    "last_synced_at": sub.last_synced_at,
                    "last_error": sub.last_error,
                    "total_papers": total,
                    "downloaded_papers": downloaded,
                    "failed_papers": int(stat.get("failed_papers") or 0),
                    "top_tier_papers": int(stat.get("top_tier_papers") or 0),
                    "starred_papers": int(stat.get("starred_papers") or 0),
                    "disk_bytes": int(stat.get("disk_bytes") or 0),
                    "tier_breakdown": tiers_by_slug.get(sub.slug, {}),
                    "folder_path": str(self.library_root / sub.slug),
                }
            )
        return items

    def upsert_papers(
        self,
        subscription_slug: str,
        papers: list[PaperRecord],
        *,
        existing_pdfs: dict[str, tuple[str, int]] | None = None,
    ) -> tuple[int, int]:
        """Insert or update conference papers and refresh their FTS5 entries."""
        now = _utc_now()
        pdf_hits = 0
        pdf_lookup = existing_pdfs or {}

        with self._lock:
            existing_rows = self._conn.execute(
                "SELECT uid, local_pdf_path, pdf_size_bytes, download_status, starred "
                "FROM papers WHERE subscription_slug = ?",
                (subscription_slug,),
            ).fetchall()
            prev_by_uid = {row["uid"]: row for row in existing_rows}

            for record in papers:
                uid = _paper_uid(subscription_slug, record.paper_id)
                prev = prev_by_uid.get(uid)
                filename = safe_filename(record.paper_id, record.title)

                local_pdf_path = prev["local_pdf_path"] if prev else None
                pdf_size_bytes = int(prev["pdf_size_bytes"]) if prev else 0
                download_status = prev["download_status"] if prev else "pending"
                starred = int(prev["starred"]) if prev else 0

                if filename in pdf_lookup:
                    local_pdf_path, pdf_size_bytes = pdf_lookup[filename]
                    download_status = "downloaded"
                    pdf_hits += 1
                elif local_pdf_path:
                    abs_path = self.library_root / local_pdf_path
                    if is_valid_pdf(abs_path):
                        pdf_size_bytes = abs_path.stat().st_size
                        download_status = "downloaded"
                        pdf_hits += 1
                    else:
                        local_pdf_path = None
                        pdf_size_bytes = 0
                        download_status = "pending" if record.pdf_url else "missing_url"
                else:
                    download_status = "pending" if record.pdf_url else "missing_url"

                authors_text = ", ".join(record.authors)
                awards_text = " ".join(record.awards)
                tier_bucket = classify_tier_bucket(record)

                self._conn.execute(
                    """
                    INSERT INTO papers(
                        uid, subscription_slug, paper_id, title, venue, year, source,
                        authors_json, authors_text, track, decision, tier_bucket,
                        awards_json, awards_text, pdf_url, supp_url, abstract, openreview_id,
                        extra_json, local_pdf_path, pdf_size_bytes, download_status,
                        download_error, starred, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                    ON CONFLICT(uid) DO UPDATE SET
                        title = excluded.title,
                        source = excluded.source,
                        authors_json = excluded.authors_json,
                        authors_text = excluded.authors_text,
                        track = excluded.track,
                        decision = excluded.decision,
                        tier_bucket = excluded.tier_bucket,
                        awards_json = excluded.awards_json,
                        awards_text = excluded.awards_text,
                        pdf_url = COALESCE(excluded.pdf_url, papers.pdf_url),
                        supp_url = COALESCE(excluded.supp_url, papers.supp_url),
                        abstract = COALESCE(excluded.abstract, papers.abstract),
                        openreview_id = COALESCE(excluded.openreview_id, papers.openreview_id),
                        extra_json = excluded.extra_json,
                        local_pdf_path = excluded.local_pdf_path,
                        pdf_size_bytes = excluded.pdf_size_bytes,
                        download_status = excluded.download_status,
                        updated_at = excluded.updated_at
                    """,
                    (
                        uid,
                        subscription_slug,
                        record.paper_id,
                        record.title,
                        record.venue.lower(),
                        record.year,
                        record.source,
                        json.dumps(record.authors, ensure_ascii=False),
                        authors_text,
                        record.track,
                        record.decision,
                        tier_bucket,
                        json.dumps(record.awards, ensure_ascii=False),
                        awards_text,
                        record.pdf_url,
                        record.supp_url,
                        record.abstract,
                        record.openreview_id,
                        json.dumps(record.extra, ensure_ascii=False),
                        local_pdf_path,
                        pdf_size_bytes,
                        download_status,
                        starred,
                        now,
                    ),
                )
                self._conn.execute("DELETE FROM papers_fts WHERE uid = ?", (uid,))
                self._conn.execute(
                    """
                    INSERT INTO papers_fts(uid, title, abstract, authors_text, track, decision, awards_text)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uid,
                        record.title,
                        record.abstract or "",
                        authors_text,
                        record.track,
                        record.decision,
                        awards_text,
                    ),
                )
            self._conn.commit()
        return len(papers), pdf_hits

    def mark_paper_downloaded(self, uid: str, relative_path: str, size_bytes: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE papers
                SET local_pdf_path = ?, pdf_size_bytes = ?, download_status = 'downloaded',
                    download_error = NULL, updated_at = ?
                WHERE uid = ?
                """,
                (relative_path, size_bytes, _utc_now(), uid),
            )
            self._conn.commit()

    def mark_paper_failed(self, uid: str, reason: str, *, status: str = "failed") -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE papers
                SET download_status = ?, download_error = ?, updated_at = ?
                WHERE uid = ?
                """,
                (status, reason, _utc_now(), uid),
            )
            self._conn.commit()

    def set_starred(self, uids: list[str], starred: bool) -> int:
        if not uids:
            return 0
        placeholders = ",".join("?" for _ in uids)
        with self._lock:
            cursor = self._conn.execute(
                f"UPDATE papers SET starred = ?, updated_at = ? WHERE uid IN ({placeholders})",
                [int(starred), _utc_now(), *uids],
            )
            self._conn.commit()
            return cursor.rowcount

    def query_papers(
        self,
        *,
        q: str = "",
        venues: list[str] | None = None,
        tracks: list[str] | None = None,
        tiers: list[str] | None = None,
        status: str | None = None,
        starred_only: bool = False,
        collection_id: str | None = None,
        sort: str = "tier",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Run fast FTS5 + structured filtering with live facet counts."""
        where_clauses: list[str] = []
        params: list[Any] = []
        join_fts = False

        if collection_id:
            rule = self.get_collection(collection_id)
            if rule is None:
                raise KeyError(f"Collection not found: {collection_id}")
            col_sql, col_params, col_uses_fts = _build_collection_sql(rule)
            where_clauses.append(f"({col_sql})")
            params.extend(col_params)
            join_fts = join_fts or col_uses_fts

        fts_query = _sanitize_fts_query(q)
        if fts_query:
            where_clauses.append("p.uid IN (SELECT uid FROM papers_fts WHERE papers_fts MATCH ?)")
            params.append(fts_query)

        if venues:
            placeholders = ",".join("?" for _ in venues)
            where_clauses.append(f"p.subscription_slug IN ({placeholders})")
            params.extend(venues)

        if tracks:
            placeholders = ",".join("?" for _ in tracks)
            where_clauses.append(f"p.track IN ({placeholders})")
            params.extend(tracks)

        parsed_tiers = parse_tiers(tiers)
        if parsed_tiers:
            placeholders = ",".join("?" for _ in parsed_tiers)
            where_clauses.append(f"p.tier_bucket IN ({placeholders})")
            params.extend(parsed_tiers)

        if status and status != "all":
            where_clauses.append("p.download_status = ?")
            params.append(status)

        if starred_only:
            where_clauses.append("p.starred = 1")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        order_sql = _resolve_sort_sql(sort)
        safe_page = max(1, page)
        safe_size = max(1, min(page_size, 500))
        offset = (safe_page - 1) * safe_size

        with self._lock:
            total = int(
                self._conn.execute(
                    f"SELECT COUNT(*) FROM papers p {where_sql}", params
                ).fetchone()[0]
            )
            downloaded_total = int(
                self._conn.execute(
                    f"SELECT COUNT(*) FROM papers p {where_sql}"
                    + (" AND " if where_sql else " WHERE ")
                    + "p.download_status = 'downloaded'",
                    params,
                ).fetchone()[0]
            )
            rows = self._conn.execute(
                f"SELECT p.* FROM papers p {where_sql} {order_sql} LIMIT ? OFFSET ?",
                [*params, safe_size, offset],
            ).fetchall()

            venue_facets = self._conn.execute(
                f"SELECT p.subscription_slug AS key, COUNT(*) AS count FROM papers p {where_sql} "
                "GROUP BY p.subscription_slug ORDER BY count DESC",
                params,
            ).fetchall()
            tier_facets = self._conn.execute(
                f"SELECT p.tier_bucket AS key, COUNT(*) AS count FROM papers p {where_sql} "
                "GROUP BY p.tier_bucket ORDER BY count DESC",
                params,
            ).fetchall()
            track_facets = self._conn.execute(
                f"SELECT p.track AS key, COUNT(*) AS count FROM papers p {where_sql} "
                "GROUP BY p.track ORDER BY count DESC LIMIT 30",
                params,
            ).fetchall()
            status_facets = self._conn.execute(
                f"SELECT p.download_status AS key, COUNT(*) AS count FROM papers p {where_sql} "
                "GROUP BY p.download_status",
                params,
            ).fetchall()

        return {
            "total": total,
            "downloaded_total": downloaded_total,
            "page": safe_page,
            "page_size": safe_size,
            "items": [self._row_to_paper_dict(row) for row in rows],
            "facets": {
                "venues": [{"key": r["key"], "count": int(r["count"])} for r in venue_facets],
                "tiers": [{"key": r["key"], "count": int(r["count"])} for r in tier_facets],
                "tracks": [{"key": r["key"], "count": int(r["count"])} for r in track_facets],
                "statuses": [{"key": r["key"], "count": int(r["count"])} for r in status_facets],
            },
        }

    def get_papers_by_uids(self, uids: list[str]) -> list[dict[str, Any]]:
        if not uids:
            return []
        placeholders = ",".join("?" for _ in uids)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM papers WHERE uid IN ({placeholders})", uids
            ).fetchall()
        by_uid = {row["uid"]: self._row_to_paper_dict(row) for row in rows}
        return [by_uid[uid] for uid in uids if uid in by_uid]

    def get_filtered_uids(
        self,
        *,
        q: str = "",
        venues: list[str] | None = None,
        tracks: list[str] | None = None,
        tiers: list[str] | None = None,
        status: str | None = None,
        starred_only: bool = False,
        collection_id: str | None = None,
    ) -> list[str]:
        result = self.query_papers(
            q=q,
            venues=venues,
            tracks=tracks,
            tiers=tiers,
            status=status,
            starred_only=starred_only,
            collection_id=collection_id,
            page=1,
            page_size=500,
        )
        if result["total"] <= 500:
            return [item["uid"] for item in result["items"]]

        # Fetch all matching UIDs cleanly when selection exceeds 500 papers.
        uids = [item["uid"] for item in result["items"]]
        total_pages = (result["total"] + 499) // 500
        for p in range(2, total_pages + 1):
            chunk = self.query_papers(
                q=q,
                venues=venues,
                tracks=tracks,
                tiers=tiers,
                status=status,
                starred_only=starred_only,
                collection_id=collection_id,
                page=p,
                page_size=500,
            )
            uids.extend(item["uid"] for item in chunk["items"])
        return uids

    def list_collections(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM collections ORDER BY updated_at DESC"
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            rule = _row_to_collection(row)
            counts = self.query_papers(collection_id=rule.id, page=1, page_size=1)
            items.append(
                {
                    "id": rule.id,
                    "name": rule.name,
                    "description": rule.description,
                    "color": rule.color,
                    "query_text": rule.query_text,
                    "venues": rule.venues,
                    "tracks": rule.tracks,
                    "tiers": rule.tiers,
                    "starred_only": rule.starred_only,
                    "pinned_uids": rule.pinned_uids,
                    "excluded_uids": rule.excluded_uids,
                    "export_dir": rule.export_dir,
                    "last_exported_at": rule.last_exported_at,
                    "created_at": rule.created_at,
                    "updated_at": rule.updated_at,
                    "matched_papers": counts["total"],
                    "downloaded_papers": counts["downloaded_total"],
                }
            )
        return items

    def get_collection(self, collection_id: str) -> CollectionRule | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM collections WHERE id = ?", (collection_id,)
            ).fetchone()
        return _row_to_collection(row) if row is not None else None

    def save_collection(
        self,
        *,
        name: str,
        description: str = "",
        color: str = "#E47C56",
        query_text: str = "",
        venues: list[str] | None = None,
        tracks: list[str] | None = None,
        tiers: list[str] | None = None,
        starred_only: bool = False,
        pinned_uids: list[str] | None = None,
        excluded_uids: list[str] | None = None,
        collection_id: str | None = None,
    ) -> dict[str, Any]:
        now = _utc_now()
        cid = collection_id or f"col_{uuid.uuid4().hex[:8]}"
        with self._lock:
            existing = self._conn.execute(
                "SELECT created_at, export_dir, last_exported_at FROM collections WHERE id = ?",
                (cid,),
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            export_dir = existing["export_dir"] if existing else None
            last_exported_at = existing["last_exported_at"] if existing else None
            self._conn.execute(
                """
                INSERT INTO collections(
                    id, name, description, color, query_text,
                    venues_json, tracks_json, tiers_json, starred_only,
                    pinned_uids_json, excluded_uids_json, export_dir, last_exported_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    color = excluded.color,
                    query_text = excluded.query_text,
                    venues_json = excluded.venues_json,
                    tracks_json = excluded.tracks_json,
                    tiers_json = excluded.tiers_json,
                    starred_only = excluded.starred_only,
                    pinned_uids_json = excluded.pinned_uids_json,
                    excluded_uids_json = excluded.excluded_uids_json,
                    updated_at = excluded.updated_at
                """,
                (
                    cid,
                    name.strip(),
                    description.strip(),
                    color,
                    query_text.strip(),
                    json.dumps(venues or []),
                    json.dumps(tracks or []),
                    json.dumps(parse_tiers(tiers)),
                    int(starred_only),
                    json.dumps(pinned_uids or []),
                    json.dumps(excluded_uids or []),
                    export_dir,
                    last_exported_at,
                    created_at,
                    now,
                ),
            )
            self._conn.commit()
        return next(item for item in self.list_collections() if item["id"] == cid)

    def delete_collection(self, collection_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM collections WHERE id = ?", (collection_id,)
            )
            self._conn.commit()
            return cursor.rowcount > 0

    def export_corpus(
        self,
        *,
        name: str,
        uids: list[str],
        group_by: str = "venue_tier",
        output_dir: Path | None = None,
        collection_id: str | None = None,
    ) -> ExportResult:
        """Export a curated set of papers into a clean, self-describing Agent-ready folder."""
        papers = self.get_papers_by_uids(uids)
        slug = safe_filename(name, "", max_slug_len=48, suffix="") or "corpus"
        target_dir = (output_dir or (self.library_root / "collections" / slug)).resolve()
        pdfs_dir = target_dir / "pdfs"
        target_dir.mkdir(parents=True, exist_ok=True)
        pdfs_dir.mkdir(parents=True, exist_ok=True)

        copied_pdfs = 0
        missing_pdfs = 0
        metadata_lines: list[str] = []
        bibtex_entries: list[str] = []
        by_venue: Counter[str] = Counter()
        by_tier: Counter[str] = Counter()
        by_source: Counter[str] = Counter()

        for paper in papers:
            by_venue[paper["subscription_slug"]] += 1
            by_tier[paper["tier_bucket"]] += 1
            by_source[paper["source"]] += 1

            exported_pdf_rel: str | None = None
            src_rel = paper.get("local_pdf_path")
            if src_rel:
                src_abs = self.library_root / src_rel
                if is_valid_pdf(src_abs):
                    sub_parts = _export_group_parts(paper, group_by)
                    dest_pdf = pdfs_dir.joinpath(
                        *sub_parts, safe_filename(paper["paper_id"], paper["title"])
                    )
                    dest_pdf.parent.mkdir(parents=True, exist_ok=True)
                    _link_or_copy(src_abs, dest_pdf)
                    exported_pdf_rel = str(dest_pdf.relative_to(target_dir))
                    copied_pdfs += 1
                else:
                    missing_pdfs += 1
            else:
                missing_pdfs += 1

            record_payload = {
                "uid": paper["uid"],
                "paper_id": paper["paper_id"],
                "title": paper["title"],
                "authors": paper["authors"],
                "venue": paper["venue"],
                "year": paper["year"],
                "source": paper["source"],
                "track": paper["track"],
                "decision": paper["decision"],
                "tier": paper["tier_bucket"],
                "awards": paper["awards"],
                "abstract": paper["abstract"],
                "pdf_url": paper["pdf_url"],
                "openreview_id": paper["openreview_id"],
                "pdf_path": exported_pdf_rel,
                "pdf_exists": exported_pdf_rel is not None,
            }
            metadata_lines.append(json.dumps(record_payload, ensure_ascii=False))
            bibtex_entries.append(format_bibtex_entry(paper))

        metadata_path = target_dir / "metadata.jsonl"
        metadata_path.write_text(
            "\n".join(metadata_lines) + ("\n" if metadata_lines else ""),
            encoding="utf-8",
        )

        bibtex_path = target_dir / "papers.bib"
        bibtex_path.write_text("\n\n".join(bibtex_entries) + ("\n" if bibtex_entries else ""), encoding="utf-8")

        manifest = {
            "name": name,
            "exported_at": _utc_now(),
            "grouping": group_by,
            "total_papers": len(papers),
            "pdfs_included": copied_pdfs,
            "pdfs_missing": missing_pdfs,
            "by_venue": dict(by_venue.most_common()),
            "by_tier": dict(by_tier.most_common()),
            "by_source": dict(by_source.most_common()),
            "files": {
                "metadata": "metadata.jsonl",
                "bibtex": "papers.bib",
                "pdfs_dir": "pdfs",
            },
        }
        manifest_path = target_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        if collection_id:
            with self._lock:
                self._conn.execute(
                    "UPDATE collections SET export_dir = ?, last_exported_at = ?, updated_at = ? WHERE id = ?",
                    (str(target_dir), _utc_now(), _utc_now(), collection_id),
                )
                self._conn.commit()

        agent_context = (
            f"Paper WithU Corpus: {name}\n"
            f"Directory: {target_dir}\n"
            f"Manifest: {manifest_path}\n"
            f"Metadata JSONL: {metadata_path} ({len(papers)} papers, {copied_pdfs} local PDFs in {pdfs_dir})\n"
            f"BibTeX: {bibtex_path}\n"
            f"Venues: {dict(by_venue.most_common())}\n"
            f"Tiers: {dict(by_tier.most_common())}"
        )

        return ExportResult(
            name=name,
            output_dir=target_dir,
            manifest_path=manifest_path,
            metadata_path=metadata_path,
            bibtex_path=bibtex_path,
            pdfs_dir=pdfs_dir,
            total_papers=len(papers),
            copied_pdfs=copied_pdfs,
            missing_pdfs=missing_pdfs,
            agent_context=agent_context,
        )

    def get_overview_metrics(self) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM subscriptions) AS total_venues,
                    (SELECT COUNT(*) FROM collections) AS total_collections,
                    COUNT(*) AS total_papers,
                    SUM(CASE WHEN download_status = 'downloaded' THEN 1 ELSE 0 END) AS downloaded_papers,
                    SUM(CASE WHEN tier_bucket IN ('oral', 'spotlight', 'highlight', 'award') THEN 1 ELSE 0 END) AS top_tier_papers,
                    SUM(CASE WHEN starred = 1 THEN 1 ELSE 0 END) AS starred_papers,
                    SUM(pdf_size_bytes) AS total_disk_bytes
                FROM papers
                """
            ).fetchone()
        return {
            "total_venues": int(row["total_venues"] or 0),
            "total_collections": int(row["total_collections"] or 0),
            "total_papers": int(row["total_papers"] or 0),
            "downloaded_papers": int(row["downloaded_papers"] or 0),
            "top_tier_papers": int(row["top_tier_papers"] or 0),
            "starred_papers": int(row["starred_papers"] or 0),
            "total_disk_bytes": int(row["total_disk_bytes"] or 0),
            "library_root": str(self.library_root),
        }

    def _row_to_paper_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        local_rel = row["local_pdf_path"]
        return {
            "uid": row["uid"],
            "subscription_slug": row["subscription_slug"],
            "paper_id": row["paper_id"],
            "title": row["title"],
            "venue": row["venue"],
            "year": int(row["year"]),
            "source": row["source"],
            "authors": json.loads(row["authors_json"] or "[]"),
            "track": row["track"],
            "decision": row["decision"],
            "tier_bucket": row["tier_bucket"],
            "awards": json.loads(row["awards_json"] or "[]"),
            "pdf_url": row["pdf_url"],
            "supp_url": row["supp_url"],
            "abstract": row["abstract"] or "",
            "openreview_id": row["openreview_id"],
            "extra": json.loads(row["extra_json"] or "{}"),
            "local_pdf_path": local_rel,
            "local_pdf_abs": str(self.library_root / local_rel) if local_rel else None,
            "pdf_size_bytes": int(row["pdf_size_bytes"] or 0),
            "download_status": row["download_status"],
            "download_error": row["download_error"],
            "starred": bool(row["starred"]),
        }


def classify_tier_bucket(paper: PaperRecord) -> str:
    """Map a paper's decision and awards to one canonical tier bucket."""
    for bucket in ("award", "oral", "spotlight", "highlight", "findings", "poster"):
        if matches_tiers(paper, (bucket,)):
            return bucket
    if "findings" in paper.track.lower():
        return "findings"
    return "accept"


def format_bibtex_entry(paper: dict[str, Any]) -> str:
    """Format a clean BibTeX entry from an indexed paper dictionary."""
    authors = paper.get("authors") or []
    first_surname = "paper"
    if authors:
        parts = authors[0].strip().split()
        if parts:
            first_surname = _BIB_KEY_CLEAN_RE.sub("", parts[-1].lower()) or "paper"
    title_words = [
        _BIB_KEY_CLEAN_RE.sub("", word.lower())
        for word in str(paper.get("title") or "").split()
    ]
    keyword = next((w for w in title_words if len(w) >= 4), "work")
    year = paper.get("year") or ""
    cite_key = f"{first_surname}{year}{keyword}"
    author_field = " and ".join(authors)
    venue = str(paper.get("venue") or "").upper()
    url = paper.get("pdf_url") or ""
    lines = [
        f"@inproceedings{{{cite_key},",
        f"  title = {{{paper.get('title', '')}}},",
        f"  author = {{{author_field}}},",
        f"  booktitle = {{{venue} {year}}},",
        f"  year = {{{year}}},",
    ]
    if url:
        lines.append(f"  url = {{{url}}},")
    lines.append("}")
    return "\n".join(lines)


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _paper_uid(subscription_slug: str, paper_id: str) -> str:
    return f"{subscription_slug}:{paper_id}"


def _row_to_subscription(row: sqlite3.Row) -> SubscriptionRecord:
    return SubscriptionRecord(
        slug=row["slug"],
        venue=row["venue"],
        year=int(row["year"]),
        raw_spec=row["raw_spec"],
        source=row["source"],
        resolved_source=row["resolved_source"],
        all_tracks=bool(row["all_tracks"]),
        tracks=json.loads(row["tracks_json"] or "[]"),
        tiers=json.loads(row["tiers_json"] or "[]"),
        group_by_track=bool(row["group_by_track"]),
        group_by_decision=bool(row["group_by_decision"]),
        status=row["status"],
        last_synced_at=row["last_synced_at"],
        last_error=row["last_error"],
        created_at=row["created_at"],
    )


def _row_to_collection(row: sqlite3.Row) -> CollectionRule:
    return CollectionRule(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        color=row["color"],
        query_text=row["query_text"],
        venues=json.loads(row["venues_json"] or "[]"),
        tracks=json.loads(row["tracks_json"] or "[]"),
        tiers=json.loads(row["tiers_json"] or "[]"),
        starred_only=bool(row["starred_only"]),
        pinned_uids=json.loads(row["pinned_uids_json"] or "[]"),
        excluded_uids=json.loads(row["excluded_uids_json"] or "[]"),
        export_dir=row["export_dir"],
        last_exported_at=row["last_exported_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _index_existing_pdfs(pdf_dir: Path, library_root: Path) -> dict[str, tuple[str, int]]:
    found: dict[str, tuple[str, int]] = {}
    if not pdf_dir.is_dir():
        return found
    for pdf_path in pdf_dir.rglob("*.pdf"):
        if not is_valid_pdf(pdf_path):
            continue
        rel = str(pdf_path.relative_to(library_root))
        found[pdf_path.name] = (rel, pdf_path.stat().st_size)
    return found


def _sanitize_fts_query(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    tokens = _FTS_TOKEN_RE.findall(cleaned)
    safe_parts: list[str] = []
    for token in tokens:
        upper = token.upper()
        if upper in ("AND", "OR", "NOT"):
            safe_parts.append(upper)
            continue
        if token.startswith('"') and token.endswith('"') and len(token) >= 3:
            inner = token[1:-1].replace('"', "")
            if inner:
                safe_parts.append(f'"{inner}"')
            continue
        escaped = token.replace('"', "")
        if escaped:
            safe_parts.append(f'"{escaped}"*')
    # Drop dangling leading/trailing boolean operators so FTS5 never raises syntax errors.
    while safe_parts and safe_parts[0] in ("AND", "OR", "NOT"):
        safe_parts.pop(0)
    while safe_parts and safe_parts[-1] in ("AND", "OR", "NOT"):
        safe_parts.pop()
    return " ".join(safe_parts)


def _build_collection_sql(rule: CollectionRule) -> tuple[str, list[Any], bool]:
    clauses: list[str] = []
    params: list[Any] = []
    uses_fts = False

    fts_query = _sanitize_fts_query(rule.query_text)
    if fts_query:
        clauses.append("p.uid IN (SELECT uid FROM papers_fts WHERE papers_fts MATCH ?)")
        params.append(fts_query)
        uses_fts = True

    if rule.venues:
        placeholders = ",".join("?" for _ in rule.venues)
        clauses.append(f"p.subscription_slug IN ({placeholders})")
        params.extend(rule.venues)

    if rule.tracks:
        placeholders = ",".join("?" for _ in rule.tracks)
        clauses.append(f"p.track IN ({placeholders})")
        params.extend(rule.tracks)

    parsed_tiers = parse_tiers(rule.tiers)
    if parsed_tiers:
        placeholders = ",".join("?" for _ in parsed_tiers)
        clauses.append(f"p.tier_bucket IN ({placeholders})")
        params.extend(parsed_tiers)

    if rule.starred_only:
        clauses.append("p.starred = 1")

    rule_sql = " AND ".join(clauses) if clauses else "1=1"
    if rule.pinned_uids:
        pin_ph = ",".join("?" for _ in rule.pinned_uids)
        rule_sql = f"(({rule_sql}) OR p.uid IN ({pin_ph}))"
        params.extend(rule.pinned_uids)

    if rule.excluded_uids:
        ex_ph = ",".join("?" for _ in rule.excluded_uids)
        rule_sql = f"(({rule_sql}) AND p.uid NOT IN ({ex_ph}))"
        params.extend(rule.excluded_uids)

    return rule_sql, params, uses_fts


def _resolve_sort_sql(sort: str) -> str:
    tier_rank = (
        "CASE p.tier_bucket "
        "WHEN 'award' THEN 1 WHEN 'oral' THEN 2 WHEN 'spotlight' THEN 3 "
        "WHEN 'highlight' THEN 4 WHEN 'findings' THEN 5 WHEN 'poster' THEN 6 ELSE 7 END"
    )
    mapping = {
        "tier": f"ORDER BY {tier_rank} ASC, p.year DESC, p.title ASC",
        "title": "ORDER BY p.title ASC",
        "venue": f"ORDER BY p.year DESC, p.venue ASC, {tier_rank} ASC",
        "status": f"ORDER BY CASE p.download_status WHEN 'downloaded' THEN 1 WHEN 'pending' THEN 2 ELSE 3 END ASC, {tier_rank} ASC",
        "starred": f"ORDER BY p.starred DESC, {tier_rank} ASC, p.title ASC",
    }
    return mapping.get(sort, mapping["tier"])


def _export_group_parts(paper: dict[str, Any], group_by: str) -> list[str]:
    venue_part = safe_filename(paper["subscription_slug"], "", suffix="")
    track_part = safe_filename(paper["track"], "", suffix="")
    tier_part = safe_filename(paper["tier_bucket"], "", suffix="")
    mapping: dict[str, list[str]] = {
        "flat": [],
        "venue": [venue_part],
        "tier": [tier_part],
        "track": [track_part],
        "venue_tier": [venue_part, tier_part],
        "track_tier": [track_part, tier_part],
    }
    return mapping.get(group_by, [venue_part, tier_part])


def _link_or_copy(src: Path, dst: Path) -> None:
    if dst.exists():
        try:
            if dst.samefile(src):
                return
        except OSError:
            pass
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
