from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from paper_withu.http_utils import safe_filename
from paper_withu.models import PaperRecord
from paper_withu.server import create_app
from paper_withu.store import PaperLibraryStore, classify_tier_bucket, format_bibtex_entry

SAMPLE_PDF_BYTES = b"%PDF-1.4\n" + (b"0" * 2048) + b"\n%%EOF\n"


class TestPaperLibraryStore:
    def test_scan_local_archives_indexes_metadata_and_pdfs(self, tmp_path: Path) -> None:
        papers = [
            _make_paper("p1", "Test-Time Scaling for Reasoning Models", decision="NeurIPS 2026 oral"),
            _make_paper("p2", "Efficient KV Cache Compression", decision="NeurIPS 2026 spotlight"),
        ]
        _seed_venue_archive(tmp_path, "neurips_2026", papers, with_pdfs={"p1"})

        store = PaperLibraryStore(tmp_path)
        try:
            scanned = store.scan_local_archives()
            assert scanned == {"venues": 1, "papers": 2, "pdfs": 1}

            overview = store.get_overview_metrics()
            assert overview["total_venues"] == 1
            assert overview["total_papers"] == 2
            assert overview["downloaded_papers"] == 1
            assert overview["total_disk_bytes"] == len(SAMPLE_PDF_BYTES)

            fts_res = store.query_papers(q="reasoning", tiers=["oral"])
            assert fts_res["total"] == 1
            assert fts_res["items"][0]["paper_id"] == "p1"
            assert fts_res["items"][0]["download_status"] == "downloaded"
        finally:
            store.close()

    def test_collection_rules_and_agent_corpus_export(self, tmp_path: Path) -> None:
        papers = [
            _make_paper("p1", "RLVR for Mathematical Reasoning", decision="ICLR 2026 oral"),
            _make_paper("p2", "Diffusion Video Editing", decision="ICLR 2026 poster"),
        ]
        _seed_venue_archive(tmp_path, "iclr_2026", papers, with_pdfs={"p1", "p2"})

        store = PaperLibraryStore(tmp_path)
        try:
            store.scan_local_archives()
            col = store.save_collection(
                name="Reasoning Oral",
                query_text="reasoning",
                tiers=["oral"],
            )
            assert col["matched_papers"] == 1
            assert col["downloaded_papers"] == 1

            uids = store.get_filtered_uids(collection_id=col["id"])
            exported = store.export_corpus(
                name="reasoning_oral",
                uids=uids,
                group_by="venue_tier",
                collection_id=col["id"],
            )
            assert exported.total_papers == 1
            assert exported.copied_pdfs == 1
            assert exported.manifest_path.is_file()
            assert exported.metadata_path.is_file()
            assert exported.bibtex_path.is_file()

            manifest = json.loads(exported.manifest_path.read_text(encoding="utf-8"))
            assert manifest["total_papers"] == 1
            assert manifest["pdfs_included"] == 1
            assert "@inproceedings{" in exported.bibtex_path.read_text(encoding="utf-8")
        finally:
            store.close()

    def test_classify_tier_bucket_and_bibtex_format(self) -> None:
        award_paper = _make_paper("a1", "Attention Mechanisms", awards=["Best Paper Award"])
        assert classify_tier_bucket(award_paper) == "award"

        bib = format_bibtex_entry(
            {
                "title": "Prefix-Conditioned SFT",
                "authors": ["Alice Zhang", "Bob Li"],
                "venue": "acl",
                "year": 2026,
                "pdf_url": "https://aclanthology.org/2026.acl-long.9.pdf",
            }
        )
        assert "@inproceedings{zhang2026prefixconditioned," in bib
        assert "booktitle = {ACL 2026}" in bib


class TestDesktopApi:
    def test_overview_filter_collection_and_export_endpoints(self, tmp_path: Path) -> None:
        papers = [
            _make_paper("a1", "Sparse Autoencoders for Interpretability", venue="icml", decision="ICML 2026 oral"),
            _make_paper("a2", "Speculative Decoding at Scale", venue="icml", decision="ICML 2026 spotlight"),
        ]
        _seed_venue_archive(tmp_path, "icml_2026", papers, with_pdfs={"a1"})

        app = create_app(library_root=tmp_path, static_dir=None, auto_scan=True)
        with TestClient(app) as client:
            ov = client.get("/api/overview")
            assert ov.status_code == 200
            body = ov.json()
            assert body["metrics"]["total_papers"] == 2
            assert body["metrics"]["downloaded_papers"] == 1

            query = client.get("/api/papers", params={"q": "interpretability", "tier": "oral"})
            assert query.status_code == 200
            assert query.json()["total"] == 1

            uid = query.json()["items"][0]["uid"]
            star = client.post("/api/papers/star", json={"uids": [uid], "starred": True})
            assert star.status_code == 200
            assert star.json()["updated"] == 1

            col_resp = client.post(
                "/api/collections",
                json={"name": "Mech Interp", "query_text": "interpretability", "starred_only": True},
            )
            assert col_resp.status_code == 200
            col_id = col_resp.json()["id"]
            assert col_resp.json()["matched_papers"] == 1

            exp_resp = client.post(
                "/api/export",
                json={"name": "mech_interp_pack", "collection_id": col_id, "group_by": "venue_tier"},
            )
            assert exp_resp.status_code == 200
            assert exp_resp.json()["copied_pdfs"] == 1

    def test_open_folder_rejects_paths_outside_library(self, tmp_path: Path) -> None:
        app = create_app(library_root=tmp_path, static_dir=None, auto_scan=False)
        with TestClient(app) as client:
            outside = tmp_path.parent
            resp = client.post("/api/system/open-folder", json={"path": str(outside)})
            assert resp.status_code == 403

    def test_subscription_sync_with_mocked_source(self, tmp_path: Path) -> None:
        mocked_records = [
            _make_paper("m1", "Mocked Alignment Theory", venue="colm", year=2026, decision="COLM 2026 oral")
        ]
        app = create_app(library_root=tmp_path, static_dir=None, auto_scan=False)
        with patch("paper_withu.tasks.fetch_conference_papers", return_value=("openreview", mocked_records)):
            with TestClient(app) as client:
                created = client.post(
                    "/api/subscriptions",
                    json={"spec": "COLM 2026", "sync_immediately": True},
                )
                assert created.status_code == 200
                assert created.json()["subscription"] == "colm_2026"


def _make_paper(
    paper_id: str,
    title: str,
    *,
    venue: str = "neurips",
    year: int = 2026,
    decision: str = "Accept",
    awards: list[str] | None = None,
) -> PaperRecord:
    return PaperRecord(
        paper_id=paper_id,
        title=title,
        venue=venue,
        year=year,
        source="openreview",
        authors=["Jane Doe", "John Smith"],
        track="Conference",
        decision=decision,
        awards=awards or [],
        pdf_url=f"https://example.org/{paper_id}.pdf",
        abstract=f"Abstract discussing {title}.",
    )


def _seed_venue_archive(
    root: Path,
    slug: str,
    papers: list[PaperRecord],
    *,
    with_pdfs: set[str],
) -> None:
    venue_dir = root / slug
    pdf_dir = venue_dir / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)

    meta_lines = [json.dumps(p.to_dict(), ensure_ascii=False) for p in papers]
    (venue_dir / "metadata.jsonl").write_text("\n".join(meta_lines) + "\n", encoding="utf-8")
    (venue_dir / "manifest.json").write_text(
        json.dumps({"venue": papers[0].venue, "year": papers[0].year, "source": papers[0].source}),
        encoding="utf-8",
    )
    for paper in papers:
        if paper.paper_id in with_pdfs:
            pdf_path = pdf_dir / safe_filename(paper.paper_id, paper.title)
            pdf_path.write_bytes(SAMPLE_PDF_BYTES)
