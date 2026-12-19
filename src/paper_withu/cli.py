from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .downloader import (
    ALL_SOURCES,
    download_conference,
    fetch_conference_papers,
    list_conference_tracks,
)
from .filtering import filter_papers_by_tiers, parse_tiers, parse_tracks
from .http_utils import DEFAULT_GLOBAL_ENV_FILE, load_dotenv
from .registry import SOURCE_PRIORITY, VENUE_INFO, parse_conference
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

_MAIN_EPILOG = """\
Examples:
  paper-dl list-sources
  paper-dl list-tracks "NeurIPS 26"
  paper-dl inspect "JMLR 2025"
  paper-dl download "ACL 2026" --output papers
  paper-dl download "ICML 2026" --limit 5 --group-by-track
  paper-dl download "NeurIPS 26" --all-tracks --tier top --group-by-decision
  paper-dl download "OSDI 25" --output papers
  paper-dl download "TPAMI 2025" --fallback-arxiv --metadata-only
  paper-dl auth-openreview

Authentication & optional env vars (read from env, ./.env, or ~/.config/paper-withu/.env):
  OPENREVIEW_TOKEN                  Bearer token for OpenReview-hosted venues (NeurIPS/ICLR/COLM/TMLR PDFs).
  OPENREVIEW_USERNAME / PASSWORD    Used by `auth-openreview` (supports MFA) to mint a 7-day token.
  HF_TOKEN                          Optional Hugging Face token for higher rate limits on `hf` mirrors.
  CROSSREF_MAILTO                   Optional email added to User-Agent for Crossref polite pool.

Output layout:
  <output>/<venue>_<year>/metadata.jsonl   One JSON object per paper (title, authors, track, decision, pdf_url, ...).
  <output>/<venue>_<year>/manifest.json    Run summary, counts by track/decision, and filters.
  <output>/<venue>_<year>/pdfs/            Downloaded PDFs (optional subdirs via --group-by-track/--group-by-decision).
  <output>/<venue>_<year>/failed.jsonl     Written only when at least one PDF download fails.

Exit codes:
  0  Success (all targeted papers downloaded or skipped)
  1  Configuration, authentication, routing, or filter error
  2  Completed with one or more failed PDF downloads (see failed.jsonl)
"""


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser for paper-dl."""
    parser = argparse.ArgumentParser(
        prog="paper-dl",
        description="CLI bulk downloader for computer science conference and journal papers.",
        epilog=_MAIN_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    subparsers.add_parser(
        "list-sources",
        help="List supported CS conferences/journals, routing order, and auth status.",
        description="Display all supported CS venues grouped by type with routing chains and auth status.",
    )

    auth_parser = subparsers.add_parser(
        "auth-openreview",
        help="Log in to OpenReview (supports MFA) and save OPENREVIEW_TOKEN.",
        description=(
            "Complete OpenReview API v2 login using OPENREVIEW_USERNAME and OPENREVIEW_PASSWORD, "
            "then save OPENREVIEW_TOKEN into ./.env (if present) or ~/.config/paper-withu/.env."
        ),
    )
    auth_parser.add_argument(
        "--expires-in",
        type=int,
        default=DEFAULT_TOKEN_EXPIRES_IN,
        help=f"Token lifetime in seconds, 60..{DEFAULT_TOKEN_EXPIRES_IN} (default: 7 days).",
    )
    auth_parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help=f"Target .env path (default: ./.env if it exists, else {DEFAULT_GLOBAL_ENV_FILE}).",
    )

    tracks_parser = subparsers.add_parser(
        "list-tracks",
        help="List available tracks/volumes and paper counts for a venue.",
        description="Query available tracks or volumes for a CS conference/journal without downloading PDFs.",
    )
    tracks_parser.add_argument(
        "conference",
        metavar="VENUE",
        help="Venue and year (e.g. 'NeurIPS 26', 'ACL 2026', 'JMLR 2025', 'OSDI 25') or OpenReview venue id.",
    )
    tracks_parser.add_argument(
        "--source",
        choices=("auto", *ALL_SOURCES),
        default="auto",
        help="Force a specific source adapter instead of auto-routing (default: auto).",
    )
    tracks_parser.add_argument(
        "--pmlr-volume",
        default=None,
        help="Explicit PMLR volume id (e.g. v306) when targeting PMLR.",
    )

    inspect_parser = subparsers.add_parser(
        "inspect",
        help="Show paper counts, tracks, decisions, and awards without downloading PDFs.",
        description="Fetch metadata for a CS venue and print summary counts before downloading.",
    )
    inspect_parser.add_argument(
        "conference",
        metavar="VENUE",
        help="Venue and year (e.g. 'NeurIPS 26', 'JMLR 2025', 'PVLDB 2025') or OpenReview venue id.",
    )
    _add_source_flags(inspect_parser)

    dl_parser = subparsers.add_parser(
        "download",
        help="Download metadata and PDFs for a CS conference or journal.",
        description=(
            "Fetch metadata and bulk-download PDFs into <output>/<venue>_<year>/. "
            "Use --metadata-only to export JSONL/manifest without PDFs, or --limit N for a quick test."
        ),
        epilog=(
            "Examples:\n"
            "  paper-dl download 'ACL 2026' --output papers\n"
            "  paper-dl download 'NeurIPS 26' --all-tracks --tier top --group-by-track --group-by-decision\n"
            "  paper-dl download 'IJCAI 2025' --limit 10\n"
            "  paper-dl download 'USENIX Security 25' --concurrency 6\n"
            "  paper-dl download 'TPAMI 2025' --fallback-arxiv\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    dl_parser.add_argument(
        "conference",
        metavar="VENUE",
        help="Venue and year (e.g. 'NeurIPS 26', 'ICML 2026', 'JMLR 2025', 'OSDI 25') or OpenReview venue id.",
    )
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
        help="Cap the number of papers to export/download (useful for smoke tests).",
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
        help="Write metadata.jsonl and manifest.json without downloading PDFs (default: disabled).",
    )
    dl_parser.add_argument(
        "--include-supp",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Download supplementary PDFs when exposed by the archive (default: disabled).",
    )
    dl_parser.add_argument(
        "--group-by-track",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Place PDFs under track/volume subdirectories (default: disabled).",
    )
    dl_parser.add_argument(
        "--group-by-decision",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Place PDFs under decision subdirectories, e.g. oral/spotlight (default: disabled).",
    )
    dl_parser.add_argument(
        "--fallback-arxiv",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Resolve OA/arXiv preprints by exact title when direct PDF links are absent (default: disabled).",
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

    try:
        if args.command == "auth-openreview":
            env_file = args.env_file or _default_env_file()
            env_path, expires_at = authenticate_openreview(
                expires_in=args.expires_in,
                env_path=env_file,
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


def _default_env_file() -> Path:
    local_env = Path.cwd() / ".env"
    if local_env.is_file():
        return local_env
    return DEFAULT_GLOBAL_ENV_FILE


def _add_source_flags(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--source",
        choices=("auto", *ALL_SOURCES),
        default="auto",
        help="Force a specific source adapter instead of auto-routing (default: auto).",
    )
    subparser.add_argument(
        "--all-tracks",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Include additional tracks such as Datasets/Position/Demos (default: disabled).",
    )
    subparser.add_argument(
        "--track",
        action="append",
        default=None,
        help=(
            "Filter by track/volume name (comma-separated or repeatable; matches exact name first, "
            "then substring, e.g. datasets, position, main, findings-emnlp, vol18)."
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
            or_status = "token configured"
        elif expires_at <= datetime.now(tz=timezone.utc):
            or_status = "token expired (run 'paper-dl auth-openreview')"
        else:
            local_exp = expires_at.astimezone().strftime("%Y-%m-%d %H:%M %Z")
            or_status = f"token active until {local_exp}"
    elif has_openreview_credentials():
        or_status = "username/password configured (run 'paper-dl auth-openreview' to cache token)"
    else:
        or_status = "not configured (optional; needed for OpenReview/TMLR PDFs)"

    hf_status = "configured" if os.environ.get("HF_TOKEN", "").strip() else "not set (optional)"
    cr_status = "configured" if os.environ.get("CROSSREF_MAILTO", "").strip() else "not set (optional)"
    print(f"OpenReview auth : {or_status}")
    print(f"HF_TOKEN        : {hf_status}")
    print(f"CROSSREF_MAILTO : {cr_status}")
    print("\nSupported CS venues (conferences & journals):")
    for venue in sorted(SOURCE_PRIORITY):
        kind, area = VENUE_INFO.get(venue, ("conf", "CS"))
        chain = " -> ".join(SOURCE_PRIORITY[venue])
        auth_note = _venue_auth_note(venue, SOURCE_PRIORITY[venue])
        print(f"  {venue:<15} {kind:<13} {area:<20} {chain:<34} {auth_note}")


def _venue_auth_note(venue: str, chain: tuple[str, ...]) -> str:
    if venue == "tmlr":
        return "[OpenReview auth or --fallback-arxiv]"
    if chain == ("crossref",):
        return "[OA PDF if exposed, else --fallback-arxiv]"
    if chain == ("catalog",):
        return "[metadata; --fallback-arxiv for PDFs]"
    if "openreview" in chain and chain[0] == "openreview":
        return "[OpenReview auth recommended]"
    return ""


def _print_tracks(venue: str, year: int, resolved_source: str, tracks: list) -> None:
    print(f"Venue  : {venue.upper()} {year}")
    print(f"Source : {resolved_source}")
    print("Tracks :")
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
    resolvable_pdfs = sum(1 for p in papers if not p.pdf_url and p.extra.get("resolve_url"))
    track_counts = Counter(p.track for p in papers)
    decision_counts = Counter(p.decision for p in papers)
    award_counts = Counter(a for p in papers for a in p.awards)
    print(f"Venue      : {venue.upper()} {year}")
    print(f"Source     : {resolved_source}")
    pdf_info = f"direct PDFs: {direct_pdfs}"
    if resolvable_pdfs:
        pdf_info += f", resolvable pages: {resolvable_pdfs}"
    if tiers:
        total_str = f" / {total_before_filter}" if total_before_filter is not None else ""
        print(f"Papers     : {len(papers)}{total_str} (tiers: {', '.join(tiers)}; {pdf_info})")
    else:
        print(f"Papers     : {len(papers)} ({pdf_info})")
    print(f"Tracks     : {dict(track_counts.most_common(8))}")
    print(f"Decisions  : {dict(decision_counts.most_common(8))}")
    if award_counts:
        print(f"Awards     : {dict(award_counts.most_common(8))}")
    if tiers and not papers and all_papers:
        avail = dict(Counter(p.decision for p in all_papers).most_common(8))
        print(f"Available  : {avail}")
