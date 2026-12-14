"""Load, validate, and expose AppConfig; define all path constants."""

from pathlib import Path
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, field_validator

# ---------------------------------------------------------------------------
# Root of the repository (two levels up from this file: src/jobnews/config.py)
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# Path constants
# ---------------------------------------------------------------------------
DB_PATH: Path = BASE_DIR / "tracker.db"
CONFIG_PATH: Path = BASE_DIR / "config.yaml"
CV_MASTER_PATH: Path = BASE_DIR / "cv_master.json"
GOOGLE_CREDS_PATH: Path = BASE_DIR / "credentials.json"
GOOGLE_TOKEN_PATH: Path = BASE_DIR / "token.json"
BROWSER_PROFILE_DIR: Path = BASE_DIR / "playwright_profile"
OUTPUT_DIR: Path = BASE_DIR / "output_applications"
FONTS_DIR: Path = BASE_DIR / "fonts"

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


class ModelsConfig(BaseModel):
    fast: str
    reasoning: str
    fallback: str = "gemini-3.8-flash"
    min_seconds_between_calls: float = 4.5

    @field_validator("fast", "reasoning")
    @classmethod
    def validate_non_empty(cls, v):
        if not v.strip():
            raise ValueError("model name must not be empty")
        return v


class AppConfig(BaseModel):
    timezone: str
    agents: Dict[str, AgentSchedule]
    models: ModelsConfig
    min_score: int = 70
    agent_timeout_seconds: int = 120
    # Optional daemon interval for the Apply agent (the `apply` agent entry's
    # `apply_interval_minutes` extra field takes precedence). None -> 15.
    apply_interval_minutes: Optional[int] = None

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
