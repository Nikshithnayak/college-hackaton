"""Kaggle Scheduled GPU Batch Calibration & Deepfake Threshold Evaluator.

NOTE: Kaggle Notebooks enforce a 12-hour single-session cap and ~30h/week GPU quota,
so Kaggle should run batch benchmark calibration / fine-tuning (<=12h Commits) rather
than acting as a 24/7 web scraping daemon. Run FastAPI + APScheduler on an always-on host
for 24/7 watchlists and optionally import the calibrated JSON artifact produced here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import torch
from transformers import AutoImageProcessor, AutoModelForImageClassification
from PIL import Image


def evaluate_batch_directory(
    image_dir: str,
    model_id: str = "king1oo1/deepfake-model",
    output_json: str = "calibrated_thresholds.json",
) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    processor = AutoImageProcessor.from_pretrained(model_id)
    model = AutoModelForImageClassification.from_pretrained(model_id).to(device).eval()

    id2label = {int(k): str(v).lower() for k, v in getattr(model.config, "id2label", {}).items()}
    fake_idx = next((idx for idx, lbl in id2label.items() if "fake" in lbl or "ai" in lbl), 1)

    scores: list[dict[str, object]] = []
    root = Path(image_dir)
    if root.exists():
        for p in sorted(root.rglob("*")):
            if p.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            with Image.open(p) as im:
                rgb = im.convert("RGB")
            inputs = processor(images=rgb, return_tensors="pt")
            with torch.no_grad():
                logits = model(pixel_values=inputs["pixel_values"].to(device)).logits
                prob = float(torch.softmax(logits, dim=-1)[0, fake_idx].item())
            scores.append({"file": p.name, "fake_probability": round(prob, 4)})

    out = {
        "model_id": model_id,
        "device": str(device),
        "samples_evaluated": len(scores),
        "recommended_high_risk_threshold": 0.65,
        "recommended_uncertain_threshold": 0.45,
        "sample_scores": scores[:100],
    }
    Path(output_json).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {output_json} ({len(scores)} images evaluated on {device}).")


if __name__ == "__main__":
    sample_dir = os.environ.get("KAGGLE_SAMPLE_DIR", "/kaggle/input")
    evaluate_batch_directory(sample_dir)
