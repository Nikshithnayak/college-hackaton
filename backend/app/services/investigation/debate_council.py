"""LangGraph 6-Agent Evidence Analysis & Multi-Round Adversarial Debate Council."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Annotated, Any, TypedDict

from google import genai
from google.genai import types
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.schemas.investigation import (
    AgentAnalysisCard,
    CreatorBreakdown,
    DebateTurn,
    EntityCandidate,
    HarvestedPost,
    MisinformationSummaryCounts,
)


def _concat_lists(a: list[Any] | None, b: list[Any] | None) -> list[Any]:
    return [*(a or []), *(b or [])]


def _non_empty_list(a: list[Any] | None, b: list[Any] | None) -> list[Any]:
    return b if b else (a or [])


def _pick_latest(a: Any, b: Any) -> Any:
    return b if b is not None else a


class DebateGraphState(TypedDict):
    entity: dict[str, Any]
    counts: dict[str, Any]
    top_creators: list[dict[str, Any]]
    posts: list[dict[str, Any]]
    api_key: str | None
    model_id: str

    agent_analyses: Annotated[list[dict[str, Any]], _concat_lists]
    round1_turns: Annotated[list[dict[str, Any]], _concat_lists]
    round2_rebuttals: Annotated[list[dict[str, Any]], _non_empty_list]
    round3_turns: Annotated[list[dict[str, Any]], _non_empty_list]

    final_verdict: Annotated[str | None, _pick_latest]
    final_confidence: Annotated[float | None, _pick_latest]
    consensus_summary: Annotated[str | None, _pick_latest]
    dissent_notes: Annotated[list[str] | None, _pick_latest]
    llm_mode: Annotated[str | None, _pick_latest]


class _LlmDebateEnrichment(BaseModel):
    round2_rebuttals: list[dict[str, str]] = Field(default_factory=list)
    consensus_summary: str
    dissent_notes: list[str] = Field(default_factory=list)


def _fanout_start(state: DebateGraphState) -> dict[str, Any]:
    return {}


def _agent_1_forensic(state: DebateGraphState) -> dict[str, Any]:
    counts = state["counts"]
    posts = state["posts"]
    deepfakes = [p for p in posts if p["classification"] == "Suspected Synthetic / Deepfake Media"]
    ml_scanned = [p for p in posts if p.get("media_fake_probability") is not None]
    peak_ml = max((float(p["media_fake_probability"]) for p in ml_scanned), default=None)

    df_count = int(counts.get("suspected_deepfake_count", 0))
    total = max(1, int(counts.get("entity_verified_items", 0)))

    if df_count >= 2 or (peak_ml is not None and peak_ml >= 0.72):
        stance = "Targeted Deepfake Activity"
        conf = min(92.0, 68.0 + df_count * 6.0)
    elif df_count == 1:
        stance = "Mixed / Unverified Noise"
        conf = 64.0
    elif ml_scanned and all(float(p["media_fake_probability"]) < 0.35 for p in ml_scanned):
        stance = "Mainly Authentic Coverage"
        conf = 72.0
    else:
        stance = "Insufficient Evidence"
        conf = 52.0

    finding = (
        f"Identified {df_count} suspected synthetic/deepfake media item(s) across {total} verified posts "
        f"(vision ML scanned {len(ml_scanned)} thumbnail(s)"
        + (f", peak fake score {peak_ml * 100:.1f}%)." if peak_ml is not None else ").")
    )
    cited = [f"{p['creator']}: {p['url']}" for p in (deepfakes or ml_scanned)[:3]]
    arg = (
        f"From a technical media-forensics lens, {df_count} of {total} items involve deepfake/synthetic allegations "
        f"or high visual detector probability. Without C2PA camera signatures on scraped social thumbnails, "
        f"full binary upload via Casefile is recommended for individual videos."
    )
    return {
        "agent_analyses": [
            AgentAnalysisCard(
                agent_id="forensic_analyst",
                agent_name="Agent 1 · Forensic & Deepfake Auditor",
                role="Media Authenticity & Deepfake Detection",
                stance=stance,
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [
            DebateTurn(
                round_num=1,
                speaker="Forensic & Deepfake Auditor",
                stance=stance,
                argument=arg,
            ).model_dump()
        ],
    }


def _agent_2_factcheck(state: DebateGraphState) -> dict[str, Any]:
    counts = state["counts"]
    posts = state["posts"]
    debunks = [p for p in posts if p["classification"] == "Debunked / False Claim"]
    clean = [p for p in posts if p["classification"] == "Verified / Primary Reporting"]
    deb_c = int(counts.get("debunked_false_count", 0))
    clean_c = int(counts.get("verified_reporting_count", 0))
    total = max(1, int(counts.get("entity_verified_items", 0)))

    if deb_c >= 3 or (deb_c >= 2 and deb_c >= clean_c):
        stance = "High Disinformation Wave"
        conf = min(95.0, 74.0 + deb_c * 4.0)
    elif deb_c >= 1:
        stance = "Mixed / Unverified Noise"
        conf = 70.0
    elif clean_c >= 3:
        stance = "Mainly Authentic Coverage"
        conf = 78.0
    else:
        stance = "Insufficient Evidence"
        conf = 48.0

    finding = (
        f"Matched {deb_c} verified fact-checker refutation(s) against {clean_c} primary reporting item(s) "
        f"out of {total} entity-confirmed records."
    )
    cited = [
        f"{p['creator']} ({p.get('factcheck_rating') or 'Refuted'}): {p['url']}"
        for p in (debunks or clean)[:3]
    ]
    arg = (
        f"Independent IFCN fact-checking publishers and archived news records directly debunked {deb_c} false claim(s) "
        f"targeting {state['entity']['label']}, compared with {clean_c} corroborated primary news reports."
    )
    return {
        "agent_analyses": [
            AgentAnalysisCard(
                agent_id="factcheck_investigator",
                agent_name="Agent 2 · Fact-Check & Primary Record Investigator",
                role="Fact-Check & Historical Corroboration",
                stance=stance,
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [
            DebateTurn(
                round_num=1,
                speaker="Fact-Check Investigator",
                stance=stance,
                argument=arg,
            ).model_dump()
        ],
    }


def _agent_3_network(state: DebateGraphState) -> dict[str, Any]:
    counts = state["counts"]
    creators = state["top_creators"]
    flagged_creators = int(counts.get("flagged_misinfo_creators_count", 0))
    total_creators = max(1, int(counts.get("unique_creators_total", 0)))
    unverified_c = int(counts.get("unverified_viral_count", 0))
    flagged_ratio = flagged_creators / float(total_creators)

    if flagged_creators >= 4 and flagged_ratio >= 0.45:
        stance = "High Disinformation Wave"
        conf = min(90.0, 66.0 + flagged_creators * 3.0)
    elif flagged_creators >= 2:
        stance = "Mixed / Unverified Noise"
        conf = 68.0
    elif total_creators >= 3 and flagged_creators == 0:
        stance = "Mainly Authentic Coverage"
        conf = 76.0
    else:
        stance = "Insufficient Evidence"
        conf = 50.0

    top_names = ", ".join(f"{c['creator']} ({c['flagged_posts']})" for c in creators[:4]) or "none"
    finding = (
        f"Tracked {flagged_creators} flagged source/creator(s) across {total_creators} distinct accounts/domains "
        f"({unverified_c} unverified social viral narratives). Top flagged contributors: {top_names}."
    )
    cited = [f"{c['creator']} [{c['platform']}] ({c['flagged_posts']} flagged): {c['sample_url']}" for c in creators[:3]]
    arg = (
        f"Mapping creator attribution shows {flagged_creators} out of {total_creators} unique creators/publishers "
        f"hosted or amplified debunked, synthetic, or unverified viral claims ({flagged_ratio * 100:.0f}% creator flag rate). "
        f"Leading sources require closer origin checks: {top_names}."
    )
    return {
        "agent_analyses": [
            AgentAnalysisCard(
                agent_id="network_tracker",
                agent_name="Agent 3 · Source & Spread Cartographer",
                role="Creator Attribution & Volume Tracking",
                stance=stance,
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [
            DebateTurn(
                round_num=1,
                speaker="Source & Spread Cartographer",
                stance=stance,
                argument=arg,
            ).model_dump()
        ],
    }


def _agent_4_skeptic(state: DebateGraphState) -> dict[str, Any]:
    counts = state["counts"]
    posts = state["posts"]
    flagged_total = (
        int(counts.get("debunked_false_count", 0))
        + int(counts.get("suspected_deepfake_count", 0))
        + int(counts.get("unverified_viral_count", 0))
    )
    social_flagged = [p for p in posts if p["platform"] in {"reddit", "x", "youtube"} and p["classification"] != "Verified / Primary Reporting"]

    if flagged_total >= 4:
        stance = "High Disinformation Wave"
        conf = min(92.0, 70.0 + flagged_total * 2.5)
    elif flagged_total >= 2:
        stance = "Targeted Deepfake Activity" if int(counts.get("suspected_deepfake_count", 0)) >= 1 else "Mixed / Unverified Noise"
        conf = 67.0
    else:
        stance = "Mixed / Unverified Noise"
        conf = 54.0

    finding = (
        f"Prosecuting misinformation risk: {flagged_total} total flagged items identified, including "
        f"{len(social_flagged)} unverified social/video posts circulating without primary source verification."
    )
    cited = [f"[{p['platform']}] {p['creator']}: {p['url']}" for p in social_flagged[:3]]
    arg = (
        f"As Adversarial Skeptic, I argue the volume of flagged content ({flagged_total} items) reveals active narrative distortion "
        f"around {state['entity']['label']}. Even where posts frame themselves as commentary, recycled clips and AI rumors "
        f"erode public trust rapidly across Reddit, X, and YouTube."
    )
    return {
        "agent_analyses": [
            AgentAnalysisCard(
                agent_id="adversarial_skeptic",
                agent_name="Agent 4 · Adversarial Manipulation Prosecutor",
                role="Devil's Advocate & Manipulation Case",
                stance=stance,
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [
            DebateTurn(
                round_num=1,
                speaker="Adversarial Manipulation Prosecutor",
                stance=stance,
                argument=arg,
            ).model_dump()
        ],
    }


def _agent_5_defender(state: DebateGraphState) -> dict[str, Any]:
    counts = state["counts"]
    posts = state["posts"]
    rejected = int(counts.get("rejected_homonyms", 0))
    debunked_posts = [p for p in posts if p["classification"] == "Debunked / False Claim"]
    clean_c = int(counts.get("verified_reporting_count", 0))
    unverified_c = int(counts.get("unverified_viral_count", 0))

    if clean_c > (int(counts.get("debunked_false_count", 0)) + int(counts.get("suspected_deepfake_count", 0))) and unverified_c <= 2:
        stance = "Mainly Authentic Coverage"
        conf = 75.0
    elif int(counts.get("entity_verified_items", 0)) < 4:
        stance = "Insufficient Evidence"
        conf = 60.0
    else:
        stance = "Mixed / Unverified Noise"
        conf = 66.0

    finding = (
        f"Defending nuance: filtered {rejected} unrelated homonym match(es); note that {len(debunked_posts)} flagged items "
        f"are journalism articles *exposing* hoaxes (not creating fakes), leaving {unverified_c} unverified social claims needing case-level proof."
    )
    cited = [f"Journalistic debunk/clean: {p['url']}" for p in (debunked_posts + [x for x in posts if x['classification'] == 'Verified / Primary Reporting'])[:3]]
    arg = (
        f"Wait before over-counting creators as malicious actors: fact-checking domains like PolitiFact/BoomLive/Snopes "
        f"publish debunks *reporting* on hoaxes rather than originating them, and {unverified_c} unverified social threads "
        f"may contain legitimate criticism or satire rather than provable fabrication. Homonym filtering also removed {rejected} off-target hit(s)."
    )
    return {
        "agent_analyses": [
            AgentAnalysisCard(
                agent_id="context_defender",
                agent_name="Agent 5 · Null-Hypothesis & Context Defender",
                role="False-Positive Defense & Precision Audit",
                stance=stance,
                confidence=round(conf, 1),
                key_finding=finding,
                evidence_cited=cited,
            ).model_dump()
        ],
        "round1_turns": [
            DebateTurn(
                round_num=1,
                speaker="Context Defender",
                stance=stance,
                argument=arg,
            ).model_dump()
        ],
    }


def _round2_debate(state: DebateGraphState) -> dict[str, Any]:
    """Cross-examination round where all specialists challenge Round 1 evidence & nuance."""
    counts = state["counts"]
    analyses = {a["agent_id"]: a for a in state["agent_analyses"]}
    skeptic_stance = analyses.get("adversarial_skeptic", {}).get("stance", "Mixed / Unverified Noise")
    defender_stance = analyses.get("context_defender", {}).get("stance", "Mixed / Unverified Noise")
    deb_c = int(counts.get("debunked_false_count", 0))
    df_c = int(counts.get("suspected_deepfake_count", 0))
    unv_c = int(counts.get("unverified_viral_count", 0))
    flagged_creators = int(counts.get("flagged_misinfo_creators_count", 0))

    rebuttals = [
        DebateTurn(
            round_num=2,
            speaker="Context Defender",
            target_agent="Adversarial Manipulation Prosecutor",
            stance=defender_stance,
            argument=(
                f"To the Prosecutor: counting {deb_c} fact-check debunks proves a hoax existed, NOT that the publisher created it. "
                f"Only unverified originators and confirmed synthetic uploads ({df_c} suspected deepfake(s)) should be flagged as active creators."
            ),
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="Source & Spread Cartographer",
            target_agent="Context Defender",
            stance=analyses.get("network_tracker", {}).get("stance", "Mixed / Unverified Noise"),
            argument=(
                f"Counterpoint to Context Defender: separating publisher debunks still leaves {unv_c} unverified social/YouTube/Reddit posts "
                f"across {flagged_creators} flagged source domains/handles actively circulating claims about {state['entity']['label']}."
            ),
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="Fact-Check Investigator",
            target_agent="Forensic & Deepfake Auditor",
            stance=analyses.get("factcheck_investigator", {}).get("stance", "Insufficient Evidence"),
            argument=(
                f"Cross-referencing Forensics with Web Records: cheapfakes and false captions ({deb_c} matched by fact-checkers) "
                f"frequently reuse real photos cleanly—explaining why ML synthetic image flags ({df_c}) are lower than total misinformation count."
            ),
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="Forensic & Deepfake Auditor",
            target_agent="Fact-Check Investigator",
            stance=analyses.get("forensic_analyst", {}).get("stance", "Insufficient Evidence"),
            argument=(
                f"Agreed with Fact-Check Investigator: cheapfake misattribution passes visual ML checks unless paired with date/claim grounding. "
                f"Social thumbnails alone cannot prove genuine audio-visual fabrication without full file inspection."
            ),
        ).model_dump(),
        DebateTurn(
            round_num=2,
            speaker="Adversarial Manipulation Prosecutor",
            target_agent="Context Defender",
            stance=skeptic_stance,
            argument=(
                f"Final challenge: regardless of whether social posters authored the hoax or amplified it recklessly, "
                f"{deb_c + df_c + unv_c} misinformation-risk items around {state['entity']['label']} warrant warning labels until audited."
            ),
        ).model_dump(),
    ]
    return {"round2_rebuttals": rebuttals}


def _agent_6_arbiter(state: DebateGraphState) -> dict[str, Any]:
    """Agent 6 (Chief Casefile Arbiter) evaluates Rounds 1 & 2, tallies votes, and renders final conclusion."""
    entity = state["entity"]
    counts = state["counts"]
    analyses = state["agent_analyses"]
    top_creators = state["top_creators"]
    posts = state["posts"]

    stances = [a["stance"] for a in analyses]
    vote_counts = Counter(stances)
    deb_c = int(counts.get("debunked_false_count", 0))
    df_c = int(counts.get("suspected_deepfake_count", 0))
    unv_c = int(counts.get("unverified_viral_count", 0))
    clean_c = int(counts.get("verified_reporting_count", 0))
    total = int(counts.get("entity_verified_items", 0))
    rej = int(counts.get("rejected_homonyms", 0))
    flagged_cr = int(counts.get("flagged_misinfo_creators_count", 0))

    if total < 3:
        verdict = "Insufficient Evidence"
        conf = 45.0
    elif df_c >= 2 and (deb_c + unv_c) >= 2:
        verdict = "Targeted Deepfake & Disinformation Activity"
        conf = 82.0
    elif deb_c >= 2 or (deb_c + df_c + unv_c) > clean_c * 1.4:
        verdict = "Active Misinformation & False Narrative Wave"
        conf = min(92.0, 68.0 + deb_c * 4.0 + df_c * 4.0)
    elif (deb_c + df_c + unv_c) > 0:
        verdict = "Mixed Coverage · Unverified Social Noise"
        conf = 68.0
    else:
        verdict = "Mainly Authentic & Corroborated Coverage"
        conf = 78.0

    # Arbiter's own Round 1-style summary card + Round 3 closing adjudication
    arbiter_stance = (
        "Targeted Deepfake Activity"
        if "Deepfake" in verdict
        else "High Disinformation Wave"
        if "Active Misinformation" in verdict
        else "Mainly Authentic Coverage"
        if "Mainly Authentic" in verdict
        else "Insufficient Evidence"
        if "Insufficient" in verdict
        else "Mixed / Unverified Noise"
    )
    arbiter_card = AgentAnalysisCard(
        agent_id="arbiter_judge",
        agent_name="Agent 6 · Chief Casefile Arbiter",
        role="Cross-Examination Adjudicator & Consensus Lead",
        stance=arbiter_stance,
        confidence=round(conf, 1),
        key_finding=(
            f"Adjudicated across 5 specialist agents (votes: {dict(vote_counts)}). "
            f"Concluded: {verdict} across {total} entity-locked items ({flagged_cr} flagged sources/creators; {rej} homonyms rejected)."
        ),
        evidence_cited=[f"{c['creator']} ({c['flagged_posts']} flagged): {c['sample_url']}" for c in top_creators[:2]],
    ).model_dump()

    base_summary = (
        f"Target investigation for {entity['label']} (Wikidata {entity['qid']}) inspected {total} entity-verified records "
        f"across Agent-Reach & news feeds while filtering out {rej} off-target homonym(s). "
        f"Breakdown: {deb_c} officially debunked false claim(s), {df_c} suspected synthetic/deepfake item(s), "
        f"{unv_c} unverified viral social post(s), and {clean_c} verified primary news report(s) involving {flagged_cr} flagged source/creator(s). "
        f"The evidence review concluded '{verdict}' ({conf:.0f}% confidence), distinguishing fact-checker debunk reporting from original social hoaxes."
    )

    dissent: list[str] = []
    for a in analyses:
        if a["stance"] != arbiter_stance:
            dissent.append(f"{a['agent_name']} voted '{a['stance']}' ({a['confidence']:.0f}%): {a['key_finding']}")

    llm_mode = "evidence_deterministic"
    api_key = state.get("api_key")
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            prompt = (
                "You are the Moderator & Arbiter of a 6-agent forensic misinformation panel.\n"
                f"Target Entity: {entity['label']} ({entity.get('description') or ''}, {entity['qid']})\n"
                f"Computed Counts (DO NOT alter numbers): {json.dumps(counts)}\n"
                f"Round 1 Specialist Findings: {json.dumps(analyses[:5])}\n"
                f"Retrieved evidence (cite only these exact URLs; do not invent facts or citations): "
                f"{json.dumps([{'title': p['title'], 'creator': p['creator'], 'class': p['classification'], 'snippet': p['snippet'], 'url': p['url']} for p in posts[:12]])}\n\n"
                "Have the specialist roles cross-examine each other's findings in Round 2. "
                "Return rebuttals that directly address a named opposing role, distinguish confirmed evidence from unverified claims, "
                "and cite exact URLs from the retrieved evidence when relevant. Do not treat a fact-check publisher as the originator "
                "of the hoax it reports. Keep all computed counts and the evidence-based final verdict unchanged. "
                "Write a concise final summary grounded only in the supplied findings, counts, and evidence."
            )
            resp = client.models.generate_content(
                model=state.get("model_id") or "gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_LlmDebateEnrichment,
                    temperature=0.1,
                ),
            )
            parsed = _LlmDebateEnrichment.model_validate_json(resp.text)
            if parsed.consensus_summary:
                base_summary = parsed.consensus_summary
            if parsed.dissent_notes:
                dissent = parsed.dissent_notes[:4]
            if parsed.round2_rebuttals:
                llm_turns = []
                for idx, item in enumerate(parsed.round2_rebuttals[:5]):
                    spk = str(item.get("speaker") or f"Specialist {idx + 1}")
                    arg = str(item.get("argument") or "")
                    if arg:
                        llm_turns.append(
                            DebateTurn(
                                round_num=2,
                                speaker=spk,
                                target_agent=item.get("target_agent"),
                                stance=str(item.get("stance") or arbiter_stance),
                                argument=arg,
                            ).model_dump()
                        )
                if llm_turns:
                    state_rebuttals = llm_turns
                    llm_mode = "llm_backed"
                    closing_turn = DebateTurn(
                        round_num=3,
                        speaker="Chief Casefile Arbiter",
                        stance=verdict,
                        argument=base_summary,
                    ).model_dump()
                    return {
                        "agent_analyses": [arbiter_card],
                        "round2_rebuttals": state_rebuttals,
                        "round3_turns": [closing_turn],
                        "final_verdict": verdict,
                        "final_confidence": round(conf, 1),
                        "consensus_summary": base_summary,
                        "dissent_notes": dissent,
                        "llm_mode": llm_mode,
                    }
            llm_mode = "llm_backed"
        except Exception:
            llm_mode = "evidence_deterministic"

    closing_turn = DebateTurn(
        round_num=3,
        speaker="Chief Casefile Arbiter",
        stance=verdict,
        argument=base_summary,
    ).model_dump()

    return {
        "agent_analyses": [arbiter_card],
        "round3_turns": [closing_turn],
        "final_verdict": verdict,
        "final_confidence": round(conf, 1),
        "consensus_summary": base_summary,
        "dissent_notes": dissent[:4],
        "llm_mode": llm_mode,
    }


def _build_debate_graph():
    graph = StateGraph(DebateGraphState)
    graph.add_node("fanout_start", _fanout_start)
    graph.add_node("forensic_analyst", _agent_1_forensic)
    graph.add_node("factcheck_investigator", _agent_2_factcheck)
    graph.add_node("network_tracker", _agent_3_network)
    graph.add_node("adversarial_skeptic", _agent_4_skeptic)
    graph.add_node("context_defender", _agent_5_defender)
    graph.add_node("round2_debate", _round2_debate)
    graph.add_node("arbiter_judge", _agent_6_arbiter)

    graph.set_entry_point("fanout_start")
    for specialist in (
        "forensic_analyst",
        "factcheck_investigator",
        "network_tracker",
        "adversarial_skeptic",
        "context_defender",
    ):
        graph.add_edge("fanout_start", specialist)
        graph.add_edge(specialist, "round2_debate")

    graph.add_edge("round2_debate", "arbiter_judge")
    graph.add_edge("arbiter_judge", END)
    return graph.compile()


_COMPILED_COUNCIL = _build_debate_graph()


def run_six_agent_debate(
    *,
    entity: EntityCandidate,
    counts: MisinformationSummaryCounts,
    top_creators: list[CreatorBreakdown],
    posts: list[HarvestedPost],
    settings: Settings,
) -> tuple[list[AgentAnalysisCard], list[DebateTurn], str, float, str, list[str], str]:
    """Execute the 6-agent LangGraph parallel analysis + debate + arbitration workflow."""
    initial_state: DebateGraphState = {
        "entity": entity.model_dump(),
        "counts": counts.model_dump(),
        "top_creators": [c.model_dump() for c in top_creators],
        "posts": [p.model_dump() for p in posts],
        "api_key": settings.gemini_api_key,
        "model_id": settings.gemini_model_id,
        "agent_analyses": [],
        "round1_turns": [],
        "round2_rebuttals": [],
        "round3_turns": [],
        "final_verdict": None,
        "final_confidence": None,
        "consensus_summary": None,
        "dissent_notes": None,
        "llm_mode": None,
    }
    final_state = _COMPILED_COUNCIL.invoke(initial_state)

    order = [
        "forensic_analyst",
        "factcheck_investigator",
        "network_tracker",
        "adversarial_skeptic",
        "context_defender",
        "arbiter_judge",
    ]
    cards_by_id = {c["agent_id"]: AgentAnalysisCard(**c) for c in final_state["agent_analyses"]}
    ordered_cards = [cards_by_id[aid] for aid in order if aid in cards_by_id]

    raw_turns = [*final_state["round1_turns"], *(final_state.get("round2_rebuttals") or []), *(final_state.get("round3_turns") or [])]
    # When LLM mode replaces round 2, round2_rebuttals has both R2 + R3 cleanly
    turns = [DebateTurn(**t) for t in raw_turns]
    turns.sort(key=lambda t: t.round_num)

    return (
        ordered_cards,
        turns,
        str(final_state.get("final_verdict") or "Insufficient Evidence"),
        float(final_state.get("final_confidence") or 50.0),
        str(final_state.get("consensus_summary") or ""),
        list(final_state.get("dissent_notes") or []),
        str(final_state.get("llm_mode") or "evidence_deterministic"),
    )
