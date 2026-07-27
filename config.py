"""
config.py
=========
Centralized application configuration using pydantic-settings.

All sensitive values (bot tokens, API keys, admin IDs) are loaded from
environment variables or a local ``.env`` file.  This keeps secrets out of
source control and makes the bot trivially configurable across environments.

Usage::

    from config import settings

    if settings.is_admin(user.id):
        ...

Future extensibility:
    * Add database URL fields here (e.g. ``DATABASE_URL``) when introducing
      SQLite/PostgreSQL persistence.
    * Add ``CHANNEL_ID`` here when implementing auto-posting to the channel.
"""

from __future__ import annotations

from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed bot configuration loaded from environment / .env."""

    # ── Required secrets ───────────────────────────────────────────────
    BOT_TOKEN: str
    COHERE_API_TOKEN: str
    ADMIN_IDS: str  # comma-separated string, parsed via admin_ids_list

    # ── Optional LLM tuning (Cohere Command) ──────────────────────────
    # Available models:
    #   command-r-plus  → most capable, best quality (default)
    #   command-r       → faster, lighter, cheaper
    #   command-r-08-2024 → pinned snapshot of command-r
    COHERE_MODEL: str = "command-r-plus"
    COHERE_TEMPERATURE: float = 0.7
    COHERE_MAX_TOKENS: int = 2500

    # ── Optional search tuning ────────────────────────────────────────
    SEARCH_MAX_RESULTS: int = 5

    # ── Optional auto-post target ─────────────────────────────────────
    # Telegram channel ID (e.g. "@Game_host1" or "-1001234567890").
    # Leave empty to disable auto-posting (copy buttons still work).
    CHANNEL_ID: str = ""

    # ── Pydantic settings metadata ────────────────────────────────────
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Derived helpers ───────────────────────────────────────────────

    @property
    def admin_ids_list(self) -> List[int]:
        """Parse the comma-separated ``ADMIN_IDS`` string into integers."""
        if not self.ADMIN_IDS:
            return []
        return [
            int(uid.strip())
            for uid in self.ADMIN_IDS.split(",")
            if uid.strip().isdigit()
        ]

    def is_admin(self, user_id: int) -> bool:
        """Return *True* if *user_id* is an authorized admin."""
        return user_id in self.admin_ids_list


# Module-level singleton – import this everywhere.
settings = Settings()
