"""Local PyTorch deepfake vision & audio model loaders with genuine gradient saliency and audio timelines."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import librosa
import matplotlib
import numpy as np
import soundfile as sf
import torch
from PIL import Image
from transformers import (
    AutoFeatureExtractor,
    AutoImageProcessor,
    AutoModelForAudioClassification,
    AutoModelForImageClassification,
    pipeline as hf_pipeline,
)

from app.core.config import Settings
from app.schemas.analysis import AudioChunkPoint

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


@dataclass
class VisionInferenceResult:
    fake_probability: float
    model_used: str
    saliency_written: bool
    face_crop_probability: float | None = None
    faces_detected: int = 0


@dataclass
class AudioInferenceResult:
    overall_spoof_probability: float
    peak_chunk_probability: float
    model_used: str
    duration_sec: float
    chunks: list[AudioChunkPoint]


def _resolve_fake_index(id2label: dict[Any, str] | None, positive_tokens: tuple[str, ...]) -> int:
    if not id2label:
        return 1
    normalized = {int(k): str(v).lower() for k, v in id2label.items()}
    for idx, label in normalized.items():
        if any(tok in label for tok in positive_tokens):
            return idx
    return 1 if 1 in normalized else next(iter(normalized))


class ModelRegistry:
    """Thread-safe lazy loader for deepfake vision and audio classifiers."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._vision_bundle: tuple[Any, Any, int, str] | None = None
        self._audio_bundle: tuple[Any, Any, int, str] | None = None
        self._asr_pipe: Any | None = None
        self._face_cascade: Any | None = None
        self._profile_cascade: Any | None = None

    def _detect_face_crops(self, orig_bgr: np.ndarray) -> list[Image.Image]:
        """Detect frontal/profile faces and return tight +25%-margin RGB crops for precision checks."""
        try:
            if self._face_cascade is None:
                cascade_path = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
                self._face_cascade = cv2.CascadeClassifier(cascade_path)
            if self._profile_cascade is None:
                profile_path = str(Path(cv2.data.haarcascades) / "haarcascade_profileface.xml")
                self._profile_cascade = cv2.CascadeClassifier(profile_path)
            gray = cv2.cvtColor(orig_bgr, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape[:2]
            min_sz = max(40, int(min(h, w) * 0.08))

            boxes: list[tuple[int, int, int, int]] = []
            if self._face_cascade is not None and not self._face_cascade.empty():
                detected = self._face_cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.12,
                    minNeighbors=5,
                    minSize=(min_sz, min_sz),
                )
                boxes.extend((int(x), int(y), int(bw), int(bh)) for x, y, bw, bh in detected)

            if not boxes and self._profile_cascade is not None and not self._profile_cascade.empty():
                prof = self._profile_cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.12,
                    minNeighbors=5,
                    minSize=(min_sz, min_sz),
                )
                boxes.extend((int(x), int(y), int(bw), int(bh)) for x, y, bw, bh in prof)

            crops: list[Image.Image] = []
            for x, y, bw, bh in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)[:2]:
                pad_x = int(bw * 0.25)
                pad_y = int(bh * 0.25)
                x1 = max(0, x - pad_x)
                y1 = max(0, y - pad_y)
                x2 = min(w, x + bw + pad_x)
                y2 = min(h, y + bh + pad_y)
                if (x2 - x1) < 32 or (y2 - y1) < 32:
                    continue
                crop_rgb = cv2.cvtColor(orig_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2RGB)
                crops.append(Image.fromarray(crop_rgb))
            return crops
        except Exception:
            return []

    def save_primary_face_crop(self, image_path: Path, out_crop_path: Path) -> Path | None:
        """Save largest detected face crop (+25% margin) for multimodal VLM artifact inspection."""
        try:
            orig_bgr = cv2.imread(str(image_path))
            if orig_bgr is None:
                return None
            crops = self._detect_face_crops(orig_bgr)
            if not crops:
                return None
            out_crop_path.parent.mkdir(parents=True, exist_ok=True)
            crops[0].save(str(out_crop_path), format="JPEG", quality=92)
            return out_crop_path
        except Exception:
            return None

    def resolve_device(self) -> torch.device:
        pref = self.settings.device_preference.lower()
        if pref == "cpu":
            return torch.device("cpu")
        if torch.cuda.is_available():
            return torch.device("cuda")
        return torch.device("cpu")

    def _load_vision(self) -> tuple[Any, Any, int, str]:
        if self._vision_bundle is not None:
            return self._vision_bundle
        with self._lock:
            if self._vision_bundle is not None:
                return self._vision_bundle
            device = self.resolve_device()
            token = self.settings.hf_token or None
            last_err: Exception | None = None
            for model_id in (self.settings.vision_model_id, self.settings.vision_fallback_model_id):
                try:
                    processor = AutoImageProcessor.from_pretrained(model_id, token=token)
                    model = AutoModelForImageClassification.from_pretrained(model_id, token=token)
                    model.to(device)
                    model.eval()
                    fake_idx = _resolve_fake_index(
                        getattr(model.config, "id2label", None),
                        ("fake", "deepfake", "ai", "synthetic", "spoof", "generated"),
                    )
                    self._vision_bundle = (processor, model, fake_idx, model_id)
                    return self._vision_bundle
                except Exception as exc:
                    last_err = exc
            raise RuntimeError(f"Failed to load vision deepfake detector: {last_err}")

    def _load_audio(self) -> tuple[Any, Any, int, str]:
        if self._audio_bundle is not None:
            return self._audio_bundle
        with self._lock:
            if self._audio_bundle is not None:
                return self._audio_bundle
            device = self.resolve_device()
            token = self.settings.hf_token or None
            last_err: Exception | None = None
            for model_id in (self.settings.audio_model_id, self.settings.audio_fallback_model_id):
                try:
                    extractor = AutoFeatureExtractor.from_pretrained(model_id, token=token)
                    model = AutoModelForAudioClassification.from_pretrained(model_id, token=token)
                    model.to(device)
                    model.eval()
                    spoof_idx = _resolve_fake_index(
                        getattr(model.config, "id2label", None),
                        ("spoof", "fake", "deepfake", "synthetic", "ai"),
                    )
                    self._audio_bundle = (extractor, model, spoof_idx, model_id)
                    return self._audio_bundle
                except Exception as exc:
                    last_err = exc
            raise RuntimeError(f"Failed to load audio deepfake detector: {last_err}")

    def analyze_image(
        self,
        aligned_preview_path: Path,
        out_saliency_path: Path | None = None,
    ) -> VisionInferenceResult:
        """Classify image authenticity and optionally write input-gradient saliency overlay."""
        processor, model, fake_idx, model_id = self._load_vision()
        device = next(model.parameters()).device

        with Image.open(aligned_preview_path) as img:
            rgb_img = img.convert("RGB")
            orig_bgr = cv2.cvtColor(np.asarray(rgb_img), cv2.COLOR_RGB2BGR)

        inputs = processor(images=rgb_img, return_tensors="pt")
        pixel_values = inputs["pixel_values"].to(device)

        if out_saliency_path is not None:
            out_saliency_path.parent.mkdir(parents=True, exist_ok=True)
            pixel_values = pixel_values.detach().clone().requires_grad_(True)
            model.zero_grad(set_to_none=True)
            outputs = model(pixel_values=pixel_values)
            logits = outputs.logits
            probs = torch.softmax(logits, dim=-1)[0]
            fake_prob = float(probs[fake_idx].detach().cpu().item())

            target_logit = logits[0, fake_idx]
            target_logit.backward()
            grad = pixel_values.grad.detach().abs().squeeze(0).max(dim=0).values.cpu().numpy()

            h, w = orig_bgr.shape[:2]
            grad_resized = cv2.resize(grad, (w, h), interpolation=cv2.INTER_CUBIC)
            grad_blur = cv2.GaussianBlur(grad_resized, (0, 0), sigmaX=max(5.0, min(h, w) * 0.02))
            hi = float(np.percentile(grad_blur, 99.0))
            lo = float(np.percentile(grad_blur, 20.0))
            norm = np.clip((grad_blur - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
            heatmap = cv2.applyColorMap((norm * 255).astype(np.uint8), cv2.COLORMAP_JET)
            overlay = cv2.addWeighted(orig_bgr, 0.54, heatmap, 0.46, 0)
            cv2.imwrite(str(out_saliency_path), overlay)
            saliency_written = True
        else:
            with torch.no_grad():
                outputs = model(pixel_values=pixel_values)
                probs = torch.softmax(outputs.logits, dim=-1)[0]
                fake_prob = float(probs[fake_idx].detach().cpu().item())
            saliency_written = False

        # Tight face-ROI pass so small face-swaps inside wide scenes are not diluted
        face_crops = self._detect_face_crops(orig_bgr)
        face_crop_prob: float | None = None
        if face_crops:
            face_scores: list[float] = []
            with torch.no_grad():
                for crop in face_crops:
                    c_in = processor(images=crop, return_tensors="pt")
                    c_logits = model(pixel_values=c_in["pixel_values"].to(device)).logits
                    c_prob = float(torch.softmax(c_logits, dim=-1)[0, fake_idx].detach().cpu().item())
                    face_scores.append(c_prob)
            if face_scores:
                face_crop_prob = round(max(face_scores), 4)
                fake_prob = max(fake_prob, face_crop_prob)

        return VisionInferenceResult(
            fake_probability=round(fake_prob, 4),
            model_used=model_id,
            saliency_written=saliency_written,
            face_crop_probability=face_crop_prob,
            faces_detected=len(face_crops),
        )

    def analyze_audio(
        self,
        wav_path: Path,
        out_spectrogram_path: Path | None = None,
    ) -> AudioInferenceResult:
        """Analyze WAV audio in 4-second windows and render mel-spectrogram with flagged regions."""
        extractor, model, spoof_idx, model_id = self._load_audio()
        device = next(model.parameters()).device

        samples, sr = sf.read(str(wav_path), dtype="float32")
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        if sr != 16000:
            samples = librosa.resample(samples, orig_sr=sr, target_sr=16000)
            sr = 16000

        duration_sec = round(len(samples) / float(sr), 2)
        win_len = sr * 4
        hop_len = sr * 2

        windows: list[tuple[float, float, np.ndarray]] = []
        if len(samples) <= win_len:
            padded = samples
            if len(padded) < sr:
                padded = np.pad(padded, (0, sr - len(padded)))
            windows.append((0.0, max(0.5, duration_sec), padded))
        else:
            for start in range(0, len(samples) - sr, hop_len):
                end = min(start + win_len, len(samples))
                seg = samples[start:end]
                if len(seg) < sr:
                    continue
                windows.append((round(start / sr, 2), round(end / sr, 2), seg))
                if len(windows) >= 25:
                    break

        chunks: list[AudioChunkPoint] = []
        probs_list: list[float] = []
        with torch.no_grad():
            for idx, (s_sec, e_sec, seg) in enumerate(windows):
                inp = extractor(seg, sampling_rate=16000, return_tensors="pt", padding=True)
                inp = {k: v.to(device) for k, v in inp.items()}
                logits = model(**inp).logits
                prob = float(torch.softmax(logits, dim=-1)[0, spoof_idx].detach().cpu().item())
                probs_list.append(prob)
                chunks.append(
                    AudioChunkPoint(
                        chunk_index=idx,
                        start_sec=s_sec,
                        end_sec=e_sec,
                        spoof_probability=round(prob, 4),
                    )
                )

        overall_prob = float(np.mean(probs_list)) if probs_list else 0.0
        peak_prob = float(np.max(probs_list)) if probs_list else 0.0

        if out_spectrogram_path is not None:
            _render_mel_spectrogram(samples, sr, chunks, out_spectrogram_path)

        return AudioInferenceResult(
            overall_spoof_probability=round(overall_prob, 4),
            peak_chunk_probability=round(peak_prob, 4),
            model_used=model_id,
            duration_sec=duration_sec,
            chunks=chunks,
        )

    def _load_asr(self) -> Any:
        if self._asr_pipe is not None:
            return self._asr_pipe
        with self._lock:
            if self._asr_pipe is not None:
                return self._asr_pipe
            device = 0 if self.resolve_device().type == "cuda" else -1
            self._asr_pipe = hf_pipeline(
                "automatic-speech-recognition",
                model="openai/whisper-tiny",
                device=device,
            )
            return self._asr_pipe

    def transcribe_audio_local(
        self,
        wav_path: Path,
        chunks: list[AudioChunkPoint],
    ) -> str | None:
        """Transcribe 16kHz WAV locally with Whisper and populate matching chunk snippets."""
        try:
            asr = self._load_asr()
            samples, sr = sf.read(str(wav_path), dtype="float32")
            if samples.ndim > 1:
                samples = samples.mean(axis=1)
            if sr != 16000:
                samples = librosa.resample(samples, orig_sr=sr, target_sr=16000)
                sr = 16000
            if len(samples) < int(0.4 * sr):
                return None

            out = asr({"raw": samples, "sampling_rate": sr}, return_timestamps=True)
            full_text = str(out.get("text") or "").strip()
            asr_chunks = out.get("chunks") or []
            for ac in chunks:
                matched: list[str] = []
                for seg in asr_chunks:
                    ts = seg.get("timestamp")
                    txt = str(seg.get("text") or "").strip()
                    if not txt or not ts or len(ts) < 2:
                        continue
                    t0 = float(ts[0]) if ts[0] is not None else 0.0
                    t1 = float(ts[1]) if ts[1] is not None else t0 + 2.0
                    if t1 >= ac.start_sec and t0 <= ac.end_sec:
                        matched.append(txt)
                if matched:
                    ac.transcript_snippet = " ".join(matched)[:180]
            return full_text or None
        except Exception:
            return None


def _render_mel_spectrogram(
    samples: np.ndarray,
    sr: int,
    chunks: list[AudioChunkPoint],
    out_path: Path,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mel = librosa.feature.melspectrogram(y=samples, sr=sr, n_mels=96, fmax=8000)
    mel_db = librosa.power_to_db(mel, ref=np.max)

    fig, ax = plt.subplots(figsize=(10, 3.6), dpi=140)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")

    duration = len(samples) / float(sr)
    ax.imshow(
        mel_db,
        aspect="auto",
        origin="lower",
        extent=[0, max(0.5, duration), 0, 8000],
        cmap="magma",
    )

    for chunk in chunks:
        if chunk.spoof_probability >= 0.55:
            ax.axvspan(chunk.start_sec, chunk.end_sec, color="#ef4444", alpha=0.28)
            ax.axvline(chunk.start_sec, color="#fca5a5", linestyle="--", linewidth=0.8, alpha=0.65)

    ax.set_title("Audio Mel-Spectrogram & Synthetic Segment Timeline", color="#f8fafc", fontsize=10, pad=8)
    ax.set_xlabel("Time (seconds)", color="#cbd5e1", fontsize=8.5)
    ax.set_ylabel("Frequency (Hz)", color="#cbd5e1", fontsize=8.5)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#334155")

    fig.tight_layout()
    fig.savefig(str(out_path), facecolor=fig.get_facecolor())
    plt.close(fig)
