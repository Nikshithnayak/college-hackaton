"""LangGraph 6-Agent Cyber Threat Hunt & Infrastructure Debate Council."""

from __future__ import annotations

import json
from typing import Annotated, Any, TypedDict

from google import genai
from google.genai import types
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.schemas.cyber import (
    CyberAgentCard,
    DomainInfraProfile,
    ExtractedIOCs,
    ThreatIntelHit,
    TyposquatHit,
    YaraMatch,
)
from app.schemas.investigation import DebateTurn


def _concat_lists(a: list[Any] | None, b: list[Any] | None) -> list[Any]:
    return [*(a or []), *(b or [])]


def _non_empty_list(a: list[Any] | None, b: list[Any] | None) -> list[Any]:
    return b if b else (a or [])


def _pick_latest(a: Any, b: Any) -> Any:
    return b if b is not None else a


class CyberDebateState(TypedDict):
    target_input: str
    iocs: dict[str, Any]
    domain_profiles: list[dict[str, Any]]
    typosquats: list[dict[str, Any]]
    threat_hits: list[dict[str, Any]]
    yara_matches: list[dict[str, Any]]
    api_key: str | None
    model_id: str

    agent_analyses: Annotated[list[dict[str, Any]], _concat_lists]
    round1_turns: Annotated[list[dict[str, Any]], _concat_lists]
    round2_rebuttals: Annotated[list[dict[str, Any]], _non_empty_list]
    round3_turns: Annotated[list[dict[str, Any]], _non_empty_list]

    risk_score: Annotated[float | None, _pick_latest]
    verdict_label: Annotated[str | None, _pick_latest]
    executive_summary: Annotated[str | None, _pick_latest]
    dissent_notes: Annotated[list[str] | None, _pick_latest]
    llm_mode: Annotated[str | None, _pick_latest]


class _LlmCyberEnrichment(BaseModel):
    round2_rebuttals: list[dict[str, str]] = Field(default_factory=list)
    executive_summary: str
    dissent_notes: list[str] = Field(default_factory=list)


def _fanout(state: CyberDebateState) -> dict[str, Any]:
    return {}


def _cyber_agent_1_payload(state: CyberDebateState) -> dict[str, Any]:
    yara_hits = state["yara_matches"]
    iocs = state["iocs"]
    qr_c = len(iocs.get("qr_payloads") or [])
    high_yara = [y for y in yara_hits if y.get("severity") == "high"]

    if high_yara or (len(yara_hits) >= 1 and qr_c >= 1):
        stance = "Suspected Phishing / Lure"
        conf = min(94.0, 74.0 + len(yara_hits) * 7.0)
    elif yara_hits or iocs.get("crypto_addresses") or iocs.get("sha256s"):
        stance = "Suspicious Anomaly"
        conf = 68.0
    elif iocs.get("urls") or iocs.get("domains"):
        stance = "Low Risk / Legitimate Surface"
        conf = 60.0
    else:
        stance = "Insufficient Evidence"
        conf = 45.0

    finding = (
        f"YARA matched {len(yara_hits)} pattern(s); extracted {len(iocs.get('urls') or [])} URL(s), "
        f"{len(iocs.get('sha256s') or [])} SHA-256 hash(es), {len(iocs.get('crypto_addresses') or [])} wallet(s), and {qr_c} QR payload(s)."
    )
    cited = [f"YARA:{y['rule_name']} ({', '.join(y.get('matched_strings') or [])})" for y in yara_hits[:3]]
    arg = (
        f"Payload & YARA inspection found {len(yara_hits)} lure/script rule match(es) and {qr_c} embedded QR code payload(s). "
        + ("High-severity social-engineering indicators justify treating associated links cautiously." if yara_hits else "No malicious lure signatures matched raw payload strings.")
    )
    return {
        "agent_analyses": [
            CyberAgentCard(
                agent_id="payload_yara",
                agent_name="Agent 1 · Payload & YARA Forensics",
                role="Lure Signatures, Hashes & QR/OCR IOCs",
                stance=stance,  # type: ignore[arg-type]
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [DebateTurn(round_num=1, speaker="Payload & YARA Forensics", stance=stance, argument=arg).model_dump()],
    }


def _cyber_agent_2_intel(state: CyberDebateState) -> dict[str, Any]:
    hits = state["threat_hits"]
    mal = [h for h in hits if h.get("verdict") == "malicious"]
    susp = [h for h in hits if h.get("verdict") == "suspicious"]
    kevs = [k for p in state["domain_profiles"] for k in (p.get("kev_matches") or [])]

    if mal or kevs:
        stance = "Critical Infrastructure Risk"
        conf = min(96.0, 78.0 + len(mal) * 6.0 + len(kevs) * 5.0)
    elif susp:
        stance = "Suspicious Anomaly"
        conf = 70.0
    elif hits:
        stance = "Low Risk / Legitimate Surface"
        conf = 76.0
    else:
        stance = "Insufficient Evidence"
        conf = 48.0

    finding = (
        f"Correlated {len(hits)} external threat-intel check(s): {len(mal)} malicious verdict(s), "
        f"{len(susp)} suspicious flag(s), and {len(kevs)} CISA KEV active vulnerability match(es)."
    )
    cited = [f"{h['provider']}: {h['indicator']} -> {h['verdict']}" for h in (mal or susp or hits)[:3]]
    arg = (
        f"Threat feeds returned {len(mal)} malicious reputation hit(s) and {len(kevs)} CISA KEV exploit matches. "
        + (f"Top threat signal: {mal[0]['summary']}" if mal else "Configured community threat feeds reported low direct blocklist overlap.")
    )
    return {
        "agent_analyses": [
            CyberAgentCard(
                agent_id="threat_intel",
                agent_name="Agent 2 · Threat-Intel & KEV Analyst",
                role="OpenPhish, URLhaus, OTX, VT & CISA KEV",
                stance=stance,  # type: ignore[arg-type]
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [DebateTurn(round_num=1, speaker="Threat-Intel & KEV Analyst", stance=stance, argument=arg).model_dump()],
    }


def _cyber_agent_3_infra(state: CyberDebateState) -> dict[str, Any]:
    profiles = state["domain_profiles"]
    typos = state["typosquats"]
    young = [p for p in profiles if p.get("domain_age_days") is not None and int(p["domain_age_days"]) <= 30]
    weak_mail = [p for p in profiles if not p.get("has_spf") and not p.get("has_dmarc")]

    if young or len(typos) >= 3:
        stance = "Suspected Phishing / Lure"
        conf = min(90.0, 72.0 + len(young) * 8.0)
    elif weak_mail or typos:
        stance = "Suspicious Anomaly"
        conf = 68.0
    elif profiles:
        stance = "Low Risk / Legitimate Surface"
        conf = 75.0
    else:
        stance = "Insufficient Evidence"
        conf = 44.0

    finding = (
        f"Profiled {len(profiles)} domain(s): {len(young)} registered <=30 days ago, "
        f"{len(weak_mail)} missing SPF+DMARC, and {len(typos)} resolving lookalike typosquat domain(s)."
    )
    cited = [
        f"{p['domain']} (age={p.get('domain_age_days')}d, ASN={p.get('asn') or '?'}, ports={len(p.get('shodan_ports') or [])})"
        for p in profiles[:3]
    ]
    arg = (
        f"Passive RDAP, crt.sh, DNS, and dnstwist scans show {len(young)} newly minted domain(s) and {len(typos)} resolving lookalike impersonator(s). "
        f"Missing SPF/DMARC controls increase spoofing exposure across {len(weak_mail)} domain(s)."
    )
    return {
        "agent_analyses": [
            CyberAgentCard(
                agent_id="infra_tracker",
                agent_name="Agent 3 · Infrastructure & ASN Tracker",
                role="RDAP Age, crt.sh, BGPView, Shodan & dnstwist",
                stance=stance,  # type: ignore[arg-type]
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [DebateTurn(round_num=1, speaker="Infrastructure & ASN Tracker", stance=stance, argument=arg).model_dump()],
    }


def _cyber_agent_4_redteam(state: CyberDebateState) -> dict[str, Any]:
    mal_c = sum(1 for h in state["threat_hits"] if h.get("verdict") == "malicious")
    yara_c = len(state["yara_matches"])
    typo_c = len(state["typosquats"])
    young_c = sum(1 for p in state["domain_profiles"] if p.get("domain_age_days") is not None and int(p["domain_age_days"]) <= 30)
    signals = mal_c + yara_c + young_c + (1 if typo_c >= 2 else 0)

    if signals >= 3:
        stance = "Critical Infrastructure Risk"
        conf = 86.0
    elif signals >= 1:
        stance = "Suspected Phishing / Lure"
        conf = 71.0
    else:
        stance = "Suspicious Anomaly"
        conf = 52.0

    finding = f"Adversarial escalation score across {signals} combined attack indicators (malicious feeds, YARA, fresh domains, typosquats)."
    arg = (
        f"From a threat-hunting escalation stance, combining {mal_c} blocklist/intel hit(s), {yara_c} lure rule(s), "
        f"{young_c} fresh registration(s), and {typo_c} active lookalike domain(s) warrants immediate defensive blocking until proven benign."
    )
    return {
        "agent_analyses": [
            CyberAgentCard(
                agent_id="redteam_prosecutor",
                agent_name="Agent 4 · Red-Team Threat Prosecutor",
                role="Worst-Case Escalation & Kill-Chain Impact",
                stance=stance,  # type: ignore[arg-type]
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=[f"Combined escalation signals={signals}"],
            ).model_dump()
        ],
        "round1_turns": [DebateTurn(round_num=1, speaker="Red-Team Threat Prosecutor", stance=stance, argument=arg).model_dump()],
    }


def _cyber_agent_5_defender(state: CyberDebateState) -> dict[str, Any]:
    profiles = state["domain_profiles"]
    hits = state["threat_hits"]
    mal_c = sum(1 for h in hits if h.get("verdict") == "malicious")
    cdn_hits = [
        p["domain"] for p in profiles
        if p.get("asn_org") and any(c in str(p["asn_org"]).lower() for c in ("cloudflare", "akamai", "fastly", "google", "amazon"))
    ]
    old_domains = [p["domain"] for p in profiles if p.get("domain_age_days") is not None and int(p["domain_age_days"]) >= 365]

    if mal_c == 0 and old_domains:
        stance = "Low Risk / Legitimate Surface"
        conf = 80.0
    elif mal_c >= 2:
        stance = "Suspected Phishing / Lure"
        conf = 64.0
    else:
        stance = "Insufficient Evidence"
        conf = 66.0

    finding = (
        f"Found {len(old_domains)} established domain(s) (>=1 yr old) and {len(cdn_hits)} behind major shared CDNs "
        f"(requiring caution against shared-IP/ASN false positives)."
    )
    arg = (
        f"Shared reverse-proxy ASNs ({', '.join(cdn_hits[:2]) or 'none'}) and benign typosquat permutations registered defensively "
        f"often inflate threat scores. With {mal_c} confirmed malicious intel hits, avoid over-blocking established infrastructure."
    )
    return {
        "agent_analyses": [
            CyberAgentCard(
                agent_id="fp_defender",
                agent_name="Agent 5 · False-Positive & CDN Defender",
                role="Shared-Host Calibration & Benign Filter",
                stance=stance,  # type: ignore[arg-type]
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=old_domains[:3],
            ).model_dump()
        ],
        "round1_turns": [DebateTurn(round_num=1, speaker="False-Positive & CDN Defender", stance=stance, argument=arg).model_dump()],
    }


def _cyber_round2_and_judge(state: CyberDebateState) -> dict[str, Any]:
    mal_c = sum(1 for h in state["threat_hits"] if h.get("verdict") == "malicious")
    susp_c = sum(1 for h in state["threat_hits"] if h.get("verdict") == "suspicious")
    yara_c = len(state["yara_matches"])
    kevs = sum(len(p.get("kev_matches") or []) for p in state["domain_profiles"])
    young_c = sum(1 for p in state["domain_profiles"] if p.get("domain_age_days") is not None and int(p["domain_age_days"]) <= 30)
    typo_c = len(state["typosquats"])

    # Compute deterministic calibrated cyber risk score (0-100)
    score = min(
        98.0,
        12.0 + mal_c * 24.0 + kevs * 22.0 + yara_c * 15.0 + young_c * 14.0 + susp_c * 10.0 + min(typo_c, 5) * 4.0,
    )
    if mal_c >= 1 or kevs >= 1 or (yara_c >= 1 and young_c >= 1):
        verdict = "Active Cyber Threat / Phishing Indicated"
    elif yara_c >= 1 or young_c >= 1 or susp_c >= 1 or typo_c >= 2:
        verdict = "Suspicious Infrastructure & Lure Posture"
    elif state["domain_profiles"] or state["threat_hits"]:
        verdict = "Low Risk / No Active Threat Indicators"
        score = min(score, 26.0)
    else:
        verdict = "Insufficient IOC Evidence"
        score = 30.0

    rebuttals = [
        DebateTurn(
            round_num=2,
            speaker="Threat-Intel & KEV Analyst",
            target_agent="False-Positive & CDN Defender",
            stance="rebuttal",
            argument=f"Blocklist reputation and CISA KEV checks operate per URL/hash/CVE rather than CDN ASN alone ({mal_c} malicious, {kevs} KEV hits).",
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="False-Positive & CDN Defender",
            target_agent="Red-Team Threat Prosecutor",
            stance="rebuttal",
            argument=f"Distinguish unowned passive typosquats ({typo_c} active DNS records) from malicious ownership unless RDAP registration date or OTX pulses corroborate abuse.",
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="Infrastructure & ASN Tracker",
            target_agent="Payload & YARA Forensics",
            stance="corroboration",
            argument=f"Fresh domain registrations ({young_c}) paired with YARA lure hits ({yara_c}) strongly indicate staged campaign infrastructure.",
        ).model_dump(),
    ]

    exec_summary = (
        f"Cyber Arbiter assessed {len(state['domain_profiles'])} domain(s), {len(state['threat_hits'])} threat-intel checks, "
        f"{len(state['yara_matches'])} YARA lure match(es), and {typo_c} resolving lookalike domain(s). "
        f"Overall Cyber Risk Verdict: {verdict} ({score:.0f}/100)."
    )
    dissent = [
        "Configured keyed APIs (VirusTotal, OTX, abuse.ch, urlscan) expand blocklist coverage when keys are supplied in .env."
        if not mal_c
        else "Active threat indicators warrant immediate blocking, IOC ingestion into STIX 2.1, and 24/7 domain watchlist monitoring."
    ]
    llm_mode = "evidence_deterministic"

    if state.get("api_key"):
        try:
            client = genai.Client(api_key=state["api_key"])
            prompt = (
                "Synthesize Round 2 cyber-hunt debate across 5 specialist agents cleanly from these computed metrics only:\n"
                + json.dumps(
                    {
                        "risk_score": score,
                        "verdict": verdict,
                        "agent_analyses": state["agent_analyses"],
                        "threat_hits": state["threat_hits"][:8],
                        "yara_matches": state["yara_matches"],
                    },
                    default=str,
                )
            )
            resp = client.models.generate_content(
                model=state["model_id"],
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_LlmCyberEnrichment,
                    temperature=0.2,
                ),
            )
            parsed = json.loads(resp.text or "{}")
            if parsed.get("executive_summary"):
                exec_summary = str(parsed["executive_summary"])
                llm_mode = "llm_backed"
            if parsed.get("dissent_notes"):
                dissent = [str(d) for d in parsed["dissent_notes"][:4]]
            llm_reb: list[dict[str, Any]] = []
            for item in (parsed.get("round2_rebuttals") or [])[:4]:
                if isinstance(item, dict) and item.get("argument"):
                    llm_reb.append(
                        DebateTurn(
                            round_num=2,
                            speaker=str(item.get("speaker") or "Cyber Council"),
                            target_agent=item.get("target_agent"),
                            stance=str(item.get("stance") or "rebuttal"),
                            argument=str(item["argument"]),
                        ).model_dump()
                    )
            if llm_reb:
                rebuttals = llm_reb
        except Exception:
            pass

    judge_turn = DebateTurn(
        round_num=3,
        speaker="Agent 6 · CISO / Hunt Arbiter Judge",
        stance=verdict,
        argument=f"{exec_summary} Risk score: {score:.1f}/100.",
    ).model_dump()

    judge_card = CyberAgentCard(
        agent_id="arbiter_judge",
        agent_name="Agent 6 · CISO / Hunt Arbiter Judge",
        role="Adjudicated Cyber Verdict & Risk Score",
        stance="Critical Infrastructure Risk" if score >= 70 else ("Suspicious Anomaly" if score >= 45 else "Low Risk / Legitimate Surface"),
        confidence=round(min(97.0, max(50.0, score if score >= 50 else 100.0 - score)), 1),
        key_finding=exec_summary,
        evidence_cited=[f"{a['agent_name']}: {a['stance']}" for a in state["agent_analyses"][:4]],
    ).model_dump()

    return {
        "agent_analyses": [judge_card],
        "round2_rebuttals": rebuttals,
        "round3_turns": [judge_turn],
        "risk_score": round(score, 1),
        "verdict_label": verdict,
        "executive_summary": exec_summary,
        "dissent_notes": dissent,
        "llm_mode": llm_mode,
    }


def _build_cyber_graph():
    g = StateGraph(CyberDebateState)
    g.add_node("fanout", _fanout)
    g.add_node("payload_yara", _cyber_agent_1_payload)
    g.add_node("threat_intel", _cyber_agent_2_intel)
    g.add_node("infra_tracker", _cyber_agent_3_infra)
    g.add_node("redteam_prosecutor", _cyber_agent_4_redteam)
    g.add_node("fp_defender", _cyber_agent_5_defender)
    g.add_node("arbiter_judge", _cyber_round2_and_judge)

    g.set_entry_point("fanout")
    specialists = ["payload_yara", "threat_intel", "infra_tracker", "redteam_prosecutor", "fp_defender"]
    for node in specialists:
        g.add_edge("fanout", node)
        g.add_edge(node, "arbiter_judge")
    g.add_edge("arbiter_judge", END)
    return g.compile()


_COMPILED_CYBER_COUNCIL = _build_cyber_graph()


def run_six_agent_cyber_debate(
    *,
    target_input: str,
    iocs: ExtractedIOCs,
    domain_profiles: list[DomainInfraProfile],
    typosquats: list[TyposquatHit],
    threat_hits: list[ThreatIntelHit],
    yara_matches: list[YaraMatch],
    settings: Settings,
) -> dict[str, Any]:
    """Execute the 6-agent LangGraph Cyber Hunt Debate Council."""
    initial_state: CyberDebateState = {
        "target_input": target_input,
        "iocs": iocs.model_dump(),
        "domain_profiles": [p.model_dump() for p in domain_profiles],
        "typosquats": [t.model_dump() for t in typosquats],
        "threat_hits": [h.model_dump() for h in threat_hits],
        "yara_matches": [y.model_dump() for y in yara_matches],
        "api_key": settings.gemini_api_key,
        "model_id": settings.gemini_model_id,
        "agent_analyses": [],
        "round1_turns": [],
        "round2_rebuttals": [],
        "round3_turns": [],
        "risk_score": None,
        "verdict_label": None,
        "executive_summary": None,
        "dissent_notes": None,
        "llm_mode": None,
    }
    final = _COMPILED_CYBER_COUNCIL.invoke(initial_state)
    all_turns = sorted(
        [*final["round1_turns"], *final["round2_rebuttals"], *final["round3_turns"]],
        key=lambda t: int(t.get("round_num") or 1),
    )
    return {
        "agent_analyses": [CyberAgentCard(**c) for c in final["agent_analyses"]],
        "debate_transcript": [DebateTurn(**t) for t in all_turns],
        "risk_score": float(final["risk_score"] or 30.0),
        "verdict_label": str(final["verdict_label"] or "Insufficient IOC Evidence"),
        "executive_summary": str(final["executive_summary"] or ""),
        "dissent_notes": list(final["dissent_notes"] or []),
        "llm_mode": final["llm_mode"] or "evidence_deterministic",
    }
