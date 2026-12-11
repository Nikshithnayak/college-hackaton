"""FastAPI REST & SSE endpoints for VeriLens."""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import torch
from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sse_starlette.sse import EventSourceResponse

from app.core.config import Settings
from app.db.database import Database
from app.schemas.analysis import (
    AnalysisReport,
    AnalyzeUrlRequest,
    CompareReport,
    ForwardHopResult,
    JobCreateResponse,
    JobStatusResponse,
    RadarItemResponse,
    ReportReviewRequest,
)
from app.schemas.cyber import (
    CyberDoctorResponse,
    CyberHuntReport,
    ThreatAlertItem,
    WatchlistCreateRequest,
    WatchlistItem,
    WatchlistToggleRequest,
)
from app.schemas.investigation import (
    DisambiguateResponse,
    InvestigationReport,
    StartInvestigationRequest,
)
from app.services.cyber.hunt_runner import run_cyber_hunt
from app.services.cyber.infra_intel import sync_threat_feeds
from app.services.cyber.stix_exporter import build_stix2_bundle
from app.services.forensics.comparator import compare_two_images
from app.services.forensics.stress_test import run_forward_stress_test
from app.services.investigation.entity_resolver import search_entity_candidates
from app.services.investigation.runner import run_target_investigation
from app.services.media.ingestor import MediaIngestionError, validate_public_url
from app.services.ml.model_registry import ModelRegistry
from app.services.pipeline import run_analysis_pipeline
from app.services.radar.feed_sync import sync_live_radar
from app.services.reports.dossier_pdf import generate_casefile_pdf
from app.services.reports.proof_card import generate_proof_card_png
from app.services.scheduler.watchlist_daemon import evaluate_watchlist_row
from app.services.scraping.scraper_router import get_scraper_doctor_report
from app.services.verification.gemini_reasoner import GeminiReasoner


router = APIRouter(prefix="/api", tags=["verilens"])


def _deps(request: Request) -> tuple[Settings, Database, ModelRegistry, GeminiReasoner, ThreadPoolExecutor]:
    state = request.app.state
    return state.settings, state.db, state.registry, state.reasoner, state.executor


@router.get("/health")
def health_check(request: Request) -> dict[str, Any]:
    settings, db, _, reasoner, _ = _deps(request)
    try:
        import c2pa  # noqa: F401
        c2pa_ok = True
    except Exception:
        c2pa_ok = False

    try:
        import rapidocr_onnxruntime  # noqa: F401
        ocr_ok = True
    except Exception:
        ocr_ok = False

    ledger = db.verify_ledger_integrity()
    doctor = get_scraper_doctor_report(settings, run_live_probe=False)
    daemon = getattr(request.app.state, "daemon", None)
    threat_counts = db.count_threat_feed_rows()
    return {
        "status": "ok",
        "cuda_available": torch.cuda.is_available(),
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "c2pa_available": c2pa_ok,
        "ocr_available": ocr_ok,
        "gemini_configured": reasoner.available,
        "gemini_key_invalid": bool(getattr(reasoner, "last_key_invalid", False)),
        "factcheck_api_configured": bool(settings.effective_factcheck_key),
        "radar_items_cached": len(db.list_radar_items(limit=100)),
        "recent_reports_count": len(db.list_reports(limit=100)),
        "ledger_valid": ledger["valid"],
        "ledger_entries": ledger["checked_entries"],
        "agent_reach_version": doctor["agent_reach_version"],
        "scraper_channels": doctor["channels"],
        "scheduler_active": bool(daemon and daemon.active),
        "cyber_feeds": threat_counts,
    }


@router.get("/scraper/doctor")
async def scraper_doctor(request: Request, live: bool = False) -> dict[str, Any]:
    settings, _, _, _, _ = _deps(request)
    return await run_in_threadpool(get_scraper_doctor_report, settings, run_live_probe=live)


@router.post("/analyze", response_model=JobCreateResponse)
async def analyze_upload_or_caption(
    request: Request,
    file: UploadFile | None = File(default=None),
    caption: str | None = Form(default=None),
    source_type: str = Form(default="upload"),
    input_url: str | None = Form(default=None),
    analysis_mode: str = Form(default="auto"),
) -> JobCreateResponse:
    settings, db, registry, reasoner, executor = _deps(request)

    if file is None and not (caption and caption.strip()) and not (input_url and input_url.strip()):
        raise HTTPException(status_code=400, detail="Provide a media file, URL, or caption/claim to verify.")

    job_id = str(uuid.uuid4())
    report_id = str(uuid.uuid4())[:12]
    saved_path: Path | None = None
    content_type: str | None = None

    if file is not None and file.filename:
        max_bytes = settings.max_upload_mb * 1024 * 1024
        safe_name = Path(file.filename).name.replace(" ", "_")
        saved_path = settings.uploads_dir / f"{job_id}_{safe_name}"
        content_type = file.content_type
        total = 0
        with saved_path.open("wb") as out:
            while chunk := await file.read(1024 * 256):
                total += len(chunk)
                if total > max_bytes:
                    out.close()
                    saved_path.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds {settings.max_upload_mb} MB limit.",
                    )
                out.write(chunk)

    normalized_source = source_type if source_type in {"upload", "url", "extension", "radar"} else "upload"
    normalized_mode = analysis_mode if analysis_mode in {"auto", "deepfake", "misinformation"} else "auto"
    db.create_job(job_id, step="Queued for multimodal verification...")

    executor.submit(
        run_analysis_pipeline,
        job_id=job_id,
        report_id=report_id,
        settings=settings,
        db=db,
        registry=registry,
        reasoner=reasoner,
        source_type=normalized_source,  # type: ignore[arg-type]
        uploaded_file_path=saved_path,
        uploaded_content_type=content_type,
        input_url=input_url.strip() if input_url else None,
        input_caption=caption.strip() if caption else None,
        analysis_mode=normalized_mode,  # type: ignore[arg-type]
    )

    return JobCreateResponse(
        job_id=job_id,
        status="queued",
        events_url=f"/api/jobs/{job_id}/events",
    )


@router.post("/analyze/url", response_model=JobCreateResponse)
def analyze_url(request: Request, payload: AnalyzeUrlRequest) -> JobCreateResponse:
    settings, db, registry, reasoner, executor = _deps(request)

    try:
        clean_url = validate_public_url(payload.url)
        clean_media_url = validate_public_url(payload.media_url) if payload.media_url else None
    except MediaIngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job_id = str(uuid.uuid4())
    report_id = str(uuid.uuid4())[:12]
    db.create_job(job_id, step="Queued for remote URL verification...")

    executor.submit(
        run_analysis_pipeline,
        job_id=job_id,
        report_id=report_id,
        settings=settings,
        db=db,
        registry=registry,
        reasoner=reasoner,
        source_type=payload.source_type,
        input_url=clean_url,
        preferred_media_url=clean_media_url,
        input_caption=payload.caption.strip() if payload.caption else None,
        analysis_mode=payload.analysis_mode,
    )

    return JobCreateResponse(
        job_id=job_id,
        status="queued",
        events_url=f"/api/jobs/{job_id}/events",
    )


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(request: Request, job_id: str) -> JobStatusResponse:
    _, db, _, _, _ = _deps(request)
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found.")
    return JobStatusResponse(**job)


@router.get("/jobs/{job_id}/events")
async def stream_job_events(request: Request, job_id: str) -> EventSourceResponse:
    _, db, _, _, _ = _deps(request)
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="Analysis job not found.")

    async def event_generator():
        last_signature: tuple[Any, ...] | None = None
        while True:
            if await request.is_disconnected():
                break
            job = db.get_job(job_id)
            if not job:
                yield {"event": "error", "data": json.dumps({"error": "Job disappeared."})}
                break
            sig = (job["status"], job["current_step"], job["progress_pct"], job["report_id"], job["error_message"])
            if sig != last_signature:
                last_signature = sig
                yield {"event": "progress", "data": json.dumps(job)}
            if job["status"] in {"completed", "failed"}:
                break
            await asyncio.sleep(0.35)

    return EventSourceResponse(event_generator())


@router.get("/reports")
def list_recent_reports(
    request: Request,
    limit: int = 20,
    q: str | None = None,
    verdict: str | None = None,
    modality: str | None = None,
) -> list[dict[str, Any]]:
    _, db, _, _, _ = _deps(request)
    return db.list_reports(limit=min(limit, 50), query=q, verdict=verdict, modality=modality)


@router.get("/stats")
def get_corpus_stats(request: Request) -> dict[str, Any]:
    _, db, _, _, _ = _deps(request)
    return db.get_corpus_stats()


@router.get("/ledger")
def get_audit_ledger(request: Request, limit: int = 40) -> list[dict[str, Any]]:
    _, db, _, _, _ = _deps(request)
    return db.list_ledger(limit=min(limit, 100))


@router.get("/ledger/verify")
def verify_audit_ledger(request: Request) -> dict[str, Any]:
    _, db, _, _, _ = _deps(request)
    return db.verify_ledger_integrity()


@router.get("/reports/{report_id}", response_model=AnalysisReport)
def get_report_detail(request: Request, report_id: str) -> AnalysisReport:
    _, db, _, _, _ = _deps(request)
    data = db.get_report(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="Report not found.")
    return AnalysisReport(**data)


@router.patch("/reports/{report_id}/review", response_model=AnalysisReport)
def review_report_signoff(
    request: Request,
    report_id: str,
    payload: ReportReviewRequest,
) -> AnalysisReport:
    _, db, _, _, _ = _deps(request)
    updated = db.update_report_review(
        report_id,
        analyst_status=payload.analyst_status,
        analyst_note=payload.analyst_note,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Report not found.")
    return AnalysisReport(**updated)


@router.get("/reports/{report_id}/proof-card.png")
def get_proof_card_png(request: Request, report_id: str) -> Response:
    settings, db, _, _, _ = _deps(request)
    data = db.get_report(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="Report not found.")

    preview_path = settings.artifacts_dir / report_id / "preview.jpg"
    if not preview_path.exists():
        candidate = settings.artifacts_dir / report_id / "frame_00_preview.jpg"
        preview_path = candidate if candidate.exists() else None  # type: ignore[assignment]

    png_bytes = generate_proof_card_png(data, preview_path=preview_path)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="verilens-{report_id}.png"'},
    )


@router.get("/reports/{report_id}/dossier.pdf")
def get_report_dossier_pdf(request: Request, report_id: str) -> Response:
    settings, db, _, _, _ = _deps(request)
    data = db.get_report(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="Report not found.")

    preview_path = settings.artifacts_dir / report_id / "preview.jpg"
    if not preview_path.exists():
        cand = settings.artifacts_dir / report_id / "frame_00_preview.jpg"
        preview_path = cand if cand.exists() else None  # type: ignore[assignment]

    ela_path = settings.artifacts_dir / report_id / "ela.png"
    if not ela_path.exists():
        ela_path = None  # type: ignore[assignment]

    pdf_bytes = generate_casefile_pdf(data, preview_path=preview_path, ela_path=ela_path)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="casefile-{report_id}.pdf"'},
    )


@router.post("/compare", response_model=CompareReport)
async def compare_media_files(
    request: Request,
    file_a: UploadFile | None = File(default=None),
    file_b: UploadFile = File(...),
    case_id_a: str | None = Form(default=None),
) -> CompareReport:
    settings, db, registry, _, _ = _deps(request)
    compare_id = str(uuid.uuid4())[:12]
    max_bytes = settings.max_upload_mb * 1024 * 1024
    temp_dir = settings.uploads_dir / f"cmp_{compare_id}"
    temp_dir.mkdir(parents=True, exist_ok=True)

    async def _save_up(up: UploadFile, prefix: str) -> tuple[Path, str]:
        name = Path(up.filename or f"{prefix}.jpg").name.replace(" ", "_")
        dest = temp_dir / f"{prefix}_{name}"
        total = 0
        with dest.open("wb") as out:
            while chunk := await up.read(1024 * 256):
                total += len(chunk)
                if total > max_bytes:
                    out.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit.")
                out.write(chunk)
        return dest, name

    path_b, name_b = await _save_up(file_b, "b")

    if file_a is not None and file_a.filename:
        path_a, name_a = await _save_up(file_a, "a")
    elif case_id_a and case_id_a.strip():
        cid = case_id_a.strip()
        if not db.get_report(cid):
            raise HTTPException(status_code=404, detail=f"Reference Case #{cid} not found.")
        rep_dir = settings.artifacts_dir / cid
        candidates = [rep_dir / "preview.jpg", rep_dir / "frame_00_preview.jpg"] + [
            p
            for p in sorted(rep_dir.glob("source_media.*"))
            if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}
        ]
        existing_img = next((c for c in candidates if c.exists()), None)
        if not existing_img:
            raise HTTPException(status_code=400, detail=f"Case #{cid} has no image artifact to compare.")
        path_a = existing_img
        name_a = f"Case #{cid} ({existing_img.name})"
    else:
        raise HTTPException(status_code=400, detail="Provide Reference Image A (or Case ID A) and Suspect Image B.")

    try:
        return await run_in_threadpool(
            compare_two_images,
            compare_id=compare_id,
            file_a=path_a,
            file_b=path_b,
            file_a_name=name_a,
            file_b_name=name_b,
            settings=settings,
            registry=registry,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Comparison failed: {exc}") from exc


@router.get("/reports/{report_id}/media")
def get_report_source_media(request: Request, report_id: str) -> FileResponse:
    settings, db, _, _, _ = _deps(request)
    if not db.get_report(report_id):
        raise HTTPException(status_code=404, detail="Report not found.")
    report_dir = settings.artifacts_dir / report_id
    matches = sorted(report_dir.glob("source_media.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="Playable media artifact not available for this report.")
    return FileResponse(path=str(matches[0]))


@router.post("/reports/{report_id}/stress-test", response_model=list[ForwardHopResult])
async def run_report_stress_test(request: Request, report_id: str) -> list[ForwardHopResult]:
    settings, db, registry, _, _ = _deps(request)
    data = db.get_report(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="Report not found.")

    cached = data.get("forward_stress_test") or []
    if cached:
        return [ForwardHopResult(**h) for h in cached]

    hops = await run_in_threadpool(
        run_forward_stress_test,
        report_dict=data,
        settings=settings,
        registry=registry,
    )
    data["forward_stress_test"] = [h.model_dump() for h in hops]
    thumb = (data.get("visual") or {}).get("original_preview_url")
    db.save_report(data, thumbnail_url=thumb)
    return hops


@router.get("/radar", response_model=list[RadarItemResponse])
def get_radar_feed(request: Request, category: str | None = None, limit: int = 32) -> list[RadarItemResponse]:
    _, db, _, _, _ = _deps(request)
    items = db.list_radar_items(category=category, limit=min(limit, 60))
    return [RadarItemResponse(**item) for item in items]


@router.post("/radar/refresh")
async def refresh_radar(request: Request) -> dict[str, Any]:
    settings, db, _, _, _ = _deps(request)
    stats = await run_in_threadpool(sync_live_radar, db, settings)
    items = db.list_radar_items(limit=32)
    return {"sync": stats, "items": items}


@router.post("/radar/{item_id}/audit")
def audit_radar_item(request: Request, item_id: str, force: bool = False) -> dict[str, Any]:
    settings, db, registry, reasoner, executor = _deps(request)
    item = db.get_radar_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Radar item not found.")

    if item.get("linked_report_id") and not force:
        existing = db.get_report(item["linked_report_id"])
        if existing:
            return {
                "already_audited": True,
                "report_id": item["linked_report_id"],
                "job_id": None,
            }

    job_id = str(uuid.uuid4())
    report_id = str(uuid.uuid4())[:12]
    db.create_job(job_id, step="Auditing live radar item...")

    caption = f"{item['title']}\n\n{item['claim_text']}"
    executor.submit(
        run_analysis_pipeline,
        job_id=job_id,
        report_id=report_id,
        settings=settings,
        db=db,
        registry=registry,
        reasoner=reasoner,
        source_type="radar",
        input_url=item["external_url"],
        preferred_media_url=item.get("thumbnail_url"),
        input_caption=caption,
        radar_item_id=item_id,
    )

    return {
        "already_audited": False,
        "report_id": report_id,
        "job_id": job_id,
        "events_url": f"/api/jobs/{job_id}/events",
    }


@router.get("/investigate/disambiguate", response_model=DisambiguateResponse)
async def disambiguate_target(q: str, context: str | None = None, limit: int = 6) -> DisambiguateResponse:
    if not q or len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="Provide at least 2 characters for target search.")
    cands = await run_in_threadpool(search_entity_candidates, q.strip(), context_hint=context, limit=min(limit, 8))
    return DisambiguateResponse(query=q.strip(), context_hint=context, candidates=cands)


@router.post("/investigate/start", response_model=JobCreateResponse)
def start_target_investigation(request: Request, payload: StartInvestigationRequest) -> JobCreateResponse:
    settings, db, registry, _, executor = _deps(request)
    if not payload.query_name or len(payload.query_name.strip()) < 2:
        raise HTTPException(status_code=400, detail="Target person or keyword name is required.")

    job_id = str(uuid.uuid4())
    inv_id = str(uuid.uuid4())[:12]
    db.create_job(job_id, step="Initializing disambiguated Agent-Reach target sweep...")

    executor.submit(
        run_target_investigation,
        job_id=job_id,
        investigation_id=inv_id,
        query_name=payload.query_name.strip(),
        context_hint=payload.context_hint.strip() if payload.context_hint else None,
        selected_qid=payload.selected_qid.strip() if payload.selected_qid else None,
        sweep_depth=payload.sweep_depth,
        settings=settings,
        db=db,
        registry=registry,
    )

    return JobCreateResponse(
        job_id=job_id,
        status="queued",
        events_url=f"/api/jobs/{job_id}/events",
    )


@router.get("/investigations")
def list_target_investigations(request: Request, limit: int = 20) -> list[dict[str, Any]]:
    _, db, _, _, _ = _deps(request)
    return db.list_investigations(limit=min(limit, 50))


@router.get("/investigations/{inv_id}", response_model=InvestigationReport)
def get_target_investigation_detail(request: Request, inv_id: str) -> InvestigationReport:
    _, db, _, _, _ = _deps(request)
    data = db.get_investigation(inv_id)
    if not data:
        raise HTTPException(status_code=404, detail="Target investigation dossier not found.")
    return InvestigationReport(**data)


# --- Cybersecurity, Cyber Hunt, 24/7 Watchlists & STIX 2.1 ---


@router.get("/cyber/doctor", response_model=CyberDoctorResponse)
def cyber_doctor(request: Request) -> CyberDoctorResponse:
    settings, db, _, _, _ = _deps(request)
    daemon = getattr(request.app.state, "daemon", None)
    return CyberDoctorResponse(
        keyless_providers={
            "crt_sh": {"status": "ready", "auth": "none", "role": "Certificate Transparency subdomain enumeration"},
            "rdap_org": {"status": "ready", "auth": "none", "role": "Domain & IP registration age / registrar lookup"},
            "shodan_internetdb": {"status": "ready", "auth": "none", "role": "Open ports, hostnames, CPEs & host CVEs"},
            "bgpview": {"status": "ready", "auth": "none", "role": "ASN & prefix infrastructure clustering"},
            "cisa_kev": {"status": "ready", "auth": "none", "role": "Actively exploited CVE feed (synced to SQLite)"},
            "first_epss": {"status": "ready", "auth": "none", "role": "CVE exploitation probability scoring"},
            "openphish": {"status": "ready", "auth": "none", "role": "Community phishing URL feed (synced to SQLite)"},
            "yara_dnstwist_stix2": {"status": "ready", "auth": "none", "role": "Local YARA lure scan, dnstwist typosquats, STIX 2.1"},
        },
        keyed_providers={
            "gemini": {"configured": bool(settings.gemini_api_key), "env": "GEMINI_API_KEY"},
            "google_factcheck": {"configured": bool(settings.effective_factcheck_key), "env": "FACTCHECK_API_KEY"},
            "urlscan_io": {"configured": bool(settings.urlscan_api_key), "env": "URLSCAN_API_KEY"},
            "abusech_urlhaus_threatfox": {"configured": bool(settings.abusech_auth_key), "env": "ABUSECH_AUTH_KEY"},
            "alienvault_otx": {"configured": bool(settings.otx_api_key), "env": "OTX_API_KEY"},
            "virustotal": {"configured": bool(settings.vt_api_key), "env": "VT_API_KEY"},
            "greynoise_community": {"configured": bool(settings.greynoise_api_key), "env": "GREYNOISE_API_KEY"},
            "abuseipdb": {"configured": bool(settings.abuseipdb_api_key), "env": "ABUSEIPDB_API_KEY"},
            "watchlist_webhook": {"configured": bool(settings.watchlist_webhook_url), "env": "WATCHLIST_WEBHOOK_URL"},
        },
        feed_counts=db.count_threat_feed_rows(),
        scheduler_active=bool(daemon and daemon.active),
    )


@router.post("/cyber/sync")
async def sync_cyber_feeds_endpoint(request: Request) -> dict[str, Any]:
    _, db, _, _, _ = _deps(request)
    res = await run_in_threadpool(sync_threat_feeds, db)
    return {"sync": res, "feed_counts": db.count_threat_feed_rows()}


@router.post("/hunt/run", response_model=CyberHuntReport)
async def execute_cyber_hunt(
    request: Request,
    target_input: str = Form(default=""),
    include_typosquats: bool = Form(default=True),
    run_agent_debate: bool = Form(default=True),
    file: UploadFile | None = File(default=None),
) -> CyberHuntReport:
    settings, db, _, _, _ = _deps(request)
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/json" in ctype and (file is None or not file.filename) and not target_input.strip():
        try:
            body = await request.json()
            if isinstance(body, dict):
                target_input = str(body.get("target_input") or "")
                if "include_typosquats" in body:
                    include_typosquats = bool(body["include_typosquats"])
                if "run_agent_debate" in body:
                    run_agent_debate = bool(body["run_agent_debate"])
        except Exception:
            pass
    if (file is None or not file.filename) and not (target_input and target_input.strip()):
        raise HTTPException(status_code=400, detail="Provide text, URL, domain, IP, hash, CVE, or screenshot image to hunt.")

    img_path: Path | None = None
    if file is not None and file.filename:
        safe_name = Path(file.filename).name.replace(" ", "_")
        img_path = settings.uploads_dir / f"hunt_{uuid.uuid4().hex[:10]}_{safe_name}"
        content = await file.read(15 * 1024 * 1024)
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        img_path.write_bytes(content)

    try:
        return await run_in_threadpool(
            run_cyber_hunt,
            target_input=target_input.strip(),
            image_path=img_path,
            include_typosquats=include_typosquats,
            run_agent_debate=run_agent_debate,
            db=db,
            settings=settings,
        )
    finally:
        if img_path is not None and img_path.exists():
            try:
                img_path.unlink()
            except Exception:
                pass


@router.get("/hunts")
def list_cyber_hunts_endpoint(request: Request, limit: int = 20) -> list[dict[str, Any]]:
    _, db, _, _, _ = _deps(request)
    return db.list_cyber_hunts(limit=min(limit, 50))


@router.get("/hunts/{hunt_id}", response_model=CyberHuntReport)
def get_cyber_hunt_detail(request: Request, hunt_id: str) -> CyberHuntReport:
    _, db, _, _, _ = _deps(request)
    data = db.get_cyber_hunt(hunt_id)
    if not data:
        raise HTTPException(status_code=404, detail="Cyber hunt dossier not found.")
    return CyberHuntReport(**data)


@router.get("/hunts/{hunt_id}/stix.json")
def download_cyber_hunt_stix(request: Request, hunt_id: str) -> Response:
    _, db, _, _, _ = _deps(request)
    data = db.get_cyber_hunt(hunt_id)
    if not data:
        raise HTTPException(status_code=404, detail="Cyber hunt dossier not found.")
    bundle = build_stix2_bundle(CyberHuntReport(**data))
    return Response(
        content=json.dumps(bundle, indent=2),
        media_type="application/stix+json",
        headers={"Content-Disposition": f'attachment; filename="casefile_stix2_{hunt_id[:8]}.json"'},
    )


@router.get("/watchlists", response_model=list[WatchlistItem])
def list_watchlists_endpoint(request: Request, limit: int = 50) -> list[WatchlistItem]:
    _, db, _, _, _ = _deps(request)
    rows = db.list_watchlists(limit=min(limit, 100))
    return [WatchlistItem(**{**r, "enabled": bool(r["enabled"])}) for r in rows]


@router.post("/watchlists", response_model=WatchlistItem)
def create_watchlist_endpoint(request: Request, payload: WatchlistCreateRequest) -> WatchlistItem:
    _, db, _, _, _ = _deps(request)
    if not payload.target_query or len(payload.target_query.strip()) < 2:
        raise HTTPException(status_code=400, detail="Target query or domain is required.")
    wid = str(uuid.uuid4())[:12]
    row = db.create_watchlist(
        watchlist_id=wid,
        watch_type=payload.watch_type,
        target_query=payload.target_query.strip(),
        entity_qid=payload.entity_qid,
        interval_minutes=payload.interval_minutes,
    )
    return WatchlistItem(**{**row, "enabled": bool(row["enabled"])})


@router.post("/watchlists/{watchlist_id}/run")
async def trigger_watchlist_run_now(request: Request, watchlist_id: str) -> dict[str, Any]:
    settings, db, registry, _, _ = _deps(request)
    wl = db.get_watchlist(watchlist_id)
    if not wl:
        raise HTTPException(status_code=404, detail="Watchlist item not found.")
    return await run_in_threadpool(
        evaluate_watchlist_row,
        wl,
        db=db,
        settings=settings,
        registry=registry,
    )


@router.patch("/watchlists/{watchlist_id}", response_model=WatchlistItem)
def toggle_watchlist_endpoint(
    request: Request,
    watchlist_id: str,
    payload: WatchlistToggleRequest,
) -> WatchlistItem:
    _, db, _, _, _ = _deps(request)
    row = db.toggle_watchlist(watchlist_id, payload.enabled)
    if not row:
        raise HTTPException(status_code=404, detail="Watchlist item not found.")
    return WatchlistItem(**{**row, "enabled": bool(row["enabled"])})


@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist_endpoint(request: Request, watchlist_id: str) -> dict[str, bool]:
    _, db, _, _, _ = _deps(request)
    ok = db.delete_watchlist(watchlist_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Watchlist item not found.")
    return {"deleted": True}


@router.get("/alerts", response_model=list[ThreatAlertItem])
def list_alerts_endpoint(request: Request, unack_only: bool = False, limit: int = 40) -> list[ThreatAlertItem]:
    _, db, _, _, _ = _deps(request)
    rows = db.list_threat_alerts(limit=min(limit, 100), unack_only=unack_only)
    return [ThreatAlertItem(**{**r, "acknowledged": bool(r["acknowledged"])}) for r in rows]


@router.post("/alerts/{alert_id}/ack")
def acknowledge_alert_endpoint(request: Request, alert_id: str) -> dict[str, bool]:
    _, db, _, _, _ = _deps(request)
    ok = db.ack_threat_alert(alert_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Threat alert not found.")
    return {"acknowledged": True}
