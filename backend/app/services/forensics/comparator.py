"""Side-by-side forensic image comparator (SSIM, PSNR, dHash distance, diff heatmap, and dual ML/ELA/C2PA inspection)."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.core.config import Settings
from app.db.database import utc_now_iso
from app.schemas.analysis import CompareReport
from app.services.forensics.provenance import inspect_provenance
from app.services.forensics.visual_signals import (
    compute_dhash_hex,
    generate_ela_artifact,
    save_aligned_preview,
)
from app.services.ml.model_registry import ModelRegistry


def _compute_ssim(gray_a: np.ndarray, gray_b: np.ndarray) -> float:
    """Compute Wang et al. Structural Similarity Index (SSIM) cleanly via OpenCV."""
    a = gray_a.astype(np.float64)
    b = gray_b.astype(np.float64)
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2

    mu1 = cv2.GaussianBlur(a, (11, 11), 1.5)
    mu2 = cv2.GaussianBlur(b, (11, 11), 1.5)
    mu1_sq = mu1 * mu1
    mu2_sq = mu2 * mu2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = cv2.GaussianBlur(a * a, (11, 11), 1.5) - mu1_sq
    sigma2_sq = cv2.GaussianBlur(b * b, (11, 11), 1.5) - mu2_sq
    sigma12 = cv2.GaussianBlur(a * b, (11, 11), 1.5) - mu1_mu2

    num = (2.0 * mu1_mu2 + c1) * (2.0 * sigma12 + c2)
    den = (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    ssim_map = num / np.maximum(den, 1e-8)
    return float(np.clip(ssim_map.mean(), 0.0, 1.0))


def compare_two_images(
    *,
    compare_id: str,
    file_a: Path,
    file_b: Path,
    file_a_name: str,
    file_b_name: str,
    settings: Settings,
    registry: ModelRegistry,
) -> CompareReport:
    """Run pixel, structural, perceptual hash, ELA, ML, and provenance comparison on two images."""
    comp_dir = settings.artifacts_dir / f"cmp_{compare_id}"
    comp_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    with Image.open(file_a) as im_a:
        t_a = ImageOps.exif_transpose(im_a)
        dims_a = f"{t_a.width}x{t_a.height}"
    with Image.open(file_b) as im_b:
        t_b = ImageOps.exif_transpose(im_b)
        dims_b = f"{t_b.width}x{t_b.height}"

    if dims_a != dims_b:
        notes.append(f"Resolution mismatch detected ({dims_a} vs {dims_b}); aligned Copy B onto Reference A geometry for pixel diff.")

    prev_a = save_aligned_preview(file_a, comp_dir / "a_preview.jpg", max_dim=1024)
    prev_b = save_aligned_preview(file_b, comp_dir / "b_preview.jpg", max_dim=1024)

    arr_a = cv2.imread(str(prev_a))
    arr_b = cv2.imread(str(prev_b))
    if arr_a is None or arr_b is None:
        raise ValueError("Unable to decode one or both uploaded image files.")

    h, w = arr_a.shape[:2]
    if arr_b.shape[:2] != (h, w):
        arr_b_aligned = cv2.resize(arr_b, (w, h), interpolation=cv2.INTER_AREA)
    else:
        arr_b_aligned = arr_b

    gray_a = cv2.cvtColor(arr_a, cv2.COLOR_BGR2GRAY)
    gray_b = cv2.cvtColor(arr_b_aligned, cv2.COLOR_BGR2GRAY)

    ssim_val = round(_compute_ssim(gray_a, gray_b), 4)
    mse = float(np.mean((arr_a.astype(np.float64) - arr_b_aligned.astype(np.float64)) ** 2))
    psnr_val = 99.9 if mse < 1e-6 else round(20.0 * math.log10(255.0 / math.sqrt(mse)), 2)

    abs_diff = np.abs(arr_a.astype(np.int16) - arr_b_aligned.astype(np.int16)).mean(axis=2)
    changed_pct = round(float(np.mean(abs_diff > 14.0) * 100.0), 2)

    scale = 255.0 / max(float(np.percentile(abs_diff, 99.2)), 18.0)
    norm_diff = np.clip(abs_diff * scale, 0, 255).astype(np.uint8)
    diff_heat = cv2.applyColorMap(norm_diff, cv2.COLORMAP_INFERNO)
    diff_path = comp_dir / "diff.png"
    cv2.imwrite(str(diff_path), diff_heat)

    dhash_a = compute_dhash_hex(prev_a)
    dhash_b = compute_dhash_hex(prev_b)
    hamming: int | None = None
    if dhash_a and dhash_b:
        hamming = (int(dhash_a, 16) ^ int(dhash_b, 16)).bit_count()

    # Run independent forensics on both copies
    ela_a = generate_ela_artifact(prev_a, comp_dir / "a_ela.png")
    ela_b = generate_ela_artifact(prev_b, comp_dir / "b_ela.png")
    vis_a = registry.analyze_image(prev_a)
    vis_b = registry.analyze_image(prev_b)
    prov_a, _ = inspect_provenance(file_a, "image", None)
    prov_b, _ = inspect_provenance(file_b, "image", None)

    if (hamming == 0 and ssim_val >= 0.99) and changed_pct < 0.5:
        verdict = "Byte/structure equivalent copy"
    elif (hamming is not None and hamming <= 8) and ssim_val >= 0.84 and changed_pct < 8.0:
        verdict = "Re-encoded / forwarded copy of the same media"
    elif (hamming is not None and hamming <= 14) and changed_pct >= 8.0:
        verdict = "Same base visual with localized tampering or cropping"
    else:
        verdict = "Distinct visuals or heavy multi-region alteration"

    if abs(vis_b.fake_probability - vis_a.fake_probability) >= 0.20:
        notes.append(
            f"Classifier score shifted noticeably between copies ({vis_a.fake_probability*100:.1f}% vs {vis_b.fake_probability*100:.1f}%)."
        )
    if prov_a.c2pa_present and not prov_b.c2pa_present:
        notes.append("Content Credentials (C2PA) present in Reference A were stripped from Copy B.")

    base = settings.backend_public_url.rstrip("/")
    return CompareReport(
        compare_id=compare_id,
        created_at=utc_now_iso(),
        file_a_name=file_a_name,
        file_b_name=file_b_name,
        file_a_dims=dims_a,
        file_b_dims=dims_b,
        ssim_score=ssim_val,
        psnr_db=psnr_val,
        dhash_a=dhash_a,
        dhash_b=dhash_b,
        dhash_hamming_distance=hamming,
        changed_area_pct=changed_pct,
        similarity_verdict=verdict,
        preview_a_url=f"{base}/artifacts/cmp_{compare_id}/a_preview.jpg",
        preview_b_url=f"{base}/artifacts/cmp_{compare_id}/b_preview.jpg",
        diff_heatmap_url=f"{base}/artifacts/cmp_{compare_id}/diff.png",
        file_a_fake_prob=vis_a.fake_probability,
        file_b_fake_prob=vis_b.fake_probability,
        file_a_ela=ela_a,
        file_b_ela=ela_b,
        provenance_a=prov_a,
        provenance_b=prov_b,
        notes=notes,
    )
