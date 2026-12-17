"""Configuration and logging utilities for SupportMind AI."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def redact_secret(value: Optional[str]) -> str:
    """Return a non-sensitive summary for secret presence checks."""
    if not value or not value.strip():
        return "<missing>"
    return f"<configured:{len(value.strip())}chars>"


def configure_logging() -> logging.Logger:
    """Configure application logger without exposing credentials."""
    logger = logging.getLogger("supportmind")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration loaded from environment variables."""

    groq_api_key: str
    groq_model: str
    hindsight_api_key: str
    hindsight_base_url: str
    sqlite_db_path: str
    request_timeout_seconds: float
    app_env: str

    @property
    def has_groq_key(self) -> bool:
        val = self.groq_api_key.strip()
        return bool(val) and val != "your_groq_api_key_here"

    @property
    def has_hindsight_key(self) -> bool:
        val = self.hindsight_api_key.strip()
        return bool(val) and val != "your_hindsight_api_key_here"

    @property
    def has_hindsight_url(self) -> bool:
        return bool(self.hindsight_base_url.strip())

    @property
    def is_hindsight_cloud(self) -> bool:
        return "hindsight.vectorize.io" in self.hindsight_base_url.lower()


def load_config(env_path: Optional[Path] = None) -> AppConfig:
    """Load configuration from .env and process environment variables."""
    target_env = env_path or (PROJECT_ROOT / ".env")
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    default_db = str(PROJECT_ROOT / "data" / "supportmind.db")
    raw_db = os.getenv("SQLITE_DB_PATH", default_db).strip() or default_db
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    raw_timeout = os.getenv("REQUEST_TIMEOUT_SECONDS", "45").strip()
    try:
        timeout = max(5.0, float(raw_timeout))
    except ValueError:
        timeout = 45.0

    return AppConfig(
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        or "openai/gpt-oss-120b",
        hindsight_api_key=os.getenv("HINDSIGHT_API_KEY", "").strip(),
        hindsight_base_url=(
            os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
            or "https://api.hindsight.vectorize.io"
        ).rstrip("/"),
        sqlite_db_path=str(db_path),
        request_timeout_seconds=timeout,
        app_env=os.getenv("APP_ENV", "development").strip() or "development",
    )
