"""Pydantic schemas for forensic signals, calibrated verdicts, provenance chains, stress tests, and API payloads."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


VerdictLabel = Literal[
    "Verified Authentic",
    "Synthetic / Deepfake",
    "Out-of-Context / Cheapfake",
    "Compound Misinformation",
    "Unverified / Inconclusive",
]


class KeyTakeaway(BaseModel):
    statement: str
    receipt_ids: list[str] = Field(default_factory=list)


class SignalReading(BaseModel):
    name: str
    score: float
    reading: Literal["flag", "unclear", "quiet"]


class ProvenanceLink(BaseModel):
    stage: Literal["Capture", "Edit", "Platform", "Recipient"]
    status: Literal["ok", "no", "bad"]
    detail: str


class ForwardHopResult(BaseModel):
    hop: int
    hop_label: str
    resolution_note: str
    verdict_stamp: str
    stamp_tone: Literal["red", "amb", "grn", "gry"]
    evidence_sufficiency: float
    signal_agreement: float
    provenance_integrity: float
    signals: list[SignalReading] = Field(default_factory=list)


class EvidenceReceipt(BaseModel):
    id: str
    modality: Literal["provenance", "visual", "audio", "cross_modal", "external"]
    severity: Literal["info", "warning", "critical"]
    title: str
    explanation: str
    artifact_url: Optional[str] = None
    source_url: Optional[str] = None
    timestamp_range: Optional[str] = None
    metric_value: Optional[str] = None


class FrameTimelinePoint(BaseModel):
    frame_index: int
    timestamp_sec: float
    fake_probability: float
    thumbnail_url: str
    ela_url: Optional[str] = None
    heatmap_url: Optional[str] = None


class AudioChunkPoint(BaseModel):
    chunk_index: int
    start_sec: float
    end_sec: float
    spoof_probability: float
    transcript_snippet: Optional[str] = None


class ProvenanceInfo(BaseModel):
    c2pa_present: bool = False
    c2pa_status: Literal["valid_camera", "ai_asserted", "present_unverified", "absent", "error"] = "absent"
    claim_generator: Optional[str] = None
    ai_generated_asserted: bool = False
    actions: list[str] = Field(default_factory=list)
    metadata_flags: list[str] = Field(default_factory=list)
    exif_summary: dict[str, str] = Field(default_factory=dict)


class VisualForensicsInfo(BaseModel):
    analyzed: bool = False
    ml_fake_probability: Optional[float] = None
    model_used: Optional[str] = None
    ela_anomaly_score: Optional[float] = None
    fft_anomaly_score: Optional[float] = None
    original_preview_url: Optional[str] = None
    ela_url: Optional[str] = None
    fft_url: Optional[str] = None
    saliency_url: Optional[str] = None
    gemini_visual_probability: Optional[float] = None
    gemini_visual_verdict: Optional[Literal["real", "fake", "uncertain"]] = None
    gemini_visual_category: Optional[str] = None
    gemini_visual_artifacts: list[str] = Field(default_factory=list)
    gemini_visual_summary: Optional[str] = None
    multimodal_branch_status: Optional[str] = None
    frame_timeline: list[FrameTimelinePoint] = Field(default_factory=list)


class AudioForensicsInfo(BaseModel):
    analyzed: bool = False
    has_audio_stream: bool = False
    duration_sec: Optional[float] = None
    ml_spoof_probability: Optional[float] = None
    peak_chunk_probability: Optional[float] = None
    model_used: Optional[str] = None
    spectrogram_url: Optional[str] = None
    chunk_timeline: list[AudioChunkPoint] = Field(default_factory=list)
    transcript: Optional[str] = None


class GroundedSource(BaseModel):
    title: str
    url: str
    publisher: Optional[str] = None
    rating: Optional[str] = None
    snippet: Optional[str] = None
    source_kind: Literal[
        "factcheck_api",
        "google_search",
        "gdelt",
        "rss",
        "wikipedia",
        "commons",
        "exa",
        "reddit",
        "wayback",
    ]


class NearDuplicateMatch(BaseModel):
    report_id: str
    hamming_distance: int
    verdict_stamp: str
    created_at: str
    input_caption: Optional[str] = None


class LedgerProof(BaseModel):
    seq: int
    entry_hash: str
    prev_hash: str
    verified: bool = True


class UrlRedirectHop(BaseModel):
    url: str
    domain: str
    status_code: int


class ClaimAnalysisInfo(BaseModel):
    analyzed: bool = False
    extracted_claims: list[str] = Field(default_factory=list)
    ocr_text: Optional[str] = None
    cross_modal_mismatch: Optional[str] = None
    cross_modal_risk_score: Optional[float] = None
    search_queries_used: list[str] = Field(default_factory=list)
    sources: list[GroundedSource] = Field(default_factory=list)
    factcheck_verdict_summary: Optional[str] = None


class VerdictAxisSummary(BaseModel):
    verdict_label: VerdictLabel
    verdict_stamp: str = "INSUFFICIENT EVIDENCE"
    stamp_tone: Literal["red", "amb", "grn", "gry"] = "amb"
    media_authenticity_score: Optional[float] = None
    claim_veracity_score: Optional[float] = None
    confidence: float
    evidence_sufficiency: float = 50.0
    signal_agreement: float = 70.0
    provenance_integrity: float = 20.0
    signal_matrix: list[SignalReading] = Field(default_factory=list)
    provenance_chain: list[ProvenanceLink] = Field(default_factory=list)
    provenance_note: str = ""
    counterfactuals: list[str] = Field(default_factory=list)
    plain_english_summary: str
    key_takeaways: list[KeyTakeaway] = Field(default_factory=list)


class AnalysisReport(BaseModel):
    id: str
    created_at: str
    analysis_mode: Literal["auto", "deepfake", "misinformation"] = "auto"
    source_type: Literal["upload", "url", "extension", "radar"]
    media_type: Literal["image", "audio", "video", "text"]
    media_meta_summary: Optional[str] = None
    input_caption: Optional[str] = None
    input_url: Optional[str] = None
    sha256_hash: str
    report_url: str
    proof_card_url: str
    dossier_pdf_url: Optional[str] = None
    source_media_url: Optional[str] = None
    verdict: VerdictAxisSummary
    provenance: ProvenanceInfo
    visual: VisualForensicsInfo
    audio: AudioForensicsInfo
    claims: ClaimAnalysisInfo
    receipts: list[EvidenceReceipt] = Field(default_factory=list)
    forward_stress_test: list[ForwardHopResult] = Field(default_factory=list)
    redirect_hops: list[UrlRedirectHop] = Field(default_factory=list)
    near_duplicates: list[NearDuplicateMatch] = Field(default_factory=list)
    ledger_proof: Optional[LedgerProof] = None
    scraping_method: Optional[str] = None
    processing_notes: list[str] = Field(default_factory=list)
    analyst_status: Literal["needs_review", "verified_by_analyst"] = "needs_review"
    analyst_note: Optional[str] = None


class ReportReviewRequest(BaseModel):
    analyst_status: Literal["needs_review", "verified_by_analyst"]
    analyst_note: Optional[str] = None


class CompareReport(BaseModel):
    compare_id: str
    created_at: str
    file_a_name: str
    file_b_name: str
    file_a_dims: str
    file_b_dims: str
    ssim_score: float
    psnr_db: float
    dhash_a: Optional[str] = None
    dhash_b: Optional[str] = None
    dhash_hamming_distance: Optional[int] = None
    changed_area_pct: float
    similarity_verdict: str
    preview_a_url: str
    preview_b_url: str
    diff_heatmap_url: str
    file_a_fake_prob: float
    file_b_fake_prob: float
    file_a_ela: float
    file_b_ela: float
    provenance_a: ProvenanceInfo
    provenance_b: ProvenanceInfo
    notes: list[str] = Field(default_factory=list)


class AnalyzeUrlRequest(BaseModel):
    url: str
    caption: Optional[str] = None
    media_url: Optional[str] = None
    source_type: Literal["url", "extension"] = "url"
    analysis_mode: Literal["auto", "deepfake", "misinformation"] = "auto"


class JobCreateResponse(BaseModel):
    job_id: str
    status: str
    events_url: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["queued", "running", "completed", "failed"]
    current_step: str
    progress_pct: int
    report_id: Optional[str] = None
    error_message: Optional[str] = None
    updated_at: str


class RadarItemResponse(BaseModel):
    id: str
    external_url: str
    publisher: str
    source_kind: str
    title: str
    claim_text: str
    rating_raw: Optional[str] = None
    threat_category: str
    thumbnail_url: Optional[str] = None
    published_at: Optional[str] = None
    fetched_at: str
    linked_report_id: Optional[str] = None
