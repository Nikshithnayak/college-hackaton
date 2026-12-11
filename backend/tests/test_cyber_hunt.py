"""Automated tests for Cyber Hunt IOC extraction, YARA, infra caching, STIX 2.1, watchlists, and face-ROI checks."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import stix2
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import Database
from app.main import create_app
from app.schemas.cyber import (
    CisaKevMatch,
    DomainInfraProfile,
    ThreatIntelHit,
    TyposquatHit,
)
from app.services.cyber.hunt_runner import run_cyber_hunt
from app.services.cyber.ioc_parser import count_total_iocs, extract_iocs_from_text_and_image
from app.services.cyber.stix_exporter import build_stix2_bundle
from app.services.cyber.yara_scanner import scan_text_with_yara
from app.services.ml.model_registry import ModelRegistry
from app.services.scheduler.watchlist_daemon import evaluate_watchlist_row


def test_ioc_parser_refang_and_entities(tmp_path: Path) -> None:
    msg = (
        "Alert: visit hxxps[:]//evil-verify[.]com/login from 8.8.8.8 "
        "related to CVE-2024-3094, sha256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855, "
        "contact support[@]evil-verify[.]com, wallet 0x742d35Cc6634C0532925a3b844Bc454e4438f44e"
    )
    iocs, summary = extract_iocs_from_text_and_image(msg, image_path=None)
    assert summary is None
    assert "https://evil-verify.com/login" in iocs.urls
    assert "evil-verify.com" in iocs.domains
    assert "8.8.8.8" in iocs.ipv4s
    assert "CVE-2024-3094" in iocs.cves
    assert len(iocs.sha256s) == 1
    assert "0x742d35Cc6634C0532925a3b844Bc454e4438f44e" in iocs.crypto_addresses
    assert count_total_iocs(iocs) >= 6


def test_yara_scanner_detects_lures_and_ignores_benign() -> None:
    benign = scan_text_with_yara("The municipal weather report predicts mild rain this Thursday.")
    assert benign == []

    phish = scan_text_with_yara(
        "URGENT: Verify your account immediately or your access will be suspended within 24 hours. Confirm your KYC."
    )
    rules = {m.rule_name for m in phish}
    assert "Phishing_Urgency_Credential_Lure" in rules

    scam = scan_text_with_yara(
        "Live stream event: Musk crypto giveaway — send 0.1 bitcoin to double your ethereum!"
    )
    assert any(m.rule_name == "Crypto_Deepfake_Giveaway_Scam" for m in scam)


def test_db_ioc_cache_feeds_and_stix2_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = Database(tmp_path / "test_cyber.db")
    db.cache_set("k1", "rdap", {"age": 5}, ttl_seconds=600)
    assert db.cache_get("k1") == {"age": 5}

    db.replace_openphish_urls(["https://evil-phish.example/login"])
    assert db.match_openphish_urls(["https://evil-phish.example/login", "https://safe.example/"]) == [
        "https://evil-phish.example/login"
    ]

    db.upsert_cisa_kev(
        [
            {
                "cveID": "CVE-2021-44228",
                "vendorProject": "Apache",
                "product": "Log4j",
                "vulnerabilityName": "Apache Log4j2 JNDI RCE",
                "dateAdded": "2021-12-10",
                "knownRansomwareCampaignUse": "Known",
            }
        ]
    )
    kevs = db.get_cisa_kev_matches(["cve-2021-44228"])
    assert len(kevs) == 1
    assert kevs[0]["product"] == "Log4j"

    # Run offline hunt with mocked remote calls and validate strict STIX 2.1 output
    monkeypatch.setattr(
        "app.services.cyber.hunt_runner.profile_domain_infrastructure",
        lambda _db, dom: DomainInfraProfile(
            domain=dom,
            domain_age_days=4,
            a_records=["8.8.8.8"],
            kev_matches=[CisaKevMatch(cve_id="CVE-2021-44228", vulnerability_name="Log4j2 RCE", epss_score=0.97)],
            flags=["Newly registered domain (4 days old)"],
        ),
    )
    monkeypatch.setattr(
        "app.services.cyber.hunt_runner.scan_typosquat_domains",
        lambda _db, dom: [TyposquatHit(domain="evil-ph1sh.example", fuzzer="homoglyph", ipv4="1.2.3.4")],
    )
    monkeypatch.setattr(
        "app.services.cyber.hunt_runner._query_keyed_threat_feeds",
        lambda _db, _st, **kw: (
            [
                ThreatIntelHit(
                    provider="OpenPhish",
                    indicator="https://evil-phish.example/login",
                    indicator_type="url",
                    verdict="malicious",
                    confidence=0.95,
                    summary="Matched OpenPhish",
                )
            ],
            {"openphish": "checked (1 hit(s))"},
        ),
    )

    settings = Settings(gemini_api_key=None, enable_scheduler=False)
    report = run_cyber_hunt(
        target_input="Verify your account immediately or suspended within 24 hours at https://evil-phish.example/login CVE-2021-44228",
        image_path=None,
        include_typosquats=True,
        run_agent_debate=True,
        db=db,
        settings=settings,
    )
    assert len(report.agent_analyses) == 6
    assert report.risk_score >= 60.0
    assert "Active Cyber Threat" in report.verdict_label

    bundle_dict = build_stix2_bundle(report)
    parsed = stix2.parse(json.dumps(bundle_dict), allow_custom=True)
    assert parsed["type"] == "bundle"
    assert len(parsed["objects"]) >= 5


def test_watchlist_diff_generates_alert_and_api_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    get_settings.cache_clear()
    db = Database(tmp_path / "wl.db")
    settings = Settings(gemini_api_key=None, enable_scheduler=False)
    registry = ModelRegistry(settings)

    wl = db.create_watchlist(
        watchlist_id="wl-dom-1",
        watch_type="domain_brand",
        target_query="example.org",
        interval_minutes=30,
        last_snapshot_json=json.dumps({"typo_domains": ["example-old.org"], "mal_providers": []}),
    )

    monkeypatch.setattr(
        "app.services.scheduler.watchlist_daemon.profile_domain_infrastructure",
        lambda _db, dom: DomainInfraProfile(domain=dom, a_records=["93.184.216.34"]),
    )
    monkeypatch.setattr(
        "app.services.scheduler.watchlist_daemon.scan_typosquat_domains",
        lambda _db, dom, max_candidates=32: [
            TyposquatHit(domain="example-old.org", fuzzer="hyphenation", ipv4="1.1.1.1"),
            TyposquatHit(domain="examp1e-login.org", fuzzer="homoglyph", ipv4="2.2.2.2"),
        ],
    )
    monkeypatch.setattr(
        "app.services.scheduler.watchlist_daemon._query_keyed_threat_feeds",
        lambda _db, _st, **kw: ([], {"openphish": "active"}),
    )

    res = evaluate_watchlist_row(wl, db=db, settings=settings, registry=registry)
    assert res["alerts_created"] == 1
    alerts = db.list_threat_alerts(unack_only=True)
    assert len(alerts) == 1
    assert "examp1e-login.org" in alerts[0]["summary"]
    assert db.ack_threat_alert(alerts[0]["id"]) is True
    assert db.list_threat_alerts(unack_only=True) == []

    # Test API doctor + hunt + watchlist HTTP routes cleanly
    with TestClient(create_app()) as client:
        doc = client.get("/api/cyber/doctor")
        assert doc.status_code == 200
        doc_json = doc.json()
        assert "crt_sh" in doc_json["keyless_providers"]
        assert "openphish" in doc_json["keyless_providers"]

        created = client.post(
            "/api/watchlists",
            json={"watch_type": "domain_brand", "target_query": "unit-test-brand.org", "interval_minutes": 60},
        )
        assert created.status_code == 200
        wid = created.json()["id"]
        assert client.delete(f"/api/watchlists/{wid}").json() == {"deleted": True}


def test_model_registry_face_roi_helper() -> None:
    reg = ModelRegistry(Settings(enable_scheduler=False))
    blank = np.zeros((240, 240, 3), dtype=np.uint8)
    crops = reg._detect_face_crops(blank)
    assert crops == []


def test_gemini_reasoner_hides_key_errors_from_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.verification.gemini_reasoner import GeminiReasoner

    r_unconf = GeminiReasoner(Settings(gemini_api_key=None, enable_scheduler=False))
    _, ext_note = r_unconf.extract_claims_and_cross_modal(caption="Test claim")
    assert ext_note is None

    r_invalid = GeminiReasoner(Settings(gemini_api_key="bad-key-123", enable_scheduler=False))

    class _FakeModels:
        @staticmethod
        def generate_content(**_kwargs):
            raise RuntimeError("400 INVALID_ARGUMENT: API key not valid.")

    class _FakeClient:
        models = _FakeModels()

    r_invalid.client = _FakeClient()  # type: ignore[assignment]
    _, err_note = r_invalid.extract_claims_and_cross_modal(caption="Test claim")
    assert err_note is None
    assert r_invalid.last_key_invalid is True


def test_analyst_review_endpoint_preserves_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    get_settings.cache_clear()
    db = Database(tmp_path / "rev.db")
    rep_dict = {
        "id": "rev-case-1",
        "created_at": "2026-12-11T00:00:00+00:00",
        "source_type": "upload",
        "media_type": "image",
        "sha256_hash": "a" * 64,
        "report_url": "/report/rev-case-1",
        "proof_card_url": "/api/reports/rev-case-1/proof-card.png",
        "verdict": {
            "verdict_label": "Verified Authentic",
            "verdict_stamp": "NO MANIPULATION SIGNALS",
            "stamp_tone": "grn",
            "confidence": 82.0,
            "plain_english_summary": "No tampering found.",
        },
        "provenance": {},
        "visual": {},
        "audio": {},
        "claims": {},
    }
    db.save_report(rep_dict)
    updated = db.update_report_review("rev-case-1", analyst_status="verified_by_analyst", analyst_note="Checked original camera.")
    assert updated is not None
    assert updated["analyst_status"] == "verified_by_analyst"
    assert updated["analyst_note"] == "Checked original camera."
    assert db.verify_ledger_integrity()["valid"] is True


def test_non_empty_dotenv_overrides_stale_os_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("GEMINI_API_KEY=\nFACTCHECK_API_KEY=dotenv-fc-valid\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "os-gemini-key")
    monkeypatch.setenv("FACTCHECK_API_KEY", "stale-os-fc")
    cfg = Settings(_env_file=str(env_path), enable_scheduler=False)
    assert cfg.gemini_api_key == "os-gemini-key"
    assert cfg.factcheck_api_key == "dotenv-fc-valid"


def test_gemini_source_evaluation_fallback() -> None:
    from app.schemas.analysis import GroundedSource
    from app.services.verification.gemini_reasoner import GeminiReasoner, _ExtractionOutput

    r = GeminiReasoner(Settings(gemini_api_key="unit-test-key", enable_scheduler=False))

    class _FakeResp:
        text = '{"verdict": "supported", "claim_misleading_score": 12.0, "summary": "Matched official history record."}'

    class _FakeModels:
        @staticmethod
        def generate_content(**_kwargs):
            return _FakeResp()

    class _FakeClient:
        models = _FakeModels()

    r.client = _FakeClient()  # type: ignore[assignment]
    out = r.evaluate_claim_with_sources(
        caption="Eiffel Tower opened in March 1889.",
        extraction=_ExtractionOutput(extracted_claims=["Eiffel Tower opened in March 1889."]),
        sources=[
            GroundedSource(
                title="Eiffel Tower history",
                url="https://www.toureiffel.paris/en/the-monument/history",
                publisher="toureiffel.paris",
                snippet="Inaugurated on March 31, 1889.",
                source_kind="exa",
            )
        ],
    )
    assert out["analyzed"] is True
    assert out["verdict"] == "supported"
    assert out["claim_misleading_score"] == 12.0


def test_ela_clean_image_and_custom_fuzzy_entity(tmp_path: Path) -> None:
    from PIL import Image, ImageDraw
    from app.schemas.investigation import EntityCandidate
    from app.services.forensics.visual_signals import generate_ela_artifact, save_aligned_preview
    from app.services.investigation.entity_resolver import build_anchored_queries, score_post_entity_relevance

    # Crisp natural high-contrast shape must not trigger extreme ELA false alarm
    raw = tmp_path / "clean.jpg"
    im = Image.new("RGB", (320, 240), (45, 90, 140))
    ImageDraw.Draw(im).rectangle([60, 60, 240, 180], fill=(220, 180, 110))
    im.save(raw, format="JPEG", quality=90)
    prev = save_aligned_preview(raw, tmp_path / "preview.jpg")
    ela_val = generate_ela_artifact(prev, tmp_path / "ela.png")
    assert ela_val < 40.0

    # Custom query with typo/descriptive role still retains legitimate hits
    custom = EntityCandidate(qid="CUSTOM", label="nvidia ceo jansen", anchor_terms=["nvidia", "jansen"])
    queries = build_anchored_queries(custom)
    assert all(not q.startswith('"nvidia ceo jansen"') for q in queries)
    ok, conf, _ = score_post_entity_relevance(
        "NVIDIA CEO Jensen Huang addresses AI demand",
        "Jensen Huang discussed NVIDIA GPU roadmap.",
        custom,
    )
    assert ok is True and conf >= 0.55


def test_hunt_run_accepts_json_body(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    import app.core.config as cfg_mod
    from app.main import create_app

    cfg_mod.DEFAULT_STORAGE_DIR = tmp_path
    app = create_app()
    with TestClient(app) as client:
        resp = client.post(
            "/api/hunt/run",
            json={"target_input": "URGENT: Ref CVE-2021-44228 from 1.1.1.1", "include_typosquats": False, "run_agent_debate": False},
        )
        assert resp.status_code == 200
        assert "verdict_label" in resp.json()


def test_gemini_visual_authenticity_and_error_handling(tmp_path: Path) -> None:
    from PIL import Image
    from app.services.verification.gemini_reasoner import GeminiReasoner

    img_path = tmp_path / "sample.png"
    Image.new("RGB", (64, 64), (120, 40, 200)).save(img_path, format="PNG")

    r = GeminiReasoner(Settings(gemini_api_key="unit-test-key", enable_scheduler=False))

    class _FakeResp:
        text = (
            '{"verdict": "fake", "fake_probability": 91.0, '
            '"manipulation_type": "ai_generated", "faces_inspected": 1, '
            '"observed_artifacts": ["Asymmetric ear lobes", "Melted background lettering"], '
            '"summary": "Synthetic diffusion rendering cues detected around face and signage."}'
        )

    class _FakeModels:
        @staticmethod
        def generate_content(**_kwargs):
            return _FakeResp()

    class _FakeClient:
        models = _FakeModels()

    r.client = _FakeClient()  # type: ignore[assignment]
    out = r.analyze_visual_authenticity(image_paths=[img_path], media_type="image")
    assert out["analyzed"] is True
    assert out["verdict"] == "fake"
    assert out["fake_probability"] == 0.91
    assert out["manipulation_type"] == "ai_generated"
    assert out["faces_inspected"] == 1
    assert len(out["observed_artifacts"]) == 2

    # Invalid API key must never raise or leak raw exception into summary
    class _ErrModels:
        @staticmethod
        def generate_content(**_kwargs):
            raise RuntimeError("400 INVALID_ARGUMENT: API_KEY_INVALID")

    r.client.models = _ErrModels()  # type: ignore[attr-defined]
    err_out = r.analyze_visual_authenticity(image_paths=[img_path], media_type="image")
    assert err_out["analyzed"] is False
    assert err_out["summary"] is None
    assert r.last_key_invalid is True


def test_multimodal_branch_status_and_gemini_verdict_fusion() -> None:
    from app.schemas.analysis import AudioForensicsInfo, ClaimAnalysisInfo, ProvenanceInfo, VisualForensicsInfo
    from app.services.scoring.verdict_engine import build_multimodal_branch_status, evaluate_calibrated_case

    assert build_multimodal_branch_status(
        VisualForensicsInfo(analyzed=True, ml_fake_probability=0.82, gemini_visual_probability=0.88, gemini_visual_verdict="fake"),
        AudioForensicsInfo(analyzed=True, has_audio_stream=True, ml_spoof_probability=0.79, peak_chunk_probability=0.84),
    ) == "CONSISTENT FAKE"

    assert build_multimodal_branch_status(
        VisualForensicsInfo(analyzed=True, ml_fake_probability=0.14, gemini_visual_probability=0.10, gemini_visual_verdict="real"),
        AudioForensicsInfo(analyzed=True, has_audio_stream=True, ml_spoof_probability=0.18, peak_chunk_probability=0.22),
    ) == "CONSISTENT REAL"

    assert build_multimodal_branch_status(
        VisualForensicsInfo(analyzed=True, ml_fake_probability=0.12, gemini_visual_probability=0.15, gemini_visual_verdict="real"),
        AudioForensicsInfo(analyzed=True, has_audio_stream=True, ml_spoof_probability=0.81, peak_chunk_probability=0.86),
    ) == "INCONCLUSIVE"

    # Uncompressed modern AI PNG (low ELA/FFT) caught at high conviction by Gemini 2.5
    cal = evaluate_calibrated_case(
        media_type="image",
        source_type="upload",
        provenance=ProvenanceInfo(),
        visual=VisualForensicsInfo(
            analyzed=True,
            ml_fake_probability=0.40,
            ela_anomaly_score=6.0,
            fft_anomaly_score=14.0,
            gemini_visual_probability=0.92,
            gemini_visual_verdict="fake",
            gemini_visual_category="ai_generated",
        ),
        audio=AudioForensicsInfo(),
        claims=ClaimAnalysisInfo(),
    )
    assert cal.verdict_label == "Synthetic / Deepfake"
    assert cal.media_authenticity_score is not None and cal.media_authenticity_score >= 70.0
    assert any(r.name == "Gemini 2.5 visual forensics" and r.reading == "flag" for r in cal.signal_matrix)


def test_analyze_endpoints_accept_deepfake_and_misinformation_modes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient
    import app.core.config as cfg_mod
    import app.api.routes as routes_mod
    from app.main import create_app

    (tmp_path / "artifacts").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    monkeypatch.setattr(cfg_mod, "DEFAULT_STORAGE_DIR", tmp_path)
    cfg_mod.get_settings.cache_clear()

    seen_modes: list[str] = []

    def _fake_pipeline(**kwargs):
        seen_modes.append(kwargs.get("analysis_mode", ""))
        return kwargs.get("report_id", "test")

    monkeypatch.setattr(routes_mod, "run_analysis_pipeline", _fake_pipeline)
    app = create_app()
    with TestClient(app) as client:
        r_mis = client.post(
            "/api/analyze",
            data={"caption": "Solar flare will shut down internet tomorrow", "analysis_mode": "misinformation"},
        )
        assert r_mis.status_code == 200
        assert "job_id" in r_mis.json()

        r_df = client.post(
            "/api/analyze/url",
            json={"url": "https://example.com/sample-clip.mp4", "analysis_mode": "deepfake"},
        )
        assert r_df.status_code == 200
        assert "job_id" in r_df.json()

    assert "misinformation" in seen_modes
    assert "deepfake" in seen_modes
    cfg_mod.get_settings.cache_clear()


def test_deepfake_summary_omits_claim_language() -> None:
    from app.schemas.analysis import EvidenceReceipt
    from app.services.verification.gemini_reasoner import GeminiReasoner

    reasoner = GeminiReasoner(Settings(gemini_api_key=None, enable_scheduler=False))
    summary, takeaways = reasoner.synthesize_stage_gated_summary(
        verdict_label="Synthetic / Deepfake",
        media_score=91.0,
        claim_score=None,
        receipts=[
            EvidenceReceipt(
                id="R-GEM-VIS",
                modality="visual",
                severity="critical",
                title="Gemini 2.5 Visual Deepfake Inspector",
                explanation="Waxy diffusion skin texture and warped fingers.",
            )
        ],
        analysis_mode="deepfake",
    )
    assert "no text claim provided" not in summary.lower()
    assert "Deepfake Assessment:" in summary
    assert len(takeaways) == 1


def test_deepfake_exports_and_verdict_filters(tmp_path: Path) -> None:
    from app.services.reports.dossier_pdf import generate_casefile_pdf
    from app.services.reports.proof_card import generate_proof_card_png

    rep = {
        "id": "df-exp-1",
        "created_at": "2026-12-11T00:00:00+00:00",
        "analysis_mode": "deepfake",
        "source_type": "upload",
        "media_type": "image",
        "sha256_hash": "b" * 64,
        "report_url": "http://localhost:3000/report/df-exp-1",
        "proof_card_url": "http://localhost:8000/api/reports/df-exp-1/proof-card.png",
        "verdict": {
            "verdict_label": "Synthetic / Deepfake",
            "verdict_stamp": "MANIPULATION INDICATED",
            "stamp_tone": "red",
            "media_authenticity_score": 92.0,
            "claim_veracity_score": None,
            "confidence": 88.0,
            "evidence_sufficiency": 85.0,
            "signal_agreement": 72.0,
            "provenance_integrity": 75.0,
            "plain_english_summary": "Synthetic rendering with AI metadata.",
            "signal_matrix": [],
            "provenance_chain": [],
            "counterfactuals": [],
        },
        "visual": {
            "analyzed": True,
            "gemini_visual_probability": 0.99,
            "multimodal_branch_status": "VISUAL FAKE",
            "gemini_visual_artifacts": ["Synthetic 3D lighting", "Digital grid background"],
        },
        "receipts": [],
    }
    png_bytes = generate_proof_card_png(rep)
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    pdf_bytes = generate_casefile_pdf(rep)
    assert pdf_bytes[:4] == b"%PDF"

    db = Database(tmp_path / "flt.db")
    db.save_report(rep)
    db.save_report({
        **rep,
        "id": "mis-exp-2",
        "analysis_mode": "misinformation",
        "media_type": "text",
        "verdict": {
            **rep["verdict"],
            "verdict_label": "Out-of-Context / Cheapfake",
            "verdict_stamp": "AUTHENTIC MEDIA · FALSE CONTEXT",
            "media_authenticity_score": None,
            "claim_veracity_score": 95.0,
        },
    })
    assert [r["id"] for r in db.list_reports(verdict="Synthetic")] == ["df-exp-1"]
    assert [r["id"] for r in db.list_reports(verdict="Out-of-Context")] == ["mis-exp-2"]








