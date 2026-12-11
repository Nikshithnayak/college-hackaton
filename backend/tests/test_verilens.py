"""Automated tests for VeriLens forensics, SSRF checks, verdict scoring, proof cards, and API."""

from __future__ import annotations

import shutil
import subprocess
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import create_app
from app.schemas.analysis import (
    AudioForensicsInfo,
    ClaimAnalysisInfo,
    GroundedSource,
    ProvenanceInfo,
    VisualForensicsInfo,
)
from app.services.forensics.av_sync import analyze_av_mouth_sync
from app.services.forensics.provenance import check_creation_vs_claim_date, inspect_provenance
from app.services.forensics.visual_signals import (
    generate_ela_artifact,
    generate_fft_artifact,
    save_aligned_preview,
)
from app.services.media.ingestor import (
    MediaIngestionError,
    detect_media_type,
    extract_audio_wav,
    extract_video_keyframes,
    probe_media,
    validate_public_url,
)
from app.services.reports.proof_card import generate_proof_card_png
from app.services.forensics.stress_test import run_forward_stress_test
from app.services.scoring.verdict_engine import (
    build_provenance_chain,
    compute_verdict_with_grounded_score,
    evaluate_calibrated_case,
)


def test_ssrf_blocks_private_and_loopback_urls() -> None:
    for bad in (
        "http://127.0.0.1:8000/api/health",
        "http://localhost:3000/test.jpg",
        "http://192.168.1.50/secret.png",
        "http://169.254.169.254/latest/meta-data/",
        "ftp://example.com/file.jpg",
    ):
        with pytest.raises(MediaIngestionError):
            validate_public_url(bad)

    assert validate_public_url("https://8.8.8.8/image.jpg") == "https://8.8.8.8/image.jpg"

    import ipaddress
    from app.services.media.ingestor import _is_blocked_ip

    assert _is_blocked_ip(ipaddress.ip_address("64:ff9b::7f00:1")) is True
    assert _is_blocked_ip(ipaddress.ip_address("64:ff9b::ac42:e3")) is False


def test_ela_fft_and_provenance(tmp_path: Path) -> None:
    img_path = tmp_path / "sample.jpg"
    img = Image.new("RGB", (320, 240), (45, 75, 110))
    draw = ImageDraw.Draw(img)
    draw.rectangle([90, 60, 220, 180], fill=(230, 230, 230))
    img.save(img_path, format="JPEG", quality=92)

    preview = save_aligned_preview(img_path, tmp_path / "preview.jpg")
    ela_score = generate_ela_artifact(preview, tmp_path / "ela.png")
    fft_score = generate_fft_artifact(preview, tmp_path / "fft.png")

    assert preview.exists()
    assert (tmp_path / "ela.png").exists() and (tmp_path / "ela.png").stat().st_size > 100
    assert (tmp_path / "fft.png").exists() and (tmp_path / "fft.png").stat().st_size > 100
    assert 0.0 <= ela_score <= 100.0
    assert 0.0 <= fft_score <= 100.0

    prov, receipts = inspect_provenance(img_path, "image", None)
    assert prov.c2pa_status == "absent"
    assert any(r.id == "R-C2PA" for r in receipts)

    dated_prov = ProvenanceInfo(exif_summary={"DateTimeOriginal": "2021:07:14 08:30:00"})
    date_rcpt, date_risk = check_creation_vs_claim_date(dated_prov, "Breaking flood happening today in 2026!")
    assert date_rcpt is not None and date_rcpt.id == "R-DATE"
    assert date_risk >= 70.0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_ffmpeg_video_and_silent_decomposition(tmp_path: Path) -> None:
    av_mp4 = tmp_path / "clip_av.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2.5:size=320x240:rate=15",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5",
            "-c:v", "libx264", "-c:a", "aac", "-shortest",
            str(av_mp4),
        ],
        check=True,
        capture_output=True,
    )

    assert detect_media_type(av_mp4) == "video"
    meta = probe_media(av_mp4)
    assert meta["has_video"] is True
    assert meta["has_audio"] is True

    frames = extract_video_keyframes(av_mp4, tmp_path / "frames", max_frames=4)
    assert len(frames) >= 2
    wav_out = tmp_path / "track.wav"
    assert extract_audio_wav(av_mp4, wav_out) is True
    assert wav_out.exists()
    sync_rcpt, sync_risk = analyze_av_mouth_sync(frames, wav_out)
    assert sync_rcpt is None and sync_risk == 0.0

    silent_mp4 = tmp_path / "clip_silent.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2.0:size=320x240:rate=15",
            "-c:v", "libx264", "-an",
            str(silent_mp4),
        ],
        check=True,
        capture_output=True,
    )
    silent_meta = probe_media(silent_mp4)
    assert silent_meta["has_video"] is True
    assert silent_meta["has_audio"] is False


def test_two_axis_verdict_matrix_quadrants() -> None:
    clean_prov = ProvenanceInfo()
    low_vis = VisualForensicsInfo(analyzed=True, ml_fake_probability=0.08, ela_anomaly_score=10.0, fft_anomaly_score=10.0)
    high_vis = VisualForensicsInfo(analyzed=True, ml_fake_probability=0.91, ela_anomaly_score=65.0, fft_anomaly_score=55.0)
    empty_aud = AudioForensicsInfo()

    safe_claims = ClaimAnalysisInfo(
        analyzed=True,
        sources=[GroundedSource(title="Verified", url="https://example.org", rating="True", source_kind="factcheck_api")],
        cross_modal_risk_score=5.0,
    )
    false_claims = ClaimAnalysisInfo(
        analyzed=True,
        sources=[GroundedSource(title="Debunked", url="https://example.org", rating="False", source_kind="factcheck_api")],
        cross_modal_risk_score=85.0,
    )

    # 1. Verified Authentic
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=low_vis, audio=empty_aud,
        claims=safe_claims, grounded_claim_score=12.0, grounded_verdict="supported"
    )
    assert lbl == "Verified Authentic"
    assert m is not None and m < 40 and c is not None and c < 36

    # 2. Synthetic / Deepfake
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=high_vis, audio=empty_aud,
        claims=safe_claims, grounded_claim_score=15.0, grounded_verdict="supported"
    )
    assert lbl == "Synthetic / Deepfake"

    # 3. Out-of-Context / Cheapfake
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=low_vis, audio=empty_aud,
        claims=false_claims, grounded_claim_score=88.0, grounded_verdict="out_of_context"
    )
    assert lbl == "Out-of-Context / Cheapfake"

    # 4. Compound Misinformation
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=high_vis, audio=empty_aud,
        claims=false_claims, grounded_claim_score=90.0, grounded_verdict="contradicted"
    )
    assert lbl == "Compound Misinformation"

    # 5. Real media + claim present but unverified -> NEVER label Verified Authentic
    unverified_claims = ClaimAnalysisInfo(analyzed=True, extracted_claims=["Unverified breaking claim"])
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=low_vis, audio=empty_aud,
        claims=unverified_claims, grounded_claim_score=None, grounded_verdict="inconclusive"
    )
    assert lbl == "Unverified / Inconclusive"

    # 6. FactCheck.org headline match using journalistic wording ("Overstate") -> Out-of-Context / Cheapfake
    fc_rss_claims = ClaimAnalysisInfo(
        analyzed=True,
        extracted_claims=["Officials claim huge decline"],
        sources=[
            GroundedSource(
                title="Officials Overstate Role in Drug-Death Decline",
                url="https://factcheck.org/example",
                publisher="FactCheck.org",
                source_kind="rss",
            )
        ],
    )
    lbl, m, c, _ = compute_verdict_with_grounded_score(
        media_type="image", provenance=clean_prov, visual=low_vis, audio=empty_aud,
        claims=fc_rss_claims, grounded_claim_score=None, grounded_verdict=None
    )
    assert lbl == "Out-of-Context / Cheapfake"
    assert c is not None and c >= 80.0

    # 7. Calibrated Abstention on Signal Disagreement
    disagree_vis = VisualForensicsInfo(analyzed=True, ml_fake_probability=0.92, ela_anomaly_score=4.0, fft_anomaly_score=5.0)
    cal = evaluate_calibrated_case(
        media_type="image", source_type="upload", provenance=clean_prov,
        visual=disagree_vis, audio=empty_aud, claims=ClaimAnalysisInfo(),
    )
    assert cal.verdict_stamp == "INSUFFICIENT EVIDENCE"
    assert cal.signal_agreement < 48.0
    assert len(cal.provenance_chain) == 4
    assert len(cal.counterfactuals) >= 1


def test_real_recompression_stress_test_hops(tmp_path: Path) -> None:
    import app.core.config as cfg_mod
    from app.services.ml.model_registry import VisionInferenceResult

    rep_id = "stress-unit-01"
    rep_dir = tmp_path / "artifacts" / rep_id
    rep_dir.mkdir(parents=True)
    src = rep_dir / "source_media.jpg"
    img = Image.new("RGB", (1400, 900), (60, 100, 140))
    draw = ImageDraw.Draw(img)
    draw.rectangle([200, 200, 700, 650], fill=(240, 210, 180))
    img.save(src, format="JPEG", quality=95)

    class StubRegistry:
        def analyze_image(self, aligned_path: Path, out_saliency_path=None) -> VisionInferenceResult:
            return VisionInferenceResult(fake_probability=0.72, model_used="stub", saliency_written=False)

    settings = cfg_mod.Settings()
    cfg_mod.DEFAULT_STORAGE_DIR = tmp_path
    report_dict = {
        "id": rep_id,
        "media_type": "image",
        "media_meta_summary": "image · 1400×900",
        "provenance": ProvenanceInfo().model_dump(),
        "claims": ClaimAnalysisInfo().model_dump(),
        "verdict": {
            "verdict_stamp": "MANIPULATION INDICATED",
            "stamp_tone": "red",
            "evidence_sufficiency": 62.0,
            "signal_agreement": 78.0,
            "provenance_integrity": 18.0,
            "signal_matrix": [{"name": "Visual artifacts", "score": 0.72, "reading": "flag"}],
        },
    }
    hops = run_forward_stress_test(report_dict=report_dict, settings=settings, registry=StubRegistry())  # type: ignore[arg-type]
    assert [h.hop for h in hops] == [0, 1, 2, 3]
    assert (rep_dir / "stress_test" / "hop_3" / "forwarded.jpg").exists()


def test_proof_card_png_dimensions(tmp_path: Path) -> None:
    thumb = tmp_path / "thumb.jpg"
    Image.new("RGB", (400, 300), (20, 120, 180)).save(thumb)
    fake_report = {
        "id": "abc12345",
        "sha256_hash": "0123456789abcdef0123456789abcdef",
        "report_url": "http://localhost:3000/report/abc12345",
        "verdict": {
            "verdict_label": "Out-of-Context / Cheapfake",
            "media_authenticity_score": 14.2,
            "claim_veracity_score": 86.5,
            "plain_english_summary": "The image is unmanipulated, but comes from a 2021 flood event rather than today.",
        },
        "receipts": [
            {"id": "R-VIS", "title": "Vision Deepfake Classifier", "metric_value": "8.0% fake"},
            {"id": "R-XMOD", "title": "Cross-Modal Consistency", "metric_value": "85/100 mismatch"},
        ],
    }
    png_bytes = generate_proof_card_png(fake_report, preview_path=thumb)
    assert png_bytes.startswith(b"\x89PNG")
    with Image.open(BytesIO(png_bytes)) as rendered:
        assert rendered.size == (1200, 630)


def test_api_health_and_radar_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.config as cfg_mod

    monkeypatch.setattr(cfg_mod, "DEFAULT_STORAGE_DIR", tmp_path)
    cfg_mod.get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        app.state.db.upsert_radar_items([
            {
                "id": "rad-1",
                "external_url": "https://example.org/factcheck-1",
                "publisher": "TestChecker",
                "source_kind": "rss",
                "title": "Sample Viral Claim Check",
                "claim_text": "Claimed photo from 2026 actually taken in 2019",
                "rating_raw": "False",
                "threat_category": "Out-of-Context Media",
                "thumbnail_url": None,
                "published_at": "2026-12-10T00:00:00Z",
            }
        ])
        radar_resp = client.get("/api/radar?category=Out-of-Context%20Media")
        assert radar_resp.status_code == 200
        assert len(radar_resp.json()) == 1
        assert radar_resp.json()[0]["id"] == "rad-1"

        # Wait briefly if initial background radar thread started
        time.sleep(0.2)
    cfg_mod.get_settings.cache_clear()


def test_ledger_dhash_fts5_and_tamper_detection(tmp_path: Path) -> None:
    from app.db.database import Database
    from app.services.forensics.visual_signals import compute_dhash_hex

    db = Database(tmp_path / "ledger_test.db")

    rep1 = {
        "id": "case-a1",
        "created_at": "2026-12-10T10:00:00+00:00",
        "source_type": "upload",
        "media_type": "image",
        "input_caption": "Flood photo claimed to show Mumbai bridges collapsed",
        "input_url": "https://example.com/post/1",
        "sha256_hash": "aaa111",
        "verdict": {
            "verdict_label": "Out-of-Context / Cheapfake",
            "verdict_stamp": "AUTHENTIC MEDIA · FALSE CONTEXT",
            "media_authenticity_score": 18.0,
            "claim_veracity_score": 88.0,
            "confidence": 85.0,
        },
        "claims": {"ocr_text": "MUMBAI BRIDGE SHOCKING"},
        "audio": {},
    }
    rep2 = {
        "id": "case-b2",
        "created_at": "2026-12-10T10:05:00+00:00",
        "source_type": "upload",
        "media_type": "text",
        "input_caption": "Vaccine microchip telemetry claim debunked",
        "input_url": None,
        "sha256_hash": "bbb222",
        "verdict": {
            "verdict_label": "Out-of-Context / Cheapfake",
            "verdict_stamp": "REFUTED",
            "media_authenticity_score": None,
            "claim_veracity_score": 92.0,
            "confidence": 90.0,
        },
        "claims": {},
        "audio": {},
    }
    db.save_report(rep1)
    db.save_report(rep2)

    # FTS5 keyword & verdict filtering
    fts_hits = db.list_reports(query="mumbai")
    assert len(fts_hits) == 1 and fts_hits[0]["id"] == "case-a1"

    verdict_hits = db.list_reports(verdict="REFUTED")
    assert len(verdict_hits) == 1 and verdict_hits[0]["id"] == "case-b2"

    # dHash near-duplicate survival after JPEG re-compression + resizing
    orig_p = tmp_path / "orig.png"
    img = Image.new("RGB", (600, 400), (35, 80, 120))
    draw = ImageDraw.Draw(img)
    draw.rectangle([80, 60, 260, 260], fill=(240, 210, 90))
    draw.ellipse([320, 100, 520, 320], fill=(210, 65, 65))
    img.save(orig_p)
    h1 = compute_dhash_hex(orig_p)
    assert h1 and len(h1) == 16
    db.save_fingerprints("case-a1", [(0, h1)])

    recomp_p = tmp_path / "forwarded.jpg"
    img.resize((360, 240), Image.Resampling.LANCZOS).save(recomp_p, format="JPEG", quality=52)
    h2 = compute_dhash_hex(recomp_p)
    assert h2 is not None
    dups = db.find_near_duplicates(h2, max_distance=8, exclude_report_id="new-case")
    assert len(dups) == 1 and dups[0]["report_id"] == "case-a1"
    assert dups[0]["hamming_distance"] <= 4

    # Ledger chain verification + tamper detection
    integrity = db.verify_ledger_integrity()
    assert integrity["valid"] is True and integrity["checked_entries"] == 2

    with db.connect() as conn:
        conn.execute("UPDATE ledger_entries SET verdict_stamp = 'SUPPORTED' WHERE report_id = 'case-a1'")
    broken = db.verify_ledger_integrity()
    assert broken["valid"] is False and broken["broken_at_seq"] == 1


def test_offline_ocr_comparator_and_pdf_dossier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.config as cfg_mod
    from app.services.forensics.comparator import compare_two_images
    from app.services.forensics.ocr_extractor import extract_ocr_text_local
    from app.services.ml.model_registry import VisionInferenceResult
    from app.services.reports.dossier_pdf import generate_casefile_pdf

    meme_path = tmp_path / "meme.png"
    im = Image.new("RGB", (640, 220), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 20, 620, 200], outline=(20, 20, 20), width=4)
    draw.text((48, 80), "URGENT VIRAL CLAIM 2026 TEST", fill=(0, 0, 0))
    im.save(meme_path)

    ocr_txt = extract_ocr_text_local([meme_path])
    assert ocr_txt is not None and "URGENT" in ocr_txt.upper()

    # Side-by-side image diff (modified rectangle copy)
    copy_b_path = tmp_path / "edited.jpg"
    im_b = im.copy()
    ImageDraw.Draw(im_b).rectangle([420, 40, 580, 180], fill=(220, 40, 40))
    im_b.save(copy_b_path, format="JPEG", quality=88)

    class StubRegistry:
        def analyze_image(self, aligned_path: Path, out_saliency_path=None) -> VisionInferenceResult:
            return VisionInferenceResult(fake_probability=0.22, model_used="stub", saliency_written=False)

    monkeypatch.setattr(cfg_mod, "DEFAULT_STORAGE_DIR", tmp_path)
    cfg_mod.get_settings.cache_clear()
    settings = cfg_mod.Settings()
    cmp_res = compare_two_images(
        compare_id="cmp01",
        file_a=meme_path,
        file_b=copy_b_path,
        file_a_name="meme.png",
        file_b_name="edited.jpg",
        settings=settings,
        registry=StubRegistry(),  # type: ignore[arg-type]
    )
    assert 0.5 < cmp_res.ssim_score < 0.99
    assert cmp_res.changed_area_pct > 5.0
    assert (tmp_path / "artifacts" / "cmp_cmp01" / "diff.png").exists()

    # PDF Casefile Dossier output
    pdf_bytes = generate_casefile_pdf(
        {
            "id": "pdf-unit-1",
            "created_at": "2026-12-10T10:00:00Z",
            "source_type": "upload",
            "media_type": "image",
            "media_meta_summary": "image · 640×220",
            "sha256_hash": "deadbeef1234",
            "input_caption": "Forwarded fake alert with smart quotes — test",
            "ledger_proof": {"seq": 1, "entry_hash": "abcdef987654", "prev_hash": "GENESIS_0000"},
            "verdict": {
                "verdict_label": "Out-of-Context / Cheapfake",
                "verdict_stamp": "REFUTED",
                "stamp_tone": "red",
                "evidence_sufficiency": 76.0,
                "signal_agreement": 84.0,
                "provenance_integrity": 20.0,
                "plain_english_summary": "Contradicted by independent records.",
                "signal_matrix": [{"name": "Visual artifacts", "score": 0.22, "reading": "quiet"}],
                "provenance_chain": [{"stage": "Capture", "status": "no", "detail": "unknown"}],
                "counterfactuals": ["Signed camera C2PA file would settle provenance."],
            },
            "receipts": [{"id": "R-OCR", "title": "OCR Text", "explanation": ocr_txt, "metric_value": "28 chars"}],
            "claims": {"sources": [{"title": "Fact Check", "url": "https://example.org", "publisher": "Snopes"}]},
        },
        preview_path=meme_path,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    cfg_mod.get_settings.cache_clear()


def test_agent_reach_scraper_router_and_doctor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.config as cfg_mod
    from app.services.scraping.scraper_router import (
        classify_url_platform,
        get_scraper_doctor_report,
    )

    assert classify_url_platform("https://x.com/jack/status/20") == "x"
    assert classify_url_platform("https://twitter.com/OpenAI/status/123") == "x"
    assert classify_url_platform("https://www.youtube.com/watch?v=jNQXAC9IVRw") == "youtube"
    assert classify_url_platform("https://youtu.be/jNQXAC9IVRw") == "youtube"
    assert classify_url_platform("https://www.reddit.com/r/news/comments/abc/") == "reddit"
    assert classify_url_platform("https://reuters.com/world/story") == "web"

    monkeypatch.setattr(cfg_mod, "DEFAULT_STORAGE_DIR", tmp_path)
    cfg_mod.get_settings.cache_clear()
    settings = cfg_mod.Settings()
    doc = get_scraper_doctor_report(settings, run_live_probe=False)
    assert doc["agent_reach_version"]
    channel_ids = {c["channel"] for c in doc["channels"]}
    assert {"web_jina", "exa_search", "youtube", "reddit", "x_twitter"}.issubset(channel_ids)

    # Social Reddit/Exa GroundedSources must NOT inflate claim_veracity_score as fact-checker debunks
    cal = evaluate_calibrated_case(
        media_type="text",
        source_type="url",
        provenance=ProvenanceInfo(),
        visual=VisualForensicsInfo(),
        audio=AudioForensicsInfo(),
        claims=ClaimAnalysisInfo(
            analyzed=True,
            extracted_claims=["Unverified social claim"],
            sources=[
                GroundedSource(title="Reddit thread", url="https://reddit.com/r/news/1", publisher="Reddit", source_kind="reddit"),
                GroundedSource(title="Exa blog post", url="https://example.org/blog", publisher="example.org", source_kind="exa"),
            ],
        ),
    )
    assert cal.verdict_stamp == "INSUFFICIENT EVIDENCE"
    assert cal.claim_veracity_score is None
    cfg_mod.get_settings.cache_clear()


def test_entity_disambiguation_filter_and_langgraph_six_agents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.config as cfg_mod
    from app.db.database import Database
    from app.schemas.investigation import (
        CreatorBreakdown,
        EntityCandidate,
        HarvestedPost,
        InvestigationReport,
        MisinformationSummaryCounts,
    )
    from app.services.investigation.debate_council import run_six_agent_debate
    from app.services.investigation.entity_resolver import (
        build_anchored_queries,
        score_post_entity_relevance,
    )
    from app.services.investigation.target_harvester import _classify_harvested_item

    # Homonym protection: Computer Scientist Michael I. Jordan vs NBA Michael Jordan
    prof_entity = EntityCandidate(
        qid="Q3308285",
        label="Michael I. Jordan",
        description="American computer scientist, University of California, Berkeley",
        occupations=["computer scientist", "professor"],
        anchor_terms=["computer scientist", "UC Berkeley", "professor"],
    )
    queries = build_anchored_queries(prof_entity, context_hint="Berkeley")
    assert any("Berkeley" in q or "computer scientist" in q for q in queries)

    ok_ai, score_ai, _ = score_post_entity_relevance(
        "Michael I. Jordan keynote on probabilistic AI",
        "Professor at UC Berkeley explains Bayesian ML limits.",
        prof_entity,
    )
    assert ok_ai is True and score_ai >= 0.7

    ok_nba, _, _ = score_post_entity_relevance(
        "Michael Jordan Chicago Bulls championship jersey auction",
        "NBA legend basketball highlights from the 1996 Finals.",
        prof_entity,
    )
    assert ok_nba is False

    # Post classification sanity check
    assert (
        _classify_harvested_item(
            title="False Claim Targets Senator Video",
            snippet="Fact check: video falsely claims ...",
            url="https://www.politifact.com/factchecks/sample",
            platform="factcheck_rss",
        )
        == "Debunked / False Claim"
    )

    monkeypatch.setattr(cfg_mod, "DEFAULT_STORAGE_DIR", tmp_path)
    cfg_mod.get_settings.cache_clear()
    settings = cfg_mod.Settings()
    settings.gemini_api_key = None  # Force deterministic debate path in offline unit test

    pol_entity = EntityCandidate(
        qid="Q99999",
        label="Jane Politician",
        description="Indian Member of Parliament",
        occupations=["politician"],
        country="India",
        anchor_terms=["politician", "India", "Parliament"],
    )
    sample_posts = [
        HarvestedPost(
            id="p1",
            title="AltNews Fact Check: Viral deepfake audio targets Jane Politician",
            url="https://www.altnews.in/sample-check",
            platform="factcheck_rss",
            creator="AltNews",
            creator_domain="altnews.in",
            snippet="Audio clip altered with voice clone",
            classification="Suspected Synthetic / Deepfake Media",
            entity_match_score=0.9,
        ),
        HarvestedPost(
            id="p2",
            title="Debunked quote attributed to Jane Politician",
            url="https://www.boomlive.in/sample-check",
            platform="factcheck_rss",
            creator="BoomLive",
            creator_domain="boomlive.in",
            snippet="False claim circulated on chat apps",
            classification="Debunked / False Claim",
            entity_match_score=0.88,
        ),
        HarvestedPost(
            id="p3",
            title="Reddit viral rumor about Jane Politician speech",
            url="https://reddit.com/r/india/comments/123",
            platform="reddit",
            creator="r/india",
            creator_domain="reddit.com",
            snippet="Unverified viral rumor clip",
            classification="Unverified Viral / Misleading Narrative",
            entity_match_score=0.82,
        ),
        HarvestedPost(
            id="p4",
            title="Parliament committee briefing by Jane Politician",
            url="https://reuters.com/world/india-briefing",
            platform="gdelt",
            creator="reuters.com",
            creator_domain="reuters.com",
            snippet="Official statement recorded in New Delhi",
            classification="Verified / Primary Reporting",
            entity_match_score=0.92,
        ),
    ]
    counts = MisinformationSummaryCounts(
        total_raw_candidates=6,
        rejected_homonyms=2,
        entity_verified_items=4,
        debunked_false_count=1,
        suspected_deepfake_count=1,
        unverified_viral_count=1,
        verified_reporting_count=1,
        unique_creators_total=4,
        flagged_misinfo_creators_count=3,
    )
    creators = [
        CreatorBreakdown(creator="AltNews", platform="factcheck_rss", total_posts=1, flagged_posts=1, categories=["Suspected Synthetic / Deepfake Media"], sample_url="https://www.altnews.in/sample-check"),
        CreatorBreakdown(creator="r/india", platform="reddit", total_posts=1, flagged_posts=1, categories=["Unverified Viral / Misleading Narrative"], sample_url="https://reddit.com/r/india/comments/123"),
    ]

    cards, turns, verdict, conf, summary, dissent, mode = run_six_agent_debate(
        entity=pol_entity,
        counts=counts,
        top_creators=creators,
        posts=sample_posts,
        settings=settings,
    )
    assert len(cards) == 6
    assert {c.agent_id for c in cards} == {
        "forensic_analyst",
        "factcheck_investigator",
        "network_tracker",
        "adversarial_skeptic",
        "context_defender",
        "arbiter_judge",
    }
    assert any(t.round_num == 1 for t in turns)
    assert any(t.round_num == 2 for t in turns)
    assert any(t.round_num == 3 for t in turns)
    assert verdict and conf > 0 and summary
    assert mode == "evidence_deterministic"

    # SQLite investigation persistence
    db = Database(tmp_path / "inv_test.db")
    rep_obj = InvestigationReport(
        id="inv-001",
        created_at="2026-12-11T00:00:00Z",
        query_name="Jane Politician",
        locked_entity=pol_entity,
        anchored_queries=queries,
        counts=counts,
        top_flagged_creators=creators,
        harvested_posts=sample_posts,
        agent_analyses=cards,
        debate_transcript=turns,
        final_verdict=verdict,
        final_confidence=conf,
        consensus_summary=summary,
        dissent_notes=dissent,
        llm_mode=mode,  # type: ignore[arg-type]
    )
    db.save_investigation(rep_obj.model_dump())
    loaded = db.get_investigation("inv-001")
    assert loaded is not None and loaded["locked_entity"]["qid"] == "Q99999"
    listed = db.list_investigations()
    assert len(listed) == 1 and listed[0]["flagged_creators_count"] == 3
    cfg_mod.get_settings.cache_clear()
