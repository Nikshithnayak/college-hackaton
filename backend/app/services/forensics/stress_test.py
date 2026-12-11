"""Real WhatsApp-style forward-chain recompression & fragility battery (never simulated)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from PIL import Image

from app.core.config import Settings
from app.schemas.analysis import (
    AudioForensicsInfo,
    ClaimAnalysisInfo,
    ForwardHopResult,
    ProvenanceInfo,
    VisualForensicsInfo,
)
from app.services.forensics.visual_signals import (
    generate_ela_artifact,
    generate_fft_artifact,
    save_aligned_preview,
)
from app.services.media.ingestor import extract_audio_wav, extract_video_keyframes
from app.services.ml.model_registry import ModelRegistry
from app.services.scoring.verdict_engine import evaluate_calibrated_case


FORWARD_SPECS = [
    (1, "1 forward (Social HD)", 1024, 75, "96k"),
    (2, "2 forwards (Re-compressed)", 720, 54, "48k"),
    (3, "3 forwards (Low-res forward)", 480, 36, "24k"),
]


def run_forward_stress_test(
    *,
    report_dict: dict[str, Any],
    settings: Settings,
    registry: ModelRegistry,
) -> list[ForwardHopResult]:
    """Re-compress the actual submitted image/audio/video through 3 forwarding hops and re-run real detectors."""
    report_id = str(report_dict["id"])
    media_type = str(report_dict["media_type"])
    report_dir = settings.artifacts_dir / report_id

    if media_type == "text":
        return []

    verdict = report_dict["verdict"]
    hop0 = ForwardHopResult(
        hop=0,
        hop_label="Original submission",
        resolution_note=report_dict.get("media_meta_summary") or "Original file",
        verdict_stamp=verdict["verdict_stamp"],
        stamp_tone=verdict["stamp_tone"],
        evidence_sufficiency=verdict["evidence_sufficiency"],
        signal_agreement=verdict["signal_agreement"],
        provenance_integrity=verdict["provenance_integrity"],
        signals=verdict["signal_matrix"],
    )

    stress_dir = report_dir / "stress_test"
    stress_dir.mkdir(parents=True, exist_ok=True)
    provenance = ProvenanceInfo(**report_dict["provenance"])
    claims = ClaimAnalysisInfo(**report_dict["claims"])
    results: list[ForwardHopResult] = [hop0]

    # Locate source image or source audio/video file
    source_matches = sorted(report_dir.glob("source_media.*"))
    source_file = source_matches[0] if source_matches else None
    preview_file = report_dir / "preview.jpg"

    for hop_num, label, max_dim, jpeg_q, aud_br in FORWARD_SPECS:
        hop_dir = stress_dir / f"hop_{hop_num}"
        hop_dir.mkdir(parents=True, exist_ok=True)

        # Social re-compression strips original C2PA & camera metadata
        hop_prov = ProvenanceInfo(
            c2pa_present=False,
            c2pa_status="absent",
            metadata_flags=["Re-compressed & metadata stripped during platform forward."],
            exif_summary={},
        )
        hop_visual = VisualForensicsInfo()
        hop_audio = AudioForensicsInfo()
        res_note = f"{max_dim}px · JPEG q={jpeg_q}"

        if media_type == "image":
            base_img = source_file if (source_file and source_file.exists()) else preview_file
            if not base_img.exists():
                break
            recomp_img = hop_dir / "forwarded.jpg"
            with Image.open(base_img) as raw:
                rgb = raw.convert("RGB")
                rgb.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
                rgb.save(recomp_img, format="JPEG", quality=jpeg_q)
                w, h = rgb.size
            res_note = f"{w}×{h} · JPEG q={jpeg_q}"
            aligned = save_aligned_preview(recomp_img, hop_dir / "aligned.jpg", max_dim=max_dim)
            ela_s = generate_ela_artifact(aligned, hop_dir / "ela.png")
            fft_s = generate_fft_artifact(aligned, hop_dir / "fft.png")
            vis_res = registry.analyze_image(aligned, out_saliency_path=None)
            hop_visual = VisualForensicsInfo(
                analyzed=True,
                ml_fake_probability=vis_res.fake_probability,
                model_used=vis_res.model_used,
                ela_anomaly_score=ela_s,
                fft_anomaly_score=fft_s,
            )

        elif media_type == "video" and source_file and source_file.exists():
            recomp_vid = hop_dir / "forwarded.mp4"
            crf = 28 if hop_num == 1 else (34 if hop_num == 2 else 40)
            scale_expr = f"scale='min({max_dim},iw)':-2"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(source_file),
                    "-vf", scale_expr,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", str(crf),
                    "-c:a", "aac", "-b:a", aud_br,
                    str(recomp_vid),
                ],
                capture_output=True,
                timeout=40,
            )
            if not recomp_vid.exists():
                break
            res_note = f"≤{max_dim}p · H.264 crf={crf} · {aud_br}"
            frames = extract_video_keyframes(recomp_vid, hop_dir / "frames", max_frames=3)
            if frames:
                probs: list[float] = []
                elas: list[float] = []
                ffts: list[float] = []
                for idx, (_, fp) in enumerate(frames):
                    aligned = save_aligned_preview(fp, hop_dir / f"f_{idx}.jpg", max_dim=max_dim)
                    probs.append(registry.analyze_image(aligned).fake_probability)
                    elas.append(generate_ela_artifact(aligned, hop_dir / f"ela_{idx}.png"))
                    ffts.append(generate_fft_artifact(aligned, hop_dir / f"fft_{idx}.png"))
                hop_visual = VisualForensicsInfo(
                    analyzed=True,
                    ml_fake_probability=round(0.65 * max(probs) + 0.35 * (sum(probs) / len(probs)), 4),
                    model_used=settings.vision_model_id,
                    ela_anomaly_score=round(max(elas), 2),
                    fft_anomaly_score=round(max(ffts), 2),
                )
            wav_hop = hop_dir / "track.wav"
            if extract_audio_wav(recomp_vid, wav_hop, max_seconds=60):
                aud_res = registry.analyze_audio(wav_hop, out_spectrogram_path=None)
                hop_audio = AudioForensicsInfo(
                    analyzed=True,
                    has_audio_stream=True,
                    duration_sec=aud_res.duration_sec,
                    ml_spoof_probability=aud_res.overall_spoof_probability,
                    peak_chunk_probability=aud_res.peak_chunk_probability,
                    model_used=aud_res.model_used,
                )

        elif media_type == "audio" and source_file and source_file.exists():
            recomp_aud = hop_dir / "forwarded.ogg"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(source_file),
                    "-c:a", "libopus", "-b:a", aud_br, "-ar", "16000",
                    str(recomp_aud),
                ],
                capture_output=True,
                timeout=30,
            )
            wav_hop = hop_dir / "track.wav"
            if recomp_aud.exists() and extract_audio_wav(recomp_aud, wav_hop, max_seconds=60):
                res_note = f"Opus {aud_br} · 16kHz"
                aud_res = registry.analyze_audio(wav_hop, out_spectrogram_path=None)
                hop_audio = AudioForensicsInfo(
                    analyzed=True,
                    has_audio_stream=True,
                    duration_sec=aud_res.duration_sec,
                    ml_spoof_probability=aud_res.overall_spoof_probability,
                    peak_chunk_probability=aud_res.peak_chunk_probability,
                    model_used=aud_res.model_used,
                )

        evaluated = evaluate_calibrated_case(
            media_type=media_type,
            source_type="upload",
            provenance=hop_prov,
            visual=hop_visual,
            audio=hop_audio,
            claims=claims,
            hop=hop_num,
        )
        results.append(
            ForwardHopResult(
                hop=hop_num,
                hop_label=label,
                resolution_note=res_note,
                verdict_stamp=evaluated.verdict_stamp,
                stamp_tone=evaluated.stamp_tone,
                evidence_sufficiency=evaluated.evidence_sufficiency,
                signal_agreement=evaluated.signal_agreement,
                provenance_integrity=evaluated.provenance_integrity,
                signals=evaluated.signal_matrix,
            )
        )

    return results
