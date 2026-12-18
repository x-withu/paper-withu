from __future__ import annotations

import asyncio
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .downloader import fetch_conference_papers
from .filtering import filter_papers_by_tiers
from .http_utils import (
    build_async_client,
    download_pdf_file,
    is_valid_pdf,
    load_dotenv,
    safe_filename,
)
from .models import ConferenceQuery, PaperRecord
from .registry import parse_conference
from .sources.catalog import resolve_preprint_pdf_url
from .sources.hf_mirror import hf_auth_headers
from .sources.openreview import create_openreview_client, download_openreview_pdfs
from .store import PaperLibraryStore

__all__ = [
    "TaskState",
    "TaskManager",
]


@dataclass(slots=True)
class TaskState:
    id: str
    kind: str
    title: str
    status: str = "queued"
    total: int = 0
    completed: int = 0
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0
    message: str = ""
    subscription_slug: str | None = None
    failures: list[dict[str, str]] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "status": self.status,
            "total": self.total,
            "completed": self.completed,
            "downloaded": self.downloaded,
            "skipped": self.skipped,
            "failed": self.failed,
            "message": self.message,
            "subscription_slug": self.subscription_slug,
            "failures": self.failures[:30],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class TaskManager:
    """Single-layer async task coordinator for metadata syncing and selective PDF downloads."""

    def __init__(self, store: PaperLibraryStore) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._tasks: dict[str, TaskState] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._running_handles: dict[str, asyncio.Task[Any]] = {}
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def list_tasks(self, *, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            ordered = sorted(
                self._tasks.values(), key=lambda t: t.created_at, reverse=True
            )
            return [task.to_dict() for task in ordered[:limit]]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return task.to_dict() if task is not None else None

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=128)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.discard(queue)

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            event = self._cancel_events.get(task_id)
            task = self._tasks.get(task_id)
            if event is None or task is None:
                return False
            if task.status in ("completed", "failed", "cancelled"):
                return False
            event.set()
            task.status = "cancelling"
            task.message = "Cancelling..."
            task.updated_at = _utc_now()
        self._broadcast("task", task.to_dict())
        return True

    async def shutdown(self) -> None:
        for event in self._cancel_events.values():
            event.set()
        handles = list(self._running_handles.values())
        for handle in handles:
            handle.cancel()
        if handles:
            await asyncio.gather(*handles, return_exceptions=True)

    def submit_sync_subscription(self, slug: str) -> dict[str, Any]:
        sub = self.store.get_subscription(slug)
        if sub is None:
            raise KeyError(f"Subscription not found: {slug}")

        now = _utc_now()
        task = TaskState(
            id=f"sync_{uuid.uuid4().hex[:8]}",
            kind="sync",
            title=f"Sync {sub.venue.upper()} {sub.year}",
            status="running",
            message="Fetching venue metadata...",
            subscription_slug=slug,
            created_at=now,
            updated_at=now,
        )
        cancel_event = threading.Event()
        with self._lock:
            self._tasks[task.id] = task
            self._cancel_events[task.id] = cancel_event

        self.store.update_subscription_status(slug, status="syncing", last_error=None)
        self._broadcast("task", task.to_dict())

        self._loop = asyncio.get_running_loop()
        handle = asyncio.create_task(self._run_sync(task, cancel_event))
        self._running_handles[task.id] = handle
        handle.add_done_callback(lambda _: self._running_handles.pop(task.id, None))
        return task.to_dict()

    def submit_download_papers(
        self,
        uids: list[str],
        *,
        title: str = "Download selected papers",
        concurrency: int | None = None,
        group_by_track: bool | None = None,
        group_by_decision: bool | None = None,
        fallback_arxiv: bool | None = None,
        include_supp: bool | None = None,
    ) -> dict[str, Any]:
        unique_uids = list(dict.fromkeys(uids))
        papers = self.store.get_papers_by_uids(unique_uids)
        if not papers:
            raise ValueError("No papers matched the download request")

        settings = self.store.get_settings()
        eff_concurrency = max(1, min(int(concurrency or settings["concurrency"]), 24))
        eff_group_track = settings["group_by_track"] if group_by_track is None else group_by_track
        eff_group_decision = (
            settings["group_by_decision"] if group_by_decision is None else group_by_decision
        )
        eff_fallback = settings["fallback_arxiv"] if fallback_arxiv is None else fallback_arxiv
        eff_supp = settings["include_supp"] if include_supp is None else include_supp

        now = _utc_now()
        task = TaskState(
            id=f"dl_{uuid.uuid4().hex[:8]}",
            kind="download",
            title=title,
            status="running",
            total=len(papers),
            message=f"Queued {len(papers)} papers (concurrency={eff_concurrency})",
            created_at=now,
            updated_at=now,
        )
        cancel_event = threading.Event()
        with self._lock:
            self._tasks[task.id] = task
            self._cancel_events[task.id] = cancel_event
        self._broadcast("task", task.to_dict())

        self._loop = asyncio.get_running_loop()
        handle = asyncio.create_task(
            self._run_download(
                task,
                papers,
                cancel_event,
                concurrency=eff_concurrency,
                group_by_track=bool(eff_group_track),
                group_by_decision=bool(eff_group_decision),
                fallback_arxiv=bool(eff_fallback),
                include_supp=bool(eff_supp),
            )
        )
        self._running_handles[task.id] = handle
        handle.add_done_callback(lambda _: self._running_handles.pop(task.id, None))
        return task.to_dict()

    async def _run_sync(self, task: TaskState, cancel_event: threading.Event) -> None:
        slug = task.subscription_slug
        assert slug is not None
        sub = self.store.get_subscription(slug)
        if sub is None:
            return

        try:
            query: ConferenceQuery = parse_conference(sub.raw_spec)
            resolved_source, fetched = await asyncio.to_thread(
                fetch_conference_papers,
                query,
                source=sub.source,
                all_tracks=sub.all_tracks,
                tracks=sub.tracks or None,
                include_findings=True,
                prefer_tier_metadata=True,
            )
            if cancel_event.is_set():
                self._finish_cancelled(task)
                self.store.update_subscription_status(slug, status="idle")
                return

            filtered = filter_papers_by_tiers(fetched, sub.tiers) if sub.tiers else fetched
            run_dir = self.store.library_root / slug
            run_dir.mkdir(parents=True, exist_ok=True)
            _write_metadata_jsonl(run_dir / "metadata.jsonl", filtered)

            indexed, pdf_hits = self.store.upsert_papers(slug, filtered)
            now = _utc_now()
            self.store.update_subscription_status(
                slug,
                status="synced",
                resolved_source=resolved_source,
                last_synced_at=now,
                last_error=None,
            )
            task.status = "completed"
            task.total = indexed
            task.completed = indexed
            task.skipped = pdf_hits
            task.message = f"Indexed {indexed} papers via {resolved_source} ({pdf_hits} PDFs already on disk)"
            task.updated_at = now
            self._broadcast("task", task.to_dict())
            self._broadcast("refresh", {"scope": "overview", "slug": slug})
        except asyncio.CancelledError:
            self._finish_cancelled(task)
            self.store.update_subscription_status(slug, status="idle")
        except Exception as exc:
            now = _utc_now()
            self.store.update_subscription_status(slug, status="error", last_error=str(exc))
            task.status = "failed"
            task.message = str(exc)
            task.updated_at = now
            self._broadcast("task", task.to_dict())
            self._broadcast("refresh", {"scope": "overview", "slug": slug})

    async def _run_download(
        self,
        task: TaskState,
        papers: list[dict[str, Any]],
        cancel_event: threading.Event,
        *,
        concurrency: int,
        group_by_track: bool,
        group_by_decision: bool,
        fallback_arxiv: bool,
        include_supp: bool,
    ) -> None:
        load_dotenv()
        try:
            openreview_items: list[dict[str, Any]] = []
            http_items: list[dict[str, Any]] = []
            for item in papers:
                if item["source"] == "openreview" and item.get("openreview_id"):
                    openreview_items.append(item)
                else:
                    http_items.append(item)

            if http_items and not cancel_event.is_set():
                await self._download_http_items(
                    task,
                    http_items,
                    cancel_event,
                    concurrency=concurrency,
                    group_by_track=group_by_track,
                    group_by_decision=group_by_decision,
                    fallback_arxiv=fallback_arxiv,
                    include_supp=include_supp,
                )

            if openreview_items and not cancel_event.is_set():
                await self._download_openreview_items(
                    task,
                    openreview_items,
                    cancel_event,
                    group_by_track=group_by_track,
                    group_by_decision=group_by_decision,
                )

            if cancel_event.is_set():
                self._finish_cancelled(task)
                self._broadcast("refresh", {"scope": "papers"})
                return

            task.status = "completed"
            task.message = (
                f"Done: {task.downloaded} downloaded, {task.skipped} skipped, {task.failed} failed"
            )
            task.updated_at = _utc_now()
            self._broadcast("task", task.to_dict())
            self._broadcast("refresh", {"scope": "papers"})
        except asyncio.CancelledError:
            self._finish_cancelled(task)
            self._broadcast("refresh", {"scope": "papers"})
        except Exception as exc:
            task.status = "failed"
            task.message = str(exc)
            task.updated_at = _utc_now()
            self._broadcast("task", task.to_dict())
            self._broadcast("refresh", {"scope": "papers"})

    async def _download_http_items(
        self,
        task: TaskState,
        items: list[dict[str, Any]],
        cancel_event: threading.Event,
        *,
        concurrency: int,
        group_by_track: bool,
        group_by_decision: bool,
        fallback_arxiv: bool,
        include_supp: bool,
    ) -> None:
        semaphore = asyncio.Semaphore(concurrency)
        hf_headers = hf_auth_headers()
        async with build_async_client(
            timeout=90.0,
            max_connections=max(16, concurrency * 2),
        ) as client:
            async def _fetch_one(item: dict[str, Any]) -> None:
                if cancel_event.is_set():
                    return
                target = _resolve_pdf_target(
                    self.store.library_root,
                    item,
                    group_by_track=group_by_track,
                    group_by_decision=group_by_decision,
                )
                if is_valid_pdf(target):
                    rel = str(target.relative_to(self.store.library_root))
                    self.store.mark_paper_downloaded(item["uid"], rel, target.stat().st_size)
                    self._record_progress(task, skipped=1)
                    return

                pdf_url = item.get("pdf_url")
                if not pdf_url and fallback_arxiv:
                    async with semaphore:
                        pdf_url = await resolve_preprint_pdf_url(client, item["title"])

                if not pdf_url:
                    self.store.mark_paper_failed(
                        item["uid"], "No direct PDF URL", status="missing_url"
                    )
                    self._record_progress(
                        task,
                        failed=1,
                        failure={"paper_id": item["paper_id"], "title": item["title"], "reason": "No PDF URL"},
                    )
                    return

                req_headers = hf_headers if item["source"] == "hf" else None
                async with semaphore:
                    if cancel_event.is_set():
                        return
                    try:
                        await download_pdf_file(client, pdf_url, target, headers=req_headers)
                        rel = str(target.relative_to(self.store.library_root))
                        self.store.mark_paper_downloaded(item["uid"], rel, target.stat().st_size)
                        if include_supp and item.get("supp_url"):
                            supp_target = target.with_name(f"{target.stem}_supp.pdf")
                            if not is_valid_pdf(supp_target):
                                try:
                                    await download_pdf_file(
                                        client, item["supp_url"], supp_target, headers=req_headers
                                    )
                                except Exception:
                                    pass
                        self._record_progress(task, downloaded=1)
                    except Exception as exc:
                        self.store.mark_paper_failed(item["uid"], str(exc))
                        self._record_progress(
                            task,
                            failed=1,
                            failure={
                                "paper_id": item["paper_id"],
                                "title": item["title"],
                                "reason": str(exc),
                            },
                        )

            await asyncio.gather(*(_fetch_one(item) for item in items))

    async def _download_openreview_items(
        self,
        task: TaskState,
        items: list[dict[str, Any]],
        cancel_event: threading.Event,
        *,
        group_by_track: bool,
        group_by_decision: bool,
    ) -> None:
        # Group by subscription_slug so each venue writes cleanly to its own pdfs/ folder.
        by_slug: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            by_slug.setdefault(item["subscription_slug"], []).append(item)

        def _sync_openreview_group(slug: str, group_items: list[dict[str, Any]]) -> None:
            pdf_dir = self.store.library_root / slug / "pdfs"
            records = [_dict_to_paper_record(item) for item in group_items]
            uid_by_pid = {item["paper_id"]: item["uid"] for item in group_items}
            chunk_size = 10
            for start in range(0, len(records), chunk_size):
                if cancel_event.is_set():
                    return
                chunk = records[start : start + chunk_size]
                dl_count, skip_count, miss_count, failures = download_openreview_pdfs(
                    chunk,
                    pdf_dir,
                    group_by_track=group_by_track,
                    group_by_decision=group_by_decision,
                    resume=True,
                    batch_size=len(chunk),
                    max_workers=1,
                )
                failed_by_pid = {f.paper_id: f.reason for f in failures}
                for rec in chunk:
                    uid = uid_by_pid[rec.paper_id]
                    target = _resolve_pdf_target_from_record(
                        self.store.library_root,
                        slug,
                        rec,
                        group_by_track=group_by_track,
                        group_by_decision=group_by_decision,
                    )
                    if is_valid_pdf(target):
                        rel = str(target.relative_to(self.store.library_root))
                        self.store.mark_paper_downloaded(uid, rel, target.stat().st_size)
                    elif rec.paper_id in failed_by_pid:
                        self.store.mark_paper_failed(uid, failed_by_pid[rec.paper_id])
                    elif not rec.pdf_url:
                        self.store.mark_paper_failed(uid, "No PDF URL", status="missing_url")

                self._record_progress(
                    task,
                    downloaded=dl_count,
                    skipped=skip_count,
                    failed=len(failures) + miss_count,
                    failures_list=[
                        {"paper_id": f.paper_id, "title": f.title, "reason": f.reason}
                        for f in failures
                    ],
                )

        # Validate OpenReview credentials early so missing auth fails cleanly once.
        await asyncio.to_thread(create_openreview_client)
        for slug, group_items in by_slug.items():
            if cancel_event.is_set():
                return
            await asyncio.to_thread(_sync_openreview_group, slug, group_items)

    def _record_progress(
        self,
        task: TaskState,
        *,
        downloaded: int = 0,
        skipped: int = 0,
        failed: int = 0,
        failure: dict[str, str] | None = None,
        failures_list: list[dict[str, str]] | None = None,
    ) -> None:
        with self._lock:
            task.downloaded += downloaded
            task.skipped += skipped
            task.failed += failed
            task.completed = task.downloaded + task.skipped + task.failed
            if failure:
                task.failures.append(failure)
            if failures_list:
                task.failures.extend(failures_list)
            task.message = (
                f"{task.completed}/{task.total} "
                f"({task.downloaded} new · {task.skipped} cached · {task.failed} failed)"
            )
            task.updated_at = _utc_now()
            snapshot = task.to_dict()
        self._broadcast("task", snapshot)

    def _finish_cancelled(self, task: TaskState) -> None:
        with self._lock:
            task.status = "cancelled"
            task.message = f"Cancelled at {task.completed}/{task.total}"
            task.updated_at = _utc_now()
            snapshot = task.to_dict()
        self._broadcast("task", snapshot)

    def _broadcast(self, event_name: str, payload: dict[str, Any]) -> None:
        message = f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        subscribers = list(self._subscribers)
        if not subscribers:
            return

        def _enqueue() -> None:
            for queue in subscribers:
                try:
                    queue.put_nowait(message)
                except asyncio.QueueFull:
                    continue

        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                _enqueue()
            else:
                loop.call_soon_threadsafe(_enqueue)
        else:
            _enqueue()


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _resolve_pdf_target(
    library_root: Path,
    item: dict[str, Any],
    *,
    group_by_track: bool,
    group_by_decision: bool,
) -> Path:
    pdf_dir = library_root / item["subscription_slug"] / "pdfs"
    parts: list[str] = []
    if group_by_track:
        parts.append(safe_filename(item["track"], "", suffix=""))
    if group_by_decision:
        parts.append(safe_filename(item["decision"], "", suffix=""))
    return pdf_dir.joinpath(*parts, safe_filename(item["paper_id"], item["title"]))


def _resolve_pdf_target_from_record(
    library_root: Path,
    slug: str,
    paper: PaperRecord,
    *,
    group_by_track: bool,
    group_by_decision: bool,
) -> Path:
    pdf_dir = library_root / slug / "pdfs"
    parts: list[str] = []
    if group_by_track:
        parts.append(safe_filename(paper.track, "", suffix=""))
    if group_by_decision:
        parts.append(safe_filename(paper.decision, "", suffix=""))
    return pdf_dir.joinpath(*parts, safe_filename(paper.paper_id, paper.title))


def _dict_to_paper_record(item: dict[str, Any]) -> PaperRecord:
    return PaperRecord(
        paper_id=item["paper_id"],
        title=item["title"],
        venue=item["venue"],
        year=int(item["year"]),
        source=item["source"],
        authors=list(item.get("authors") or []),
        track=item["track"],
        decision=item["decision"],
        awards=list(item.get("awards") or []),
        pdf_url=item.get("pdf_url"),
        supp_url=item.get("supp_url"),
        abstract=item.get("abstract") or None,
        openreview_id=item.get("openreview_id"),
        extra=dict(item.get("extra") or {}),
    )


def _write_metadata_jsonl(path: Path, papers: list[PaperRecord]) -> None:
    tmp_path = path.with_suffix(".jsonl.part")
    with tmp_path.open("w", encoding="utf-8") as handle:
        for paper in papers:
            handle.write(json.dumps(paper.to_dict(), ensure_ascii=False) + "\n")
    tmp_path.replace(path)
