from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from paper_withu.cli import build_parser
from paper_withu.downloader import download_conference
from paper_withu.filtering import (
    filter_papers_by_tiers,
    filter_papers_by_tracks,
    matches_tiers,
    parse_tiers,
    parse_tracks,
    select_matching_tracks,
)
from paper_withu.http_utils import (
    download_pdf_file,
    is_valid_pdf,
    load_dotenv,
    normalize_title,
    safe_filename,
    upsert_dotenv_var,
)
from paper_withu.models import ConferenceQuery, PaperRecord
from paper_withu.registry import parse_conference, resolve_source_order
from paper_withu.sources.catalog import load_virtual_site_tier_map, resolve_preprint_pdf_url
from paper_withu.sources.crossref import fetch_crossref_papers
from paper_withu.sources.cs_proceedings import (
    _parse_ndss_html,
    _parse_popets_html,
    _parse_pvldb_html,
    _parse_rss_html,
    resolve_ndss_pdf_url,
)
from paper_withu.sources.cvf import _parse_cvf_page
from paper_withu.sources.ecva import _parse_ecva_html
from paper_withu.sources.hf_mirror import _extract_next_link
from paper_withu.sources.ijcai import _parse_ijcai_html
from paper_withu.sources.jmlr import _find_jmlr_volumes, _parse_jmlr_volume_html, _parse_tmlr_html
from paper_withu.sources.neurips_proc import _parse_neurips_proceedings_html
from paper_withu.sources.openreview import (
    DEFAULT_TOKEN_EXPIRES_IN,
    authenticate_openreview,
    create_openreview_client,
    download_openreview_pdfs,
    fetch_openreview_papers,
    get_token_expiration,
    list_openreview_tracks,
)
from paper_withu.sources.pmlr import _parse_pmlr_volume_html, find_pmlr_volume
from paper_withu.sources.usenix import _parse_usenix_sessions_html, resolve_usenix_pdf_url

VALID_PDF_BYTES = b"%PDF-1.7\n" + (b"0" * 2048) + b"\n%%EOF\n"

SAMPLE_PMLR_INDEX = """
<html><body><ul>
  <li><a href="v306">Volume 306</a> Proceedings of ICML 2026</li>
  <li><a href="v292">Volume 292</a> TerraBytes at ICML 2025</li>
  <li><a href="v267">Volume 267</a> Proceedings of ICML 2025</li>
  <li><a href="v336">Volume 336</a> Proceedings of COLT 2026</li>
</ul></body></html>
"""

SAMPLE_PMLR_VOLUME = """
<html><body>
  <div class="paper">
    <p class="title">Conference on Learning Theory 2026: Preface</p>
    <p class="links"><a href="https://example.com/preface.pdf">Download PDF</a></p>
  </div>
  <div class="paper">
    <p class="title">Tight Bounds for Online Learning</p>
    <span class="authors">Alice Smith,&nbsp;Bob Jones</span>
    <p class="links">
      <a href="https://proceedings.mlr.press/v336/smith26a.html">abs</a>
      <a href="https://raw.githubusercontent.com/mlresearch/v336/main/assets/smith26a/smith26a.pdf">Download PDF</a>
      <a href="https://raw.githubusercontent.com/mlresearch/v336/main/assets/smith26a/smith26a-supp.pdf">Supplementary PDF</a>
    </p>
  </div>
</body></html>
"""

SAMPLE_CVF_HTML = """
<html><body><dl>
  <dt class="ptitle"><a href="/content/CVPR2026/html/a.html">Fast 3D Tracking</a></dt>
  <dd>Jane Doe, John Smith</dd>
  <dd>
    [<a href="/content/CVPR2026/papers/Doe_Fast_3D_Tracking_CVPR_2026_paper.pdf">pdf</a>]
    [<a href="/content/CVPR2026/supplemental/Doe_Fast_3D_Tracking_CVPR_2026_supplemental.pdf">supp</a>]
  </dd>
</dl></body></html>
"""

SAMPLE_ECVA_HTML = """
<html><body><dl>
  <dt class="ptitle"><a href="papers/eccv_2024/papers_ECCV/html/00004.php">Machine Unlearning</a></dt>
  <dd>Alice, Bob</dd>
  <dd>
    [<a href="papers/eccv_2024/papers_ECCV/papers/00004.pdf">pdf</a>]
    [<a href="papers/eccv_2024/papers_ECCV/papers/00004-supp.pdf">supplementary material</a>]
  </dd>
  <dt class="ptitle"><a href="papers/eccv_2022/papers_ECCV/html/00001.php">Old Paper</a></dt>
  <dd>Carol</dd>
  <dd>[<a href="papers/eccv_2022/papers_ECCV/papers/00001.pdf">pdf</a>]</dd>
</dl></body></html>
"""

SAMPLE_NEURIPS_HTML = """
<html><body><ul>
  <li>
    <a href="/paper_files/paper/2024/hash/000f947dcaff8fbffcc3f53a1314f358-Abstract-Conference.html">Main Paper</a>
    <i>Alice, Bob</i>
  </li>
  <li>
    <a href="/paper_files/paper/2024/hash/111f947dcaff8fbffcc3f53a1314f358-Abstract-Datasets_and_Benchmarks_Track.html">Benchmark Paper</a>
    <i>Carol</i>
  </li>
</ul></body></html>
"""


class TestRegistry:
    def test_parse_common_aliases_and_two_digit_years(self) -> None:
        q1 = parse_conference("NeurIPS 26")
        assert q1.venue == "neurips"
        assert q1.year == 2026
        assert q1.slug == "neurips_2026"

        q2 = parse_conference("ACM MM 2026")
        assert q2.venue == "acmmm"
        assert q2.year == 2026

        q3 = parse_conference("nips25")
        assert q3.venue == "neurips"
        assert q3.year == 2025

        assert parse_conference("USENIX Security 25").venue == "usenixsecurity"
        assert parse_conference("VLDB 2025").venue == "pvldb"
        assert parse_conference("PETS 2025").venue == "popets"
        assert parse_conference("JMLR 25").venue == "jmlr"
        assert parse_conference("TMLR 2026").venue == "tmlr"
        assert parse_conference("TPAMI 2025").venue == "tpami"
        assert parse_conference("CL 2025").venue == "cl"
        assert parse_conference("MIDL 2026").venue == "midl"

    def test_parse_explicit_openreview_venue_id(self) -> None:
        query = parse_conference("NeurIPS.cc/2026/Conference")
        assert query.venue == "neurips"
        assert query.year == 2026
        assert query.openreview_venue_id == "NeurIPS.cc/2026/Conference"
        assert resolve_source_order(query, has_openreview_auth=False) == ["openreview"]

    def test_parse_invalid_specs_raise(self) -> None:
        with pytest.raises(ValueError):
            parse_conference("")
        with pytest.raises(ValueError):
            parse_conference("UnknownConf 2026")

    def test_source_order_respects_openreview_auth(self) -> None:
        query = ConferenceQuery(venue="neurips", year=2026, raw="NeurIPS 26")
        with_auth = resolve_source_order(query, has_openreview_auth=True)
        without_auth = resolve_source_order(query, has_openreview_auth=False)
        assert with_auth[0] == "openreview"
        assert "openreview" not in without_auth
        assert without_auth == ["neurips_proc", "hf", "catalog"]

        icml_query = ConferenceQuery(venue="icml", year=2026, raw="ICML 26")
        assert resolve_source_order(icml_query, has_openreview_auth=True)[0] == "pmlr"
        assert (
            resolve_source_order(icml_query, has_openreview_auth=True, prefer_tier_metadata=True)[0]
            == "openreview"
        )


class TestHttpUtils:
    def test_load_dotenv_preserves_existing_env(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        env_file = tmp_path / ".env"
        env_file.write_text("OPENREVIEW_USERNAME=from_file\nHF_TOKEN='tok123'\n", encoding="utf-8")
        monkeypatch.setenv("OPENREVIEW_USERNAME", "from_env")
        monkeypatch.delenv("HF_TOKEN", raising=False)

        load_dotenv(env_file)
        assert os.environ["OPENREVIEW_USERNAME"] == "from_env"
        assert os.environ["HF_TOKEN"] == "tok123"

    def test_upsert_dotenv_var_updates_in_place_and_sets_mode(self, tmp_path: Path) -> None:
        env_file = tmp_path / ".env"
        env_file.write_text("# comment\nOPENREVIEW_USERNAME=u\nOPENREVIEW_TOKEN=old\n", encoding="utf-8")

        upsert_dotenv_var("OPENREVIEW_TOKEN", "new_tok", path=env_file)
        assert env_file.read_text(encoding="utf-8") == "# comment\nOPENREVIEW_USERNAME=u\nOPENREVIEW_TOKEN=new_tok\n"
        if os.name != "nt":
            assert (env_file.stat().st_mode & 0o777) == 0o600

        upsert_dotenv_var("HF_TOKEN", "hf_1", path=env_file)
        assert env_file.read_text(encoding="utf-8").endswith("HF_TOKEN=hf_1\n")

    def test_safe_filename_and_normalize_title(self) -> None:
        name = safe_filename("2026.emnlp-main.1", "Attention: Is All You Need?!")
        assert name == "2026_emnlp_main_1_Attention_Is_All_You_Need.pdf"
        assert normalize_title("Attention: Is All You Need?!") == "attention is all you need"

    def test_download_pdf_retries_429_and_writes_atomically(self, tmp_path: Path) -> None:
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "GET"
            assert request.url == httpx.URL("https://papers.example/p1.pdf")
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(200, content=VALID_PDF_BYTES)

        dest = tmp_path / "p1.pdf"

        async def _run() -> None:
            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport) as client:
                await download_pdf_file(client, "https://papers.example/p1.pdf", dest, base_delay=0.0)

        asyncio.run(_run())
        assert attempts["count"] == 2
        assert is_valid_pdf(dest)
        assert not dest.with_suffix(".pdf.part").exists()

    def test_download_pdf_rejects_html_and_cleans_part_file(self, tmp_path: Path) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"<!doctype html><html>challenge</html>")

        dest = tmp_path / "bad.pdf"

        async def _run() -> None:
            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport) as client:
                await download_pdf_file(client, "https://papers.example/bad.pdf", dest, max_retries=0)

        with pytest.raises(ValueError, match="not a valid PDF"):
            asyncio.run(_run())
        assert not dest.exists()
        assert not dest.with_suffix(".pdf.part").exists()


class TestParsers:
    def test_pmlr_volume_lookup_excludes_workshops(self) -> None:
        assert find_pmlr_volume(SAMPLE_PMLR_INDEX, "icml", 2026) == "v306"
        assert find_pmlr_volume(SAMPLE_PMLR_INDEX, "icml", 2025) == "v267"
        assert find_pmlr_volume(SAMPLE_PMLR_INDEX, "colt", 2026) == "v336"

    def test_pmlr_volume_html_skips_preface(self) -> None:
        papers = _parse_pmlr_volume_html(
            SAMPLE_PMLR_VOLUME,
            venue="colt",
            year=2026,
            volume="v336",
            base_url="https://proceedings.mlr.press/v336/",
        )
        assert len(papers) == 1
        assert papers[0].title == "Tight Bounds for Online Learning"
        assert papers[0].authors == ["Alice Smith", "Bob Jones"]
        assert papers[0].pdf_url and papers[0].pdf_url.endswith("smith26a.pdf")
        assert papers[0].supp_url and papers[0].supp_url.endswith("smith26a-supp.pdf")

    def test_cvf_and_ecva_and_neurips_parsers(self) -> None:
        cvf_papers = _parse_cvf_page(
            SAMPLE_CVF_HTML,
            venue="cvpr",
            year=2026,
            base_url="https://openaccess.thecvf.com/CVPR2026?day=all",
        )
        assert len(cvf_papers) == 1
        assert cvf_papers[0].pdf_url == "https://openaccess.thecvf.com/content/CVPR2026/papers/Doe_Fast_3D_Tracking_CVPR_2026_paper.pdf"

        ecva_papers = _parse_ecva_html(SAMPLE_ECVA_HTML, year=2024)
        assert len(ecva_papers) == 1
        assert ecva_papers[0].paper_id == "eccv2024_00004"
        assert ecva_papers[0].supp_url and ecva_papers[0].supp_url.endswith("00004-supp.pdf")

        nips_main = _parse_neurips_proceedings_html(SAMPLE_NEURIPS_HTML, year=2024, all_tracks=False)
        nips_all = _parse_neurips_proceedings_html(SAMPLE_NEURIPS_HTML, year=2024, all_tracks=True)
        assert len(nips_main) == 1
        assert len(nips_all) == 2
        assert nips_main[0].pdf_url == (
            "https://proceedings.neurips.cc/paper_files/paper/2024/file/"
            "000f947dcaff8fbffcc3f53a1314f358-Paper-Conference.pdf"
        )

    def test_hf_link_pagination_and_preprint_resolution(self) -> None:
        header = '<https://huggingface.co/api/datasets/x/tree/main?cursor=abc>; rel="next"'
        assert _extract_next_link(header) == "https://huggingface.co/api/datasets/x/tree/main?cursor=abc"
        assert _extract_next_link(None) is None

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.openalex.org":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": "Exact Match Paper",
                                "best_oa_location": {"pdf_url": "https://arxiv.org/pdf/2601.00001.pdf"},
                            }
                        ]
                    },
                )
            return httpx.Response(404)

        async def _run() -> str | None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await resolve_preprint_pdf_url(client, "Exact Match Paper!")

        assert asyncio.run(_run()) == "https://arxiv.org/pdf/2601.00001.pdf"


class TestOpenReviewBatch:
    def test_fetch_and_batch_download_with_resume_and_fallback(self, tmp_path: Path) -> None:
        fake_notes = [
            SimpleNamespace(
                id="id_a",
                number=1,
                content={
                    "title": {"value": "Paper Alpha"},
                    "authors": {"value": ["Alice"]},
                    "venue": {"value": "NeurIPS 2026 Oral"},
                    "pdf": {"value": "/pdf/id_a.pdf"},
                },
            ),
            SimpleNamespace(
                id="id_b",
                number=2,
                content={
                    "title": {"value": "Paper Beta"},
                    "authors": {"value": ["Bob"]},
                    "venue": {"value": "NeurIPS 2026 Poster"},
                    "pdf": {"value": "/pdf/id_b.pdf"},
                },
            ),
        ]

        class _FakeClient:
            def __init__(self) -> None:
                self.batch_calls: list[list[str]] = []
                self.single_calls: list[str] = []

            def get_all_notes(self, *, content: dict, sort: str) -> list:
                assert content == {"venueid": "NeurIPS.cc/2026/Conference"}
                return fake_notes

            def get_attachment(self, *, field_name: str, id: str | None = None, ids: list[str] | None = None) -> bytes:
                assert field_name == "pdf"
                if ids is not None:
                    self.batch_calls.append(list(ids))
                    return _build_zip({"id_a_pdf.pdf": VALID_PDF_BYTES})
                assert id is not None
                self.single_calls.append(id)
                return VALID_PDF_BYTES

        fake_client = _FakeClient()
        with patch("paper_withu.sources.openreview.create_openreview_client", return_value=fake_client):
            papers = fetch_openreview_papers("neurips", 2026)
            assert len(papers) == 2

            downloaded, skipped, missing, failures = download_openreview_pdfs(papers, tmp_path)
            assert (downloaded, skipped, missing, len(failures)) == (2, 0, 0, 0)
            assert fake_client.batch_calls == [["id_a", "id_b"]]
            assert fake_client.single_calls == ["id_b"]

            downloaded2, skipped2, missing2, failures2 = download_openreview_pdfs(papers, tmp_path, resume=True)
            assert (downloaded2, skipped2, missing2, len(failures2)) == (0, 2, 0, 0)

    def test_authenticate_openreview_saves_token_and_reports_expiry(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        env_file = tmp_path / ".env"
        env_file.write_text("OPENREVIEW_USERNAME=user@example.com\nOPENREVIEW_PASSWORD=secret\n", encoding="utf-8")
        monkeypatch.delenv("OPENREVIEW_USERNAME", raising=False)
        monkeypatch.delenv("OPENREVIEW_PASSWORD", raising=False)
        monkeypatch.delenv("OPENREVIEW_TOKEN", raising=False)

        exp_ts = int(time.time()) + 3600
        minted = _make_jwt(exp_ts)
        captured: dict = {}

        def fake_ctor(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(token=minted)

        with patch("paper_withu.sources.openreview.openreview.api.OpenReviewClient", side_effect=fake_ctor):
            saved_path, expires_at = authenticate_openreview(env_path=env_file)

        assert saved_path == env_file
        assert captured["username"] == "user@example.com"
        assert captured["password"] == "secret"
        assert captured["tokenExpiresIn"] == DEFAULT_TOKEN_EXPIRES_IN
        assert expires_at is not None and int(expires_at.timestamp()) == exp_ts
        assert f"OPENREVIEW_TOKEN={minted}" in env_file.read_text(encoding="utf-8")
        assert os.environ["OPENREVIEW_TOKEN"] == minted

        with pytest.raises(ValueError):
            authenticate_openreview(expires_in=10, env_path=env_file)

    def test_create_client_reuses_valid_token_and_falls_back_when_expired(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        valid_tok = _make_jwt(int(time.time()) + 3600)
        expired_tok = _make_jwt(int(time.time()) - 3600)
        fresh_tok = _make_jwt(int(time.time()) + 7200)
        assert get_token_expiration(valid_tok) is not None

        monkeypatch.setenv("OPENREVIEW_TOKEN", valid_tok)
        monkeypatch.setenv("OPENREVIEW_USERNAME", "user@example.com")
        monkeypatch.setenv("OPENREVIEW_PASSWORD", "secret")

        calls: list[dict] = []

        def fake_ctor(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(token=kwargs.get("token") or fresh_tok)

        with patch("paper_withu.sources.openreview.openreview.api.OpenReviewClient", side_effect=fake_ctor):
            create_openreview_client()
            assert calls[-1]["token"] == valid_tok

            monkeypatch.setenv("OPENREVIEW_TOKEN", expired_tok)
            create_openreview_client()
            assert "username" in calls[-1]
            assert os.environ["OPENREVIEW_TOKEN"] == fresh_tok

            monkeypatch.setenv("OPENREVIEW_TOKEN", expired_tok)
            monkeypatch.delenv("OPENREVIEW_USERNAME")
            monkeypatch.delenv("OPENREVIEW_PASSWORD")
            with pytest.raises(RuntimeError, match="expired"):
                create_openreview_client()

    def test_list_and_pushdown_filter_openreview_tracks(self) -> None:
        groups = [
            SimpleNamespace(id="NeurIPS.cc/2026/Conference", content={"submission_id": {"value": "x"}}),
            SimpleNamespace(id="NeurIPS.cc/2026/Evaluations_and_Datasets_Track", content={"submission_id": {"value": "y"}}),
            SimpleNamespace(id="NeurIPS.cc/2026/Position_Paper_Track", content={"submission_id": {"value": "z"}}),
        ]
        counts = {
            "NeurIPS.cc/2026/Conference": 7895,
            "NeurIPS.cc/2026/Evaluations_and_Datasets_Track": 970,
            "NeurIPS.cc/2026/Position_Paper_Track": 137,
        }
        queried_vids: list[str] = []

        class _FakeClient:
            def get_groups(self, *, prefix: str) -> list:
                assert prefix == "NeurIPS.cc/2026"
                return groups

            def get_notes(self, *, content: dict, limit: int, with_count: bool):
                vid = content["venueid"]
                return [], counts[vid]

            def get_all_notes(self, *, content: dict, sort: str) -> list:
                vid = content["venueid"]
                queried_vids.append(vid)
                return [
                    SimpleNamespace(
                        id="pos_1",
                        number=1,
                        content={
                            "title": {"value": "A Position Paper"},
                            "authors": {"value": ["Alice"]},
                            "venue": {"value": "NeurIPS 2026 Position Paper Track Oral"},
                            "pdf": {"value": "/pdf/pos_1.pdf"},
                        },
                    )
                ]

        with patch("paper_withu.sources.openreview.create_openreview_client", return_value=_FakeClient()):
            track_infos = list_openreview_tracks("neurips", 2026)
            assert [(t.name, t.count) for t in track_infos] == [
                ("Conference", 7895),
                ("Evaluations_and_Datasets_Track", 970),
                ("Position_Paper_Track", 137),
            ]

            papers = fetch_openreview_papers("neurips", 2026, tracks=["position"])
            assert queried_vids == ["NeurIPS.cc/2026/Position_Paper_Track"]
            assert len(papers) == 1
            assert papers[0].track == "Position_Paper_Track"

            with pytest.raises(RuntimeError, match="Available tracks"):
                fetch_openreview_papers("neurips", 2026, tracks=["nonexistent"])

    def test_openreview_enriches_missing_orals_from_virtual_site(self) -> None:
        fake_notes = [
            SimpleNamespace(
                id="id_oral",
                number=1,
                content={
                    "title": {"value": "Unified Scaling"},
                    "authors": {"value": ["Alice"]},
                    "venue": {"value": "COLM 2026"},
                    "pdf": {"value": "/pdf/id_oral.pdf"},
                },
            ),
            SimpleNamespace(
                id="id_poster",
                number=2,
                content={
                    "title": {"value": "Regular Poster"},
                    "authors": {"value": ["Bob"]},
                    "venue": {"value": "COLM 2026"},
                    "pdf": {"value": "/pdf/id_poster.pdf"},
                },
            ),
        ]

        class _FakeClient:
            def get_all_notes(self, *, content: dict, sort: str) -> list:
                return fake_notes

        with (
            patch("paper_withu.sources.openreview.create_openreview_client", return_value=_FakeClient()),
            patch(
                "paper_withu.sources.openreview.load_virtual_site_tier_map",
                return_value=({}, {"unified scaling": "oral"}),
            ),
        ):
            papers = fetch_openreview_papers("colm", 2026)
        assert papers[0].decision == "COLM 2026 oral"
        assert papers[1].decision == "COLM 2026"
        assert [p.paper_id for p in filter_papers_by_tiers(papers, ["top"])] == ["id_oral"]


class TestDownloaderAndCli:
    def test_metadata_only_writes_jsonl_and_manifest(self, tmp_path: Path) -> None:
        sample_papers = [
            PaperRecord(
                paper_id="p1",
                title="Test Paper",
                venue="emnlp",
                year=2026,
                source="acl",
                track="main",
                decision="Accept",
                pdf_url="https://aclanthology.org/2026.emnlp-main.1.pdf",
            )
        ]
        query = ConferenceQuery(venue="emnlp", year=2026, raw="EMNLP 2026")
        with patch("paper_withu.downloader.fetch_conference_papers", return_value=("acl", sample_papers)):
            summary = download_conference(query, output_dir=tmp_path, metadata_only=True)

        assert summary.total_papers == 1
        assert summary.downloaded == 0
        metadata_path = tmp_path / "emnlp_2026" / "metadata.jsonl"
        manifest_path = tmp_path / "emnlp_2026" / "manifest.json"
        assert metadata_path.is_file()
        assert manifest_path.is_file()
        rows = [json.loads(line) for line in metadata_path.read_text(encoding="utf-8").splitlines()]
        assert rows[0]["paper_id"] == "p1"

    def test_cli_flags_use_positive_boolean_optional_action(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "download",
                "NeurIPS 26",
                "--all-tracks",
                "--no-resume",
                "--limit",
                "5",
                "--tier",
                "oral,spotlight",
                "--group-by-decision",
            ]
        )
        assert args.conference == "NeurIPS 26"
        assert args.all_tracks is True
        assert args.resume is False
        assert args.limit == 5
        assert args.tier == ["oral,spotlight"]
        assert args.group_by_decision is True

        auth_args = parser.parse_args(["auth-openreview", "--expires-in", "86400"])
        assert auth_args.command == "auth-openreview"
        assert auth_args.expires_in == 86400

        tracks_args = parser.parse_args(["list-tracks", "NeurIPS 26"])
        assert tracks_args.command == "list-tracks"
        assert tracks_args.conference == "NeurIPS 26"

        combo_args = parser.parse_args(
            ["download", "NeurIPS 26", "--track", "Evaluations_and_Datasets_Track", "--tier", "oral,spotlight"]
        )
        assert combo_args.track == ["Evaluations_and_Datasets_Track"]
        assert combo_args.tier == ["oral,spotlight"]

    def test_track_matching_and_combined_track_tier_download(self, tmp_path: Path) -> None:
        assert parse_tracks(["Conference,position", "conference"]) == ["Conference", "position"]
        available = ["Conference", "Evaluations_and_Datasets_Track", "Position_Paper_Track"]
        assert select_matching_tracks(available, ["position"]) == ["Position_Paper_Track"]
        assert select_matching_tracks(available, ["Conference", "datasets"]) == [
            "Conference",
            "Evaluations_and_Datasets_Track",
        ]

        papers = [
            PaperRecord(paper_id="1", title="Main Oral", venue="neurips", year=2026, source="openreview", track="Conference", decision="NeurIPS 2026 oral", pdf_url="https://x/1.pdf"),
            PaperRecord(paper_id="2", title="Pos Oral", venue="neurips", year=2026, source="openreview", track="Position_Paper_Track", decision="NeurIPS 2026 Position Paper Track Oral", pdf_url="https://x/2.pdf"),
            PaperRecord(paper_id="3", title="Pos Reg", venue="neurips", year=2026, source="openreview", track="Position_Paper_Track", decision="NeurIPS 2026 Position Paper Track", pdf_url="https://x/3.pdf"),
        ]
        assert [p.paper_id for p in filter_papers_by_tracks(papers, ["position"])] == ["2", "3"]

        query = ConferenceQuery(venue="neurips", year=2026, raw="NeurIPS 26")
        with patch("paper_withu.downloader.fetch_conference_papers", return_value=("openreview", papers[1:])):
            summary = download_conference(
                query,
                output_dir=tmp_path,
                metadata_only=True,
                tracks=["Position_Paper_Track"],
                tiers=["oral"],
            )
        assert summary.total_papers == 1
        assert summary.track_filter == ["Position_Paper_Track"]
        assert summary.tiers == ["oral"]
        manifest = json.loads((tmp_path / "neurips_2026" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["track_filter"] == ["Position_Paper_Track"]
        assert manifest["tiers"] == ["oral"]

    def test_tier_filtering_presets_awards_and_custom_keywords(self, tmp_path: Path) -> None:
        assert parse_tiers(["top"]) == ["oral", "spotlight", "highlight", "award"]
        assert parse_tiers(["oral,spotlight", "oral"]) == ["oral", "spotlight"]

        papers = [
            PaperRecord(paper_id="1", title="A", venue="neurips", year=2026, source="openreview", decision="NeurIPS 2026 oral", pdf_url="https://x/1.pdf"),
            PaperRecord(paper_id="2", title="B", venue="neurips", year=2026, source="openreview", decision="NeurIPS 2026 spotlight", pdf_url="https://x/2.pdf"),
            PaperRecord(paper_id="3", title="C", venue="neurips", year=2026, source="openreview", decision="NeurIPS 2026 poster", pdf_url="https://x/3.pdf"),
            PaperRecord(paper_id="4", title="D", venue="emnlp", year=2026, source="acl", decision="Accept", awards=["Best Paper Award"], pdf_url="https://x/4.pdf"),
        ]
        assert [p.paper_id for p in filter_papers_by_tiers(papers, ["oral", "spotlight"])] == ["1", "2"]
        assert [p.paper_id for p in filter_papers_by_tiers(papers, ["top"])] == ["1", "2", "4"]
        assert [p.paper_id for p in filter_papers_by_tiers(papers, ["best paper"])] == ["4"]
        assert matches_tiers(papers[0], ["oral"])
        assert not matches_tiers(papers[2], ["top"])

        query = ConferenceQuery(venue="neurips", year=2026, raw="NeurIPS 26")
        with patch("paper_withu.downloader.fetch_conference_papers", return_value=("openreview", papers[:3])):
            summary = download_conference(query, output_dir=tmp_path, metadata_only=True, tiers="oral,spotlight")
            assert summary.total_papers == 2
            assert summary.tiers == ["oral", "spotlight"]
            manifest = json.loads((tmp_path / "neurips_2026" / "manifest.json").read_text(encoding="utf-8"))
            assert manifest["tiers"] == ["oral", "spotlight"]

            with pytest.raises(RuntimeError, match="No papers matched tier filter"):
                download_conference(query, output_dir=tmp_path, metadata_only=True, tiers="highlight")

    def test_cli_removes_ui_subcommand_and_exposes_help(self, capsys: pytest.CaptureFixture[str]) -> None:
        parser = build_parser()
        help_text = parser.format_help()
        assert "OpenReview" in help_text
        assert "Exit codes:" in help_text
        assert "ui" not in parser.format_usage()
        with pytest.raises(SystemExit):
            parser.parse_args(["ui"])
        capsys.readouterr()

    def test_tmlr_requires_openreview_auth_or_fallback(self, tmp_path: Path) -> None:
        tmlr_papers = [
            PaperRecord(
                paper_id="abc123",
                title="Sample TMLR Paper",
                venue="tmlr",
                year=2026,
                source="jmlr",
                track="journal",
                decision="Accept",
                pdf_url="https://openreview.net/pdf?id=abc123",
                openreview_id="abc123",
            )
        ]
        query = ConferenceQuery(venue="tmlr", year=2026, raw="TMLR 2026")
        with (
            patch("paper_withu.downloader.fetch_conference_papers", return_value=("jmlr", tmlr_papers)),
            patch("paper_withu.downloader.has_openreview_credentials", return_value=False),
        ):
            with pytest.raises(RuntimeError, match="TMLR PDFs are hosted on OpenReview"):
                download_conference(query, output_dir=tmp_path, metadata_only=False)
            assert (tmp_path / "tmlr_2026" / "metadata.jsonl").is_file()

        with (
            patch("paper_withu.downloader.fetch_conference_papers", return_value=("jmlr", tmlr_papers)),
            patch("paper_withu.downloader.has_openreview_credentials", return_value=True),
            patch(
                "paper_withu.downloader.download_openreview_pdfs",
                return_value=(1, 0, 0, []),
            ) as mock_or_dl,
        ):
            summary = download_conference(query, output_dir=tmp_path, metadata_only=False)
            assert summary.downloaded == 1
            mock_or_dl.assert_called_once()


class TestExpandedCsAdapters:
    def test_jmlr_and_tmlr_parsers(self) -> None:
        jmlr_idx = """
        <html><body>
          <p><a href="v26">Volume 26</a> (January 2025 - Present)</p>
          <p><a href="v25">Volume 25</a> (January 2024 - December 2024)</p>
        </body></html>
        """
        assert _find_jmlr_volumes(jmlr_idx, 2025) == ["v26"]
        assert _find_jmlr_volumes(jmlr_idx, 2026) == ["v26"]
        assert _find_jmlr_volumes(jmlr_idx, 2024) == ["v25"]

        jmlr_vol = """
        <html><body>
          <dl>
            <dt>Paper 2025</dt>
            <dd><b><i>Alice, Bob</i></b>; (1):1-20, 2025.
            [<a href="/papers/v26/24-0001.html">abs</a>][<a href="/papers/volume26/24-0001/24-0001.pdf">pdf</a>]</dd>
          </dl>
          <dl>
            <dt>Paper 2026</dt>
            <dd><b><i>Carol</i></b>; (2):1-10, 2026.
            [<a href="/papers/volume26/25-0002/25-0002.pdf">pdf</a>]</dd>
          </dl>
        </body></html>
        """
        papers_2025 = _parse_jmlr_volume_html(
            jmlr_vol,
            year=2025,
            volume="v26",
            base_url="https://www.jmlr.org/papers/v26/",
        )
        assert [p.title for p in papers_2025] == ["Paper 2025"]
        assert papers_2025[0].authors == ["Alice", "Bob"]
        assert papers_2025[0].pdf_url == "https://www.jmlr.org/papers/volume26/24-0001/24-0001.pdf"

        tmlr_html = """
        <html><body><ul>
          <li class="item featured">
            <h4><a class="paper-data-bs-title" href="https://openreview.net/pdf?id=or123"><b>Neural Proofs</b></a></h4>
            <p><i>Alice, Bob</i>, March 2026 [<a href="https://openreview.net/forum?id=or123">openreview</a>]</p>
          </li>
          <li class="item nocertificate">
            <h4><a class="paper-data-bs-title" href="https://openreview.net/pdf?id=or456"><b>Older Work</b></a></h4>
            <p><i>Carol</i>, May 2025</p>
          </li>
        </ul></body></html>
        """
        tmlr_2026 = _parse_tmlr_html(tmlr_html, year=2026)
        assert len(tmlr_2026) == 1
        assert tmlr_2026[0].openreview_id == "or123"
        assert tmlr_2026[0].awards == ["featured"]

    def test_ijcai_parser(self) -> None:
        html = """
        <html><body>
          <h3>Main Track</h3>
          <div class="paper_wrapper">
            <a class="title" href="/proceedings/2025/1">Planning Fast</a>
            <div class="authors"><a href="/a">Alice</a>, <a href="/b">Bob</a></div>
            <div class="details">Pages 1-9 · <a href="https://doi.org/10.24963/ijcai.2025/1">doi:10.24963/ijcai.2025/1</a></div>
            <a class="button" href="/proceedings/2025/0001.pdf">PDF</a>
          </div>
        </body></html>
        """
        papers = _parse_ijcai_html(html, year=2025, base_url="https://www.ijcai.org/proceedings/2025/")
        assert len(papers) == 1
        assert papers[0].track == "Main Track"
        assert papers[0].pdf_url == "https://www.ijcai.org/proceedings/2025/0001.pdf"
        assert papers[0].extra["doi"] == "10.24963/ijcai.2025/1"

    def test_usenix_parser_and_pdf_resolver(self) -> None:
        sessions = """
        <html><body>
          <article class="node-paper">
            <h2><a href="/conference/osdi25/presentation/smith">Fast Kernel</a></h2>
            <div class="field-name-field-paper-people-text">
              <p>Alice Smith and Bob Jones, <em>MIT;</em> Carol Lee, <em>CMU</em><br/>
              <strong><em>Awarded Best Paper!</em></strong></p>
            </div>
          </article>
        </body></html>
        """
        papers = _parse_usenix_sessions_html(
            sessions,
            venue="osdi",
            year=2025,
            base_url="https://www.usenix.org/conference/osdi25/technical-sessions",
        )
        assert len(papers) == 1
        assert papers[0].authors == ["Alice Smith", "Bob Jones", "Carol Lee"]
        assert papers[0].awards == ["Awarded Best Paper"]
        assert papers[0].extra["resolve_url"] == "https://www.usenix.org/conference/osdi25/presentation/smith"

        def handler(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == "https://www.usenix.org/conference/osdi25/presentation/smith"
            return httpx.Response(
                200,
                text='<head><meta name="citation_pdf_url" content="https://www.usenix.org/system/files/osdi25-smith.pdf"></head>',
            )

        async def _run() -> str | None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await resolve_usenix_pdf_url(client, "https://www.usenix.org/conference/osdi25/presentation/smith")

        assert asyncio.run(_run()) == "https://www.usenix.org/system/files/osdi25-smith.pdf"

    def test_cs_proceedings_parsers_and_ndss_resolver(self) -> None:
        pvldb_html = (
            '<script>data={"papers":[{"Author Names":"Alice and Bob","Paper ID":"vol18/FrontMatterVol18No1",'
            '"Paper Title":"Front Matter","Abstract":""},{"Author Names":"Alice, Bob",'
            '"Paper ID":"vol18/p1-alice","Paper Title":"Fast Joins","Abstract":"Great."}]}</script>'
        )
        pvldb = _parse_pvldb_html(pvldb_html, year=2025, volume=18)
        assert len(pvldb) == 1
        assert pvldb[0].pdf_url == "https://www.vldb.org/pvldb/vol18/p1-alice.pdf"

        rss_html = (
            '<table><tr><td><a href="p001.html">Dexterous Grasping</a><br/><i>Alice, Bob</i></td>'
            '<td><a href="p001.pdf">PDF</a></td></tr></table>'
        )
        rss = _parse_rss_html(rss_html, year=2025, volume=21, base_url="https://www.roboticsproceedings.org/rss21/index.html")
        assert len(rss) == 1
        assert rss[0].pdf_url == "https://www.roboticsproceedings.org/rss21/p001.pdf"

        popets_html = (
            '<ul><li><b><a href="popets-2025-0001.pdf">Editors\' Introduction</a></b><i>Ed</i></li>'
            '<li><b><a href="popets-2025-0002.php">Private Stats</a></b> [<a href="popets-2025-0002.pdf">PDF</a>]'
            '<i>Alice (MIT), Bob (CMU)</i></li></ul>'
        )
        popets = _parse_popets_html(popets_html, year=2025, base_url="https://petsymposium.org/popets/2025/")
        assert len(popets) == 1
        assert popets[0].authors == ["Alice", "Bob"]

        ndss_html = (
            '<div class="pt-cv-content-item" data-pid="19983"><h2 class="pt-cv-title">'
            '<a href="https://www.ndss-symposium.org/ndss-paper/foo/">Zero Trust</a></h2>'
            '<div class="pt-cv-ctf-display_authors">Alice (MIT), Bob</div></div>'
        )
        ndss = _parse_ndss_html(ndss_html, year=2025, base_url="https://www.ndss-symposium.org/ndss2025/accepted-papers/")
        assert len(ndss) == 1
        assert ndss[0].paper_id == "ndss2025_19983"
        assert ndss[0].extra["resolve_url"] == "https://www.ndss-symposium.org/ndss-paper/foo/"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                text='<a href="https://www.ndss-symposium.org/wp-content/uploads/2025-1-slides.pdf">Slides</a>'
                '<a href="https://www.ndss-symposium.org/wp-content/uploads/2025-1-paper.pdf">Paper</a>',
            )

        async def _run() -> str | None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await resolve_ndss_pdf_url(client, "https://www.ndss-symposium.org/ndss-paper/foo/")

        assert asyncio.run(_run()) == "https://www.ndss-symposium.org/wp-content/uploads/2025-1-paper.pdf"

    def test_crossref_fetches_metadata_and_oa_pdf_links(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CROSSREF_MAILTO", "test@example.com")
        captured: dict = {}

        class _FakeResponse:
            status_code = 200

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {
                    "message": {
                        "items": [
                            {
                                "title": ["Reasoning Models"],
                                "DOI": "10.1613/jair.1.10000",
                                "author": [{"given": "Alice", "family": "Smith"}],
                                "volume": "82",
                                "abstract": "<jats:p>Clean <b>abstract</b>.</jats:p>",
                                "link": [
                                    {
                                        "URL": "https://jair.org/index.php/jair/article/download/10000/1",
                                        "content-type": "application/pdf",
                                    }
                                ],
                            }
                        ]
                    }
                }

        class _FakeSyncClient:
            def __init__(self, **kwargs) -> None:
                captured["headers"] = kwargs.get("headers")

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                return None

            def get(self, url: str, params: dict | None = None):
                captured["url"] = url
                captured["params"] = params
                return _FakeResponse()

        with patch("paper_withu.sources.crossref.build_sync_client", side_effect=_FakeSyncClient):
            papers = fetch_crossref_papers("jair", 2025, rows=10, max_pages=1)

        assert captured["url"] == "https://api.crossref.org/journals/1076-9757/works"
        assert "mailto:test@example.com" in captured["headers"]["User-Agent"]
        assert "type:journal-article" in captured["params"]["filter"]
        assert len(papers) == 1
        assert papers[0].authors == ["Alice Smith"]
        assert papers[0].abstract == "Clean abstract."
        assert papers[0].pdf_url == "https://jair.org/index.php/jair/article/download/10000/1"

    def test_pmlr_matches_new_conferences(self) -> None:
        html = """
        <html><body><ul>
          <li><a href="v315">Volume 315</a> Proceedings of MIDL 2026</li>
          <li><a href="v333">Volume 333</a> Proceedings of CHIL 2026</li>
          <li><a href="v331">Volume 331</a> Proceedings of L4DC 2026</li>
          <li><a href="v328">Volume 328</a> Proceedings of CPAL 2026</li>
          <li><a href="v293">Volume 293</a> Proceedings of AutoML 2025</li>
        </ul></body></html>
        """
        assert find_pmlr_volume(html, "midl", 2026) == "v315"
        assert find_pmlr_volume(html, "chil", 2026) == "v333"
        assert find_pmlr_volume(html, "l4dc", 2026) == "v331"
        assert find_pmlr_volume(html, "cpal", 2026) == "v328"
        assert find_pmlr_volume(html, "automl", 2025) == "v293"


def _make_jwt(exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


def _build_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()
