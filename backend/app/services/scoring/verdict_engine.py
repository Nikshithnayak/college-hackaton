"""Calibrated Casefile Verdict Engine with Signal Disagreement Matrix, Provenance Chain, and Counterfactuals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas.analysis import (
    AudioForensicsInfo,
    ClaimAnalysisInfo,
    GroundedSource,
    ProvenanceInfo,
    ProvenanceLink,
    SignalReading,
    VerdictLabel,
    VisualForensicsInfo,
)

FACTCHECK_PUBLISHERS = (
    "politifact", "snopes", "altnews", "factcheck.org",
    "afp fact check", "reuters fact check", "boom",
)


@dataclass
class CalibratedVerdictOutput:
    verdict_label: VerdictLabel
    verdict_stamp: str
    stamp_tone: Literal["red", "amb", "grn", "gry"]
    media_authenticity_score: float | None
    claim_veracity_score: float | None
    confidence: float
    evidence_sufficiency: float
    signal_agreement: float
    provenance_integrity: float
    signal_matrix: list[SignalReading]
    provenance_chain: list[ProvenanceLink]
    provenance_note: str
    counterfactuals: list[str]


def _reading(score_0_1: float) -> Literal["flag", "unclear", "quiet"]:
    if score_0_1 >= 0.60:
        return "flag"
    if score_0_1 <= 0.30:
        return "quiet"
    return "unclear"


def _score_factcheck_sources(sources: list[GroundedSource]) -> float | None:
    ratings: list[float] = []
    for src in sources:
        if src.rating:
            r = src.rating.lower()
            if any(w in r for w in ("false", "fake", "pants on fire", "altered", "manipulated", "miscaptioned", "misleading", "hoax", "satire")):
                ratings.append(90.0)
                continue
            if any(w in r for w in ("partly", "half", "missing context", "unproven", "mixture")):
                ratings.append(68.0)
                continue
            if any(w in r for w in ("true", "accurate", "verified", "correct")):
                ratings.append(12.0)
                continue

        pub = (src.publisher or "").lower()
        if src.source_kind == "factcheck_api" or any(fp in pub for fp in FACTCHECK_PUBLISHERS):
            title_lower = f"{src.title} {src.snippet or ''}".lower()
            if any(
                w in title_lower
                for w in (
                    "false", "fake", "hoax", "debunk", "old photo", "old video",
                    "unrelated", "ai-generated", "miscaptioned", "falsely", "not from",
                    "no, ", "overstate", "overstates", "exaggerate", "exaggerates",
                    "mislead", "misleads", "misleading", "unsupported", "baseless",
                    "unfounded", "inaccurate", "not true", "altered", "fabricated",
                    "out of context", "missing context",
                )
            ):
                ratings.append(86.0)
    if not ratings:
        return None
    return sum(ratings) / len(ratings)


def build_provenance_chain(
    provenance: ProvenanceInfo,
    source_type: str,
    media_type: str,
    hop: int = 0,
) -> tuple[list[ProvenanceLink], float, str]:
    """Build 4-stage Capture -> Edit -> Platform -> Recipient provenance chain & integrity score."""
    if media_type == "text":
        chain = [
            ProvenanceLink(stage="Capture", status="no", detail="text only"),
            ProvenanceLink(stage="Edit", status="no", detail="n/a"),
            ProvenanceLink(stage="Platform", status="no", detail="untracked"),
            ProvenanceLink(stage="Recipient", status="ok", detail="submitted"),
        ]
        return chain, 15.0, "Text claim has no cryptographic media provenance chain."

    if provenance.c2pa_status == "valid_camera":
        cap = ProvenanceLink(stage="Capture", status="ok", detail="C2PA signed")
        base_integrity = 90.0
    elif provenance.c2pa_status == "ai_asserted":
        cap = ProvenanceLink(stage="Capture", status="bad", detail="AI asserted")
        base_integrity = 75.0
    elif provenance.c2pa_status == "present_unverified":
        cap = ProvenanceLink(stage="Capture", status="bad", detail="unverified")
        base_integrity = 35.0
    elif any(k in provenance.exif_summary for k in ("Make", "Model", "DateTimeOriginal")):
        cap = ProvenanceLink(stage="Capture", status="ok", detail="EXIF camera")
        base_integrity = 48.0
    else:
        cap = ProvenanceLink(stage="Capture", status="no", detail="unknown")
        base_integrity = 18.0

    actions_text = ", ".join(provenance.actions[:2]) if provenance.actions else ""
    if provenance.ai_generated_asserted:
        edit = ProvenanceLink(stage="Edit", status="bad", detail="AI generated")
    elif actions_text:
        edit = ProvenanceLink(stage="Edit", status="ok", detail=actions_text[:22])
    else:
        edit = ProvenanceLink(stage="Edit", status="no", detail="none recorded")

    if hop > 0:
        plat = ProvenanceLink(stage="Platform", status="no", detail=f"re-encoded ×{hop}")
        base_integrity = max(8.0, base_integrity - 15.0 * hop)
    elif any("Lavf" in f or "transcoding" in f.lower() for f in provenance.metadata_flags):
        plat = ProvenanceLink(stage="Platform", status="no", detail="re-encoded")
    elif provenance.c2pa_present:
        plat = ProvenanceLink(stage="Platform", status="ok", detail="manifest kept")
    else:
        plat = ProvenanceLink(stage="Platform", status="no", detail="stripped")

    rec_detail = "captured via ext" if source_type == "extension" else "received"
    rec = ProvenanceLink(stage="Recipient", status="ok", detail=rec_detail)

    integrity = round(max(0.0, min(100.0, base_integrity)), 1)
    if integrity < 35.0:
        note = "Chain broken. A missing credential is not evidence of fakery, it is a gap."
    elif provenance.ai_generated_asserted:
        note = "Manifest intact and explicitly records AI synthesis in the creation chain."
    else:
        note = "Chain mostly intact, though a valid origin credential still says nothing about whether a caption claim is true."
    return [cap, edit, plat, rec], integrity, note


def build_signal_matrix(
    *,
    visual: VisualForensicsInfo,
    audio: AudioForensicsInfo,
    provenance: ProvenanceInfo,
    av_sync_risk: float = 0.0,
    date_risk: float = 0.0,
    claim_score: float | None = None,
) -> list[SignalReading]:
    """Assemble the calibrated Signal Disagreement Matrix rows."""
    matrix: list[SignalReading] = []

    if visual.analyzed and visual.gemini_visual_probability is not None:
        s = round(max(0.0, min(1.0, visual.gemini_visual_probability)), 2)
        matrix.append(SignalReading(name="Gemini 2.5 visual forensics", score=s, reading=_reading(s)))

    if visual.analyzed and visual.ml_fake_probability is not None:
        s = round(max(0.0, min(1.0, visual.ml_fake_probability)), 2)
        matrix.append(SignalReading(name="Visual artifacts", score=s, reading=_reading(s)))

    if visual.analyzed and visual.ela_anomaly_score is not None:
        s = round(max(0.0, min(1.0, visual.ela_anomaly_score / 100.0)), 2)
        matrix.append(SignalReading(name="Compression (ELA)", score=s, reading=_reading(s)))

    if visual.analyzed and visual.fft_anomaly_score is not None:
        s = round(max(0.0, min(1.0, visual.fft_anomaly_score / 100.0)), 2)
        matrix.append(SignalReading(name="Frequency traces", score=s, reading=_reading(s)))

    if audio.analyzed and audio.has_audio_stream and audio.ml_spoof_probability is not None:
        raw_aud = audio.peak_chunk_probability if audio.peak_chunk_probability is not None else audio.ml_spoof_probability
        s = round(max(0.0, min(1.0, raw_aud)), 2)
        matrix.append(SignalReading(name="Voice clone", score=s, reading=_reading(s)))

    if av_sync_risk > 0 or (visual.frame_timeline and audio.has_audio_stream):
        s = round(max(0.0, min(1.0, av_sync_risk / 100.0)), 2)
        matrix.append(SignalReading(name="Lip-sync / mouth activity", score=s, reading=_reading(s)))

    if provenance.ai_generated_asserted:
        matrix.append(SignalReading(name="C2PA AI assertion", score=0.95, reading="flag"))
    elif date_risk > 0:
        s = round(max(0.0, min(1.0, date_risk / 100.0)), 2)
        matrix.append(SignalReading(name="Metadata date check", score=s, reading=_reading(s)))

    if claim_score is not None:
        s = round(max(0.0, min(1.0, claim_score / 100.0)), 2)
        matrix.append(SignalReading(name="Claim & web context", score=s, reading=_reading(s)))

    return matrix


def build_multimodal_branch_status(
    visual: VisualForensicsInfo,
    audio: AudioForensicsInfo,
) -> str:
    """Fuse independent visual and audio branch decisions (consistent/inconclusive pattern)."""
    vis_branch: str | None = None
    if visual.analyzed:
        probs = [p for p in (visual.gemini_visual_probability, visual.ml_fake_probability) if p is not None]
        if visual.gemini_visual_probability is not None and visual.ml_fake_probability is not None:
            vis_eff = 0.55 * visual.gemini_visual_probability + 0.45 * visual.ml_fake_probability
        elif probs:
            vis_eff = probs[0]
        else:
            vis_eff = None
        if vis_eff is not None:
            if visual.gemini_visual_verdict == "fake" and visual.gemini_visual_probability is not None and visual.gemini_visual_probability >= 0.74:
                vis_branch = "FAKE"
            elif vis_eff >= 0.56:
                vis_branch = "FAKE"
            elif vis_eff <= 0.38:
                vis_branch = "REAL"
            else:
                vis_branch = "UNCERTAIN"

    aud_branch: str | None = None
    if audio.analyzed and audio.has_audio_stream and audio.ml_spoof_probability is not None:
        aud_eff = audio.peak_chunk_probability if audio.peak_chunk_probability is not None else audio.ml_spoof_probability
        if aud_eff >= 0.56:
            aud_branch = "FAKE"
        elif aud_eff <= 0.38:
            aud_branch = "REAL"
        else:
            aud_branch = "UNCERTAIN"

    if vis_branch and aud_branch:
        if vis_branch == "FAKE" and aud_branch == "FAKE":
            return "CONSISTENT FAKE"
        if vis_branch == "REAL" and aud_branch == "REAL":
            return "CONSISTENT REAL"
        if (vis_branch == "FAKE" and aud_branch == "REAL") or (vis_branch == "REAL" and aud_branch == "FAKE"):
            return "INCONCLUSIVE"
        if vis_branch == "FAKE":
            return "VISUAL FAKE"
        if aud_branch == "FAKE":
            return "AUDIO FAKE"
        return "INCONCLUSIVE"
    if vis_branch:
        return "VISUAL FAKE" if vis_branch == "FAKE" else ("VISUAL REAL" if vis_branch == "REAL" else "INCONCLUSIVE")
    if aud_branch:
        return "AUDIO FAKE" if aud_branch == "FAKE" else ("AUDIO REAL" if aud_branch == "REAL" else "INCONCLUSIVE")
    return "UNANALYZED"


def evaluate_calibrated_case(
    *,
    media_type: str,
    source_type: str,
    provenance: ProvenanceInfo,
    visual: VisualForensicsInfo,
    audio: AudioForensicsInfo,
    claims: ClaimAnalysisInfo,
    grounded_claim_score: float | None = None,
    grounded_verdict: str | None = None,
    av_sync_risk: float = 0.0,
    date_risk: float = 0.0,
    hop: int = 0,
) -> CalibratedVerdictOutput:
    """Compute calibrated Casefile verdict with explicit signal agreement, sufficiency, provenance chain, and counterfactuals."""
    # 1. Media Authenticity composite
    visual_comp: float | None = None
    if visual.analyzed and (visual.ml_fake_probability is not None or visual.gemini_visual_probability is not None):
        ela_score = visual.ela_anomaly_score or 0.0
        fft_score = visual.fft_anomaly_score or 0.0
        gem_score = visual.gemini_visual_probability * 100.0 if visual.gemini_visual_probability is not None else None
        ml_score = visual.ml_fake_probability * 100.0 if visual.ml_fake_probability is not None else None
        if gem_score is not None and ml_score is not None:
            visual_comp = 0.42 * gem_score + 0.34 * ml_score + 0.14 * ela_score + 0.10 * fft_score
        elif gem_score is not None:
            visual_comp = 0.72 * gem_score + 0.16 * ela_score + 0.12 * fft_score
        elif ml_score is not None:
            visual_comp = 0.62 * ml_score + 0.22 * ela_score + 0.16 * fft_score
        if (
            visual_comp is not None
            and visual.gemini_visual_verdict == "fake"
            and visual.gemini_visual_probability is not None
            and visual.gemini_visual_probability >= 0.74
        ):
            visual_comp = max(visual_comp, round(0.85 * (visual.gemini_visual_probability * 100.0), 1))

    audio_comp: float | None = None
    if audio.analyzed and audio.has_audio_stream and audio.ml_spoof_probability is not None:
        peak = (audio.peak_chunk_probability if audio.peak_chunk_probability is not None else audio.ml_spoof_probability) * 100.0
        avg = audio.ml_spoof_probability * 100.0
        audio_comp = 0.65 * peak + 0.35 * avg

    media_score: float | None = None
    if media_type != "text":
        if visual_comp is not None and audio_comp is not None:
            media_score = 0.65 * max(visual_comp, audio_comp) + 0.35 * ((visual_comp + audio_comp) / 2.0)
        elif visual_comp is not None:
            media_score = visual_comp
        elif audio_comp is not None:
            media_score = audio_comp

        if media_score is not None:
            if provenance.ai_generated_asserted:
                media_score = max(media_score, 92.0)
            elif provenance.c2pa_status == "valid_camera" and media_score < 75.0:
                media_score = min(35.0, media_score * 0.45)

            if any("AI/synthesis tool signature" in f for f in provenance.metadata_flags):
                media_score = max(media_score, 85.0)
            media_score = round(max(0.0, min(100.0, media_score)), 1)

    # 2. Claim Veracity composite
    claim_signals: list[tuple[float, float]] = []
    fc_score = _score_factcheck_sources(claims.sources)
    if fc_score is not None:
        claim_signals.append((fc_score, 0.50))
    if grounded_claim_score is not None:
        claim_signals.append((grounded_claim_score, 0.45))
    if claims.cross_modal_risk_score is not None and claims.cross_modal_risk_score >= 25.0:
        claim_signals.append((claims.cross_modal_risk_score, 0.35))

    claim_score: float | None = None
    if claim_signals:
        total_w = sum(w for _, w in claim_signals)
        weighted = sum(s * w for s, w in claim_signals) / total_w
        if claims.cross_modal_risk_score and claims.cross_modal_risk_score >= 70.0:
            weighted = max(weighted, 72.0)
        if grounded_verdict in {"contradicted", "out_of_context"} and grounded_claim_score and grounded_claim_score >= 70.0:
            weighted = max(weighted, grounded_claim_score)
        claim_score = round(max(0.0, min(100.0, weighted)), 1)

    # 3. Provenance Chain & Signal Disagreement Matrix
    chain, prov_integrity, prov_note = build_provenance_chain(provenance, source_type, media_type, hop=hop)
    matrix = build_signal_matrix(
        visual=visual,
        audio=audio,
        provenance=provenance,
        av_sync_risk=av_sync_risk,
        date_risk=date_risk,
        claim_score=claim_score,
    )

    media_signal_vals = [
        r.score for r in matrix
        if r.name in {
            "Gemini 2.5 visual forensics",
            "Visual artifacts",
            "Compression (ELA)",
            "Frequency traces",
            "Voice clone",
            "Lip-sync / mouth activity",
        }
    ]
    if len(media_signal_vals) >= 2:
        spread = max(media_signal_vals) - min(media_signal_vals)
        signal_agreement = round(max(0.0, min(100.0, (1.0 - spread) * 100.0)), 1)
    elif len(media_signal_vals) == 1:
        signal_agreement = 68.0
    else:
        signal_agreement = 75.0 if claims.sources else 40.0

    # Evidence sufficiency combines signal agreement, provenance, external sources & modality breadth
    modality_coverage = min(
        1.0,
        (0.35 if visual.analyzed else 0.0)
        + (0.25 if (audio.analyzed and audio.has_audio_stream) else 0.0)
        + (0.25 if claims.sources else 0.0)
        + (0.15 if provenance.c2pa_present else 0.05),
    )
    evidence_sufficiency = round(
        max(
            18.0,
            min(
                98.0,
                18.0 + 46.0 * (signal_agreement / 100.0) * (0.45 + 0.55 * (prov_integrity / 100.0)) + 26.0 * modality_coverage,
            ),
        ),
        1,
    )
    if provenance.ai_generated_asserted:
        evidence_sufficiency = max(evidence_sufficiency, 88.0)

    # 4. Calibrated Verdict + Abstention Stamp
    media_high = media_score is not None and media_score >= 56.0
    claim_high = claim_score is not None and claim_score >= 58.0
    claim_safe = claim_score is not None and claim_score <= 36.0
    has_claim_context = bool(claims.extracted_claims or claims.ocr_text or audio.transcript)
    strong_detection = provenance.ai_generated_asserted or (
        visual.gemini_visual_verdict == "fake"
        and visual.gemini_visual_probability is not None
        and visual.gemini_visual_probability >= 0.74
    )
    strong_disagreement = signal_agreement < 48.0 and not strong_detection

    if media_high and claim_high:
        label: VerdictLabel = "Compound Misinformation"
        stamp = "COMPOUND MISINFORMATION"
        tone: Literal["red", "amb", "grn", "gry"] = "red"
    elif claim_high and (media_score is None or media_score < 48.0):
        label = "Out-of-Context / Cheapfake"
        stamp = "AUTHENTIC MEDIA · FALSE CONTEXT"
        tone = "amb"
    elif strong_disagreement and not claim_high:
        label = "Unverified / Inconclusive"
        stamp = "INSUFFICIENT EVIDENCE"
        tone = "amb"
    elif media_high:
        label = "Synthetic / Deepfake"
        stamp = "MANIPULATION INDICATED"
        tone = "red"
    elif (media_score is None or media_score < 42.0) and (
        (has_claim_context and claim_safe)
        or (not has_claim_context and media_score is not None and media_score < 38.0)
    ):
        label = "Verified Authentic"
        stamp = "NO MANIPULATION SIGNALS" if not has_claim_context else "SUPPORTED"
        tone = "grn"
    else:
        label = "Unverified / Inconclusive"
        stamp = "INSUFFICIENT EVIDENCE"
        tone = "amb"

    confidence_parts: list[float] = []
    if media_score is not None:
        confidence_parts.append(50.0 + abs(media_score - 50.0))
    if claim_score is not None:
        confidence_parts.append(50.0 + abs(claim_score - 50.0))
    base_conf = sum(confidence_parts) / len(confidence_parts) if confidence_parts else 45.0
    confidence = round(max(30.0, min(98.0, base_conf * 0.72 + evidence_sufficiency * 0.25)), 1)

    # 5. Actionable Counterfactuals ("What would change this verdict?")
    counterfactuals: list[str] = []
    if not provenance.c2pa_present:
        counterfactuals.append(
            "A valid C2PA Content Credential from a verified capture device would raise provenance integrity."
        )
    if signal_agreement < 55.0:
        counterfactuals.append(
            f"Forensic signals disagreed ({signal_agreement:.0f}% agreement); an uncompressed original file would resolve detector divergence."
        )
    if hop > 0 or any("transcoding" in f.lower() for f in provenance.metadata_flags):
        counterfactuals.append(
            "Media appears re-encoded or forwarded; tracing the earliest public upload would restore lost high-frequency evidence."
        )
    if has_claim_context and not claims.sources:
        counterfactuals.append(
            "No independent fact-check or news source matched directly; a primary news report or official record would settle the caption."
        )
    if claim_high and (media_score is not None and media_score < 42.0):
        counterfactuals.append(
            "A dated primary report matching both the scene and claimed year would support the attached caption."
        )
    if not counterfactuals:
        counterfactuals.append(
            "Independent corroboration from primary witnesses or an archival hash-signed master file would further lock down certainty."
        )

    return CalibratedVerdictOutput(
        verdict_label=label,
        verdict_stamp=stamp,
        stamp_tone=tone,
        media_authenticity_score=media_score,
        claim_veracity_score=claim_score,
        confidence=confidence,
        evidence_sufficiency=evidence_sufficiency,
        signal_agreement=signal_agreement,
        provenance_integrity=prov_integrity,
        signal_matrix=matrix,
        provenance_chain=chain,
        provenance_note=prov_note,
        counterfactuals=counterfactuals[:4],
    )


def compute_verdict_with_grounded_score(
    *,
    media_type: str,
    provenance: ProvenanceInfo,
    visual: VisualForensicsInfo,
    audio: AudioForensicsInfo,
    claims: ClaimAnalysisInfo,
    grounded_claim_score: float | None,
    grounded_verdict: str | None,
    source_type: str = "upload",
    av_sync_risk: float = 0.0,
    date_risk: float = 0.0,
) -> tuple[VerdictLabel, float | None, float | None, float]:
    """Backward-compatible wrapper returning (label, media_score, claim_score, confidence)."""
    res = evaluate_calibrated_case(
        media_type=media_type,
        source_type=source_type,
        provenance=provenance,
        visual=visual,
        audio=audio,
        claims=claims,
        grounded_claim_score=grounded_claim_score,
        grounded_verdict=grounded_verdict,
        av_sync_risk=av_sync_risk,
        date_risk=date_risk,
    )
    return res.verdict_label, res.media_authenticity_score, res.claim_veracity_score, res.confidence
