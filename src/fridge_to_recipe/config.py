"""Settings for the whole app, read once from the environment and `.env`.

Every setting except the API key has a default, so `.env` only needs
`ANTHROPIC_API_KEY`. See `.env.example` for the full list (issue #2).
"""
from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[2]


class MissingApiKey(RuntimeError):
    """Raised when a step needs Claude but no ANTHROPIC_API_KEY is set."""


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None
    vision_model: str = "claude-sonnet-5-5"
    agent_model: str = "claude-sonnet-5-5"
    agent_effort: str = "medium"
    agent_max_iterations: int = 8
    mealdb_key: str = "1"
    data_dir: Path = REPO_ROOT / "data"
    access_code: str | None = None  # set on the hosted app, so only the class can spend the key

    @property
    def meals_cache(self) -> Path:
        return self.data_dir / "meals.json"

    def require_api_key(self) -> str:
        if not self.anthropic_api_key:
            raise MissingApiKey(
                "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        return self.anthropic_api_key


def load_settings(env: Mapping[str, str | None] | None = None) -> Settings:
    """Build Settings from `env`, or from `.env` overlaid by the real environment.

    Real environment variables win over `.env`, so CI and one-off runs can override it.
    """
    if env is None:
        env = {**dotenv_values(REPO_ROOT / ".env"), **os.environ}

    def get(name: str) -> str | None:
        value = env.get(name)
        return value.strip() or None if isinstance(value, str) else None

    defaults = Settings(anthropic_api_key=None)
    data_dir = get("DATA_DIR")
    return Settings(
        anthropic_api_key=get("ANTHROPIC_API_KEY"),
        vision_model=get("VISION_MODEL") or defaults.vision_model,
        agent_model=get("AGENT_MODEL") or defaults.agent_model,
        agent_effort=get("AGENT_EFFORT") or defaults.agent_effort,
        agent_max_iterations=int(get("AGENT_MAX_ITERATIONS") or defaults.agent_max_iterations),
        mealdb_key=get("MEALDB_KEY") or defaults.mealdb_key,
        data_dir=(REPO_ROOT / data_dir) if data_dir else defaults.data_dir,
        access_code=get("ACCESS_CODE"),
    )


def access_ok(entered: str | None, code: str | None) -> bool:
    """True when no code is set, or `entered` matches it, ignoring case and outer spaces."""
    if code is None:
        return True
    return hmac.compare_digest((entered or "").strip().casefold().encode(), code.strip().casefold().encode())
