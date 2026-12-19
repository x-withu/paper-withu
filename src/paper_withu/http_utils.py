from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any

import httpx

__all__ = [
    "DEFAULT_USER_AGENT",
    "DEFAULT_GLOBAL_ENV_FILE",
    "PDF_MAGIC_PREFIX",
    "load_dotenv",
    "upsert_dotenv_var",
    "build_async_client",
    "build_sync_client",
    "request_with_retry",
    "download_pdf_file",
    "is_valid_pdf",
    "safe_filename",
    "normalize_title",
]

DEFAULT_USER_AGENT = "paper-withu/1.0.0 (+https://github.com/x-withu/paper-withu)"
DEFAULT_GLOBAL_ENV_FILE = Path.home() / ".config" / "paper-withu" / ".env"
PDF_MAGIC_PREFIX = b"%PDF-"
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_NON_ALNUM_RE = re.compile(r"[^a-zA-Z0-9]+")


def load_dotenv(path: Path | None = None) -> None:
    """Load key=value pairs from .env files without overriding existing env vars."""
    if path is not None:
        _load_single_dotenv(path)
        return
    _load_single_dotenv(Path.cwd() / ".env")
    _load_single_dotenv(DEFAULT_GLOBAL_ENV_FILE)


def _load_single_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def upsert_dotenv_var(key: str, value: str, path: Path | None = None) -> Path:
    """Update an existing key or append it to a local .env file atomically."""
    env_path = path or (Path.cwd() / ".env")
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    new_line = f"{key}={value}"
    updated = False
    output_lines: list[str] = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if not updated and stripped and not stripped.startswith("#") and "=" in stripped:
            existing_key = stripped.split("=", 1)[0].strip()
            if existing_key == key:
                output_lines.append(new_line)
                updated = True
                continue
        output_lines.append(raw_line)

    if not updated:
        output_lines.append(new_line)

    env_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = env_path.with_name(f"{env_path.name}.part")
    tmp_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, env_path)
    return env_path


def build_async_client(
    *,
    timeout: float = 60.0,
    max_connections: int = 32,
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    """Create a reusable pooled asynchronous HTTP client."""
    merged_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        merged_headers.update(headers)
    limits = httpx.Limits(
        max_connections=max_connections,
        max_keepalive_connections=max_connections,
    )
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=20.0),
        follow_redirects=True,
        headers=merged_headers,
        limits=limits,
    )


def build_sync_client(
    *,
    timeout: float = 30.0,
    headers: dict[str, str] | None = None,
) -> httpx.Client:
    """Create a reusable synchronous HTTP client."""
    merged_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        merged_headers.update(headers)
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=20.0),
        follow_redirects=True,
        headers=merged_headers,
    )


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_retries: int = 4,
    base_delay: float = 1.0,
    **kwargs: Any,
) -> httpx.Response:
    """Execute an HTTP request with retry handling for 429, 5xx, and transport errors."""
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = await client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt == max_retries:
                raise
            await asyncio.sleep(base_delay * (2**attempt))
            continue

        if response.status_code not in _RETRYABLE_STATUS_CODES:
            return response

        if attempt == max_retries:
            return response

        retry_after = _parse_retry_after(response.headers.get("Retry-After"))
        delay = retry_after if retry_after is not None else base_delay * (2**attempt)
        await asyncio.sleep(min(delay, 60.0))

    assert last_error is not None
    raise last_error


async def download_pdf_file(
    client: httpx.AsyncClient,
    url: str,
    dest_path: Path,
    *,
    max_retries: int = 4,
    base_delay: float = 1.0,
    headers: dict[str, str] | None = None,
) -> None:
    """Stream a PDF to a temporary .part file, validate its header, and atomically move it."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")

    for attempt in range(max_retries + 1):
        try:
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    delay = retry_after if retry_after is not None else base_delay * (2**attempt)
                    await asyncio.sleep(min(delay, 60.0))
                    continue

                if response.status_code != 200:
                    raise RuntimeError(f"HTTP {response.status_code}")

                first_chunk = True
                with part_path.open("wb") as handle:
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if not chunk:
                            continue
                        if first_chunk:
                            # Reject HTML error or challenge pages early without keeping corrupt files.
                            if PDF_MAGIC_PREFIX not in chunk[:1024]:
                                raise ValueError("Response payload is not a valid PDF")
                            first_chunk = False
                        handle.write(chunk)

                if first_chunk:
                    raise ValueError("Empty response body")

            os.replace(part_path, dest_path)
            return
        except (httpx.HTTPError, OSError) as exc:
            _cleanup_part(part_path)
            if attempt == max_retries:
                raise RuntimeError(str(exc)) from exc
            await asyncio.sleep(base_delay * (2**attempt))
        except BaseException:
            _cleanup_part(part_path)
            raise


def is_valid_pdf(path: Path) -> bool:
    """Return True when path points to a non-empty file starting with the PDF magic header."""
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < 1024:
            return False
        with path.open("rb") as handle:
            head = handle.read(1024)
        return PDF_MAGIC_PREFIX in head
    except OSError:
        return False


def safe_filename(paper_id: str, title: str, *, max_slug_len: int = 80, suffix: str = ".pdf") -> str:
    """Build a deterministic, filesystem-safe filename from paper id and title."""
    clean_id = _NON_ALNUM_RE.sub("_", paper_id).strip("_") or "paper"
    slug = _NON_ALNUM_RE.sub("_", title).strip("_")
    if len(slug) > max_slug_len:
        slug = slug[:max_slug_len].rstrip("_")
    if slug:
        return f"{clean_id}_{slug}{suffix}"
    return f"{clean_id}{suffix}"


def normalize_title(title: str) -> str:
    """Normalize a paper title for exact cross-source matching."""
    return _NON_ALNUM_RE.sub(" ", title).strip().lower()


def _parse_retry_after(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        return None


def _cleanup_part(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
