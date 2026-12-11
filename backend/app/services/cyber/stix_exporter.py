"""STIX 2.1 Bundle exporter compatible with OpenCTI and MISP."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from stix2 import (
    AttackPattern,
    Bundle,
    DomainName,
    IPv4Address,
    Identity,
    Indicator,
    ObservedData,
    Relationship,
    URL,
    Vulnerability,
)

from app.schemas.cyber import CyberHuntReport


def _parse_stix_dt(iso_str: str) -> datetime:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def build_stix2_bundle(report: CyberHuntReport) -> dict[str, Any]:
    """Convert a CyberHuntReport dossier into a valid STIX 2.1 JSON Bundle."""
    ts = _parse_stix_dt(report.created_at)
    producer = Identity(
        name="Casefile VeriLens Cyber Hunt Engine",
        identity_class="system",
        description="Automated Multimodal Deepfake, OSINT, and Cyber Threat Hunt Workbench",
    )
    campaign_pattern = AttackPattern(
        name=report.verdict_label or "Suspected Cyber Threat",
        description=report.executive_summary[:400],
        created_by_ref=producer.id,
    )
    objects: list[Any] = [producer, campaign_pattern]
    observed_refs: list[Any] = []

    for u in report.extracted_iocs.urls[:15]:
        obs = URL(value=u)
        ind = Indicator(
            name=f"Suspicious URL: {u[:80]}",
            pattern=f"[url:value = '{u.replace(chr(39), '')}']",
            pattern_type="stix",
            valid_from=ts,
            created_by_ref=producer.id,
        )
        objects.extend([obs, ind, Relationship(ind, "indicates", campaign_pattern)])
        observed_refs.append(obs)

    for dom in report.extracted_iocs.domains[:15]:
        obs = DomainName(value=dom)
        ind = Indicator(
            name=f"Hunted Domain: {dom}",
            pattern=f"[domain-name:value = '{dom}']",
            pattern_type="stix",
            valid_from=ts,
            created_by_ref=producer.id,
        )
        objects.extend([obs, ind, Relationship(ind, "indicates", campaign_pattern)])
        observed_refs.append(obs)

    for ip in report.extracted_iocs.ipv4s[:15]:
        obs = IPv4Address(value=ip)
        ind = Indicator(
            name=f"Observed IPv4: {ip}",
            pattern=f"[ipv4-addr:value = '{ip}']",
            pattern_type="stix",
            valid_from=ts,
            created_by_ref=producer.id,
        )
        objects.extend([obs, ind, Relationship(ind, "indicates", campaign_pattern)])
        observed_refs.append(obs)

    for h in report.extracted_iocs.sha256s[:10]:
        ind = Indicator(
            name=f"Observed SHA-256: {h[:16]}...",
            pattern=f"[file:hashes.'SHA-256' = '{h}']",
            pattern_type="stix",
            valid_from=ts,
            created_by_ref=producer.id,
        )
        objects.extend([ind, Relationship(ind, "indicates", campaign_pattern)])

    seen_cves: set[str] = set()
    for profile in report.domain_profiles:
        for kev in profile.kev_matches:
            if kev.cve_id in seen_cves:
                continue
            seen_cves.add(kev.cve_id)
            objects.append(
                Vulnerability(
                    name=kev.cve_id,
                    description=kev.vulnerability_name or f"CISA KEV listed vulnerability {kev.cve_id}",
                    created_by_ref=producer.id,
                )
            )
    for cve in report.extracted_iocs.cves[:10]:
        if cve not in seen_cves:
            seen_cves.add(cve)
            objects.append(Vulnerability(name=cve, created_by_ref=producer.id))

    if observed_refs:
        objects.append(
            ObservedData(
                first_observed=ts,
                last_observed=ts,
                number_observed=len(observed_refs),
                object_refs=[o.id for o in observed_refs],
                created_by_ref=producer.id,
            )
        )

    bundle = Bundle(objects=objects, allow_custom=True)
    return json.loads(bundle.serialize())
