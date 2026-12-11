"""24/7 APScheduler background daemon for CISA KEV/OpenPhish/RSS syncing and Target/Brand Watchlists."""

from __future__ import annotations

import json
import logging
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx
from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import Settings
from app.db.database import Database
from app.services.cyber.infra_intel import (
    _query_keyed_threat_feeds,
    profile_domain_infrastructure,
    scan_typosquat_domains,
    sync_threat_feeds,
)
from app.services.investigation.entity_resolver import resolve_locked_entity
from app.services.investigation.target_harvester import harvest_target_evidence
from app.services.media.ingestor import validate_public_url
from app.services.ml.model_registry import ModelRegistry
from app.services.radar.feed_sync import sync_live_radar

logger = logging.getLogger(__name__)


def _dispatch_webhook(settings: Settings, title: str, summary: str, evidence_url: str | None) -> None:
    if not settings.watchlist_webhook_url:
        return
    try:
        safe_hook = validate_public_url(settings.watchlist_webhook_url)
        msg = f"**[Casefile 24/7 Watchlist Alert] {title}**\n{summary}"
        if evidence_url:
            msg += f"\nEvidence: {evidence_url}"
        payload = {"content": msg, "text": msg}
        with httpx.Client(timeout=6.0) as client:
            client.post(safe_hook, json=payload)
    except Exception as exc:
        logger.debug("Watchlist webhook delivery skipped/failed: %s", exc)


def evaluate_watchlist_row(
    wl: dict[str, Any],
    *,
    db: Database,
    settings: Settings,
    registry: ModelRegistry,
) -> dict[str, Any]:
    """Run one check cycle for a target_qid or domain_brand watchlist and record diff alerts."""
    wid = str(wl["id"])
    wtype = str(wl["watch_type"])
    target = str(wl["target_query"]).strip()
    prior: dict[str, Any] = {}
    if wl.get("last_snapshot_json"):
        try:
            prior = json.loads(str(wl["last_snapshot_json"]))
        except Exception:
            prior = {}

    alerts_created: list[dict[str, Any]] = []
    new_snapshot: dict[str, Any] = {}

    if wtype == "target_qid":
        entity = resolve_locked_entity(target, selected_qid=wl.get("entity_qid"))
        with tempfile.TemporaryDirectory(prefix="verilens_wl_") as tmp:
            _, counts, _, posts = harvest_target_evidence(
                entity=entity,
                context_hint=None,
                sweep_depth="fast",
                work_dir=Path(tmp),
                db=db,
                settings=settings,
                registry=registry,
            )
        flagged_posts = [p for p in posts if p.classification != "Verified / Primary Reporting"]
        current_ids = [p.id for p in flagged_posts]
        prior_ids = set(prior.get("flagged_ids") or [])
        newly_flagged = [p for p in flagged_posts if p.id not in prior_ids]
        new_snapshot = {
            "flagged_ids": current_ids[:80],
            "flagged_count": len(flagged_posts),
            "debunked_false_count": counts.debunked_false_count,
            "suspected_deepfake_count": counts.suspected_deepfake_count,
        }

        if newly_flagged and prior:
            top = newly_flagged[0]
            sev = (
                "high"
                if any(p.classification in {"Suspected Synthetic / Deepfake Media", "Debunked / False Claim"} for p in newly_flagged)
                else "medium"
            )
            title = f"{entity.label}: {len(newly_flagged)} new flagged post(s) detected"
            summary = f"Latest flagged item ({top.classification}) by {top.creator}: {top.title[:160]}"
            alert = db.insert_threat_alert(
                alert_id=str(uuid.uuid4())[:12],
                watchlist_id=wid,
                severity=sev,
                title=title,
                summary=summary,
                evidence_url=top.url,
            )
            alerts_created.append(alert)
            _dispatch_webhook(settings, title, summary, top.url)

    elif wtype == "domain_brand":
        dom = target.lower().lstrip("www.")
        profile = profile_domain_infrastructure(db, dom)
        typos = scan_typosquat_domains(db, dom, max_candidates=32)
        intel_hits, _ = _query_keyed_threat_feeds(
            db,
            settings,
            urls=[f"https://{dom}"],
            domains=[dom],
            ips=profile.a_records,
            hashes=[],
        )
        typo_domains = sorted({t.domain for t in typos})
        mal_providers = sorted({h.provider for h in intel_hits if h.verdict == "malicious"})
        prior_typos = set(prior.get("typo_domains") or [])
        prior_mal = set(prior.get("mal_providers") or [])

        new_typos = [d for d in typo_domains if d not in prior_typos]
        new_mal = [p for p in mal_providers if p not in prior_mal]
        new_snapshot = {
            "typo_domains": typo_domains[:80],
            "mal_providers": mal_providers,
            "kev_count": len(profile.kev_matches),
        }

        if prior and (new_typos or new_mal):
            parts = []
            if new_typos:
                parts.append(f"{len(new_typos)} new resolving lookalike domain(s): {', '.join(new_typos[:3])}")
            if new_mal:
                parts.append(f"New malicious threat-intel hit(s): {', '.join(new_mal)}")
            title = f"Infrastructure Alert for {dom}"
            summary = "; ".join(parts)
            alert = db.insert_threat_alert(
                alert_id=str(uuid.uuid4())[:12],
                watchlist_id=wid,
                severity="high",
                title=title,
                summary=summary,
                evidence_url=f"https://{new_typos[0]}" if new_typos else f"https://{dom}",
            )
            alerts_created.append(alert)
            _dispatch_webhook(settings, title, summary, alert.get("evidence_url"))

    db.update_watchlist_run(
        wid,
        interval_minutes=int(wl.get("interval_minutes") or 60),
        snapshot_json=json.dumps(new_snapshot),
    )
    return {
        "watchlist_id": wid,
        "watch_type": wtype,
        "target_query": target,
        "alerts_created": len(alerts_created),
        "snapshot": new_snapshot,
    }


class WatchlistDaemon:
    """Thread-safe lifecycle wrapper around APScheduler BackgroundScheduler."""

    def __init__(self, db: Database, settings: Settings, registry: ModelRegistry) -> None:
        self.db = db
        self.settings = settings
        self.registry = registry
        self._scheduler: BackgroundScheduler | None = None

    @property
    def active(self) -> bool:
        return bool(self._scheduler and self._scheduler.running)

    def run_feeds_sync(self) -> None:
        try:
            sync_threat_feeds(self.db)
        except Exception as exc:
            logger.debug("Threat feed sync error: %s", exc)
        try:
            sync_live_radar(self.db, self.settings)
        except Exception as exc:
            logger.debug("Radar RSS sync error: %s", exc)

    def run_due_watchlists(self) -> None:
        due = self.db.get_due_watchlists()
        for wl in due[:5]:
            try:
                evaluate_watchlist_row(wl, db=self.db, settings=self.settings, registry=self.registry)
            except Exception as exc:
                logger.debug("Watchlist check failed (%s): %s", wl.get("id"), exc)

    def start(self) -> None:
        if not self.settings.enable_scheduler:
            return
        if self._scheduler and self._scheduler.running:
            return
        sched = BackgroundScheduler(daemon=True)
        sched.add_job(
            self.run_feeds_sync,
            trigger="interval",
            hours=6,
            id="verilens_feeds_6h",
            replace_existing=True,
        )
        sched.add_job(
            self.run_due_watchlists,
            trigger="interval",
            minutes=15,
            id="verilens_watchlists_15m",
            replace_existing=True,
        )
        sched.start()
        self._scheduler = sched
        logger.info("APScheduler 24/7 Watchlist Daemon started (6h threat-feed sync + 15m watchlist polling).")

    def stop(self) -> None:
        if self._scheduler and self._scheduler.running:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:
                pass
        self._scheduler = None
