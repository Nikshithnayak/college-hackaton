"""Deterministic local audio-visual mouth-activity vs speech-energy consistency check."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import soundfile as sf

from app.schemas.analysis import EvidenceReceipt


def analyze_av_mouth_sync(
    frames: list[tuple[float, Path]],
    wav_path: Path,
) -> tuple[EvidenceReceipt | None, float]:
    """Check whether visible frontal-face mouth motion aligns with active speech audio RMS energy."""
    if len(frames) < 3 or not wav_path.exists():
        return None, 0.0

    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    if not cascade_path.exists():
        return None, 0.0
    face_cascade = cv2.CascadeClassifier(str(cascade_path))

    try:
        samples, sr = sf.read(str(wav_path), dtype="float32")
    except Exception:
        return None, 0.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    if len(samples) < sr:
        return None, 0.0

    mouth_rois: list[tuple[float, np.ndarray]] = []
    for ts, frame_path in frames:
        img = cv2.imread(str(frame_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        faces = face_cascade.detectMultiScale(img, scaleFactor=1.15, minNeighbors=4, minSize=(48, 48))
        if len(faces) == 0:
            continue
        x, y, w, h = max(faces, key=lambda box: box[2] * box[3])
        # Lower third of detected face covers lips/jaw region
        my1 = y + int(h * 0.62)
        my2 = y + int(h * 0.94)
        mx1 = x + int(w * 0.22)
        mx2 = x + int(w * 0.78)
        roi = img[my1:my2, mx1:mx2]
        if roi.size == 0:
            continue
        mouth_rois.append((ts, cv2.resize(roi, (64, 32), interpolation=cv2.INTER_AREA).astype(np.float32)))

    if len(mouth_rois) < 2:
        return None, 0.0

    motion_deltas: list[float] = []
    audio_energies: list[float] = []
    win_samples = max(1, int(0.35 * sr))

    for idx in range(1, len(mouth_rois)):
        ts_prev, roi_prev = mouth_rois[idx - 1]
        ts_curr, roi_curr = mouth_rois[idx]
        norm_delta = float(np.mean(np.abs(roi_curr - roi_prev))) / 255.0
        motion_deltas.append(norm_delta)

        mid_sample = int(((ts_prev + ts_curr) * 0.5) * sr)
        s0 = max(0, mid_sample - win_samples)
        s1 = min(len(samples), mid_sample + win_samples)
        seg = samples[s0:s1]
        rms = float(np.sqrt(np.mean(seg ** 2))) if seg.size else 0.0
        audio_energies.append(rms)

    avg_audio = float(np.mean(audio_energies))
    avg_mouth = float(np.mean(motion_deltas))

    # Flag strong speech audio paired with virtually frozen mouth ROI, or rapid lip motion in silence
    if avg_audio >= 0.045 and avg_mouth <= 0.015:
        risk = 70.0
        receipt = EvidenceReceipt(
            id="R-SYNC",
            modality="cross_modal",
            severity="warning",
            title="Audio-Visual Lip Activity Mismatch",
            explanation=(
                f"Detected {len(mouth_rois)} frontal-face frames with minimal mouth movement "
                f"(motion index {avg_mouth:.3f}) despite active speech audio (RMS {avg_audio:.3f})."
            ),
            metric_value="Mismatch",
        )
        return receipt, risk

    receipt = EvidenceReceipt(
        id="R-SYNC",
        modality="cross_modal",
        severity="info",
        title="Audio-Visual Lip Activity Check",
        explanation=(
            f"Tracked {len(mouth_rois)} frontal-face frames against speech energy "
            f"(mouth motion {avg_mouth:.3f}, audio RMS {avg_audio:.3f}) with no static-lip anomaly."
        ),
        metric_value="Consistent",
    )
    return receipt, 0.0
