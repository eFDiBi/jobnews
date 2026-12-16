"""Property test for GeminiBrain._generate_with_retry pacing across a cascade chain."""
from types import SimpleNamespace
from unittest.mock import patch

from hypothesis import given, settings, strategies as st

from jobnews import llm_client
from jobnews.config import FREE_TIER_CASCADE
from jobnews.llm_client import GeminiBrain


class _FakeClock:
    """Deterministic monotonic clock; sleep just advances it."""

    def __init__(self, start: float):
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(0.0, seconds)


class _FakeModels:
    def __init__(self, clock: _FakeClock, outcomes, call_times):
        self._clock = clock
        self._outcomes = list(outcomes)
        self.call_times = call_times

    def generate_content(self, model, contents, config):
        self.call_times.append(self._clock.monotonic())
        # Requests themselves take some (fake) time.
        outcome = self._outcomes.pop(0) if self._outcomes else "ok"
        if outcome == "ok":
            return "response"
        raise RuntimeError({"429": "429 RESOURCE_EXHAUSTED", "503": "503 UNAVAILABLE", "404": "404 NOT_FOUND"}[outcome])


# Feature: free-tier-model-cascade, Property 5: Pacing across models
# **Validates: Requirements 6.3**
@settings(max_examples=150, deadline=None)
@given(
    cascade=st.lists(st.sampled_from(FREE_TIER_CASCADE), min_size=1, max_size=len(FREE_TIER_CASCADE), unique=True),
    outcomes=st.lists(st.sampled_from(["429", "503", "404", "ok"]), max_size=12),
    min_interval=st.floats(min_value=0.0, max_value=30.0, allow_nan=False),
    start=st.floats(min_value=0.0, max_value=10_000.0, allow_nan=False),
    initial_last_call=st.floats(min_value=0.0, max_value=10_000.0, allow_nan=False),
)
def test_property_5_gap_between_requests_at_least_min_interval(
    cascade, outcomes, min_interval, start, initial_last_call
):
    clock = _FakeClock(start)
    call_times: list = []

    brain = GeminiBrain.__new__(GeminiBrain)
    brain.cascade = list(cascade)
    brain.fallback_model = cascade[-1]
    brain.min_interval = min_interval
    brain._last_call_ts = min(initial_last_call, start)
    brain.quota_errors = 0
    brain.ok_calls = 0
    brain.client = SimpleNamespace(models=_FakeModels(clock, outcomes, call_times))

    fake_time = SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep)
    with patch.object(llm_client, "time", fake_time):
        try:
            brain._generate_with_retry(cascade[0], "prompt", None)
        except Exception:
            pass  # exhausted chain is fine; only pacing is under test

    for earlier, later in zip(call_times, call_times[1:]):
        assert later - earlier >= min_interval - 1e-9
