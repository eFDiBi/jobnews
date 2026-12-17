"""Unit tests for AppConfig validation (Requirements 3.1 – 3.4)."""

import pytest
from pydantic import ValidationError

from jobnews.config import AppConfig, AgentSchedule, ModelsConfig


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _minimal_app_config(**overrides) -> dict:
    """Return keyword arguments for a minimal valid AppConfig."""
    base = dict(
        timezone="UTC",
        agents={},
        models=ModelsConfig(fast="gemini-flash", reasoning="gemini-pro"),
    )
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Requirement 3.2 – AgentSchedule: times validation
# ---------------------------------------------------------------------------

class TestAgentScheduleTimes:
    def test_invalid_times_single_digit_hour_raises(self):
        """'9:00' (not HH:MM) must be rejected (Req 3.2)."""
        with pytest.raises(ValidationError):
            AgentSchedule(days=["mon"], times=["9:00"])

    def test_valid_times_zero_padded_does_not_raise(self):
        """'09:00' is a valid HH:MM value and must be accepted (Req 3.2)."""
        schedule = AgentSchedule(days=["mon"], times=["09:00"])
        assert schedule.times == ["09:00"]

    def test_multiple_times_one_invalid_raises(self):
        """A single invalid entry in a list of times must trigger a ValidationError."""
        with pytest.raises(ValidationError):
            AgentSchedule(days=["mon"], times=["09:00", "9:30"])


# ---------------------------------------------------------------------------
# Requirement 3.2 – AgentSchedule: days validation
# ---------------------------------------------------------------------------

class TestAgentScheduleDays:
    def test_invalid_day_full_name_raises(self):
        """'monday' is not in the allowed set {mon, …, sun} (Req 3.2)."""
        with pytest.raises(ValidationError):
            AgentSchedule(days=["monday"], times=["09:00"])

    def test_valid_all_short_days_do_not_raise(self):
        """All seven short-day codes must be accepted without error."""
        schedule = AgentSchedule(
            days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
            times=["09:00"],
        )
        assert len(schedule.days) == 7


# ---------------------------------------------------------------------------
# Requirement 3.3 – min_score range validation
# ---------------------------------------------------------------------------

class TestMinScore:
    def test_min_score_negative_raises(self):
        """min_score=-1 is below the allowed minimum of 0 (Req 3.3)."""
        with pytest.raises(ValidationError):
            AppConfig(**_minimal_app_config(min_score=-1))

    def test_min_score_above_100_raises(self):
        """min_score=101 exceeds the allowed maximum of 100 (Req 3.3)."""
        with pytest.raises(ValidationError):
            AppConfig(**_minimal_app_config(min_score=101))

    def test_min_score_zero_is_valid(self):
        """min_score=0 is on the lower boundary and must be accepted (Req 3.3)."""
        cfg = AppConfig(**_minimal_app_config(min_score=0))
        assert cfg.min_score == 0

    def test_min_score_100_is_valid(self):
        """min_score=100 is on the upper boundary and must be accepted (Req 3.3)."""
        cfg = AppConfig(**_minimal_app_config(min_score=100))
        assert cfg.min_score == 100


# ---------------------------------------------------------------------------
# Requirement 3.4 – models non-empty string validation
# ---------------------------------------------------------------------------

class TestModelsConfig:
    def test_empty_fast_raises(self):
        """models.fast='' must be rejected as an empty string (Req 3.4)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="", reasoning="gemini-pro")

    def test_whitespace_only_fast_raises(self):
        """models.fast containing only whitespace must also be rejected (Req 3.4)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="   ", reasoning="gemini-pro")

    def test_empty_reasoning_raises(self):
        """models.reasoning='' must be rejected as an empty string (Req 3.4)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="gemini-flash", reasoning="")

    def test_whitespace_only_reasoning_raises(self):
        """models.reasoning containing only whitespace must also be rejected (Req 3.4)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="gemini-flash", reasoning="   ")

    def test_valid_models_config_does_not_raise(self):
        """Non-empty fast and reasoning values must be accepted (Req 3.4)."""
        cfg = ModelsConfig(fast="gemini-flash", reasoning="gemini-pro")
        assert cfg.fast == "gemini-flash"
        assert cfg.reasoning == "gemini-pro"


# ---------------------------------------------------------------------------
# Requirement 3.1 – Full AppConfig round-trip
# ---------------------------------------------------------------------------

class TestAppConfigValid:
    def test_minimal_valid_app_config_does_not_raise(self):
        """A minimal but complete AppConfig must be accepted without error (Req 3.1)."""
        cfg = AppConfig(
            timezone="America/Argentina/Buenos_Aires",
            agents={
                "scout": AgentSchedule(days=["mon", "fri"], times=["09:00", "14:00"]),
            },
            models=ModelsConfig(fast="gemini-flash", reasoning="gemini-pro"),
            min_score=50,
        )
        assert cfg.timezone == "America/Argentina/Buenos_Aires"
        assert cfg.min_score == 50
        assert "scout" in cfg.agents


# ---------------------------------------------------------------------------
# Free-tier model cascade (Requirements 1.1, 1.3, 1.4, 2.2)
# ---------------------------------------------------------------------------

EXPECTED_DEFAULT_CASCADE = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemma-4-31b-it",
    "gemma-4-26b-a4b-it",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]


class TestModelsCascade:
    def test_default_cascade_is_free_tier_list_in_rank_order(self):
        """Default cascade holds the eight Free Tier models in rank order (Req 1.1)."""
        cfg = ModelsConfig(fast="gemini-flash", reasoning="gemini-pro")
        assert cfg.cascade == EXPECTED_DEFAULT_CASCADE

    def test_default_cascade_is_not_shared_between_instances(self):
        """Mutating one instance's default cascade must not affect another."""
        a = ModelsConfig(fast="f", reasoning="r")
        b = ModelsConfig(fast="f", reasoning="r")
        a.cascade.append("extra")
        assert b.cascade == EXPECTED_DEFAULT_CASCADE

    def test_loaded_yaml_without_cascade_key_uses_default(self, tmp_path):
        """A config.yaml whose models section has no cascade key gets the default (Req 1.3)."""
        from jobnews.config import load_config

        path = tmp_path / "config.yaml"
        path.write_text(
            "timezone: UTC\n"
            "agents: {}\n"
            "models:\n"
            "  fast: gemini-flash\n"
            "  reasoning: gemini-pro\n"
        )
        cfg = load_config(path)
        assert cfg.models.cascade == EXPECTED_DEFAULT_CASCADE

    def test_custom_cascade_is_used_in_given_order(self):
        """A custom cascade replaces the default and keeps its order (Req 1.4)."""
        custom = ["gemma-4-31b-it", "gemini-3.8-flash"]
        cfg = ModelsConfig(fast="f", reasoning="r", cascade=custom)
        assert cfg.cascade == custom

    def test_blank_cascade_entry_raises(self):
        """An empty cascade entry is rejected at load (Req 2.2)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="f", reasoning="r", cascade=["gemini-3.8-flash", ""])

    def test_whitespace_only_cascade_entry_raises(self):
        """A whitespace-only cascade entry is rejected at load (Req 2.2)."""
        with pytest.raises(ValidationError):
            ModelsConfig(fast="f", reasoning="r", cascade=["   "])


# ---------------------------------------------------------------------------
# Generation cooldown (Requirement 6.5)
# ---------------------------------------------------------------------------

class TestGenerationCooldownSeconds:
    def test_default_is_600(self):
        """generation_cooldown_seconds defaults to 600 (Req 6.5)."""
        cfg = AppConfig(**_minimal_app_config())
        assert cfg.generation_cooldown_seconds == 600

    def test_custom_value_is_used(self):
        """A custom generation_cooldown_seconds value is preserved (Req 6.5)."""
        cfg = AppConfig(**_minimal_app_config(generation_cooldown_seconds=120))
        assert cfg.generation_cooldown_seconds == 120

    def test_negative_value_raises(self):
        """A negative generation_cooldown_seconds is rejected at load (Req 6.5)."""
        with pytest.raises(ValidationError):
            AppConfig(**_minimal_app_config(generation_cooldown_seconds=-1))
