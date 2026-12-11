"""Offline CPU OCR extraction for memes, screenshots, tweets, and video keyframes."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

_OCR_LOCK = threading.Lock()
_OCR_ENGINE: Any = None


def _get_ocr_engine() -> Any:
    global _OCR_ENGINE
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    with _OCR_LOCK:
        if _OCR_ENGINE is None:
            from rapidocr_onnxruntime import RapidOCR

            _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def extract_ocr_text_local(image_paths: list[Path], max_chars: int = 800) -> str | None:
    """Extract readable text from images/keyframes locally via RapidOCR ONNX."""
    if not image_paths:
        return None
    try:
        engine = _get_ocr_engine()
    except Exception as exc:
        logger.warning("RapidOCR unavailable: %s", exc)
        return None

    lines_seen: set[str] = set()
    collected: list[str] = []

    for img_path in image_paths[:4]:
        if not img_path.exists():
            continue
        try:
            with Image.open(img_path) as raw:
                rgb = ImageOps.exif_transpose(raw).convert("RGB")
                # Upscale small memes/screenshots modestly so small social fonts remain crisp
                if max(rgb.width, rgb.height) < 640:
                    scale = 640 / max(1, max(rgb.width, rgb.height))
                    rgb = rgb.resize(
                        (int(rgb.width * scale), int(rgb.height * scale)),
                        Image.Resampling.BICUBIC,
                    )
                arr = np.asarray(rgb)
            res, _ = engine(arr)
        except Exception as exc:
            logger.debug("RapidOCR failed on %s: %s", img_path, exc)
            continue

        if not res:
            continue
        for item in res:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            text = " ".join(str(item[1]).split()).strip()
            conf = float(item[2]) if len(item) >= 3 and item[2] is not None else 0.9
            if conf < 0.55 or len(text) < 2:
                continue
            norm = text.lower()
            if norm not in lines_seen:
                lines_seen.add(norm)
                collected.append(text)

    if not collected:
        return None
    joined = " | ".join(collected)
    return joined[:max_chars]
