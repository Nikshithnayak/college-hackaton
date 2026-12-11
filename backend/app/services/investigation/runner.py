"""Background orchestration pipeline for Target Entity Investigation & 6-Agent Debate."""

from __future__ import annotations

from typing import Literal

from app.core.config import Settings
from app.db.database import Database, utc_now_iso
from app.schemas.investigation import InvestigationReport
from app.services.investigation.debate_council import run_six_agent_debate
from app.services.investigation.entity_resolver import resolve_locked_entity
from app.services.investigation.target_harvester import harvest_target_evidence
from app.services.ml.model_registry import ModelRegistry


def run_target_investigation(
    *,
    job_id: str,
    investigation_id: str,
    query_name: str,
    context_hint: str | None,
    selected_qid: str | None,
    sweep_depth: Literal["fast", "deep"],
    settings: Settings,
    db: Database,
    registry: ModelRegistry,
) -> str:
    """Execute disambiguation -> Agent-Reach harvesting -> 6-agent LangGraph debate."""
    work_dir = settings.artifacts_dir / f"inv_{investigation_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        db.update_job(
            job_id,
            status="running",
            current_step="Resolving exact person identity via Wikidata & Wikipedia...",
            progress_pct=15,
        )
        entity = resolve_locked_entity(
            query_name=query_name,
            context_hint=context_hint,
            selected_qid=selected_qid,
        )

        db.update_job(
            job_id,
            current_step=f"Harvesting live Agent-Reach sources for {entity.label} ({entity.qid})...",
            progress_pct=42,
        )
        anchored_queries, counts, top_creators, posts = harvest_target_evidence(
            entity=entity,
            context_hint=context_hint,
            sweep_depth=sweep_depth,
            settings=settings,
            db=db,
            registry=registry,
            work_dir=work_dir,
        )

        db.update_job(
            job_id,
            current_step="Running 6-Agent LangGraph evidence analysis & adversarial debate...",
            progress_pct=78,
        )
        cards, turns, final_verdict, final_conf, summary, dissent, llm_mode = run_six_agent_debate(
            entity=entity,
            counts=counts,
            top_creators=top_creators,
            posts=posts,
            settings=settings,
        )

        report = InvestigationReport(
            id=investigation_id,
            created_at=utc_now_iso(),
            query_name=query_name,
            context_hint=context_hint,
            sweep_depth=sweep_depth,
            locked_entity=entity,
            anchored_queries=anchored_queries,
            counts=counts,
            top_flagged_creators=top_creators,
            harvested_posts=posts,
            agent_analyses=cards,
            debate_transcript=turns,
            final_verdict=final_verdict,
            final_confidence=final_conf,
            consensus_summary=summary,
            dissent_notes=dissent,
            llm_mode=llm_mode,  # type: ignore[arg-type]
        )
        db.save_investigation(report.model_dump())

        db.update_job(
            job_id,
            status="completed",
            current_step="Target investigation & 6-agent debate complete",
            progress_pct=100,
            report_id=investigation_id,
        )
        return investigation_id
    except Exception as exc:
        db.update_job(
            job_id,
            status="failed",
            current_step="Target investigation failed",
            progress_pct=100,
            error_message=str(exc),
        )
        raise
