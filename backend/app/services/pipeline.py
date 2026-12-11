"""End-to-end multimodal analysis pipeline orchestrating Layers 1-4."""

from __future__ import annotations

import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from app.core.config import Settings
from app.db.database import Database, utc_now_iso
from app.schemas.analysis import (
    AnalysisReport,
    AudioForensicsInfo,
    ClaimAnalysisInfo,
    EvidenceReceipt,
    FrameTimelinePoint,
    GroundedSource,
    LedgerProof,
    NearDuplicateMatch,
    ProvenanceInfo,
    UrlRedirectHop,
    VerdictAxisSummary,
    VisualForensicsInfo,
)
from app.services.forensics.av_sync import analyze_av_mouth_sync
from app.services.forensics.ocr_extractor import extract_ocr_text_local
from app.services.forensics.provenance import check_creation_vs_claim_date, inspect_provenance
from app.services.cyber.ioc_parser import count_total_iocs, extract_iocs_from_text_and_image
from app.services.forensics.visual_signals import (
    compute_dhash_hex,
    generate_ela_artifact,
    generate_fft_artifact,
    save_aligned_preview,
)
from app.services.media.ingestor import (
    IngestedInput,
    compute_sha256_bytes,
    compute_sha256_file,
    detect_media_type,
    extract_audio_wav,
    extract_video_keyframes,
    ingest_url,
    probe_media,
)
from app.services.ml.model_registry import ModelRegistry
from app.services.scoring.verdict_engine import build_multimodal_branch_status, evaluate_calibrated_case
from app.services.verification.factcheck import (
    check_wayback_snapshot,
    search_exa_context,
    search_gdelt_news,
    search_google_factcheck,
    search_google_news_rss,
    search_local_radar_matches,
    search_reddit_context,
    search_wikimedia_commons,
    search_wikipedia_context,
)
from app.services.verification.gemini_reasoner import GeminiReasoner


def _artifact_url(settings: Settings, report_id: str, filename: str) -> str:
    return f"{settings.backend_public_url.rstrip('/')}/artifacts/{report_id}/{filename}"


def _dedupe_sources(sources: list[GroundedSource]) -> list[GroundedSource]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out: list[GroundedSource] = []
    for s in sources:
        norm_title = " ".join(s.title.lower().split())[:60]
        if s.url and s.url not in seen_urls and norm_title not in seen_titles:
            seen_urls.add(s.url)
            seen_titles.add(norm_title)
            out.append(s)
    return out


def run_analysis_pipeline(
    *,
    job_id: str,
    report_id: str,
    settings: Settings,
    db: Database,
    registry: ModelRegistry,
    reasoner: GeminiReasoner,
    source_type: Literal["upload", "url", "extension", "radar"],
    uploaded_file_path: Path | None = None,
    uploaded_content_type: str | None = None,
    input_url: str | None = None,
    preferred_media_url: str | None = None,
    input_caption: str | None = None,
    radar_item_id: str | None = None,
    analysis_mode: Literal["auto", "deepfake", "misinformation"] = "auto",
) -> str:
    """Execute full multimodal deepfake + misinformation pipeline and save AnalysisReport to SQLite."""
    artifacts_dir = settings.artifacts_dir / report_id
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    try:
        db.update_job(job_id, status="running", current_step="Ingesting media & metadata...", progress_pct=10)

        # 1. Ingestion
        if uploaded_file_path is not None:
            mtype = detect_media_type(uploaded_file_path, uploaded_content_type)
            ingested = IngestedInput(
                media_type=mtype,
                file_path=uploaded_file_path,
                sha256_hash=compute_sha256_file(uploaded_file_path),
                extracted_caption=input_caption,
            )
        elif input_url:
            ingested = ingest_url(
                input_url,
                artifacts_dir / "raw_ingest",
                preferred_media_url=preferred_media_url,
                user_caption=input_caption,
                max_upload_mb=settings.max_upload_mb,
                max_video_seconds=settings.max_video_seconds,
                settings=settings,
            )
            notes.extend(ingested.notes or [])
        elif input_caption and input_caption.strip():
            clean_txt = input_caption.strip()
            ingested = IngestedInput(
                media_type="text",
                file_path=None,
                sha256_hash=compute_sha256_bytes(clean_txt.encode("utf-8")),
                extracted_caption=clean_txt,
            )
        else:
            raise ValueError("Provide a media file, a public URL, or a caption/claim to verify.")

        effective_caption = ingested.extracted_caption or input_caption
        receipts: list[EvidenceReceipt] = []

        # 2. Layer 1: Provenance, Creation Date Check & ffprobe
        db.update_job(job_id, current_step="Checking C2PA provenance & container tags...", progress_pct=25)
        ffprobe_meta = probe_media(ingested.file_path) if ingested.file_path else None
        source_media_url: str | None = None
        media_meta_summary: str | None = None
        if ingested.file_path:
            ext = ingested.file_path.suffix.lower() or (
                ".mp4" if ingested.media_type == "video" else ".mp3" if ingested.media_type == "audio" else ".jpg"
            )
            media_copy = artifacts_dir / f"source_media{ext}"
            if ingested.file_path != media_copy:
                shutil.copy2(ingested.file_path, media_copy)
            if ingested.media_type in {"audio", "video"}:
                source_media_url = f"{settings.backend_public_url.rstrip('/')}/api/reports/{report_id}/media"

            if ingested.media_type == "image":
                from PIL import Image as PILImage
                try:
                    with PILImage.open(ingested.file_path) as im:
                        media_meta_summary = f"image · {im.width}×{im.height}"
                except Exception:
                    media_meta_summary = "image"
            elif ingested.media_type == "video" and ffprobe_meta:
                dur = float(ffprobe_meta.get("duration_sec") or 0)
                mins, secs = divmod(int(round(dur)), 60)
                h_px = ffprobe_meta.get("height")
                res_part = f" · {h_px}p" if h_px else ""
                media_meta_summary = f"video · {mins}:{secs:02d}{res_part}"
            elif ingested.media_type == "audio" and ffprobe_meta:
                dur = float(ffprobe_meta.get("duration_sec") or 0)
                mins, secs = divmod(int(round(dur)), 60)
                media_meta_summary = f"audio · {mins}:{secs:02d}"

            provenance, prov_receipts = inspect_provenance(ingested.file_path, ingested.media_type, ffprobe_meta)
            receipts.extend(prov_receipts)
            if analysis_mode != "deepfake":
                date_receipt, date_risk = check_creation_vs_claim_date(provenance, effective_caption)
                if date_receipt:
                    receipts.append(date_receipt)
            else:
                date_risk = 0.0
        else:
            media_meta_summary = "text claim"
            provenance = ProvenanceInfo()
            date_risk = 0.0

        # 3. Decompose Video or prepare Image/Audio inputs
        visual = VisualForensicsInfo()
        audio = AudioForensicsInfo()
        gemini_image_paths: list[Path] = []
        gemini_visual_paths: list[Path] = []
        audio_wav_path: Path | None = None
        frames: list[tuple[float, Path]] = []
        sync_risk = 0.0
        dhashes_to_store: list[tuple[int, str]] = []
        near_dups: list[dict] = []

        if ingested.media_type == "image" and ingested.file_path:
            db.update_job(job_id, current_step="Running ELA, FFT & AI deepfake vision forensics...", progress_pct=42)
            preview_path = save_aligned_preview(ingested.file_path, artifacts_dir / "preview.jpg")
            ela_path = artifacts_dir / "ela.png"
            fft_path = artifacts_dir / "fft.png"
            saliency_path = artifacts_dir / "saliency.png"

            ela_score = generate_ela_artifact(preview_path, ela_path)
            fft_score = generate_fft_artifact(preview_path, fft_path)
            vis_res = registry.analyze_image(preview_path, out_saliency_path=saliency_path)
            img_dhash = compute_dhash_hex(preview_path)
            if img_dhash:
                dhashes_to_store.append((0, img_dhash))
                near_dups = db.find_near_duplicates(img_dhash, max_distance=8, exclude_report_id=report_id)

            visual = VisualForensicsInfo(
                analyzed=True,
                ml_fake_probability=vis_res.fake_probability,
                model_used=vis_res.model_used,
                ela_anomaly_score=ela_score,
                fft_anomaly_score=fft_score,
                original_preview_url=_artifact_url(settings, report_id, "preview.jpg"),
                ela_url=_artifact_url(settings, report_id, "ela.png"),
                fft_url=_artifact_url(settings, report_id, "fft.png"),
                saliency_url=_artifact_url(settings, report_id, "saliency.png") if vis_res.saliency_written else None,
            )
            gemini_image_paths = [preview_path]

            receipts.append(
                EvidenceReceipt(
                    id="R-VIS",
                    modality="visual",
                    severity="critical" if vis_res.fake_probability >= 0.65 else ("warning" if vis_res.fake_probability >= 0.45 else "info"),
                    title="Vision Deepfake Classifier",
                    explanation=(
                        f"Vision model ({vis_res.model_used}) scored synthetic probability at {vis_res.fake_probability * 100:.1f}%"
                        + (
                            f" (including tight face-ROI check across {vis_res.faces_detected} face(s): {vis_res.face_crop_probability * 100:.1f}%)."
                            if vis_res.faces_detected > 0 and vis_res.face_crop_probability is not None
                            else "."
                        )
                    ),
                    artifact_url=visual.saliency_url,
                    metric_value=f"{vis_res.fake_probability * 100:.1f}% fake",
                )
            )
            receipts.append(
                EvidenceReceipt(
                    id="R-ELA",
                    modality="visual",
                    severity="warning" if ela_score >= 55.0 else "info",
                    title="Error Level Analysis (Compression Consistency)",
                    explanation=f"Regional JPEG recompression contrast scored {ela_score:.1f}/100.",
                    artifact_url=visual.ela_url,
                    metric_value=f"{ela_score:.1f}/100",
                )
            )
            receipts.append(
                EvidenceReceipt(
                    id="R-FFT",
                    modality="visual",
                    severity="warning" if fft_score >= 55.0 else "info",
                    title="2D FFT Frequency Spectrum",
                    explanation=f"High-frequency periodic upsampling anomaly scored {fft_score:.1f}/100.",
                    artifact_url=visual.fft_url,
                    metric_value=f"{fft_score:.1f}/100",
                )
            )

        elif ingested.media_type == "video" and ingested.file_path:
            db.update_job(job_id, current_step="Decomposing video keyframes & audio track...", progress_pct=40)
            frames = extract_video_keyframes(ingested.file_path, artifacts_dir / "frames", max_frames=8)
            frame_points: list[FrameTimelinePoint] = []
            max_prob = -1.0
            max_idx = 0

            for idx, (ts, raw_frame) in enumerate(frames):
                aligned_name = f"frame_{idx:02d}_preview.jpg"
                sal_name = f"frame_{idx:02d}_saliency.png"
                ela_name = f"frame_{idx:02d}_ela.png"
                aligned_path = save_aligned_preview(raw_frame, artifacts_dir / aligned_name, max_dim=800)
                vis_res = registry.analyze_image(aligned_path, out_saliency_path=artifacts_dir / sal_name)
                ela_val = generate_ela_artifact(aligned_path, artifacts_dir / ela_name)

                if vis_res.fake_probability > max_prob:
                    max_prob = vis_res.fake_probability
                    max_idx = idx

                frame_points.append(
                    FrameTimelinePoint(
                        frame_index=idx,
                        timestamp_sec=ts,
                        fake_probability=vis_res.fake_probability,
                        thumbnail_url=_artifact_url(settings, report_id, aligned_name),
                        ela_url=_artifact_url(settings, report_id, ela_name),
                        heatmap_url=_artifact_url(settings, report_id, sal_name) if vis_res.saliency_written else None,
                    )
                )

            if frame_points:
                peak_frame_file = artifacts_dir / f"frame_{max_idx:02d}_preview.jpg"
                fft_val = generate_fft_artifact(peak_frame_file, artifacts_dir / "fft.png")
                peak_ela = generate_ela_artifact(peak_frame_file, artifacts_dir / "ela.png")
                probs = [fp.fake_probability for fp in frame_points]
                blended_prob = round(0.65 * max(probs) + 0.35 * (sum(probs) / len(probs)), 4)

                visual = VisualForensicsInfo(
                    analyzed=True,
                    ml_fake_probability=blended_prob,
                    model_used=settings.vision_model_id,
                    ela_anomaly_score=peak_ela,
                    fft_anomaly_score=fft_val,
                    original_preview_url=frame_points[max_idx].thumbnail_url,
                    ela_url=_artifact_url(settings, report_id, "ela.png"),
                    fft_url=_artifact_url(settings, report_id, "fft.png"),
                    saliency_url=frame_points[max_idx].heatmap_url,
                    frame_timeline=frame_points,
                )
                sample_indices = sorted({0, max_idx, len(frame_points) // 2, len(frame_points) - 1})
                gemini_image_paths = [artifacts_dir / f"frame_{i:02d}_preview.jpg" for i in sample_indices]
                for fi, fp_path in enumerate(gemini_image_paths):
                    fh = compute_dhash_hex(fp_path)
                    if fh:
                        dhashes_to_store.append((fi, fh))
                        if not near_dups:
                            near_dups = db.find_near_duplicates(fh, max_distance=8, exclude_report_id=report_id)

                receipts.append(
                    EvidenceReceipt(
                        id="R-VIS",
                        modality="visual",
                        severity="critical" if blended_prob >= 0.65 else ("warning" if blended_prob >= 0.45 else "info"),
                        title="Video Keyframe Timeline Forensics",
                        explanation=(
                            f"Analyzed {len(frame_points)} keyframes. Peak synthetic frame probability "
                            f"{max(probs) * 100:.1f}% occurred at {frame_points[max_idx].timestamp_sec:.1f}s."
                        ),
                        artifact_url=visual.saliency_url,
                        timestamp_range=f"{frame_points[max_idx].timestamp_sec:.1f}s",
                        metric_value=f"{blended_prob * 100:.1f}%",
                    )
                )

            if ffprobe_meta and ffprobe_meta.get("has_audio"):
                wav_candidate = artifacts_dir / "audio_track.wav"
                if extract_audio_wav(ingested.file_path, wav_candidate, max_seconds=settings.max_video_seconds):
                    audio_wav_path = wav_candidate

        elif ingested.media_type == "audio" and ingested.file_path:
            wav_candidate = artifacts_dir / "audio_track.wav"
            if extract_audio_wav(ingested.file_path, wav_candidate, max_seconds=settings.max_video_seconds):
                audio_wav_path = wav_candidate

        if visual.analyzed and gemini_image_paths:
            face_crop_path = registry.save_primary_face_crop(gemini_image_paths[0], artifacts_dir / "face_crop.jpg")
            gemini_visual_paths = [gemini_image_paths[0]] + ([face_crop_path] if face_crop_path else []) + gemini_image_paths[1:3]

        # 4. Audio Spoof Forensics (for Audio or Video with Audio)
        if audio_wav_path is not None:
            db.update_job(job_id, current_step="Running chunked audio deepfake & spectrogram analysis...", progress_pct=58)
            spec_path = artifacts_dir / "mel_spectrogram.png"
            aud_res = registry.analyze_audio(audio_wav_path, out_spectrogram_path=spec_path)
            audio = AudioForensicsInfo(
                analyzed=True,
                has_audio_stream=True,
                duration_sec=aud_res.duration_sec,
                ml_spoof_probability=aud_res.overall_spoof_probability,
                peak_chunk_probability=aud_res.peak_chunk_probability,
                model_used=aud_res.model_used,
                spectrogram_url=_artifact_url(settings, report_id, "mel_spectrogram.png"),
                chunk_timeline=aud_res.chunks,
            )
            flagged_chunks = [c for c in aud_res.chunks if c.spoof_probability >= 0.55]
            peak_chunk = max(aud_res.chunks, key=lambda c: c.spoof_probability) if aud_res.chunks else None
            receipts.append(
                EvidenceReceipt(
                    id="R-AUD",
                    modality="audio",
                    severity="critical" if aud_res.peak_chunk_probability >= 0.65 else ("warning" if aud_res.peak_chunk_probability >= 0.50 else "info"),
                    title="Voice & Audio Spoof Analysis",
                    explanation=(
                        f"Scanned {len(aud_res.chunks)} audio windows ({aud_res.duration_sec:.1f}s) with {aud_res.model_used}. "
                        f"Peak spoof probability {aud_res.peak_chunk_probability * 100:.1f}% "
                        f"({len(flagged_chunks)} flagged segment(s))."
                    ),
                    artifact_url=audio.spectrogram_url,
                    timestamp_range=f"{peak_chunk.start_sec:.1f}s–{peak_chunk.end_sec:.1f}s" if peak_chunk else None,
                    metric_value=f"{aud_res.peak_chunk_probability * 100:.1f}% peak",
                )
            )
        elif ingested.media_type == "video":
            notes.append("Video contains no audio track; audio spoofing excluded from media score.")

        # 4b. Local Audio-Visual Lip Activity Check (when both frames and audio track exist)
        if frames and audio_wav_path is not None:
            sync_receipt, sync_risk = analyze_av_mouth_sync(frames, audio_wav_path)
            if sync_receipt:
                receipts.append(sync_receipt)

        # 5. Layer 3: Claim Extraction, Cross-Modal Consistency, Fact Check & Grounded Search
        run_claim_evidence = analysis_mode != "deepfake"
        if run_claim_evidence:
            db.update_job(job_id, current_step="Extracting claims & checking live web evidence...", progress_pct=75)
            extraction, ext_note = reasoner.extract_claims_and_cross_modal(
                caption=effective_caption,
                image_paths=gemini_image_paths,
                audio_wav_path=audio_wav_path,
            )
            if ext_note:
                notes.append(ext_note)

            if extraction.transcript:
                audio.transcript = extraction.transcript
            elif getattr(ingested, "extracted_transcript", None):
                audio.transcript = ingested.extracted_transcript
                if not extraction.extracted_claims:
                    extraction.extracted_claims = [str(ingested.extracted_transcript)[:240]]
            elif audio_wav_path is not None:
                local_tx = registry.transcribe_audio_local(audio_wav_path, audio.chunk_timeline)
                if local_tx:
                    audio.transcript = local_tx
                    if not extraction.extracted_claims:
                        extraction.extracted_claims = [local_tx[:240]]

            # Local CPU ONNX OCR fallback for meme / tweet / WhatsApp screenshots
            if gemini_image_paths and not extraction.ocr_text:
                local_ocr = extract_ocr_text_local(gemini_image_paths)
                if local_ocr:
                    extraction.ocr_text = local_ocr
                    notes.append("Extracted embedded on-screen text locally via RapidOCR ONNX engine.")
                    if not extraction.extracted_claims:
                        extraction.extracted_claims = [local_ocr[:240]]

            if extraction.ocr_text and len(extraction.ocr_text.strip()) >= 12:
                receipts.append(
                    EvidenceReceipt(
                        id="R-OCR",
                        modality="cross_modal",
                        severity="info",
                        title="On-Screen Text & Meme OCR Extraction",
                        explanation=f"Detected readable overlay text: \"{extraction.ocr_text[:220]}\".",
                        metric_value=f"{len(extraction.ocr_text)} chars",
                    )
                )

            # Auto-pivot QR payloads & embedded IOC URLs / crypto wallets for Cyber Hunt inspection
            try:
                qr_img = gemini_image_paths[0] if gemini_image_paths else None
                ioc_blob = " ".join(p for p in [effective_caption or "", extraction.ocr_text or ""] if p.strip())
                parsed_iocs, _ = extract_iocs_from_text_and_image(ioc_blob, image_path=qr_img)
                ioc_total = count_total_iocs(parsed_iocs)
                if parsed_iocs.qr_payloads or parsed_iocs.crypto_addresses or parsed_iocs.urls:
                    sample_items = (parsed_iocs.qr_payloads + parsed_iocs.urls + parsed_iocs.crypto_addresses)[:3]
                    receipts.append(
                        EvidenceReceipt(
                            id="R-QR",
                            modality="cross_modal",
                            severity="warning" if (parsed_iocs.qr_payloads or parsed_iocs.crypto_addresses) else "info",
                            title="Embedded IOC & QR Payload Discovery",
                            explanation=(
                                f"Extracted {ioc_total} cyber indicator(s) "
                                f"({len(parsed_iocs.qr_payloads)} QR, {len(parsed_iocs.urls)} URL, {len(parsed_iocs.crypto_addresses)} wallet): "
                                f"{', '.join(sample_items)}. Pivot via Cyber Hunt (/hunt) to audit infrastructure."
                            ),
                            metric_value=f"{ioc_total} IOC(s)",
                        )
                    )
            except Exception:
                pass
        else:
            from app.services.verification.gemini_reasoner import _ExtractionOutput
            db.update_job(job_id, current_step="Generating AI & deepfake forensic reasoning...", progress_pct=78)
            extraction = _ExtractionOutput()
            notes.append("Multimodal deepfake mode: focused strictly on AI/manipulation reasoning without external web evidence.")

        if near_dups:
            top_dup = near_dups[0]
            receipts.append(
                EvidenceReceipt(
                    id="R-DUP",
                    modality="provenance",
                    severity="warning" if "REFUTED" in top_dup["verdict_stamp"].upper() or "MANIPULATION" in top_dup["verdict_stamp"].upper() else "info",
                    title="Perceptual Fingerprint Match (dHash)",
                    explanation=(
                        f"Matches previously archived Casefile {top_dup['report_id']} "
                        f"(64-bit Hamming distance {top_dup['hamming_distance']}/64, verdict: {top_dup['verdict_stamp']}) "
                        "despite possible resizing or recompression."
                    ),
                    metric_value=f"dist={top_dup['hamming_distance']}",
                )
            )

        # Query Fact Check API + Exa + Reddit + GDELT + Google News RSS + Wikipedia + Commons + Wayback concurrently
        lookup_query = (
            (
                extraction.extracted_claims[0]
                if extraction.extracted_claims
                else (effective_caption or extraction.ocr_text or extraction.transcript or "")
            )
            if run_claim_evidence
            else ""
        )
        radar_matches = search_local_radar_matches(db, lookup_query, limit=3) if lookup_query else []

        def _safe_fut(fut: Any, default: Any) -> Any:
            try:
                return fut.result(timeout=18.0)
            except Exception:
                return default

        with ThreadPoolExecutor(max_workers=9, thread_name_prefix="verilens-web") as web_pool:
            fut_fc = web_pool.submit(search_google_factcheck, lookup_query, settings.effective_factcheck_key, 4) if lookup_query else None
            fut_exa = web_pool.submit(search_exa_context, lookup_query, 3) if lookup_query else None
            fut_reddit = web_pool.submit(search_reddit_context, lookup_query, 2) if lookup_query else None
            fut_gdelt = web_pool.submit(search_gdelt_news, lookup_query, 4) if lookup_query else None
            fut_gnews = web_pool.submit(search_google_news_rss, lookup_query, 4) if lookup_query else None
            fut_wiki = web_pool.submit(search_wikipedia_context, lookup_query, 2) if lookup_query else None
            fut_commons = web_pool.submit(search_wikimedia_commons, lookup_query, 2) if lookup_query else None
            fut_wayback = web_pool.submit(check_wayback_snapshot, input_url) if (input_url and run_claim_evidence) else None
            fut_grounded = (
                web_pool.submit(
                    reasoner.run_grounded_fact_check,
                    caption=effective_caption,
                    extraction=extraction,
                    image_paths=gemini_image_paths,
                )
                if run_claim_evidence
                else None
            )
            fut_gem_visual = (
                web_pool.submit(
                    reasoner.analyze_visual_authenticity,
                    image_paths=gemini_visual_paths,
                    context_note=effective_caption,
                    media_type=ingested.media_type,
                )
                if (visual.analyzed and gemini_visual_paths)
                else None
            )

            fc_sources = _safe_fut(fut_fc, []) if fut_fc else []
            exa_sources = _safe_fut(fut_exa, []) if fut_exa else []
            reddit_sources = _safe_fut(fut_reddit, []) if fut_reddit else []
            gdelt_sources = _safe_fut(fut_gdelt, []) if fut_gdelt else []
            gnews_sources = _safe_fut(fut_gnews, []) if fut_gnews else []
            wiki_sources = _safe_fut(fut_wiki, []) if fut_wiki else []
            commons_sources = _safe_fut(fut_commons, []) if fut_commons else []
            wayback_snap = _safe_fut(fut_wayback, None) if fut_wayback else None
            grounded = _safe_fut(fut_grounded, {"analyzed": False, "sources": []}) if fut_grounded else {"analyzed": False, "sources": []}
            gem_vis = _safe_fut(fut_gem_visual, None) if fut_gem_visual else None

        if isinstance(gem_vis, dict) and gem_vis.get("analyzed"):
            visual.gemini_visual_probability = gem_vis.get("fake_probability")
            visual.gemini_visual_verdict = gem_vis.get("verdict")
            visual.gemini_visual_category = gem_vis.get("manipulation_type")
            visual.gemini_visual_artifacts = gem_vis.get("observed_artifacts") or []
            visual.gemini_visual_summary = gem_vis.get("summary")

            g_prob = visual.gemini_visual_probability if visual.gemini_visual_probability is not None else 0.5
            g_verdict = visual.gemini_visual_verdict or "uncertain"
            g_cat = visual.gemini_visual_category or "uncertain"
            g_arts = "; ".join(visual.gemini_visual_artifacts[:3])
            receipts.append(
                EvidenceReceipt(
                    id="R-GEM-VIS",
                    modality="visual",
                    severity="critical" if (g_verdict == "fake" and g_prob >= 0.70) else ("warning" if (g_prob >= 0.45 or g_verdict == "fake") else "info"),
                    title="Gemini 2.5 Visual Deepfake Inspector",
                    explanation=(
                        (visual.gemini_visual_summary or f"Gemini 2.5 rated visual manipulation probability at {g_prob * 100:.0f}%.")
                        + (f" Observed cues: {g_arts}." if g_arts else "")
                    ),
                    artifact_url=visual.original_preview_url,
                    metric_value=f"{g_prob * 100:.0f}% ({g_verdict} · {g_cat})",
                )
            )

        if grounded.get("note"):
            notes.append(str(grounded["note"]))

        extra_sources = [*( [wayback_snap] if wayback_snap else [] ), *wiki_sources, *commons_sources]
        merged_sources = _dedupe_sources(
            [
                *fc_sources,
                *radar_matches,
                *(grounded.get("sources") or []),
                *exa_sources,
                *gdelt_sources,
                *gnews_sources,
                *reddit_sources,
                *extra_sources,
            ]
        )

        if not grounded.get("analyzed") and reasoner.available and merged_sources:
            fallback_eval = reasoner.evaluate_claim_with_sources(
                caption=effective_caption,
                extraction=extraction,
                sources=merged_sources,
            )
            if fallback_eval.get("analyzed"):
                grounded = {
                    **grounded,
                    "analyzed": True,
                    "verdict": fallback_eval.get("verdict"),
                    "claim_misleading_score": fallback_eval.get("claim_misleading_score"),
                    "summary": fallback_eval.get("summary"),
                }

        fallback_summary = grounded.get("summary")
        if not fallback_summary and merged_sources:
            fallback_summary = (
                f"Retrieved {len(merged_sources)} external news/fact-check reference(s) matching the claim keywords."
            )

        effective_cross_modal_risk = max(
            extraction.cross_modal_risk_score or 0.0,
            date_risk,
            sync_risk,
        )
        cross_modal_desc = extraction.cross_modal_mismatch
        if not cross_modal_desc and date_risk >= 60.0:
            cross_modal_desc = "File creation metadata pre-dates the claimed event timeframe."
        elif not cross_modal_desc and sync_risk >= 60.0:
            cross_modal_desc = "Detected active speech audio with minimal frontal-face mouth movement."

        claims = ClaimAnalysisInfo(
            analyzed=bool(grounded.get("analyzed") or merged_sources or extraction.extracted_claims),
            extracted_claims=extraction.extracted_claims,
            ocr_text=extraction.ocr_text,
            cross_modal_mismatch=cross_modal_desc,
            cross_modal_risk_score=round(effective_cross_modal_risk, 1)
            if (effective_caption or extraction.transcript or extraction.ocr_text or date_risk > 0 or sync_risk > 0)
            else None,
            search_queries_used=grounded.get("search_queries") or [],
            sources=merged_sources[:10],
            factcheck_verdict_summary=fallback_summary,
        )

        if extraction.cross_modal_mismatch and extraction.cross_modal_risk_score >= 30.0:
            receipts.append(
                EvidenceReceipt(
                    id="R-XMOD",
                    modality="cross_modal",
                    severity="critical" if extraction.cross_modal_risk_score >= 65.0 else "warning",
                    title="Cross-Modal Consistency Check",
                    explanation=extraction.cross_modal_mismatch,
                    metric_value=f"{extraction.cross_modal_risk_score:.0f}/100 mismatch",
                )
            )

        for idx, src in enumerate(merged_sources[:4], start=1):
            receipts.append(
                EvidenceReceipt(
                    id=f"R-WEB-{idx}",
                    modality="external",
                    severity="warning" if src.rating and any(k in src.rating.lower() for k in ("false", "fake", "misleading", "altered")) else "info",
                    title=f"{src.publisher or src.source_kind.upper()}: {src.title[:70]}",
                    explanation=src.snippet or (f"Rated: {src.rating}" if src.rating else "External reference retrieved during verification."),
                    source_url=src.url,
                    metric_value=src.rating,
                )
            )

        # 6. Layer 4: Calibrated Casefile Verdict + Stage-Gated Synthesis
        db.update_job(job_id, current_step="Synthesizing Evidence Dossier & Proof Card...", progress_pct=90)
        visual.multimodal_branch_status = build_multimodal_branch_status(visual, audio)
        cal = evaluate_calibrated_case(
            media_type=ingested.media_type,
            source_type=source_type,
            provenance=provenance,
            visual=visual,
            audio=audio,
            claims=claims,
            grounded_claim_score=grounded.get("claim_misleading_score"),
            grounded_verdict=grounded.get("verdict"),
            av_sync_risk=sync_risk,
            date_risk=date_risk,
        )

        summary_text, takeaways = reasoner.synthesize_stage_gated_summary(
            verdict_label=cal.verdict_label,
            media_score=cal.media_authenticity_score,
            claim_score=cal.claim_veracity_score,
            receipts=receipts,
            analysis_mode=analysis_mode,
        )

        report = AnalysisReport(
            id=report_id,
            created_at=utc_now_iso(),
            analysis_mode=analysis_mode,
            source_type=source_type,
            media_type=ingested.media_type,
            media_meta_summary=media_meta_summary,
            input_caption=effective_caption,
            input_url=input_url,
            sha256_hash=ingested.sha256_hash,
            report_url=f"{settings.frontend_public_url.rstrip('/')}/report/{report_id}",
            proof_card_url=f"{settings.backend_public_url.rstrip('/')}/api/reports/{report_id}/proof-card.png",
            dossier_pdf_url=f"{settings.backend_public_url.rstrip('/')}/api/reports/{report_id}/dossier.pdf",
            source_media_url=source_media_url,
            verdict=VerdictAxisSummary(
                verdict_label=cal.verdict_label,
                verdict_stamp=cal.verdict_stamp,
                stamp_tone=cal.stamp_tone,
                media_authenticity_score=cal.media_authenticity_score,
                claim_veracity_score=cal.claim_veracity_score,
                confidence=cal.confidence,
                evidence_sufficiency=cal.evidence_sufficiency,
                signal_agreement=cal.signal_agreement,
                provenance_integrity=cal.provenance_integrity,
                signal_matrix=cal.signal_matrix,
                provenance_chain=cal.provenance_chain,
                provenance_note=cal.provenance_note,
                counterfactuals=cal.counterfactuals,
                plain_english_summary=summary_text,
                key_takeaways=takeaways,
            ),
            provenance=provenance,
            visual=visual,
            audio=audio,
            claims=claims,
            receipts=receipts,
            redirect_hops=[UrlRedirectHop(**h) for h in (getattr(ingested, "redirect_hops", None) or [])],
            near_duplicates=[NearDuplicateMatch(**m) for m in near_dups],
            scraping_method=getattr(ingested, "scraping_method", None),
            processing_notes=notes,
        )

        ledger_entry = db.save_report(report.model_dump(), thumbnail_url=visual.original_preview_url)
        report.ledger_proof = LedgerProof(
            seq=ledger_entry["seq"],
            entry_hash=ledger_entry["entry_hash"],
            prev_hash=ledger_entry["prev_hash"],
            verified=True,
        )
        if dhashes_to_store:
            db.save_fingerprints(report_id, dhashes_to_store)
        if radar_item_id:
            db.link_radar_report(radar_item_id, report_id)

        db.update_job(
            job_id,
            status="completed",
            current_step="Analysis complete",
            progress_pct=100,
            report_id=report_id,
        )
        return report_id

    except Exception as exc:
        db.update_job(
            job_id,
            status="failed",
            current_step="Analysis failed",
            progress_pct=100,
            error_message=str(exc),
        )
        raise
