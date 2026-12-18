from __future__ import annotations

import asyncio
import os
import platform
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .downloader import ALL_SOURCES
from .http_utils import load_dotenv, upsert_dotenv_var
from .registry import SOURCE_PRIORITY, parse_conference
from .sources.openreview import get_token_expiration, has_openreview_credentials
from .store import DEFAULT_LIBRARY_ROOT, PaperLibraryStore
from .tasks import TaskManager

__all__ = [
    "create_app",
    "resolve_default_static_dir",
]


class SubscriptionCreateRequest(BaseModel):
    spec: str = Field(..., min_length=2)
    source: str = "auto"
    all_tracks: bool = True
    tracks: list[str] = Field(default_factory=list)
    tiers: list[str] = Field(default_factory=list)
    group_by_track: bool = True
    group_by_decision: bool = True
    sync_immediately: bool = True


class StarRequest(BaseModel):
    uids: list[str] = Field(default_factory=list)
    starred: bool = True


class PaperFilterPayload(BaseModel):
    q: str = ""
    venues: list[str] = Field(default_factory=list)
    tracks: list[str] = Field(default_factory=list)
    tiers: list[str] = Field(default_factory=list)
    status: str = "all"
    starred_only: bool = False
    collection_id: str | None = None


class DownloadPapersRequest(BaseModel):
    uids: list[str] = Field(default_factory=list)
    filters: PaperFilterPayload | None = None
    title: str = "Download selected papers"
    concurrency: int | None = None
    group_by_track: bool | None = None
    group_by_decision: bool | None = None
    fallback_arxiv: bool | None = None
    include_supp: bool | None = None


class CollectionPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    color: str = "#E47C56"
    query_text: str = ""
    venues: list[str] = Field(default_factory=list)
    tracks: list[str] = Field(default_factory=list)
    tiers: list[str] = Field(default_factory=list)
    starred_only: bool = False
    pinned_uids: list[str] = Field(default_factory=list)
    excluded_uids: list[str] = Field(default_factory=list)


class ExportCorpusRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    uids: list[str] = Field(default_factory=list)
    filters: PaperFilterPayload | None = None
    group_by: str = "venue_tier"
    collection_id: str | None = None


class SettingsUpdateRequest(BaseModel):
    concurrency: int | None = None
    group_by_track: bool | None = None
    group_by_decision: bool | None = None
    fallback_arxiv: bool | None = None
    include_supp: bool | None = None
    theme: str | None = None


class CredentialsUpdateRequest(BaseModel):
    openreview_token: str | None = None
    openreview_username: str | None = None
    openreview_password: str | None = None
    hf_token: str | None = None


class OpenFolderRequest(BaseModel):
    path: str


def create_app(
    *,
    library_root: Path = DEFAULT_LIBRARY_ROOT,
    static_dir: Path | None = None,
    auto_scan: bool = True,
    env_path: Path | None = None,
) -> FastAPI:
    """Create the local FastAPI application powering the Paper WithU desktop client."""
    load_dotenv(env_path)
    store = PaperLibraryStore(library_root=library_root)
    tasks = TaskManager(store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if auto_scan:
            await asyncio.to_thread(store.scan_local_archives)
        try:
            yield
        finally:
            await tasks.shutdown()
            store.close()

    app = FastAPI(title="Paper WithU Local Engine", version="0.2.0", lifespan=lifespan)
    app.state.store = store
    app.state.tasks = tasks

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ],
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost|tauri\.localhost)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "library_root": str(store.library_root)}

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        return {
            "metrics": store.get_overview_metrics(),
            "subscriptions": store.list_subscriptions_summary(),
            "collections": store.list_collections(),
            "tasks": tasks.list_tasks(limit=15),
            "auth": _get_auth_status(),
            "supported_venues": sorted(SOURCE_PRIORITY.keys()),
            "sources": list(ALL_SOURCES),
        }

    @app.post("/api/rescan")
    async def rescan_local() -> dict[str, Any]:
        summary = await asyncio.to_thread(store.scan_local_archives)
        return {"scanned": summary, "overview": overview()}

    @app.post("/api/subscriptions")
    async def create_subscription(payload: SubscriptionCreateRequest) -> dict[str, Any]:
        try:
            parse_conference(payload.spec)
            record = store.create_subscription_from_spec(
                payload.spec,
                source=payload.source,
                all_tracks=payload.all_tracks,
                tracks=payload.tracks,
                tiers=payload.tiers,
                group_by_track=payload.group_by_track,
                group_by_decision=payload.group_by_decision,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        task_info = None
        if payload.sync_immediately:
            task_info = tasks.submit_sync_subscription(record.slug)
        return {"subscription": record.slug, "task": task_info}

    @app.post("/api/subscriptions/{slug}/sync")
    async def sync_subscription(slug: str) -> dict[str, Any]:
        try:
            return tasks.submit_sync_subscription(slug)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/subscriptions/{slug}/download")
    async def download_subscription(slug: str, only_missing: bool = True) -> dict[str, Any]:
        sub = store.get_subscription(slug)
        if sub is None:
            raise HTTPException(status_code=404, detail=f"Subscription not found: {slug}")
        uids = store.get_filtered_uids(
            venues=[slug],
            status="pending" if only_missing else "all",
        )
        if not uids:
            return {"message": "All papers are already downloaded", "total": 0}
        return tasks.submit_download_papers(
            uids,
            title=f"Download {sub.venue.upper()} {sub.year} ({len(uids)} papers)",
            group_by_track=sub.group_by_track,
            group_by_decision=sub.group_by_decision,
        )

    @app.delete("/api/subscriptions/{slug}")
    def delete_subscription(slug: str, delete_files: bool = False) -> dict[str, Any]:
        deleted = store.delete_subscription(slug, delete_files=delete_files)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Subscription not found: {slug}")
        return {"deleted": slug}

    @app.get("/api/papers")
    def list_papers(
        q: str = "",
        venue: list[str] | None = Query(default=None),
        track: list[str] | None = Query(default=None),
        tier: list[str] | None = Query(default=None),
        status: str = "all",
        starred: bool = False,
        collection_id: str | None = None,
        sort: str = "tier",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        try:
            return store.query_papers(
                q=q,
                venues=venue,
                tracks=track,
                tiers=tier,
                status=status,
                starred_only=starred,
                collection_id=collection_id,
                sort=sort,
                page=page,
                page_size=page_size,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/papers/star")
    def star_papers(payload: StarRequest) -> dict[str, Any]:
        updated = store.set_starred(payload.uids, payload.starred)
        return {"updated": updated}

    @app.post("/api/papers/download")
    async def download_papers(payload: DownloadPapersRequest) -> dict[str, Any]:
        uids = list(payload.uids)
        if not uids and payload.filters is not None:
            f = payload.filters
            uids = store.get_filtered_uids(
                q=f.q,
                venues=f.venues or None,
                tracks=f.tracks or None,
                tiers=f.tiers or None,
                status=f.status,
                starred_only=f.starred_only,
                collection_id=f.collection_id,
            )
        if not uids:
            raise HTTPException(status_code=400, detail="No matching papers selected for download")
        return tasks.submit_download_papers(
            uids,
            title=payload.title,
            concurrency=payload.concurrency,
            group_by_track=payload.group_by_track,
            group_by_decision=payload.group_by_decision,
            fallback_arxiv=payload.fallback_arxiv,
            include_supp=payload.include_supp,
        )

    @app.get("/api/collections")
    def list_collections() -> list[dict[str, Any]]:
        return store.list_collections()

    @app.post("/api/collections")
    def create_collection(payload: CollectionPayload) -> dict[str, Any]:
        return store.save_collection(
            name=payload.name,
            description=payload.description,
            color=payload.color,
            query_text=payload.query_text,
            venues=payload.venues,
            tracks=payload.tracks,
            tiers=payload.tiers,
            starred_only=payload.starred_only,
            pinned_uids=payload.pinned_uids,
            excluded_uids=payload.excluded_uids,
        )

    @app.patch("/api/collections/{collection_id}")
    def update_collection(collection_id: str, payload: CollectionPayload) -> dict[str, Any]:
        if store.get_collection(collection_id) is None:
            raise HTTPException(status_code=404, detail=f"Collection not found: {collection_id}")
        return store.save_collection(
            collection_id=collection_id,
            name=payload.name,
            description=payload.description,
            color=payload.color,
            query_text=payload.query_text,
            venues=payload.venues,
            tracks=payload.tracks,
            tiers=payload.tiers,
            starred_only=payload.starred_only,
            pinned_uids=payload.pinned_uids,
            excluded_uids=payload.excluded_uids,
        )

    @app.delete("/api/collections/{collection_id}")
    def delete_collection(collection_id: str) -> dict[str, Any]:
        if not store.delete_collection(collection_id):
            raise HTTPException(status_code=404, detail=f"Collection not found: {collection_id}")
        return {"deleted": collection_id}

    @app.post("/api/export")
    def export_corpus(payload: ExportCorpusRequest) -> dict[str, Any]:
        uids = list(payload.uids)
        if not uids and payload.collection_id:
            uids = store.get_filtered_uids(collection_id=payload.collection_id)
        elif not uids and payload.filters is not None:
            f = payload.filters
            uids = store.get_filtered_uids(
                q=f.q,
                venues=f.venues or None,
                tracks=f.tracks or None,
                tiers=f.tiers or None,
                status=f.status,
                starred_only=f.starred_only,
                collection_id=f.collection_id,
            )
        if not uids:
            raise HTTPException(status_code=400, detail="No papers matched export scope")
        result = store.export_corpus(
            name=payload.name,
            uids=uids,
            group_by=payload.group_by,
            collection_id=payload.collection_id,
        )
        return result.to_dict()

    @app.get("/api/tasks")
    def list_tasks() -> list[dict[str, Any]]:
        return tasks.list_tasks(limit=30)

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str) -> dict[str, Any]:
        if not tasks.cancel_task(task_id):
            raise HTTPException(status_code=404, detail=f"Active task not found: {task_id}")
        return {"cancelled": task_id}

    @app.get("/api/events")
    async def sse_events() -> StreamingResponse:
        queue = tasks.subscribe()

        async def _generator():
            try:
                yield "event: ping\ndata: {\"ok\": true}\n\n"
                while True:
                    try:
                        chunk = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield chunk
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                tasks.unsubscribe(queue)

        return StreamingResponse(
            _generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {"settings": store.get_settings(), "auth": _get_auth_status()}

    @app.patch("/api/settings")
    def patch_settings(payload: SettingsUpdateRequest) -> dict[str, Any]:
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        return {"settings": store.update_settings(updates)}

    @app.post("/api/auth/credentials")
    def update_credentials(payload: CredentialsUpdateRequest) -> dict[str, Any]:
        env_map = {
            "OPENREVIEW_TOKEN": payload.openreview_token,
            "OPENREVIEW_USERNAME": payload.openreview_username,
            "OPENREVIEW_PASSWORD": payload.openreview_password,
            "HF_TOKEN": payload.hf_token,
        }
        updated_keys: list[str] = []
        for env_key, raw_val in env_map.items():
            if raw_val is not None and raw_val.strip():
                cleaned = raw_val.strip()
                upsert_dotenv_var(env_key, cleaned, path=env_path)
                os.environ[env_key] = cleaned
                updated_keys.append(env_key)
        return {"updated": updated_keys, "auth": _get_auth_status()}

    @app.post("/api/system/open-folder")
    def open_folder(payload: OpenFolderRequest) -> dict[str, Any]:
        target = Path(payload.path).resolve()
        if not target.exists():
            raise HTTPException(status_code=404, detail=f"Path does not exist: {target}")
        if not _is_within_root(target, store.library_root):
            raise HTTPException(status_code=403, detail="Path must stay within the paper library root")
        folder = target if target.is_dir() else target.parent
        _launch_os_file_manager(folder)
        return {"opened": str(folder)}

    resolved_static = static_dir or resolve_default_static_dir()
    if resolved_static and (resolved_static / "index.html").is_file():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            candidate = (resolved_static / full_path).resolve()
            if full_path and _is_within_root(candidate, resolved_static.resolve()) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(resolved_static / "index.html"))

    return app


def resolve_default_static_dir() -> Path | None:
    """Locate the compiled desktop frontend bundle when present."""
    candidates = [
        Path.cwd() / "desktop" / "dist",
        Path(__file__).resolve().parents[2] / "desktop" / "dist",
    ]
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _get_auth_status() -> dict[str, Any]:
    token = os.environ.get("OPENREVIEW_TOKEN", "").strip()
    hf_configured = bool(os.environ.get("HF_TOKEN", "").strip())
    if token:
        exp = get_token_expiration(token)
        if exp is None:
            return {"openreview": "active", "expires_at": None, "hf_token": hf_configured}
        expired = exp <= datetime.now(tz=timezone.utc)
        return {
            "openreview": "expired" if expired else "active",
            "expires_at": exp.isoformat(),
            "hf_token": hf_configured,
        }
    if has_openreview_credentials():
        return {"openreview": "credentials_only", "expires_at": None, "hf_token": hf_configured}
    return {"openreview": "unconfigured", "expires_at": None, "hf_token": hf_configured}


def _is_within_root(target: Path, root: Path) -> bool:
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return False


def _launch_os_file_manager(folder: Path) -> None:
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(["explorer", str(folder)])
        return
    if system == "Darwin":
        subprocess.Popen(["open", str(folder)])
        return
    # On WSL, open natively in Windows Explorer when available.
    if "microsoft" in platform.release().lower():
        try:
            win_path = subprocess.check_output(["wslpath", "-w", str(folder)], text=True).strip()
            subprocess.Popen(["explorer.exe", win_path])
            return
        except Exception:
            pass
    subprocess.Popen(["xdg-open", str(folder)])
