"""Runtime configuration.

Every connection string and secret is read from environment variables; nothing
sensitive is committed to the repository.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_DATABASE_URL = "sqlite+pysqlite:///:memory:"


@dataclass(frozen=True)
class Settings:
    """Process-wide settings resolved once at startup."""

    database_url: str
    contract_enc_key: str | None
    default_site_timezone_offset_minutes: int


def load_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
        contract_enc_key=os.getenv("CONTRACT_ENC_KEY"),
        default_site_timezone_offset_minutes=int(
            os.getenv("SITE_DEFAULT_TZ_OFFSET_MINUTES", "480")
        ),
    )
