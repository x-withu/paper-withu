from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from tqdm import tqdm

from .filtering import (
    TIER_PRESETS,
    filter_papers_by_tiers,
    filter_papers_by_tracks,
    parse_tiers,
    parse_tracks,
)
from .http_utils import (
    build_async_client,
    download_pdf_file,
    is_valid_pdf,
    load_dotenv,
    safe_filename,
)
from .models import ConferenceQuery, DownloadFailure, DownloadSummary, PaperRecord, TrackInfo
from .registry import OPENREVIEW_NATIVE_VENUES, resolve_source_order
from .sources.acl_anthology import fetch_acl_papers, list_acl_tracks
from .sources.catalog import fetch_catalog_papers, resolve_preprint_pdf_url
from .sources.crossref import fetch_crossref_papers
from .sources.cs_proceedings import fetch_cs_proceedings_papers, resolve_ndss_pdf_url
from .sources.cvf import fetch_cvf_papers
from .sources.ecva import fetch_ecva_papers
from .sources.hf_mirror import fetch_hf_mirror_papers, hf_auth_headers
from .sources.ijcai import fetch_ijcai_papers
from .sources.jmlr import fetch_jmlr_papers
from .sources.neurips_proc import fetch_neurips_proceedings_papers
from .sources.openreview import (
    download_openreview_pdfs,
    fetch_openreview_papers,
    has_openreview_credentials,
    list_openreview_tracks,
)
from .sources.pmlr import fetch_pmlr_papers
from .sources.usenix import fetch_usenix_papers, resolve_usenix_pdf_url

__all__ = [
    "ALL_SOURCES",
    "list_conference_tracks",
    "fetch_conference_papers",
    "download_conference",
]

ALL_SOURCES = (
    "openreview",
    "acl",
    "pmlr",
    "cvf",
    "ecva",
    "neurips_proc",
    "jmlr",
    "ijcai",
    "usenix",
    "cs_proc",
    "crossref",
    "hf",
    "catalog",
)


def list_conference_tracks(
    query: ConferenceQuery,
    *,
    source: str = "auto",
    pmlr_volume: str | None = None,
) -> tuple[str, list[TrackInfo]]:
    """List available tracks and accepted paper counts for a conference."""
    load_dotenv()

    if source != "auto":
        if source not in ALL_SOURCES:
            raise ValueError(f"Unknown source '{source}'. Expected one of: {', '.join(ALL_SOURCES)}")
        return source, _list_tracks_from_source(source, query, pmlr_volume=pmlr_volume)

    has_or_auth = has_openreview_credentials()
    candidates = resolve_source_order(
        query,
        has_openreview_auth=has_or_auth,
        prefer_tier_metadata=True,
    )
    errors: list[str] = []

    for candidate in candidates:
        try:
            tracks = _list_tracks_from_source(candidate, query, pmlr_volume=pmlr_volume)
        except Exception as exc:
            errors.append(f"{candidate}: {exc}")
            continue
        if tracks:
            return candidate, tracks

    if query.venue in OPENREVIEW_NATIVE_VENUES and not has_or_auth:
        raise RuntimeError(
            f"No credential-free archive found for {query.venue.upper()} {query.year}. "
            "Configure OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD (or OPENREVIEW_TOKEN) in .env "
            "to inspect tracks via the official OpenReview API v2."
        )
    detail = f" ({'; '.join(errors)})" if errors else ""
    raise RuntimeError(f"No tracks found for {query.venue.upper()} {query.year}{detail}")


def fetch_conference_papers(
    query: ConferenceQuery,
    *,
    source: str = "auto",
    all_tracks: bool = False,
    tracks: list[str] | str | None = None,
    include_findings: bool = True,
    pmlr_volume: str | None = None,
    prefer_tier_metadata: bool = False,
) -> tuple[str, list[PaperRecord]]:
    """Fetch accepted paper metadata from the requested or auto-selected source."""
    load_dotenv()
    parsed_tracks = parse_tracks(tracks)
    effective_all_tracks = all_tracks or bool(parsed_tracks)
    prefer_rich = prefer_tier_metadata or bool(parsed_tracks)

    if source != "auto":
        if source not in ALL_SOURCES:
            raise ValueError(f"Unknown source '{source}'. Expected one of: {', '.join(ALL_SOURCES)}")
        records = _fetch_from_source(
            source,
            query,
            all_tracks=effective_all_tracks,
            tracks=parsed_tracks or None,
            include_findings=include_findings,
            pmlr_volume=pmlr_volume,
        )
        return source, _apply_track_filter(records, parsed_tracks, source=source, query=query)

    has_or_auth = has_openreview_credentials()
    candidates = resolve_source_order(
        query,
        has_openreview_auth=has_or_auth,
        prefer_tier_metadata=prefer_rich,
    )
    errors: list[str] = []

    for candidate in candidates:
        try:
            records = _fetch_from_source(
                candidate,
                query,
                all_tracks=effective_all_tracks,
                tracks=parsed_tracks or None,
                include_findings=include_findings,
                pmlr_volume=pmlr_volume,
            )
            filtered = _apply_track_filter(records, parsed_tracks, source=candidate, query=query)
        except Exception as exc:
            errors.append(f"{candidate}: {exc}")
            continue
        if filtered:
            return candidate, filtered

    if query.venue in OPENREVIEW_NATIVE_VENUES and not has_or_auth:
        raise RuntimeError(
            f"No credential-free archive found for {query.venue.upper()} {query.year}. "
            "Configure OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD (or OPENREVIEW_TOKEN) in .env "
            "to access the official OpenReview API v2."
        )
    detail = f" ({'; '.join(errors)})" if errors else ""
    raise RuntimeError(f"No accepted papers found for {query.venue.upper()} {query.year}{detail}")


def download_conference(
    query: ConferenceQuery,
    *,
    output_dir: Path = Path("papers"),
    source: str = "auto",
    concurrency: int = 8,
    limit: int | None = None,
    resume: bool = True,
    metadata_only: bool = False,
    all_tracks: bool = False,
    tracks: list[str] | str | None = None,
    include_findings: bool = True,
    include_supp: bool = False,
    group_by_track: bool = False,
    group_by_decision: bool = False,
    fallback_arxiv: bool = False,
    pmlr_volume: str | None = None,
    tiers: list[str] | str | None = None,
) -> DownloadSummary:
    """Fetch metadata and download accepted paper PDFs for a conference."""
    started = time.monotonic()
    parsed_tracks = parse_tracks(tracks)
    parsed_tiers = parse_tiers(tiers)
    resolved_source, all_papers = fetch_conference_papers(
        query,
        source=source,
        all_tracks=all_tracks,
        tracks=parsed_tracks or None,
        include_findings=include_findings,
        pmlr_volume=pmlr_volume,
        prefer_tier_metadata=bool(parsed_tiers),
    )
    papers = filter_papers_by_tiers(all_papers, parsed_tiers)
    if parsed_tiers and not papers:
        available = dict(Counter(p.decision for p in all_papers).most_common(6))
        presets = ", ".join(["top", *TIER_PRESETS.keys()])
        raise RuntimeError(
            f"No papers matched tier filter {parsed_tiers} in {query.venue.upper()} {query.year} "
            f"(source={resolved_source}, total={len(all_papers)}, available decisions={available}). "
            f"Built-in tiers: {presets}."
        )
    if limit is not None and limit > 0:
        papers = papers[:limit]

    run_dir = output_dir / query.slug
    pdf_dir = run_dir / "pdfs"
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_metadata_jsonl(run_dir / "metadata.jsonl", papers)

    summary = DownloadSummary(
        query=query,
        source=resolved_source,
        output_dir=run_dir,
        total_papers=len(papers),
        track_filter=parsed_tracks,
        tiers=parsed_tiers,
    )

    if metadata_only or not papers:
        summary.elapsed_seconds = time.monotonic() - started
        _write_manifest(run_dir / "manifest.json", summary, papers)
        return summary

    if resolved_source == "openreview" or (
        resolved_source == "jmlr" and query.venue == "tmlr" and has_openreview_credentials()
    ):
        downloaded, skipped, missing_url, failures = download_openreview_pdfs(
            papers,
            pdf_dir,
            group_by_track=group_by_track,
            group_by_decision=group_by_decision,
            resume=resume,
        )
        summary.downloaded = downloaded
        summary.skipped = skipped
        summary.missing_url = missing_url
        summary.failed = len(failures)
        summary.failures = failures
    else:
        if resolved_source == "jmlr" and query.venue == "tmlr":
            if not fallback_arxiv:
                summary.missing_url = len(papers)
                summary.elapsed_seconds = time.monotonic() - started
                _write_manifest(run_dir / "manifest.json", summary, papers)
                raise RuntimeError(
                    f"Saved {len(papers)} metadata records to {run_dir / 'metadata.jsonl'}, "
                    "but TMLR PDFs are hosted on OpenReview. Configure OPENREVIEW_TOKEN (or "
                    "OPENREVIEW_USERNAME + OPENREVIEW_PASSWORD) and run 'paper-dl auth-openreview', "
                    "or re-run with --fallback-arxiv to resolve OA/arXiv preprints."
                )
            for paper in papers:
                if paper.pdf_url and "openreview.net" in paper.pdf_url:
                    paper.pdf_url = None

        direct_or_resolvable = sum(
            1 for p in papers if p.pdf_url or p.extra.get("resolve_url")
        )
        if direct_or_resolvable == 0 and not fallback_arxiv:
            summary.missing_url = len(papers)
            summary.elapsed_seconds = time.monotonic() - started
            _write_manifest(run_dir / "manifest.json", summary, papers)
            if query.venue in OPENREVIEW_NATIVE_VENUES and not has_openreview_credentials():
                raise RuntimeError(
                    f"Saved {len(papers)} metadata records to {run_dir / 'metadata.jsonl'}, "
                    f"but official PDFs for {query.venue.upper()} {query.year} are hosted on OpenReview. "
                    "Set OPENREVIEW_USERNAME + OPENREVIEW_PASSWORD (or OPENREVIEW_TOKEN) in .env for "
                    "official full-corpus PDF downloads, or re-run with --fallback-arxiv to resolve "
                    "preprints via OpenAlex/arXiv."
                )
            raise RuntimeError(
                f"Saved {len(papers)} metadata records to {run_dir / 'metadata.jsonl'}, "
                "but no direct PDF URLs are available in this catalog. Re-run with --fallback-arxiv "
                "to resolve OA/arXiv preprints."
            )

        extra_headers = hf_auth_headers() if resolved_source == "hf" else None
        downloaded, skipped, missing_url, failures = asyncio.run(
            _download_http_corpus(
                papers,
                pdf_dir,
                concurrency=max(1, concurrency),
                resume=resume,
                include_supp=include_supp,
                group_by_track=group_by_track,
                group_by_decision=group_by_decision,
                fallback_arxiv=fallback_arxiv,
                headers=extra_headers,
            )
        )
        if fallback_arxiv or any(p.extra.get("resolve_url") for p in papers):
            _write_metadata_jsonl(run_dir / "metadata.jsonl", papers)
        summary.downloaded = downloaded
        summary.skipped = skipped
        summary.missing_url = missing_url
        summary.failed = len(failures)
        summary.failures = failures

    if summary.failures:
        _write_failures_jsonl(run_dir / "failed.jsonl", summary.failures)
    elif (run_dir / "failed.jsonl").exists():
        (run_dir / "failed.jsonl").unlink(missing_ok=True)

    summary.elapsed_seconds = time.monotonic() - started
    _write_manifest(run_dir / "manifest.json", summary, papers)
    return summary


def _list_tracks_from_source(
    source: str,
    query: ConferenceQuery,
    *,
    pmlr_volume: str | None,
) -> list[TrackInfo]:
    if source == "openreview":
        return list_openreview_tracks(
            query.venue,
            query.year,
            explicit_venue_id=query.openreview_venue_id,
        )
    if source == "acl":
        return list_acl_tracks(query.venue, query.year)
    records = _fetch_from_source(
        source,
        query,
        all_tracks=True,
        tracks=None,
        include_findings=True,
        pmlr_volume=pmlr_volume,
    )
    counts = Counter(p.track for p in records)
    return [TrackInfo(name=name, count=count) for name, count in counts.most_common()]


def _apply_track_filter(
    records: list[PaperRecord],
    parsed_tracks: list[str],
    *,
    source: str,
    query: ConferenceQuery,
) -> list[PaperRecord]:
    if not parsed_tracks or not records:
        return records
    filtered = filter_papers_by_tracks(records, parsed_tracks)
    if not filtered:
        available = ", ".join(dict.fromkeys(p.track for p in records))
        raise RuntimeError(
            f"No tracks matched {parsed_tracks} in {query.venue.upper()} {query.year} "
            f"(source={source}). Available tracks: {available}."
        )
    return filtered


def _fetch_from_source(
    source: str,
    query: ConferenceQuery,
    *,
    all_tracks: bool,
    tracks: list[str] | None,
    include_findings: bool,
    pmlr_volume: str | None,
) -> list[PaperRecord]:
    if source == "openreview":
        return fetch_openreview_papers(
            query.venue,
            query.year,
            all_tracks=all_tracks,
            tracks=tracks,
            explicit_venue_id=query.openreview_venue_id,
        )
    if source == "acl":
        return fetch_acl_papers(
            query.venue,
            query.year,
            include_findings=include_findings,
            all_tracks=all_tracks,
            tracks=tracks,
        )
    if source == "pmlr":
        return fetch_pmlr_papers(query.venue, query.year, volume=pmlr_volume)
    if source == "cvf":
        return fetch_cvf_papers(query.venue, query.year)
    if source == "ecva":
        return fetch_ecva_papers(query.venue, query.year)
    if source == "neurips_proc":
        return fetch_neurips_proceedings_papers(query.venue, query.year, all_tracks=all_tracks)
    if source == "jmlr":
        return fetch_jmlr_papers(query.venue, query.year)
    if source == "ijcai":
        return fetch_ijcai_papers(query.venue, query.year)
    if source == "usenix":
        return fetch_usenix_papers(query.venue, query.year)
    if source == "cs_proc":
        return fetch_cs_proceedings_papers(query.venue, query.year)
    if source == "crossref":
        return fetch_crossref_papers(query.venue, query.year)
    if source == "hf":
        return fetch_hf_mirror_papers(query.venue, query.year)
    if source == "catalog":
        return fetch_catalog_papers(query.venue, query.year, all_tracks=all_tracks)
    raise ValueError(f"Unsupported source: {source}")


async def _download_http_corpus(
    papers: list[PaperRecord],
    pdf_dir: Path,
    *,
    concurrency: int,
    resume: bool,
    include_supp: bool,
    group_by_track: bool,
    group_by_decision: bool,
    fallback_arxiv: bool,
    headers: dict[str, str] | None = None,
) -> tuple[int, int, int, list[DownloadFailure]]:
    pdf_dir.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(concurrency)
    downloaded = 0
    skipped = 0
    missing_url = 0
    failures: list[DownloadFailure] = []

    async with build_async_client(
        timeout=90.0,
        max_connections=max(16, concurrency * 2),
        headers=headers,
    ) as client:
        page_resolvable = [
            p for p in papers if not p.pdf_url and p.extra.get("resolve_url")
        ]
        if page_resolvable:
            resolve_sem = asyncio.Semaphore(min(concurrency, 6))
            with tqdm(total=len(page_resolvable), desc="Resolving PDF URLs", unit="paper") as rbar:
                async def _resolve_page(record: PaperRecord) -> None:
                    async with resolve_sem:
                        target = _resolve_target_path(
                            pdf_dir,
                            record,
                            group_by_track=group_by_track,
                            group_by_decision=group_by_decision,
                        )
                        if not (resume and is_valid_pdf(target)):
                            kind = record.extra.get("resolve_kind")
                            url = str(record.extra["resolve_url"])
                            if kind == "usenix":
                                resolved = await resolve_usenix_pdf_url(client, url)
                            elif kind == "ndss":
                                resolved = await resolve_ndss_pdf_url(client, url)
                            else:
                                resolved = None
                            if resolved:
                                record.pdf_url = resolved
                    rbar.update(1)

                await asyncio.gather(*(_resolve_page(p) for p in page_resolvable))

        if fallback_arxiv:
            unresolved = [p for p in papers if not p.pdf_url]
            if unresolved:
                resolve_sem = asyncio.Semaphore(min(concurrency, 4))
                with tqdm(total=len(unresolved), desc="Resolving OA/arXiv", unit="paper") as rbar:
                    async def _resolve_one(record: PaperRecord) -> None:
                        async with resolve_sem:
                            resolved = await resolve_preprint_pdf_url(client, record.title)
                            if resolved:
                                record.pdf_url = resolved
                        rbar.update(1)

                    await asyncio.gather(*(_resolve_one(p) for p in unresolved))

        with tqdm(total=len(papers), desc="Downloading PDFs", unit="paper") as bar:
            async def _fetch_one(record: PaperRecord) -> None:
                nonlocal downloaded, skipped, missing_url
                target = _resolve_target_path(
                    pdf_dir,
                    record,
                    group_by_track=group_by_track,
                    group_by_decision=group_by_decision,
                )
                if resume and is_valid_pdf(target):
                    skipped += 1
                    bar.update(1)
                    return

                if not record.pdf_url:
                    missing_url += 1
                    bar.update(1)
                    return

                async with semaphore:
                    try:
                        await download_pdf_file(client, record.pdf_url, target)
                        downloaded += 1
                        if include_supp and record.supp_url:
                            supp_target = target.with_name(f"{target.stem}_supp.pdf")
                            if not (resume and is_valid_pdf(supp_target)):
                                try:
                                    await download_pdf_file(client, record.supp_url, supp_target)
                                except Exception:
                                    pass
                    except Exception as exc:
                        failures.append(
                            DownloadFailure(
                                paper_id=record.paper_id,
                                title=record.title,
                                url=record.pdf_url,
                                reason=str(exc),
                            )
                        )
                bar.update(1)

            await asyncio.gather(*(_fetch_one(p) for p in papers))

    return downloaded, skipped, missing_url, failures


def _resolve_target_path(
    pdf_dir: Path,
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
    return pdf_dir.joinpath(*parts, filename)


def _write_metadata_jsonl(path: Path, papers: list[PaperRecord]) -> None:
    tmp_path = path.with_suffix(".jsonl.part")
    with tmp_path.open("w", encoding="utf-8") as handle:
        for paper in papers:
            handle.write(json.dumps(paper.to_dict(), ensure_ascii=False) + "\n")
    tmp_path.replace(path)


def _write_failures_jsonl(path: Path, failures: list[DownloadFailure]) -> None:
    tmp_path = path.with_suffix(".jsonl.part")
    with tmp_path.open("w", encoding="utf-8") as handle:
        for item in failures:
            handle.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")
    tmp_path.replace(path)


def _write_manifest(path: Path, summary: DownloadSummary, papers: list[PaperRecord]) -> None:
    payload: dict[str, Any] = summary.to_dict()
    payload["tracks"] = dict(Counter(p.track for p in papers))
    payload["decisions"] = dict(Counter(p.decision for p in papers))
    tmp_path = path.with_suffix(".json.part")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(path)
