"""Deterministic visual forensics: Error Level Analysis (ELA) and 2D FFT spectral inspection."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


def save_aligned_preview(image_path: Path, out_preview_path: Path, max_dim: int = 1024) -> Path:
    """Save an EXIF-oriented RGB preview image so all forensic overlays align pixel-for-pixel."""
    out_preview_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGB")
        img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        img.save(out_preview_path, format="JPEG", quality=92)
    return out_preview_path


def generate_ela_artifact(aligned_preview_path: Path, out_ela_path: Path) -> float:
    """Compute Error Level Analysis (ELA) heatmap and normalized regional anomaly score (0-100)."""
    out_ela_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(aligned_preview_path) as img:
        orig_rgb = img.convert("RGB")
        buf = BytesIO()
        orig_rgb.save(buf, format="JPEG", quality=90)
        buf.seek(0)
        recompressed = Image.open(buf).convert("RGB")

        orig_arr = np.asarray(orig_rgb, dtype=np.float32)
        recomp_arr = np.asarray(recompressed, dtype=np.float32)

    diff = np.abs(orig_arr - recomp_arr)
    gray_diff = diff.mean(axis=2)

    # Regional block variance: splicing creates stark localized error spikes vs uniform background
    h, w = gray_diff.shape
    block = max(12, min(h, w) // 16)
    bh, bw = h // block, w // block
    if bh >= 2 and bw >= 2:
        trimmed = gray_diff[: bh * block, : bw * block]
        blocks = trimmed.reshape(bh, block, bw, block).mean(axis=(1, 3))
        median_err = float(np.median(blocks)) + 1.85
        p90 = float(np.percentile(blocks, 90))
        top_p95 = float(np.percentile(blocks, 95))
        top_p99 = float(np.percentile(blocks, 99))
        contrast_excess = max(0.0, (top_p95 - median_err) / median_err - 0.65)
        tail_jump = max(0.0, (top_p99 - p90) / (p90 + 2.2) - 0.55)
        anomaly_score = float(np.clip(contrast_excess * 22.0 + tail_jump * 28.0, 0.0, 100.0))
    else:
        anomaly_score = float(np.clip(gray_diff.std() * 5.0, 0.0, 100.0))

    scale = 255.0 / max(float(np.percentile(gray_diff, 99.5)), 8.0)
    norm = np.clip(gray_diff * scale, 0, 255).astype(np.uint8)
    heatmap = cv2.applyColorMap(norm, cv2.COLORMAP_INFERNO)
    cv2.imwrite(str(out_ela_path), heatmap)
    return round(anomaly_score, 2)


def generate_fft_artifact(aligned_preview_path: Path, out_fft_path: Path) -> float:
    """Compute 2D FFT log-magnitude spectrum PNG and high-frequency grid/peak anomaly score (0-100)."""
    out_fft_path.parent.mkdir(parents=True, exist_ok=True)
    gray = cv2.imread(str(aligned_preview_path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return 0.0

    f_transform = np.fft.fft2(gray.astype(np.float32))
    f_shift = np.fft.fftshift(f_transform)
    magnitude = np.log1p(np.abs(f_shift))

    # Measure abnormal outer-ring high-frequency periodic peaks (GAN/diffusion upsampling artifacts)
    h, w = magnitude.shape
    cy, cx = h // 2, w // 2
    yy, xx = np.ogrid[:h, :w]
    dist = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    max_r = min(cy, cx)
    outer_ring = magnitude[(dist >= max_r * 0.45) & (dist <= max_r * 0.92)]
    if outer_ring.size > 0:
        ring_mean = float(outer_ring.mean())
        ring_p995 = float(np.percentile(outer_ring, 99.5))
        spike_excess = max(0.0, (ring_p995 - ring_mean) / max(ring_mean, 1e-3) - 0.55)
        fft_score = float(np.clip(spike_excess * 58.0, 0.0, 100.0))
    else:
        fft_score = 0.0

    mag_norm = cv2.normalize(magnitude, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    spectrum_color = cv2.applyColorMap(mag_norm, cv2.COLORMAP_VIRIDIS)
    cv2.imwrite(str(out_fft_path), spectrum_color)
    return round(fft_score, 2)


def compute_dhash_hex(image_path: Path) -> str | None:
    """Compute a 64-bit difference hash (dHash) robust to resizing and JPEG recompression."""
    try:
        with Image.open(image_path) as raw:
            gray = ImageOps.exif_transpose(raw).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            arr = np.asarray(gray, dtype=np.int16)
    except Exception:
        return None

    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f"{bits:016x}"

