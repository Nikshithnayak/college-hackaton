"""Pydantic schemas for Cyber Threat Hunting (/hunt), 24/7 Watchlists, Alerts & STIX 2.1 exports."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.investigation import DebateTurn


class ExtractedIOCs(BaseModel):
    urls: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    ipv4s: list[str] = Field(default_factory=list)
    ipv6s: list[str] = Field(default_factory=list)
    sha256s: list[str] = Field(default_factory=list)
    md5s: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)
    cves: list[str] = Field(default_factory=list)
    crypto_addresses: list[str] = Field(default_factory=list)
    qr_payloads: list[str] = Field(default_factory=list)


class CisaKevMatch(BaseModel):
    cve_id: str
    vendor: Optional[str] = None
    product: Optional[str] = None
    vulnerability_name: Optional[str] = None
    date_added: Optional[str] = None
    due_date: Optional[str] = None
    known_ransomware: Optional[str] = None
    epss_score: Optional[float] = None


class DomainInfraProfile(BaseModel):
    domain: str
    rdap_created_at: Optional[str] = None
    domain_age_days: Optional[int] = None
    registrar: Optional[str] = None
    a_records: list[str] = Field(default_factory=list)
    mx_records: list[str] = Field(default_factory=list)
    has_spf: bool = False
    has_dmarc: bool = False
    asn: Optional[str] = None
    asn_org: Optional[str] = None
    ct_subdomains_count: int = 0
    ct_sample_subdomains: list[str] = Field(default_factory=list)
    shodan_ports: list[int] = Field(default_factory=list)
    shodan_tags: list[str] = Field(default_factory=list)
    shodan_cves: list[str] = Field(default_factory=list)
    kev_matches: list[CisaKevMatch] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


class TyposquatHit(BaseModel):
    domain: str
    fuzzer: str
    ipv4: Optional[str] = None
    mx: Optional[str] = None
    rdap_created_at: Optional[str] = None


class ThreatIntelHit(BaseModel):
    provider: str
    indicator: str
    indicator_type: Literal["url", "domain", "ip", "hash", "cve"]
    verdict: Literal["malicious", "suspicious", "clean", "info", "skipped"]
    confidence: float = 0.0
    malware_family: Optional[str] = None
    reference_url: Optional[str] = None
    summary: str = ""


class YaraMatch(BaseModel):
    rule_name: str
    severity: Literal["high", "medium", "low"]
    tags: list[str] = Field(default_factory=list)
    description: str
    matched_strings: list[str] = Field(default_factory=list)


class CyberAgentCard(BaseModel):
    agent_id: str
    agent_name: str
    role: str
    stance: Literal[
        "Critical Infrastructure Risk",
        "Suspected Phishing / Lure",
        "Suspicious Anomaly",
        "Low Risk / Legitimate Surface",
        "Insufficient Evidence",
    ]
    confidence: float
    key_finding: str
    evidence_cited: list[str] = Field(default_factory=list)


class CyberHuntReport(BaseModel):
    id: str
    created_at: str
    target_input: str
    input_kind: str
    ocr_or_qr_extracted: Optional[str] = None
    extracted_iocs: ExtractedIOCs
    total_ioc_count: int
    domain_profiles: list[DomainInfraProfile] = Field(default_factory=list)
    typosquats: list[TyposquatHit] = Field(default_factory=list)
    threat_intel_hits: list[ThreatIntelHit] = Field(default_factory=list)
    provider_diagnostics: dict[str, str] = Field(default_factory=dict)
    yara_matches: list[YaraMatch] = Field(default_factory=list)
    agent_analyses: list[CyberAgentCard] = Field(default_factory=list)
    debate_transcript: list[DebateTurn] = Field(default_factory=list)
    risk_score: float
    verdict_label: str
    executive_summary: str
    dissent_notes: list[str] = Field(default_factory=list)
    llm_mode: Literal["llm_backed", "evidence_deterministic"] = "evidence_deterministic"
    stix_bundle_url: str


class CyberHuntSummary(BaseModel):
    id: str
    created_at: str
    target_input: str
    input_kind: str
    risk_score: float
    verdict_label: str
    ioc_count: int


class StartCyberHuntRequest(BaseModel):
    target_input: str
    include_typosquats: bool = True
    run_agent_debate: bool = True


class WatchlistCreateRequest(BaseModel):
    watch_type: Literal["target_qid", "domain_brand"]
    target_query: str
    entity_qid: Optional[str] = None
    interval_minutes: int = Field(default=60, ge=5, le=1440)


class WatchlistToggleRequest(BaseModel):
    enabled: bool


class WatchlistItem(BaseModel):
    id: str
    watch_type: str
    target_query: str
    entity_qid: Optional[str] = None
    interval_minutes: int
    enabled: bool
    last_run_at: Optional[str] = None
    next_run_at: Optional[str] = None
    created_at: str


class ThreatAlertItem(BaseModel):
    id: str
    watchlist_id: str
    severity: Literal["high", "medium", "low"]
    title: str
    summary: str
    evidence_url: Optional[str] = None
    acknowledged: bool
    created_at: str


class CyberDoctorResponse(BaseModel):
    keyless_providers: dict[str, dict[str, Any]]
    keyed_providers: dict[str, dict[str, Any]]
    feed_counts: dict[str, int]
    scheduler_active: bool
