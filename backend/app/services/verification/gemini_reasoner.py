"""Multimodal claim extraction, Google Search grounding, and stage-gated synthesis via google-genai."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.schemas.analysis import EvidenceReceipt, GroundedSource, KeyTakeaway


class _ExtractionOutput(BaseModel):
    transcript: str | None = None
    ocr_text: str | None = None
    extracted_claims: list[str] = Field(default_factory=list)
    visual_context_summary: str | None = None
    cross_modal_mismatch: str | None = None
    cross_modal_risk_score: float = 0.0


class _SynthesisOutput(BaseModel):
    plain_english_summary: str
    key_takeaways: list[KeyTakeaway] = Field(default_factory=list)


class _ClaimEvalOutput(BaseModel):
    verdict: str = "inconclusive"
    claim_misleading_score: float = 50.0
    summary: str = ""


class _VisualAuthenticityOutput(BaseModel):
    verdict: str = "uncertain"  # "real" | "fake" | "uncertain"
    fake_probability: float = 50.0
    manipulation_type: str = "uncertain"
    faces_inspected: int = 0
    observed_artifacts: list[str] = Field(default_factory=list)
    summary: str = ""


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        brace_match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if brace_match:
            text = brace_match.group(0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


class GeminiReasoner:
    """Wrapper around google-genai SDK for multimodal extraction, web grounding, and evidence synthesis."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = genai.Client(api_key=settings.gemini_api_key) if settings.gemini_api_key else None
        self.last_key_invalid: bool = False

    @property
    def available(self) -> bool:
        return self.client is not None

    def _build_media_parts(
        self,
        *,
        image_paths: list[Path] | None = None,
        audio_wav_path: Path | None = None,
    ) -> list[types.Part]:
        parts: list[types.Part] = []
        for img_path in (image_paths or [])[:4]:
            if img_path.exists():
                suf = img_path.suffix.lower()
                mime = "image/png" if suf == ".png" else "image/webp" if suf == ".webp" else "image/jpeg"
                parts.append(
                    types.Part.from_bytes(
                        data=img_path.read_bytes(),
                        mime_type=mime,
                    )
                )
        if audio_wav_path and audio_wav_path.exists() and audio_wav_path.stat().st_size <= 16 * 1024 * 1024:
            parts.append(
                types.Part.from_bytes(
                    data=audio_wav_path.read_bytes(),
                    mime_type="audio/wav",
                )
            )
        return parts

    def extract_claims_and_cross_modal(
        self,
        *,
        caption: str | None,
        image_paths: list[Path] | None = None,
        audio_wav_path: Path | None = None,
    ) -> tuple[_ExtractionOutput, str | None]:
        """Extract ASR transcript, OCR text, factual claims, and visual-vs-caption contradictions."""
        if not self.client:
            fallback_claims = [caption.strip()] if caption and caption.strip() else []
            return _ExtractionOutput(extracted_claims=fallback_claims), None

        media_parts = self._build_media_parts(image_paths=image_paths, audio_wav_path=audio_wav_path)
        prompt = (
            "You are a forensic fact-checking extractor. Inspect the provided media and user caption carefully.\n"
            f"User Caption / Context: {caption or '(none provided)'}\n\n"
            "Return JSON matching the schema:\n"
            "- transcript: accurate verbatim speech transcription if audio is present, else null.\n"
            "- ocr_text: visible text, banners, chyrons, watermarks, or signs in the visuals, else null.\n"
            "- extracted_claims: 1 to 3 concise, checkable factual claims combining caption, OCR, and speech.\n"
            "- visual_context_summary: objective description of visible setting, landmarks, people, clothing, weather, or clues.\n"
            "- cross_modal_mismatch: describe any contradiction between the caption/audio and what is visually depicted "
            "(or lip-sync/dubbing mismatch), else null if consistent or no claim.\n"
            "- cross_modal_risk_score: number 0-100 indicating likelihood of caption/audio-to-visual contradiction (0 if consistent)."
        )

        try:
            resp = self.client.models.generate_content(
                model=self.settings.gemini_model_id,
                contents=[*media_parts, prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_ExtractionOutput,
                    temperature=0.0,
                ),
            )
            parsed = _ExtractionOutput.model_validate_json(resp.text)
            return parsed, None
        except Exception as exc:
            fallback_claims = [caption.strip()] if caption and caption.strip() else []
            msg = str(exc)
            if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                self.last_key_invalid = True
            return _ExtractionOutput(extracted_claims=fallback_claims), None

    def run_grounded_fact_check(
        self,
        *,
        caption: str | None,
        extraction: _ExtractionOutput,
        image_paths: list[Path] | None = None,
    ) -> dict[str, Any]:
        """Verify extracted claims and visual context against live Google Search grounding."""
        if not self.client:
            return {
                "analyzed": False,
                "verdict": "inconclusive",
                "claim_misleading_score": None,
                "summary": None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }

        has_context = bool(
            (caption and caption.strip())
            or extraction.extracted_claims
            or extraction.ocr_text
            or extraction.transcript
            or extraction.visual_context_summary
        )
        if not has_context:
            return {
                "analyzed": False,
                "verdict": "inconclusive",
                "claim_misleading_score": None,
                "summary": None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }

        media_parts = self._build_media_parts(image_paths=(image_paths or [])[:2])
        prompt = (
            "Verify the authenticity of the claim and real-world context of the attached media using Google Search.\n"
            f"Caption: {caption or '(none)'}\n"
            f"Extracted Claims: {extraction.extracted_claims}\n"
            f"Visible OCR Text: {extraction.ocr_text or '(none)'}\n"
            f"Spoken Transcript: {extraction.transcript or '(none)'}\n"
            f"Visual Scene: {extraction.visual_context_summary or '(none)'}\n\n"
            "Search specifically to check:\n"
            "1. Has this event, quote, or image/video already been debunked by fact-checkers or reputable news?\n"
            "2. Is this real historical footage/photo from an earlier year or different location being misrepresented?\n"
            "3. Are the core factual claims supported or contradicted by reliable primary reporting?\n\n"
            "Respond ONLY with a JSON object:\n"
            '{"verdict": "supported" | "contradicted" | "out_of_context" | "inconclusive", '
            '"claim_misleading_score": <float 0-100 where 100 means definitely false/out-of-context and 0 means verified accurate>, '
            '"summary": "<2-3 plain-English sentences summarizing what web evidence shows with dates/events>"}'
        )

        try:
            resp = self.client.models.generate_content(
                model=self.settings.gemini_model_id,
                contents=[*media_parts, prompt],
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.0,
                ),
            )
        except Exception as exc:
            msg = str(exc)
            if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                self.last_key_invalid = True
            return {
                "analyzed": False,
                "verdict": "inconclusive",
                "claim_misleading_score": None,
                "summary": None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }

        parsed = _extract_json_block(resp.text or "")
        verdict = str(parsed.get("verdict") or "inconclusive").lower()
        if verdict not in {"supported", "contradicted", "out_of_context", "inconclusive"}:
            verdict = "inconclusive"

        raw_score = parsed.get("claim_misleading_score")
        try:
            score = float(raw_score) if raw_score is not None else (
                82.0 if verdict in {"contradicted", "out_of_context"} else 18.0 if verdict == "supported" else 50.0
            )
        except (TypeError, ValueError):
            score = 50.0
        score = max(0.0, min(100.0, score))

        search_queries: list[str] = []
        sources: list[GroundedSource] = []
        if resp.candidates and getattr(resp.candidates[0], "grounding_metadata", None):
            meta = resp.candidates[0].grounding_metadata
            search_queries = list(getattr(meta, "web_search_queries", None) or [])
            seen_urls: set[str] = set()
            for chunk in getattr(meta, "grounding_chunks", None) or []:
                web = getattr(chunk, "web", None)
                if web and getattr(web, "uri", None) and web.uri not in seen_urls:
                    seen_urls.add(web.uri)
                    sources.append(
                        GroundedSource(
                            title=str(getattr(web, "title", None) or "Web Source")[:160],
                            url=str(web.uri),
                            source_kind="google_search",
                        )
                    )

        return {
            "analyzed": True,
            "verdict": verdict,
            "claim_misleading_score": round(score, 2),
            "summary": str(parsed.get("summary") or resp.text or "")[:600],
            "search_queries": search_queries[:6],
            "sources": sources[:8],
            "note": None,
        }

    def evaluate_claim_with_sources(
        self,
        *,
        caption: str | None,
        extraction: _ExtractionOutput,
        sources: list[GroundedSource],
    ) -> dict[str, Any]:
        """Evaluate extracted claims against retrieved Agent-Reach/OSINT sources via standard Gemini JSON."""
        if not self.client or not sources:
            return {
                "analyzed": False,
                "verdict": "inconclusive",
                "claim_misleading_score": None,
                "summary": None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }

        src_lines = [
            f"- [{s.source_kind}] {s.publisher or 'Web'}: {s.title}"
            + (f" (Rating: {s.rating})" if s.rating else "")
            + (f" — {s.snippet[:220]}" if s.snippet else "")
            for s in sources[:8]
        ]
        prompt = (
            "Evaluate whether the claim is supported, contradicted, or out-of-context using ONLY the retrieved sources.\n"
            f"Caption / Context: {caption or '(none)'}\n"
            f"Extracted Claims: {extraction.extracted_claims}\n"
            f"OCR Text: {extraction.ocr_text or '(none)'}\n"
            f"Transcript: {extraction.transcript or '(none)'}\n\n"
            "Retrieved Evidence:\n"
            + "\n".join(src_lines)
            + "\n\nReturn JSON with:\n"
            '- verdict: "supported" | "contradicted" | "out_of_context" | "inconclusive"\n'
            "- claim_misleading_score: float 0-100 (0 = accurately supported, 100 = contradicted/false/out-of-context)\n"
            "- summary: 2 concise sentences referencing retrieved dates, publishers, or facts."
        )
        try:
            resp = self.client.models.generate_content(
                model=self.settings.gemini_model_id,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_ClaimEvalOutput,
                    temperature=0.0,
                ),
            )
            parsed = _ClaimEvalOutput.model_validate_json(resp.text)
            verdict = parsed.verdict.lower().strip()
            if verdict not in {"supported", "contradicted", "out_of_context", "inconclusive"}:
                verdict = "inconclusive"
            score = max(0.0, min(100.0, float(parsed.claim_misleading_score)))
            return {
                "analyzed": True,
                "verdict": verdict,
                "claim_misleading_score": round(score, 2),
                "summary": parsed.summary.strip()[:600] or None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }
        except Exception as exc:
            msg = str(exc)
            if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                self.last_key_invalid = True
            return {
                "analyzed": False,
                "verdict": "inconclusive",
                "claim_misleading_score": None,
                "summary": None,
                "search_queries": [],
                "sources": [],
                "note": None,
            }

    def synthesize_stage_gated_summary(
        self,
        *,
        verdict_label: str,
        media_score: float | None,
        claim_score: float | None,
        receipts: list[EvidenceReceipt],
        analysis_mode: str = "auto",
    ) -> tuple[str, list[KeyTakeaway]]:
        """Generate everyday-user explanation citing strictly verified EvidenceReceipt IDs."""
        valid_ids = {r.id for r in receipts}
        fallback_summary = self._deterministic_summary(
            verdict_label,
            media_score,
            claim_score,
            receipts,
            analysis_mode=analysis_mode,
        )
        fallback_takeaways = [
            KeyTakeaway(statement=f"{r.title}: {r.explanation}", receipt_ids=[r.id])
            for r in receipts[:4]
        ]

        if not self.client or not receipts:
            return fallback_summary, fallback_takeaways

        receipt_lines = [
            f"- [{r.id}] ({r.severity.upper()} | {r.modality}) {r.title}: {r.explanation}"
            for r in receipts
        ]
        if analysis_mode == "deepfake":
            prompt = (
                "Write a crisp, high-signal verdict caption explaining WHY this media got its AI / deepfake score.\n"
                f"Deepfake Verdict: {verdict_label}\n"
                f"AI / Tampering Risk Score (0-100): {media_score}\n\n"
                "STRICT RULE: State only concrete visual, facial, audio, compression, frequency, or C2PA provenance reasons backed by these inspected signals. "
                "Do NOT mention news sources or missing text claims:\n"
                + "\n".join(receipt_lines)
                + "\n\nReturn JSON with:\n"
                "- plain_english_summary: ONE short punchy caption (10-18 words max) stating directly what was detected and why it scored high/low.\n"
                "- key_takeaways: 2 to 4 short scannable reason tags (under 14 words each), each citing at least one receipt_ids entry."
            )
        else:
            prompt = (
                "Write a crisp, high-signal verdict caption for a misinformation & evidence check.\n"
                f"Verdict: {verdict_label}\n"
                f"Media Manipulation Score (0-100): {media_score}\n"
                f"Misleading Claim Score (0-100): {claim_score}\n\n"
                "STRICT RULE: Only state facts backed by these verified Evidence Receipts and cite their IDs:\n"
                + "\n".join(receipt_lines)
                + "\n\nReturn JSON with:\n"
                "- plain_english_summary: ONE crisp caption sentence (12-20 words max) saying directly what happened and why the rate is high or low.\n"
                "- key_takeaways: 2 to 4 short scannable bullets (under 15 words each), each citing at least one receipt_ids entry."
            )

        try:
            resp = self.client.models.generate_content(
                model=self.settings.gemini_model_id,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_SynthesisOutput,
                    temperature=0.0,
                ),
            )
            parsed = _SynthesisOutput.model_validate_json(resp.text)
            cleaned_takeaways: list[KeyTakeaway] = []
            for item in parsed.key_takeaways[:4]:
                filtered_ids = [rid for rid in item.receipt_ids if rid in valid_ids]
                if filtered_ids and item.statement.strip():
                    cleaned_takeaways.append(KeyTakeaway(statement=item.statement.strip(), receipt_ids=filtered_ids))
            if not cleaned_takeaways:
                cleaned_takeaways = fallback_takeaways
            summary = parsed.plain_english_summary.strip() or fallback_summary
            return summary, cleaned_takeaways
        except Exception:
            return fallback_summary, fallback_takeaways

    @staticmethod
    def _deterministic_summary(
        verdict_label: str,
        media_score: float | None,
        claim_score: float | None,
        receipts: list[EvidenceReceipt],
        *,
        analysis_mode: str = "auto",
    ) -> str:
        top = next((r for r in receipts if r.severity == "critical"), receipts[0] if receipts else None)
        media_txt = f"Media manipulation risk is {media_score:.0f}/100" if media_score is not None else "No media file analyzed"
        detail = f" Primary indicator: {top.title}." if top else ""
        if analysis_mode == "deepfake":
            return f"Deepfake Assessment: {verdict_label}. {media_txt}.{detail}"
        has_claim_ctx = any(r.modality in {"external", "cross_modal"} for r in receipts)
        claim_txt = (
            f"claim misleading risk is {claim_score:.0f}/100"
            if claim_score is not None
            else ("external claim consensus is inconclusive" if has_claim_ctx else "no text claim provided")
        )
        return f"Verdict: {verdict_label}. {media_txt} and {claim_txt}.{detail}"

    def analyze_visual_authenticity(
        self,
        *,
        image_paths: list[Path],
        context_note: str | None = None,
        media_type: str = "image",
    ) -> dict[str, Any]:
        """Use Gemini 2.5 multimodal vision to inspect pixels & face crops for deepfake/AI artifacts."""
        empty = {
            "analyzed": False,
            "verdict": "uncertain",
            "fake_probability": None,
            "manipulation_type": "uncertain",
            "faces_inspected": 0,
            "observed_artifacts": [],
            "summary": None,
        }
        parts = self._build_media_parts(image_paths=image_paths)
        if not self.client or not parts:
            return empty

        prompt = (
            f"You are an expert digital image & {media_type} forensics examiner.\n"
            "Inspect the supplied visual frame(s) carefully. When multiple frames are attached, "
            "they may include zoomed facial crops or video keyframes alongside the main image.\n"
            + (f"Optional user context/caption: {context_note.strip()[:280]}\n\n" if context_note and context_note.strip() else "\n")
            + "Examine systematically for visual tampering or AI generation:\n"
            "1. Facial deepfakes / face-swaps: jawline or hairline blending halos, mismatched skin tone or resolution between face and neck, warped teeth/irises, asymmetric earrings/glasses, unnatural eye specular highlights.\n"
            "2. Generative AI / diffusion artifacts: waxy plastic skin, anatomically impossible hands/fingers, garbled text/signage, melted background geometry, incoherent reflections or shadows.\n"
            "3. Splicing / compositing: abrupt edge cutouts, mismatched lighting direction, inconsistent sensor noise or JPEG grain between foreground and background.\n"
            "4. Authentic photography cues: natural camera optical grain, coherent motion/depth blur, consistent illumination across subjects and background.\n\n"
            "Be calibrated: ordinary social media JPEG compression or low resolution alone is NOT proof of fakery.\n"
            "Return strict JSON matching the schema:\n"
            "- verdict: 'real', 'fake', or 'uncertain'\n"
            "- fake_probability: integer percentage 0 (clearly authentic real capture) to 100 (clearly AI-generated, face-swapped, or manipulated)\n"
            "- manipulation_type: one of 'authentic', 'ai_generated', 'deepfake_faceswap', 'manipulated_splice', 'uncertain'\n"
            "- faces_inspected: integer count of distinct faces inspected (0 if none)\n"
            "- observed_artifacts: 1 to 4 ultra-short visual cues (under 10 words each) strictly visible in the pixels\n"
            "- summary: ONE crisp short caption (under 18 words) stating what visual artifacts or natural traits explain the score."
        )

        try:
            resp = self.client.models.generate_content(
                model=self.settings.gemini_model_id,
                contents=[*parts, prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_VisualAuthenticityOutput,
                    temperature=0.0,
                ),
            )
            parsed = _VisualAuthenticityOutput.model_validate_json(resp.text)
            verdict = parsed.verdict.strip().lower()
            if verdict not in {"real", "fake", "uncertain"}:
                verdict = "uncertain"
            raw_prob = float(parsed.fake_probability)
            # Handle accidental 0-1 scale if a model outputs probability instead of 0-100 percent
            if 0.0 < raw_prob <= 1.0 and raw_prob not in {0.0, 1.0}:
                raw_prob *= 100.0
            prob_pct = max(0.0, min(100.0, raw_prob))
            category = parsed.manipulation_type.strip().lower() or "uncertain"
            if category not in {"authentic", "ai_generated", "deepfake_faceswap", "manipulated_splice", "uncertain"}:
                category = "uncertain"
            artifacts = [a.strip()[:180] for a in parsed.observed_artifacts[:5] if a and a.strip()]
            return {
                "analyzed": True,
                "verdict": verdict,
                "fake_probability": round(prob_pct / 100.0, 4),
                "manipulation_type": category,
                "faces_inspected": max(0, int(parsed.faces_inspected)),
                "observed_artifacts": artifacts,
                "summary": parsed.summary.strip()[:500] or None,
            }
        except Exception as exc:
            msg = str(exc)
            if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                self.last_key_invalid = True
            return empty

