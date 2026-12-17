"""Load, validate, and expose AppConfig; define all path constants."""

import logging
import os
from pathlib import Path
from typing import Dict, List, Literal, Optional, Sequence
from pydantic import BaseModel, ConfigDict, Field, field_validator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Root of the repository (two levels up from this file: src/jobnews/config.py)
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parents[2]


def _env_dir(name: str, default: Path) -> Path:
    """Directory from environment variable ``name``; ``default`` when unset or blank."""
    raw = os.environ.get(name, "").strip()
    return Path(raw).expanduser() if raw else default


# Optional overrides for cloud deployments. Unset -> repository-relative defaults.
DATA_DIR: Path = _env_dir("JOBNEWS_DATA_DIR", BASE_DIR)  # DB and generated outputs
SECRETS_DIR: Path = _env_dir("JOBNEWS_SECRETS_DIR", BASE_DIR)  # token.json, credentials.json

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------
DB_PATH: Path = DATA_DIR / "tracker.db"
CONFIG_PATH: Path = BASE_DIR / "config.yaml"
CV_MASTER_PATH: Path = BASE_DIR / "cv_master.json"
GOOGLE_CREDS_PATH: Path = SECRETS_DIR / "credentials.json"
GOOGLE_TOKEN_PATH: Path = SECRETS_DIR / "token.json"
BROWSER_PROFILE_DIR: Path = BASE_DIR / "playwright_profile"
OUTPUT_DIR: Path = DATA_DIR / "output_applications"
FONTS_DIR: Path = BASE_DIR / "fonts"


def artifact_path(stored: str) -> Path:
    """Resolve a DB-stored artifact path (possibly an absolute path from another
    machine) to ``OUTPUT_DIR / <file name>``. ``OUTPUT_DIR`` is read at call time."""
    return OUTPUT_DIR / Path(stored).name

# ---------------------------------------------------------------------------
# Misc constants
# ---------------------------------------------------------------------------
DEFAULT_BRAND_COLOR: str = "#0050C3"

# Privilegios mínimos: NUNCA incluir 'gmail.send' para garantizar freno humano
GOOGLE_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.readonly",
]


# Free Tier models in rank order (default for models.cascade).
FREE_TIER_CASCADE: List[str] = [
    "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash",
    "gemini-3-flash-preview", "gemma-4-31b-it", "gemma-4-26b-a4b-it",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
]

# Models the Free Tier does not serve (limit 0); never part of a cascade.
BLOCKED_MODELS: frozenset[str] = frozenset({
    "gemini-4-carbon", "gemini-4-neon",
    "gemini-3.1-pro-preview", "gemini-3.7-flash",
})


def build_cascade_chain(requested: str, cascade: Sequence[str], fallback: str) -> List[str]:
    """Ordered, deduplicated model chain: requested, cascade, fallback.

    Blocked models are dropped. If ``requested`` is blocked, a warning is
    logged and the chain starts at the first non-blocked cascade entry.
    """
    if requested in BLOCKED_MODELS:
        logger.warning(
            "requested model %r is blocked (not served by the Free Tier); "
            "starting at the first available cascade model", requested
        )
    chain: List[str] = []
    for m in [requested, *cascade, fallback]:
        if m in BLOCKED_MODELS or m in chain:
            continue
        chain.append(m)
    return chain


class AgentSchedule(BaseModel):
    enabled: bool = True
    days: List[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]
    times: List[str]  # validated HH:MM
    model_config = ConfigDict(extra="allow")

    @field_validator("times", mode="before")
    @classmethod
    def validate_times(cls, v):
        import re
        for t in v:
            if not re.match(r"^\d{2}:\d{2}$", t):
                raise ValueError(f"time {t!r} must match HH:MM")
        return v


class ProviderConfig(BaseModel):
    """OpenAI-compatible fallback provider, tried in order after the Gemini cascade fails."""
    name: str
    base_url: str
    api_key_env: str
    models: List[str]
    min_seconds_between_calls: float = 2.0
    timeout_seconds: float = 90

    @field_validator("name", "base_url", "api_key_env")
    @classmethod
    def validate_provider_text(cls, v):
        if not v.strip():
            raise ValueError("provider name, base_url and api_key_env must not be empty")
        return v.strip()

    @field_validator("models")
    @classmethod
    def validate_provider_models(cls, v):
        if not v or any(not m.strip() for m in v):
            raise ValueError("provider models must be a non-empty list of non-empty names")
        return v


class ModelsConfig(BaseModel):
    fast: str
    reasoning: str
    fallback: str = "gemini-3.8-flash"
    cascade: List[str] = Field(default_factory=lambda: list(FREE_TIER_CASCADE))
    min_seconds_between_calls: float = 4.5
    providers: List[ProviderConfig] = Field(default_factory=list)

    @field_validator("fast", "reasoning")
    @classmethod
    def validate_non_empty(cls, v):
        if not v.strip():
            raise ValueError("model name must not be empty")
        return v

    @field_validator("cascade")
    @classmethod
    def validate_cascade(cls, v):
        if any(not m.strip() for m in v):
            raise ValueError("cascade entries must not be empty")
        kept = []
        for m in v:
            if m.strip() in BLOCKED_MODELS:
                logger.warning(
                    "models.cascade: removed blocked model %r (not served by the Free Tier)", m
                )
            else:
                kept.append(m)
        return kept


class AppConfig(BaseModel):
    timezone: str
    agents: Dict[str, AgentSchedule]
    models: ModelsConfig
    min_score: int = 70
    agent_timeout_seconds: int = 120
    # Optional daemon interval for the Apply agent (the `apply` agent entry's
    # `apply_interval_minutes` extra field takes precedence). None -> 15.
    apply_interval_minutes: Optional[int] = None
    # Cloud/hybrid deployment options (all optional; defaults keep standalone unchanged).
    role: Optional[Literal["standalone", "cloud", "worker"]] = None
    enrichment_timeout_hours: float = 24
    enrichment_interval_minutes: int = 15
    enrichment_max_per_run: int = 10
    backup_keep: int = 14
    sync_url: Optional[str] = None
    cost_ceiling_usd: float = 0
    # Telegram on-demand document generation: seconds to wait after a failed
    # generation before the same application may be retried (Requirement 6.5).
    generation_cooldown_seconds: int = 600

    @field_validator("enrichment_timeout_hours", "cost_ceiling_usd", "generation_cooldown_seconds")
    @classmethod
    def validate_non_negative(cls, v):
        if v < 0:
            raise ValueError(f"value {v} must be >= 0")
        return v

    @field_validator("enrichment_interval_minutes", "enrichment_max_per_run", "backup_keep")
    @classmethod
    def validate_positive_int(cls, v):
        if v < 1:
            raise ValueError(f"value {v} must be >= 1")
        return v

    @field_validator("apply_interval_minutes")
    @classmethod
    def validate_apply_interval(cls, v):
        if v is not None and v < 1:
            raise ValueError(f"apply_interval_minutes {v} must be >= 1")
        return v

    @field_validator("min_score")
    @classmethod
    def validate_min_score(cls, v):
        if not (0 <= v <= 100):
            raise ValueError(f"min_score {v} must be in range [0, 100]")
        return v


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------
import yaml
from jobnews.models import ConfigurationError


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load, validate, and return the AppConfig from *path*.

    If *path* does not exist, write a normalised default config to it first.
    On validation failure, raise ConfigurationError with all error messages.
    """
    if not path.exists():
        default = AppConfig(
            timezone="UTC",
            agents={},
            models=ModelsConfig(fast="gemini-flash", reasoning="gemini-pro"),
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            yaml.dump(default.model_dump(), fh, allow_unicode=True, sort_keys=False)
        return default

    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    try:
        return AppConfig.model_validate(raw)
    except Exception as exc:
        from pydantic import ValidationError
        if isinstance(exc, ValidationError):
            messages = [f"{'.'.join(str(loc) for loc in e['loc'])}: {e['msg']}" for e in exc.errors()]
        else:
            messages = [str(exc)]
        raise ConfigurationError(messages) from exc
