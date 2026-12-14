"""Runtime settings, read once from the environment (.env is loaded by the entry points)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # LLM
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "google_genai"))
    # Default is the Flash-Lite model: on Gemini's free tier it allows far more requests per day
    # than gemini-3-flash (20/day), and one brief needs about 12-16 calls.
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gemini-3.5-flash-lite"))
    fallback_provider: str = field(default_factory=lambda: os.getenv("FALLBACK_PROVIDER", ""))
    fallback_model: str = field(default_factory=lambda: os.getenv("FALLBACK_MODEL", ""))
    # Smaller, faster model for the many per-posting extraction calls (empty = use the main model)
    fast_model: str = field(default_factory=lambda: os.getenv("FAST_MODEL", ""))
    # Client-side requests-per-minute cap per model (free tier Flash-Lite allows 15/min)
    llm_rpm: int = field(default_factory=lambda: env_int("LLM_RPM", 14))

    # Jobs API (Adzuna)
    adzuna_app_id: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_ID", ""))
    adzuna_app_key: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY", ""))
    http_timeout_s: float = 15.0

    # Agent knobs (each one is explained in the README)
    max_clarify_rounds: int = 2          # ask, and ask once more if the answer was vague
    max_search_retries: int = 2          # broaden at most twice (assessment rule)
    max_tool_calls_per_round: int = 8    # cap on the fetch agent's tool calls in one round
    batch_size: int = field(default_factory=lambda: env_int("BATCH_SIZE", 20))
    # 3, measured: on the Gemini free tier 8 calls at once drew 503s/504s that each cost up to 20 s
    # (Software Engineer, Austin: 265 s at 8, 83 s at 3, with 43 vs 8 failed calls).
    max_parallel_llm_calls: int = field(default_factory=lambda: env_int("MAX_PARALLEL", 3))
    max_postings_analysed: int = field(default_factory=lambda: env_int("MAX_POSTINGS", 600))

    # Long-term memory
    memory_db_path: str = field(default_factory=lambda: os.getenv("MEMORY_DB", ".scout_memory.db"))


def get_settings() -> Settings:
    return Settings()


PROVIDER_KEYS = {
    "google_genai": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
}


def missing_config() -> list[str]:
    """Human-readable list of settings that must be filled in .env before a run."""
    s = get_settings()
    missing = []
    keys = PROVIDER_KEYS.get(s.llm_provider, ())
    if keys and not any(os.getenv(k) for k in keys):
        missing.append(f"{keys[0]} (needed for LLM_PROVIDER={s.llm_provider})")
    if not s.adzuna_app_id:
        missing.append("ADZUNA_APP_ID")
    if not s.adzuna_app_key:
        missing.append("ADZUNA_APP_KEY")
    return missing
