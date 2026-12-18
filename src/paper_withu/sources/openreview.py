from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import functools
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

import openreview
from tqdm import tqdm

from ..filtering import parse_tracks, select_matching_tracks
from ..http_utils import (
    PDF_MAGIC_PREFIX,
    is_valid_pdf,
    load_dotenv,
    normalize_title,
    safe_filename,
    upsert_dotenv_var,
)
from ..models import DownloadFailure, PaperRecord, TrackInfo
from .catalog import VIRTUAL_SITE_JSON_TEMPLATES, load_virtual_site_tier_map

__all__ = [
    "OPENREVIEW_API_V2_URL",
    "DEFAULT_TOKEN_EXPIRES_IN",
    "VENUE_GROUP_TEMPLATES",
    "has_openreview_credentials",
    "get_token_expiration",
    "authenticate_openreview",
    "create_openreview_client",
    "discover_venue_ids",
    "list_openreview_tracks",
    "fetch_openreview_papers",
    "download_openreview_pdfs",
]

OPENREVIEW_API_V2_URL = "https://api2.openreview.net"
DEFAULT_TOKEN_EXPIRES_IN = 604800  # OpenReview API v2 maximum: 7 days (seconds).

VENUE_GROUP_TEMPLATES: dict[str, tuple[str, str]] = {
    "neurips": ("NeurIPS.cc/{year}/Conference", "NeurIPS.cc/{year}"),
    "iclr": ("ICLR.cc/{year}/Conference", "ICLR.cc/{year}"),
    "icml": ("ICML.cc/{year}/Conference", "ICML.cc/{year}"),
    "colm": ("colmweb.org/COLM/{year}/Conference", "colmweb.org/COLM/{year}"),
    "corl": ("robot-learning.org/CoRL/{year}/Conference", "robot-learning.org/CoRL/{year}"),
    "aaai": ("AAAI.org/{year}/Conference", "AAAI.org/{year}"),
    "uai": ("auai.org/UAI/{year}/Conference", "auai.org/UAI/{year}"),
    "aistats": ("aistats.org/AISTATS/{year}/Conference", "aistats.org/AISTATS/{year}"),
    "colt": ("learningtheory.org/COLT/{year}/Conference", "learningtheory.org/COLT/{year}"),
    "acmmm": ("acmmm.org/ACMMM/{year}/Conference", "acmmm.org/ACMMM/{year}"),
}

_EXCLUDED_TRACK_KEYWORDS = (
    "workshop",
    "tutorial",
    "competition",
    "affinity",
    "proposal",
    "social",
    "reviewer",
    "area_chair",
    "program_chair",
    "author",
)


def has_openreview_credentials() -> bool:
    """Return True when OpenReview credentials are available via env or local .env."""
    load_dotenv()
    token = os.environ.get("OPENREVIEW_TOKEN", "").strip()
    username = os.environ.get("OPENREVIEW_USERNAME", "").strip()
    password = os.environ.get("OPENREVIEW_PASSWORD", "").strip()
    return bool(token or (username and password))


def get_token_expiration(token: str) -> datetime | None:
    """Decode the JWT exp claim without signature verification, returning UTC datetime."""
    cleaned = token.removeprefix("Bearer ").strip()
    parts = cleaned.split(".")
    if len(parts) < 2:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
    except Exception:
        return None
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        return datetime.fromtimestamp(exp, tz=timezone.utc)
    return None


def authenticate_openreview(
    *,
    expires_in: int = DEFAULT_TOKEN_EXPIRES_IN,
    env_path: Path | None = None,
) -> tuple[Path, datetime | None]:
    """Complete interactive OpenReview login (including MFA) and persist OPENREVIEW_TOKEN."""
    if not 60 <= expires_in <= DEFAULT_TOKEN_EXPIRES_IN:
        raise ValueError(f"expires_in must be between 60 and {DEFAULT_TOKEN_EXPIRES_IN} seconds (7 days)")

    load_dotenv(env_path)
    baseurl = os.environ.get("OPENREVIEW_API_BASEURL_V2", OPENREVIEW_API_V2_URL).strip()
    username = os.environ.get("OPENREVIEW_USERNAME", "").strip()
    password = os.environ.get("OPENREVIEW_PASSWORD", "").strip()
    if not (username and password):
        raise RuntimeError(
            "OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD must be set in .env before running auth-openreview."
        )

    client = openreview.api.OpenReviewClient(
        baseurl=baseurl,
        username=username,
        password=password,
        tokenExpiresIn=expires_in,
    )
    if not client.token:
        raise RuntimeError("OpenReview login succeeded without returning a bearer token")

    target_path = upsert_dotenv_var("OPENREVIEW_TOKEN", client.token, path=env_path)
    os.environ["OPENREVIEW_TOKEN"] = client.token
    return target_path, get_token_expiration(client.token)


def create_openreview_client() -> openreview.api.OpenReviewClient:
    """Instantiate an authenticated OpenReview API v2 client."""
    load_dotenv()
    baseurl = os.environ.get("OPENREVIEW_API_BASEURL_V2", OPENREVIEW_API_V2_URL).strip()
    token = os.environ.get("OPENREVIEW_TOKEN", "").strip()
    username = os.environ.get("OPENREVIEW_USERNAME", "").strip()
    password = os.environ.get("OPENREVIEW_PASSWORD", "").strip()

    if token:
        if not _is_token_expired(token):
            return _configure_session_timeout(
                openreview.api.OpenReviewClient(baseurl=baseurl, token=token)
            )
        if not (username and password):
            raise RuntimeError(
                "OPENREVIEW_TOKEN has expired. Run 'uv run paper-dl auth-openreview' to refresh it."
            )
        print(
            "Notice: OPENREVIEW_TOKEN expired; falling back to username/password login.",
            file=sys.stderr,
        )

    if username and password:
        client = _configure_session_timeout(
            openreview.api.OpenReviewClient(
                baseurl=baseurl,
                username=username,
                password=password,
                tokenExpiresIn=DEFAULT_TOKEN_EXPIRES_IN,
            )
        )
        # Reuse the freshly minted token within this process to avoid repeated MFA prompts.
        if client.token:
            os.environ["OPENREVIEW_TOKEN"] = client.token
        return client
    raise RuntimeError(
        "OpenReview API v2 requires authentication (anonymous requests trigger 403 ChallengeRequiredError). "
        "Set OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD (or OPENREVIEW_TOKEN) in .env."
    )


def discover_venue_ids(
    client: openreview.api.OpenReviewClient,
    venue: str,
    year: int,
    *,
    all_tracks: bool = False,
    explicit_venue_id: str | None = None,
) -> list[str]:
    """Resolve target OpenReview venue IDs for a conference and year."""
    if explicit_venue_id:
        return [explicit_venue_id]

    template = VENUE_GROUP_TEMPLATES.get(venue)
    if template is None:
        return []

    main_id = template[0].format(year=year)
    prefix = template[1].format(year=year)
    if not all_tracks:
        return [main_id]

    discovered: list[str] = [main_id]
    try:
        groups = client.get_groups(prefix=prefix)
    except Exception:
        return discovered

    for group in groups:
        gid = getattr(group, "id", "")
        if not gid or gid in discovered:
            continue
        # Only consider direct track groups under the year prefix (e.g., NeurIPS.cc/2026/Position_Paper_Track).
        rel = gid.removeprefix(prefix).strip("/")
        if not rel or "/" in rel:
            continue
        lowered = rel.lower()
        if any(kw in lowered for kw in _EXCLUDED_TRACK_KEYWORDS):
            continue
        content = getattr(group, "content", None) or {}
        if "submission_id" in content or "track" in lowered:
            discovered.append(gid)
    return discovered


def list_openreview_tracks(
    venue: str,
    year: int,
    *,
    explicit_venue_id: str | None = None,
) -> list[TrackInfo]:
    """List OpenReview tracks and accepted paper counts without fetching full note payloads."""
    client = create_openreview_client()
    venue_ids = discover_venue_ids(
        client,
        venue,
        year,
        all_tracks=True,
        explicit_venue_id=explicit_venue_id,
    )
    if not venue_ids:
        return []

    tracks: list[TrackInfo] = []
    for vid in venue_ids:
        try:
            _, count = client.get_notes(content={"venueid": vid}, limit=1, with_count=True)
        except Exception as exc:
            if "ChallengeRequiredError" in str(exc):
                raise RuntimeError(
                    "OpenReview returned ChallengeRequiredError. Verify your OPENREVIEW_TOKEN or credentials."
                ) from exc
            continue
        if count and count > 0:
            tracks.append(TrackInfo(name=vid.split("/")[-1], count=int(count), detail=vid))
    return tracks


def fetch_openreview_papers(
    venue: str,
    year: int,
    *,
    all_tracks: bool = False,
    tracks: list[str] | None = None,
    explicit_venue_id: str | None = None,
) -> list[PaperRecord]:
    """Fetch all accepted papers from OpenReview API v2 for the given venue."""
    client = create_openreview_client()
    parsed_tracks = parse_tracks(tracks)
    venue_ids = discover_venue_ids(
        client,
        venue,
        year,
        all_tracks=all_tracks or bool(parsed_tracks),
        explicit_venue_id=explicit_venue_id,
    )
    if not venue_ids:
        return []

    if parsed_tracks:
        track_to_vid = {vid.split("/")[-1]: vid for vid in venue_ids}
        matched_names = select_matching_tracks(list(track_to_vid.keys()), parsed_tracks)
        if not matched_names:
            # Also support matching against full venue_id strings.
            matched_vids = select_matching_tracks(venue_ids, parsed_tracks)
        else:
            matched_vids = [track_to_vid[name] for name in matched_names]
        if not matched_vids:
            available = ", ".join(track_to_vid.keys())
            raise RuntimeError(
                f"No OpenReview tracks matched {parsed_tracks} for {venue.upper()} {year}. "
                f"Available tracks: {available}."
            )
        venue_ids = matched_vids

    records: list[PaperRecord] = []
    seen_ids: set[str] = set()
    for vid in venue_ids:
        try:
            notes = client.get_all_notes(content={"venueid": vid}, sort="number:asc")
        except Exception as exc:
            message = str(exc)
            if "ChallengeRequiredError" in message:
                raise RuntimeError(
                    "OpenReview returned ChallengeRequiredError. Verify your OPENREVIEW_USERNAME / "
                    "OPENREVIEW_PASSWORD or OPENREVIEW_TOKEN in .env."
                ) from exc
            if vid == venue_ids[0] and len(venue_ids) == 1:
                raise
            continue

        track_name = vid.split("/")[-1]
        for note in notes:
            note_id = getattr(note, "id", None)
            if not note_id or note_id in seen_ids:
                continue
            seen_ids.add(note_id)
            content = getattr(note, "content", None) or {}
            title = _extract_field(content, "title") or note_id
            authors = _extract_field(content, "authors") or []
            if isinstance(authors, str):
                authors = [authors]
            venue_label = _extract_field(content, "venue") or track_name
            abstract = _extract_field(content, "abstract")
            pdf_field = _extract_field(content, "pdf")
            pdf_url = f"https://openreview.net/pdf?id={note_id}" if pdf_field else None
            awards = _extract_awards(content)

            records.append(
                PaperRecord(
                    paper_id=str(note_id),
                    title=str(title).strip(),
                    venue=venue,
                    year=year,
                    source="openreview",
                    authors=[str(a).strip() for a in authors if str(a).strip()],
                    track=track_name,
                    decision=str(venue_label),
                    awards=awards,
                    pdf_url=pdf_url,
                    abstract=str(abstract).strip() if abstract else None,
                    openreview_id=str(note_id),
                    extra={"number": getattr(note, "number", None), "venueid": vid},
                )
            )

    if records and venue in VIRTUAL_SITE_JSON_TEMPLATES and not any("oral" in r.decision.lower() for r in records):
        _enrich_decisions_from_virtual_site(records, venue=venue, year=year)
    return records


def download_openreview_pdfs(
    papers: list[PaperRecord],
    dest_dir: Path,
    *,
    group_by_track: bool = False,
    group_by_decision: bool = False,
    resume: bool = True,
    batch_size: int = 10,
    max_workers: int = 2,
) -> tuple[int, int, int, list[DownloadFailure]]:
    """Download OpenReview PDFs in bounded zip batches with per-paper fallback."""
    client = create_openreview_client()
    dest_dir.mkdir(parents=True, exist_ok=True)

    downloaded = 0
    skipped = 0
    missing_url = 0
    failures: list[DownloadFailure] = []
    pending: list[tuple[PaperRecord, Path]] = []

    for paper in papers:
        if not paper.openreview_id or not paper.pdf_url:
            missing_url += 1
            continue
        target = _resolve_paper_path(
            dest_dir,
            paper,
            group_by_track=group_by_track,
            group_by_decision=group_by_decision,
        )
        if resume and is_valid_pdf(target):
            skipped += 1
            continue
        pending.append((paper, target))

    if not pending:
        return downloaded, skipped, missing_url, failures

    batch_size = max(2, min(batch_size, 50))
    batches: list[list[tuple[PaperRecord, Path]]] = [
        pending[i : i + batch_size] for i in range(0, len(pending), batch_size)
    ]
    # OpenReview returns raw PDF bytes instead of a zip archive when ids has length 1.
    if len(batches) > 1 and len(batches[-1]) == 1:
        batches[-1].insert(0, batches[-2].pop())

    def _process_batch(
        batch: list[tuple[PaperRecord, Path]],
    ) -> tuple[int, list[DownloadFailure]]:
        batch_ok = 0
        batch_failures: list[DownloadFailure] = []
        if len(batch) == 1:
            ok, fail = _download_single(client, batch[0][0], batch[0][1])
            if ok:
                batch_ok += 1
            elif fail:
                batch_failures.append(fail)
            return batch_ok, batch_failures

        batch_ids = [item[0].openreview_id for item in batch if item[0].openreview_id]
        try:
            archive_bytes = client.get_attachment(ids=batch_ids, field_name="pdf")
            saved_ids = _extract_batch_zip(archive_bytes, batch)
            batch_ok += len(saved_ids)
            missing_items = [item for item in batch if item[0].openreview_id not in saved_ids]
        except Exception:
            missing_items = batch

        for paper, target in missing_items:
            ok, fail = _download_single(client, paper, target)
            if ok:
                batch_ok += 1
            elif fail:
                batch_failures.append(fail)
        return batch_ok, batch_failures

    workers = max(1, min(max_workers, len(batches)))
    with tqdm(total=len(pending), desc="OpenReview PDFs", unit="paper") as bar:
        if workers == 1:
            for batch in batches:
                batch_ok, batch_failures = _process_batch(batch)
                downloaded += batch_ok
                failures.extend(batch_failures)
                bar.update(len(batch))
        else:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_to_size = {executor.submit(_process_batch, batch): len(batch) for batch in batches}
                for future in as_completed(future_to_size):
                    batch_ok, batch_failures = future.result()
                    downloaded += batch_ok
                    failures.extend(batch_failures)
                    bar.update(future_to_size[future])

    return downloaded, skipped, missing_url, failures


def _configure_session_timeout(
    client: openreview.api.OpenReviewClient,
    *,
    timeout: tuple[float, float] = (20.0, 120.0),
) -> openreview.api.OpenReviewClient:
    session = getattr(client, "session", None)
    if session is not None and hasattr(session, "request"):
        original_request = session.request

        @functools.wraps(original_request)
        def _timed_request(*args: Any, **kwargs: Any) -> Any:
            kwargs.setdefault("timeout", timeout)
            return original_request(*args, **kwargs)

        session.request = _timed_request
    return client


def _enrich_decisions_from_virtual_site(
    records: list[PaperRecord],
    *,
    venue: str,
    year: int,
) -> None:
    by_id, by_title = load_virtual_site_tier_map(venue, year)
    if not by_id and not by_title:
        return

    tier_priority = {"oral": 3, "spotlight": 2, "highlight": 1}
    for record in records:
        tier = by_id.get(record.openreview_id or "") or by_title.get(normalize_title(record.title))
        if not tier:
            continue
        lowered = record.decision.lower()
        current_rank = next((rank for key, rank in tier_priority.items() if key in lowered), 0)
        if tier_priority[tier] <= current_rank:
            continue
        base_label = record.decision
        for old_tok in ("spotlight", "poster", "regular", "highlight"):
            if old_tok in lowered:
                base_label = base_label[: lowered.index(old_tok)].strip()
                break
        record.decision = f"{base_label} {tier}".strip()


def _is_token_expired(token: str, *, skew_seconds: int = 60) -> bool:
    expires_at = get_token_expiration(token)
    if expires_at is None:
        return False
    now = datetime.now(tz=timezone.utc)
    return (expires_at - now).total_seconds() <= skew_seconds


def _extract_field(content: dict[str, Any], key: str) -> Any:
    raw = content.get(key)
    if isinstance(raw, dict) and "value" in raw:
        return raw["value"]
    return raw


def _extract_awards(content: dict[str, Any]) -> list[str]:
    awards: list[str] = []
    for key in ("award", "awards", "honors"):
        val = _extract_field(content, key)
        if isinstance(val, list):
            awards.extend(str(item).strip() for item in val if str(item).strip())
        elif isinstance(val, str) and val.strip():
            awards.append(val.strip())
    return awards


def _resolve_paper_path(
    dest_dir: Path,
    paper: PaperRecord,
    *,
    group_by_track: bool,
    group_by_decision: bool = False,
) -> Path:
    filename = safe_filename(paper.paper_id, paper.title)
    parts: list[str] = []
    if group_by_track:
        parts.append(safe_filename(paper.track, "", suffix=""))
    if group_by_decision:
        parts.append(safe_filename(paper.decision, "", suffix=""))
    return dest_dir.joinpath(*parts, filename)


def _write_pdf_bytes(target: Path, payload: bytes) -> None:
    if len(payload) < 1024 or PDF_MAGIC_PREFIX not in payload[:1024]:
        raise ValueError("Payload is not a valid PDF")
    target.parent.mkdir(parents=True, exist_ok=True)
    part_path = target.with_suffix(target.suffix + ".part")
    try:
        part_path.write_bytes(payload)
        os.replace(part_path, target)
    except BaseException:
        if part_path.exists():
            part_path.unlink(missing_ok=True)
        raise


def _extract_batch_zip(
    archive_bytes: bytes,
    batch: list[tuple[PaperRecord, Path]],
) -> set[str]:
    by_id = {paper.openreview_id: (paper, target) for paper, target in batch if paper.openreview_id}
    by_number = {
        str(paper.extra.get("number")): (paper, target)
        for paper, target in batch
        if paper.extra.get("number") is not None
    }
    saved_ids: set[str] = set()

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            stem = Path(member.filename).stem
            matched = _match_zip_member(stem, by_id, by_number)
            if matched is None:
                continue
            paper, target = matched
            payload = archive.read(member)
            _write_pdf_bytes(target, payload)
            if paper.openreview_id:
                saved_ids.add(paper.openreview_id)
    return saved_ids


def _match_zip_member(
    stem: str,
    by_id: dict[str, tuple[PaperRecord, Path]],
    by_number: dict[str, tuple[PaperRecord, Path]],
) -> tuple[PaperRecord, Path] | None:
    if stem in by_id:
        return by_id[stem]
    prefix = stem.split("_", 1)[0]
    if prefix in by_id:
        return by_id[prefix]
    if prefix in by_number:
        return by_number[prefix]
    for oid, item in by_id.items():
        if oid in stem:
            return item
    return None


def _download_single(
    client: openreview.api.OpenReviewClient,
    paper: PaperRecord,
    target: Path,
) -> tuple[bool, DownloadFailure | None]:
    try:
        payload = client.get_attachment(id=paper.openreview_id, field_name="pdf")
        _write_pdf_bytes(target, payload)
        return True, None
    except Exception as exc:
        return False, DownloadFailure(
            paper_id=paper.paper_id,
            title=paper.title,
            url=paper.pdf_url,
            reason=str(exc),
        )
