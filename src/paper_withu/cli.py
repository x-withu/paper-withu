from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
import sys
from collections import Counter
from pathlib import Path

from .downloader import (
    ALL_SOURCES,
    download_conference,
    fetch_conference_papers,
    list_conference_tracks,
)
from .filtering import filter_papers_by_tiers, parse_tiers, parse_tracks
from .http_utils import load_dotenv
from .registry import SOURCE_PRIORITY, parse_conference
from .sources.openreview import (
    DEFAULT_TOKEN_EXPIRES_IN,
    authenticate_openreview,
    get_token_expiration,
    has_openreview_credentials,
)

__all__ = [
    "build_parser",
    "run_cli",
]


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser for paper-dl."""
    parser = argparse.ArgumentParser(
        prog="paper-dl",
        description="Bulk-download accepted AI/ML conference papers and metadata.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "list-sources",
        help="Show supported conferences, routing priority, and credential status.",
    )

    auth_parser = subparsers.add_parser(
        "auth-openreview",
        help="Complete OpenReview login (with MFA) once and save OPENREVIEW_TOKEN into .env.",
    )
    auth_parser.add_argument(
        "--expires-in",
        type=int,
        default=DEFAULT_TOKEN_EXPIRES_IN,
        help=f"Token lifetime in seconds (60..{DEFAULT_TOKEN_EXPIRES_IN}, default: 7 days).",
    )
    auth_parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Target .env file path (default: .env).",
    )

    tracks_parser = subparsers.add_parser(
        "list-tracks",
        help="List all available tracks and paper counts for a conference.",
    )
    tracks_parser.add_argument("conference", help="Conference name and year, e.g. 'NeurIPS 26'.")
    tracks_parser.add_argument(
        "--source",
        choices=("auto", *ALL_SOURCES),
        default="auto",
        help="Force a specific source adapter instead of auto-routing.",
    )
    tracks_parser.add_argument(
        "--pmlr-volume",
        default=None,
        help="Explicit PMLR volume id (e.g. v306) when targeting PMLR.",
    )

    inspect_parser = subparsers.add_parser(
        "inspect",
        help="Query paper counts, tracks, and resolved source without downloading PDFs.",
    )
    inspect_parser.add_argument("conference", help="Conference name and year, e.g. 'NeurIPS 26'.")
    _add_source_flags(inspect_parser)

    dl_parser = subparsers.add_parser(
        "download",
        help="Download metadata and accepted paper PDFs for a conference.",
    )
    dl_parser.add_argument("conference", help="Conference name and year, e.g. 'NeurIPS 26'.")
    _add_source_flags(dl_parser)
    dl_parser.add_argument(
        "--output",
        type=Path,
        default=Path("papers"),
        help="Root output directory (default: papers).",
    )
    dl_parser.add_argument(
        "--concurrency",
        type=int,
        default=8,
        help="Maximum concurrent HTTP PDF downloads (default: 8).",
    )
    dl_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional cap on the number of papers to download (useful for smoke tests).",
    )
    dl_parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip already downloaded valid PDFs (default: enabled).",
    )
    dl_parser.add_argument(
        "--metadata-only",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Export metadata.jsonl and manifest.json without downloading PDFs.",
    )
    dl_parser.add_argument(
        "--include-supp",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Also download supplementary PDFs when exposed by the archive.",
    )
    dl_parser.add_argument(
        "--group-by-track",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Organize downloaded PDFs into track subdirectories.",
    )
    dl_parser.add_argument(
        "--group-by-decision",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Organize downloaded PDFs into decision subdirectories (e.g. oral/spotlight).",
    )
    dl_parser.add_argument(
        "--fallback-arxiv",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Resolve OA/arXiv preprint PDFs by exact title when official PDF links are unavailable.",
    )

    ui_parser = subparsers.add_parser(
        "ui",
        help="Start the local Paper WithU desktop engine and Beszel-style curation UI.",
    )
    ui_parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    ui_parser.add_argument("--port", type=int, default=7420, help="Bind port (default: 7420).")
    ui_parser.add_argument(
        "--library",
        type=Path,
        default=Path("papers"),
        help="Local paper library root directory (default: papers).",
    )
    return parser


def run_cli(argv: list[str] | None = None) -> int:
    """Execute the CLI and return a process exit code."""
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list-sources":
        _print_sources()
        return 0

    if args.command == "ui":
        import uvicorn

        from .server import create_app

        app = create_app(library_root=args.library)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
        return 0

    try:
        if args.command == "auth-openreview":
            env_path, expires_at = authenticate_openreview(
                expires_in=args.expires_in,
                env_path=args.env_file,
            )
            exp_text = (
                expires_at.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
                if expires_at is not None
                else "unknown"
            )
            print(f"Saved OPENREVIEW_TOKEN to {env_path} (expires: {exp_text})")
            return 0

        query = parse_conference(args.conference)
        if args.command == "list-tracks":
            resolved_source, tracks = list_conference_tracks(
                query,
                source=args.source,
                pmlr_volume=args.pmlr_volume,
            )
            _print_tracks(query.venue, query.year, resolved_source, tracks)
            return 0

        tracks_filter = parse_tracks(args.track)
        tiers = parse_tiers(args.tier)
        if args.command == "inspect":
            resolved_source, all_papers = fetch_conference_papers(
                query,
                source=args.source,
                all_tracks=args.all_tracks,
                tracks=tracks_filter or None,
                include_findings=args.include_findings,
                pmlr_volume=args.pmlr_volume,
                prefer_tier_metadata=bool(tiers),
            )
            matched_papers = filter_papers_by_tiers(all_papers, tiers)
            _print_inspect(
                query.venue,
                query.year,
                resolved_source,
                matched_papers,
                total_before_filter=len(all_papers),
                tiers=tiers,
                all_papers=all_papers,
            )
            return 0

        summary = download_conference(
            query,
            output_dir=args.output,
            source=args.source,
            concurrency=args.concurrency,
            limit=args.limit,
            resume=args.resume,
            metadata_only=args.metadata_only,
            all_tracks=args.all_tracks,
            tracks=tracks_filter or None,
            include_findings=args.include_findings,
            include_supp=args.include_supp,
            group_by_track=args.group_by_track,
            group_by_decision=args.group_by_decision,
            fallback_arxiv=args.fallback_arxiv,
            pmlr_volume=args.pmlr_volume,
            tiers=tiers,
        )
        track_note = f" tracks={','.join(summary.track_filter)}" if summary.track_filter else ""
        tier_note = f" tiers={','.join(summary.tiers)}" if summary.tiers else ""
        print(
            f"Done [{summary.query.venue.upper()} {summary.query.year}] via {summary.source}"
            f"{track_note}{tier_note} -> {summary.output_dir}\n"
            f"  total={summary.total_papers} downloaded={summary.downloaded} "
            f"skipped={summary.skipped} missing_url={summary.missing_url} "
            f"failed={summary.failed} elapsed={summary.elapsed_seconds:.1f}s"
        )
        return 0 if summary.failed == 0 else 2
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def _add_source_flags(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--source",
        choices=("auto", *ALL_SOURCES),
        default="auto",
        help="Force a specific source adapter instead of auto-routing.",
    )
    subparser.add_argument(
        "--all-tracks",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Include additional tracks (e.g. Datasets/Position/Industry/Demos).",
    )
    subparser.add_argument(
        "--track",
        action="append",
        default=None,
        help=(
            "Filter by track name (comma-separated or repeatable; supports exact names or substrings "
            "such as Evaluations_and_Datasets_Track, datasets, position, main, findings-emnlp)."
        ),
    )
    subparser.add_argument(
        "--include-findings",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Include Findings papers for ACL Anthology venues (default: enabled).",
    )
    subparser.add_argument(
        "--pmlr-volume",
        default=None,
        help="Explicit PMLR volume id (e.g. v306) when targeting PMLR.",
    )
    subparser.add_argument(
        "--tier",
        action="append",
        default=None,
        help=(
            "Filter by decision/award tier (comma-separated or repeatable): "
            "top (=oral,spotlight,highlight,award), oral, spotlight, highlight, award, poster, or custom text."
        ),
    )


def _print_sources() -> None:
    token = os.environ.get("OPENREVIEW_TOKEN", "").strip()
    if token:
        expires_at = get_token_expiration(token)
        if expires_at is None:
            auth_status = "token configured"
        elif expires_at <= datetime.now(tz=timezone.utc):
            auth_status = "token expired (run 'uv run paper-dl auth-openreview')"
        else:
            local_exp = expires_at.astimezone().strftime("%Y-%m-%d %H:%M %Z")
            auth_status = f"token active until {local_exp}"
    elif has_openreview_credentials():
        auth_status = "username/password configured (run 'uv run paper-dl auth-openreview' to cache token)"
    else:
        auth_status = "not configured (set .env)"
    print(f"OpenReview API v2 auth: {auth_status}")
    print("\nSupported conference routing:")
    for venue in sorted(SOURCE_PRIORITY):
        chain = " -> ".join(SOURCE_PRIORITY[venue])
        print(f"  {venue:<10} {chain}")


def _print_tracks(venue: str, year: int, resolved_source: str, tracks: list) -> None:
    print(f"Conference : {venue.upper()} {year}")
    print(f"Source     : {resolved_source}")
    print("Tracks     :")
    width = max((len(t.name) for t in tracks), default=10)
    for item in tracks:
        detail = f"  ({item.detail})" if item.detail else ""
        print(f"  {item.name:<{width}}  {item.count:>5} papers{detail}")


def _print_inspect(
    venue: str,
    year: int,
    resolved_source: str,
    papers: list,
    *,
    total_before_filter: int | None = None,
    tiers: list[str] | None = None,
    all_papers: list | None = None,
) -> None:
    direct_pdfs = sum(1 for p in papers if p.pdf_url)
    track_counts = Counter(p.track for p in papers)
    decision_counts = Counter(p.decision for p in papers)
    award_counts = Counter(a for p in papers for a in p.awards)
    print(f"Conference : {venue.upper()} {year}")
    print(f"Source     : {resolved_source}")
    if tiers:
        total_str = f" / {total_before_filter}" if total_before_filter is not None else ""
        print(f"Papers     : {len(papers)}{total_str} (tiers: {', '.join(tiers)}; direct PDF URLs: {direct_pdfs})")
    else:
        print(f"Papers     : {len(papers)} (direct PDF URLs: {direct_pdfs})")
    print(f"Tracks     : {dict(track_counts.most_common(8))}")
    print(f"Decisions  : {dict(decision_counts.most_common(8))}")
    if award_counts:
        print(f"Awards     : {dict(award_counts.most_common(8))}")
    if tiers and not papers and all_papers:
        avail = dict(Counter(p.decision for p in all_papers).most_common(8))
        print(f"Available  : {avail}")
