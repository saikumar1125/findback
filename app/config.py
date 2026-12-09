"""Application settings, read once from environment variables.

Secrets (the Gemini API key) are never hard-coded: set them as environment
variables locally or in the Vercel project settings.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    gemini_model: str
    embed_model: str
    embed_dims: int
    sqlite_path: str
    seed_demo: bool
    max_upload_bytes: int
    match_threshold: float
    rate_limit_per_minute: int

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    # Serverless hosts such as Vercel only allow writes under the temp dir.
    default_db = os.path.join(tempfile.gettempdir(), "findback.db")
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
        embed_model=os.getenv("EMBED_MODEL", "gemini-embedding-001"),
        embed_dims=int(os.getenv("EMBED_DIMS", "256")),
        sqlite_path=os.getenv("SQLITE_PATH", default_db),
        seed_demo=_bool("SEED_DEMO", True),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024,
        match_threshold=float(os.getenv("MATCH_THRESHOLD", "0.55")),
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "30")),
    )
