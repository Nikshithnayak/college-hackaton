"""FastAPI application entrypoint with CORS, static artifacts mount, and non-blocking startup radar sync."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.core.config import get_settings
from app.db.database import Database
from app.services.ml.model_registry import ModelRegistry
from app.services.radar.feed_sync import sync_live_radar
from app.services.scheduler.watchlist_daemon import WatchlistDaemon
from app.services.verification.gemini_reasoner import GeminiReasoner


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db = Database(settings.db_path)
    registry = ModelRegistry(settings)
    reasoner = GeminiReasoner(settings)
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="verilens-worker")
    daemon = WatchlistDaemon(db, settings, registry)

    app.state.settings = settings
    app.state.db = db
    app.state.registry = registry
    app.state.reasoner = reasoner
    app.state.executor = executor
    app.state.daemon = daemon

    # Populate Live Viral Claim Radar & threat feeds in background on first boot if empty
    if not db.list_radar_items(limit=1):
        threading.Thread(
            target=sync_live_radar,
            args=(db, settings),
            daemon=True,
            name="verilens-initial-radar",
        ).start()
    feed_counts = db.count_threat_feed_rows()
    if feed_counts["cisa_kev_cves"] == 0 and settings.enable_scheduler:
        threading.Thread(
            target=daemon.run_feeds_sync,
            daemon=True,
            name="verilens-initial-threat-feeds",
        ).start()

    daemon.start()

    try:
        yield
    finally:
        daemon.stop()
        executor.shutdown(wait=False, cancel_futures=True)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?|chrome-extension://.*)$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.mount("/artifacts", StaticFiles(directory=str(settings.artifacts_dir)), name="artifacts")
    app.include_router(router)
    return app


app = create_app()
