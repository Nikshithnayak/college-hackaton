"""Pydantic schemas for Target Entity Disambiguation, Live Agent-Reach Harvesting, and 6-Agent Debate."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class EntityCandidate(BaseModel):
    qid: str
    label: str
    description: Optional[str] = None
    wikipedia_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    occupations: list[str] = Field(default_factory=list)
    offices_held: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    official_x_handle: Optional[str] = None
    aliases: list[str] = Field(default_factory=list)
    anchor_terms: list[str] = Field(default_factory=list)
    match_score: float = 0.0


PostClassification = Literal[
    "Debunked / False Claim",
    "Suspected Synthetic / Deepfake Media",
    "Unverified Viral / Misleading Narrative",
    "Verified / Primary Reporting",
]


class HarvestedPost(BaseModel):
    id: str
    title: str
    url: str
    platform: Literal["exa", "reddit", "youtube", "x", "gdelt", "factcheck_rss", "factcheck_api", "news_rss"]
    creator: str
    creator_domain: str
    published_at: Optional[str] = None
    snippet: str
    classification: PostClassification
    entity_match_score: float
    matched_anchors: list[str] = Field(default_factory=list)
    factcheck_rating: Optional[str] = None
    thumbnail_url: Optional[str] = None
    media_fake_probability: Optional[float] = None
    notes: list[str] = Field(default_factory=list)


class CreatorBreakdown(BaseModel):
    creator: str
    platform: str
    total_posts: int
    flagged_posts: int
    categories: list[str] = Field(default_factory=list)
    sample_url: str


class MisinformationSummaryCounts(BaseModel):
    total_raw_candidates: int = 0
    rejected_homonyms: int = 0
    entity_verified_items: int = 0
    debunked_false_count: int = 0
    suspected_deepfake_count: int = 0
    unverified_viral_count: int = 0
    verified_reporting_count: int = 0
    unique_creators_total: int = 0
    flagged_misinfo_creators_count: int = 0


class AgentAnalysisCard(BaseModel):
    agent_id: str
    agent_name: str
    role: str
    stance: Literal[
        "High Disinformation Wave",
        "Targeted Deepfake Activity",
        "Mixed / Unverified Noise",
        "Mainly Authentic Coverage",
        "Insufficient Evidence",
    ]
    confidence: float
    key_finding: str
    evidence_cited: list[str] = Field(default_factory=list)


class DebateTurn(BaseModel):
    round_num: int
    speaker: str
    target_agent: Optional[str] = None
    stance: str
    argument: str


class InvestigationReport(BaseModel):
    id: str
    created_at: str
    query_name: str
    context_hint: Optional[str] = None
    sweep_depth: Literal["fast", "deep"] = "fast"
    locked_entity: EntityCandidate
    anchored_queries: list[str] = Field(default_factory=list)
    counts: MisinformationSummaryCounts
    top_flagged_creators: list[CreatorBreakdown] = Field(default_factory=list)
    harvested_posts: list[HarvestedPost] = Field(default_factory=list)
    agent_analyses: list[AgentAnalysisCard] = Field(default_factory=list)
    debate_transcript: list[DebateTurn] = Field(default_factory=list)
    final_verdict: str
    final_confidence: float
    consensus_summary: str
    dissent_notes: list[str] = Field(default_factory=list)
    llm_mode: Literal["llm_backed", "evidence_deterministic"] = "evidence_deterministic"


class DisambiguateResponse(BaseModel):
    query: str
    context_hint: Optional[str] = None
    candidates: list[EntityCandidate] = Field(default_factory=list)


class StartInvestigationRequest(BaseModel):
    query_name: str
    context_hint: Optional[str] = None
    selected_qid: Optional[str] = None
    sweep_depth: Literal["fast", "deep"] = "fast"
