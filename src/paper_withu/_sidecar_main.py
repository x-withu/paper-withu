from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn

from paper_withu.server import create_app

__all__ = ["resolve_app_data_dir", "resolve_default_library_dir", "run_sidecar"]


def resolve_app_data_dir() -> Path:
    """Return a user-writable configuration directory for standalone desktop builds."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / "PaperWithU"
    return Path.home() / ".paper-withu"


def resolve_default_library_dir() -> Path:
    """Return a user-writable default paper archive directory for standalone desktop builds."""
    return Path.home() / "Documents" / "PaperWithU"


def run_sidecar(argv: list[str] | None = None) -> None:
    """Launch the local FastAPI engine for the packaged Windows desktop shell."""
    # Frozen --noconsole builds on Windows set stdout/stderr to None, which breaks default logging.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    parser = argparse.ArgumentParser(prog="paper-withu-engine")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7420)
    parser.add_argument("--library", type=Path, default=None)
    parser.add_argument("--env-file", type=Path, default=None)
    args = parser.parse_args(argv)

    app_data = resolve_app_data_dir()
    app_data.mkdir(parents=True, exist_ok=True)
    env_lib = os.environ.get("PAPER_WITHU_LIBRARY", "").strip()
    library_root = args.library or (Path(env_lib) if env_lib else resolve_default_library_dir())
    library_root.mkdir(parents=True, exist_ok=True)
    env_file = args.env_file or (app_data / ".env")

    app = create_app(
        library_root=library_root,
        static_dir=None,
        auto_scan=True,
        env_path=env_file,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_config=None)


if __name__ == "__main__":
    run_sidecar()
