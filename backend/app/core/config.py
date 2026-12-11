"""Application settings and filesystem path configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from pydantic import Field
from pydantic_settings import BaseSettings, DotEnvSettingsSource, PydanticBaseSettingsSource, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_STORAGE_DIR = BACKEND_DIR / "storage"


class _NonEmptyDotEnvSource(DotEnvSettingsSource):
    """DotEnv source that ignores empty values so blank templates fall back cleanly to OS env."""

    def __call__(self) -> dict[str, Any]:
        raw = super().__call__()
        return {
            key: value
            for key, value in raw.items()
            if not (isinstance(value, str) and value.strip() == "")
        }


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Prioritize explicit init args, then non-empty backend/.env values, then OS environment."""
        non_empty_dotenv = _NonEmptyDotEnvSource(
            settings_cls,
            env_file=getattr(dotenv_settings, "env_file", cls.model_config.get("env_file")),
            env_file_encoding=getattr(dotenv_settings, "env_file_encoding", "utf-8"),
        )
        return (init_settings, non_empty_dotenv, env_settings, file_secret_settings)

    app_name: str = "VeriLens API"
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    factcheck_api_key: str | None = Field(default=None, validation_alias="FACTCHECK_API_KEY")
    google_api_key: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    hf_token: str | None = Field(default=None, validation_alias="HF_TOKEN")
    xreach_auth_token: str | None = Field(default=None, validation_alias="XREACH_AUTH_TOKEN")
    xreach_ct0: str | None = Field(default=None, validation_alias="XREACH_CT0")
    xreach_cookie_source: str | None = Field(default=None, validation_alias="XREACH_COOKIE_SOURCE")

    urlscan_api_key: str | None = Field(default=None, validation_alias="URLSCAN_API_KEY")
    abusech_auth_key: str | None = Field(default=None, validation_alias="ABUSECH_AUTH_KEY")
    otx_api_key: str | None = Field(default=None, validation_alias="OTX_API_KEY")
    vt_api_key: str | None = Field(default=None, validation_alias="VT_API_KEY")
    greynoise_api_key: str | None = Field(default=None, validation_alias="GREYNOISE_API_KEY")
    abuseipdb_api_key: str | None = Field(default=None, validation_alias="ABUSEIPDB_API_KEY")
    watchlist_webhook_url: str | None = Field(default=None, validation_alias="WATCHLIST_WEBHOOK_URL")
    enable_scheduler: bool = Field(default=True, validation_alias="ENABLE_SCHEDULER")

    device_preference: str = Field(default="auto", validation_alias="DEVICE_PREFERENCE")
    max_upload_mb: int = Field(default=100, validation_alias="MAX_UPLOAD_MB")
    max_video_seconds: int = Field(default=180, validation_alias="MAX_VIDEO_SECONDS")
    cors_origins: str = Field(default="http://localhost:3000", validation_alias="CORS_ORIGINS")
    backend_public_url: str = Field(default="http://localhost:8000", validation_alias="BACKEND_PUBLIC_URL")
    frontend_public_url: str = Field(default="http://localhost:3000", validation_alias="FRONTEND_PUBLIC_URL")
    hf_home: str = Field(default=str(DEFAULT_STORAGE_DIR / "hf_cache"), validation_alias="HF_HOME")

    vision_model_id: str = "king1oo1/deepfake-model"
    vision_fallback_model_id: str = "prithivMLmods/Deep-Fake-Detector-v2-Model"
    audio_model_id: str = "abhishtagatya/wav2vec2-base-960h-itw-deepfake"
    audio_fallback_model_id: str = "Vansh180/deepfake-audio-wav2vec2"
    gemini_model_id: str = "gemini-2.5-flash"

    @property
    def storage_dir(self) -> Path:
        return DEFAULT_STORAGE_DIR

    @property
    def uploads_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def artifacts_dir(self) -> Path:
        return self.storage_dir / "artifacts"

    @property
    def db_path(self) -> Path:
        return self.storage_dir / "verilens.db"

    @property
    def effective_factcheck_key(self) -> str | None:
        return self.factcheck_api_key or self.google_api_key

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def ensure_directories(self) -> None:
        """Create required storage directories and point Hugging Face cache to D:."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        Path(self.hf_home).mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(self.hf_home))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance with initialized directories."""
    settings = Settings()
    settings.ensure_directories()
    return settings
