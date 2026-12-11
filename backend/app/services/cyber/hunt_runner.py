"""End-to-end orchestrator for Cyber Threat Hunts (/hunt)."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core.config import Settings
from app.db.database import Database, utc_now_iso
from app.schemas.cyber import CyberHuntReport
from app.services.cyber.cyber_council import run_six_agent_cyber_debate
from app.services.cyber.infra_intel import (
    _query_keyed_threat_feeds,
    profile_domain_infrastructure,
    scan_typosquat_domains,
)
from app.services.cyber.ioc_parser import count_total_iocs, extract_iocs_from_text_and_image
from app.services.cyber.yara_scanner import scan_text_with_yara


def run_cyber_hunt(
    *,
    target_input: str,
    image_path: Path | None,
    include_typosquats: bool,
    run_agent_debate: bool,
    db: Database,
    settings: Settings,
) -> CyberHuntReport:
    """Execute IOC parsing, infrastructure profiling, YARA scan, threat intel, and 6-agent debate."""
    hunt_id = str(uuid.uuid4())
    created_at = utc_now_iso()

    iocs, ocr_or_qr = extract_iocs_from_text_and_image(target_input, image_path=image_path)
    total_iocs = count_total_iocs(iocs)

    input_kind = "screenshot_qr_ocr" if image_path is not None else "text_or_ioc"
    scan_text = "\n".join(p for p in [target_input, ocr_or_qr or ""] if p.strip())
    yara_matches = scan_text_with_yara(scan_text)

    # Profile up to 3 primary domains concurrently + optional dnstwist typosquat sweep on primary domain
    domain_profiles = []
    typosquats = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_doms = [pool.submit(profile_domain_infrastructure, db, dom) for dom in iocs.domains[:3]]
        f_typo = (
            pool.submit(scan_typosquat_domains, db, iocs.domains[0])
            if (include_typosquats and iocs.domains)
            else None
        )
        f_intel = pool.submit(
            _query_keyed_threat_feeds,
            db,
            settings,
            urls=iocs.urls,
            domains=iocs.domains,
            ips=iocs.ipv4s,
            hashes=iocs.sha256s or iocs.md5s,
        )

        for fut in f_doms:
            domain_profiles.append(fut.result())
        if f_typo is not None:
            typosquats = f_typo.result()
        threat_hits, provider_diag = f_intel.result()

    if run_agent_debate:
        debate = run_six_agent_cyber_debate(
            target_input=target_input[:400] or (ocr_or_qr or "uploaded image")[:400],
            iocs=iocs,
            domain_profiles=domain_profiles,
            typosquats=typosquats,
            threat_hits=threat_hits,
            yara_matches=yara_matches,
            settings=settings,
        )
    else:
        debate = {
            "agent_analyses": [],
            "debate_transcript": [],
            "risk_score": 25.0,
            "verdict_label": "Quick IOC Extraction Complete",
            "executive_summary": f"Extracted {total_iocs} IOC(s) and ran {len(threat_hits)} threat-intel lookup(s).",
            "dissent_notes": [],
            "llm_mode": "evidence_deterministic",
        }

    report = CyberHuntReport(
        id=hunt_id,
        created_at=created_at,
        target_input=target_input[:600] or "[Screenshot / QR / Image Intake]",
        input_kind=input_kind,
        ocr_or_qr_extracted=ocr_or_qr,
        extracted_iocs=iocs,
        total_ioc_count=total_iocs,
        domain_profiles=domain_profiles,
        typosquats=typosquats,
        threat_intel_hits=threat_hits,
        provider_diagnostics=provider_diag,
        yara_matches=yara_matches,
        agent_analyses=debate["agent_analyses"],
        debate_transcript=debate["debate_transcript"],
        risk_score=debate["risk_score"],
        verdict_label=debate["verdict_label"],
        executive_summary=debate["executive_summary"],
        dissent_notes=debate["dissent_notes"],
        llm_mode=debate["llm_mode"],
        stix_bundle_url=f"/api/hunts/{hunt_id}/stix.json",
    )
    db.save_cyber_hunt(report.model_dump())
    return report
