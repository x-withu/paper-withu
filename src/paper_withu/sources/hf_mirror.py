from __future__ import annotations

import os
import re
from pathlib import Path

from ..http_utils import build_sync_client, load_dotenv
from ..models import PaperRecord

__all__ = [
    "HF_SHARD_REPOS",
    "hf_auth_headers",
    "fetch_hf_mirror_papers",
]

HF_SHARD_REPOS: dict[str, str] = {
    "aaai": "GenAI4ELab/papercli-papers-aaai",
    "acl": "GenAI4ELab/papercli-papers-acl",
    "cvpr": "GenAI4ELab/papercli-papers-cvpr",
    "eccv": "GenAI4ELab/papercli-papers-eccv",
    "emnlp": "GenAI4ELab/papercli-papers-emnlp",
    "iccv": "GenAI4ELab/papercli-papers-iccv",
    "iclr": "GenAI4ELab/papercli-papers-iclr",
    "icml": "GenAI4ELab/papercli-papers-icml",
    "ijcai": "GenAI4ELab/papercli-papers-ijcai",
    "naacl": "GenAI4ELab/papercli-papers-naacl",
    "neurips": "GenAI4ELab/papercli-papers-neurips",
    "wacv": "GenAI4ELab/papercli-papers-wacv",
}

_NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


def hf_auth_headers() -> dict[str, str]:
    """Return optional Authorization header when HF_TOKEN is configured."""
    load_dotenv()
    token = os.environ.get("HF_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def fetch_hf_mirror_papers(venue: str, year: int) -> list[PaperRecord]:
    """List archived conference PDFs from Hugging Face GenAI4ELab paper shards."""
    repo = HF_SHARD_REPOS.get(venue)
    if repo is None:
        return []

    url: str | None = (
        f"https://huggingface.co/api/datasets/{repo}/tree/main/pdfs/{venue}/{year}"
        "?recursive=true&limit=1000"
    )
    headers = hf_auth_headers()
    records: list[PaperRecord] = []

    with build_sync_client(timeout=30.0, headers=headers) as client:
        while url:
            resp = client.get(url)
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            entries = resp.json()
            for entry in entries:
                if entry.get("type") != "file":
                    continue
                rel_path = str(entry.get("path") or "")
                if not rel_path.lower().endswith(".pdf"):
                    continue
                stem = Path(rel_path).stem
                pdf_url = f"https://huggingface.co/datasets/{repo}/resolve/main/{rel_path}"
                records.append(
                    PaperRecord(
                        paper_id=stem,
                        title=stem.replace("_", " ").replace("-", " "),
                        venue=venue,
                        year=year,
                        source="hf",
                        track="main",
                        decision="Accept",
                        pdf_url=pdf_url,
                        extra={"hf_repo": repo, "hf_path": rel_path, "size": entry.get("size")},
                    )
                )
            url = _extract_next_link(resp.headers.get("Link"))

    return records


def _extract_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = _NEXT_LINK_RE.search(link_header)
    return match.group(1) if match else None
