"""Example tests for the Gemini model cascade in GeminiBrain._generate_with_retry."""

import logging
from unittest.mock import patch

import pytest

from jobnews.config import AppConfig, ModelsConfig
from jobnews.llm_client import GeminiBrain, StubGeminiBrain

CASCADE = ["m1", "m2", "m3"]
FALLBACK = "fb"
FULL_CHAIN = ["m1", "m2", "m3", "fb"]


class _Resp:
    def __init__(self, text="ok"):
        self.text = text


class _FakeModels:
    def __init__(self, outcomes):
        self.outcomes = outcomes  # model -> exception | list of (exception | response)
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        outcome = self.outcomes.get(model, _Resp(model))
        if isinstance(outcome, list):
            outcome = outcome.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _FakeClient:
    def __init__(self, outcomes):
        self.models = _FakeModels(outcomes)


def _brain(outcomes):
    brain = GeminiBrain.__new__(GeminiBrain)
    brain.cascade = list(CASCADE)
    brain.fallback_model = FALLBACK
    brain.min_interval = 0.0
    brain._last_call_ts = 0.0
    brain.client = _FakeClient(outcomes)
    brain.quota_errors = 0
    brain.ok_calls = 0
    return brain


def _run(brain, model="m1"):
    with patch("jobnews.llm_client.time.sleep") as sleep:
        try:
            result = brain._generate_with_retry(model, "prompt", None)
            error = None
        except Exception as exc:  # noqa: BLE001
            result, error = None, exc
    return result, error, sleep


QUOTA = lambda: Exception("429 RESOURCE_EXHAUSTED")  # noqa: E731
UNAVAIL = lambda: Exception("503 UNAVAILABLE")  # noqa: E731


def test_404_moves_to_next_model_and_warns(caplog):
    brain = _brain({"m1": Exception("404 NOT_FOUND")})
    with caplog.at_level(logging.WARNING, logger="jobnews.llm_client"):
        result, error, sleep = _run(brain)
    assert error is None
    assert result.text == "m2"
    assert brain.client.models.calls == ["m1", "m2"]
    assert any("m1" in r.getMessage() and "404" in r.getMessage() for r in caplog.records)
    sleep.assert_not_called()
    assert brain.ok_calls == 1


def test_success_on_other_model_is_logged(caplog):
    brain = _brain({"m1": QUOTA()})
    with caplog.at_level(logging.INFO, logger="jobnews.llm_client"):
        result, error, _ = _run(brain)
    assert result.text == "m2"
    assert any("Respondió 'm2'" in r.getMessage() for r in caplog.records)


def test_503_retries_same_model_once_then_succeeds():
    brain = _brain({"m1": [UNAVAIL(), _Resp("again")]})
    result, error, sleep = _run(brain)
    assert error is None
    assert result.text == "again"
    assert brain.client.models.calls == ["m1", "m1"]
    sleep.assert_called_once_with(8.0)
    assert brain.ok_calls == 1


def test_two_503_on_a_model_moves_to_next():
    brain = _brain({"m1": [UNAVAIL(), UNAVAIL()]})
    result, error, sleep = _run(brain)
    assert result.text == "m2"
    assert brain.client.models.calls == ["m1", "m1", "m2"]
    sleep.assert_called_once_with(8.0)


def test_all_503_raises_without_quota_error_count():
    brain = _brain({m: [UNAVAIL(), UNAVAIL()] for m in FULL_CHAIN})
    result, error, sleep = _run(brain)
    assert error is not None and "503" in str(error)
    assert brain.client.models.calls == [m for m in FULL_CHAIN for _ in range(2)]
    assert brain.quota_errors == 0
    assert brain.ok_calls == 0
    assert [c.args[0] for c in sleep.call_args_list] == [8.0] * len(FULL_CHAIN)


def test_402_counts_quota_error_and_raises_without_trying_next():
    brain = _brain({"m1": Exception("402 prepayment credits depleted")})
    result, error, sleep = _run(brain)
    assert error is not None and "402" in str(error)
    assert brain.client.models.calls == ["m1"]
    assert brain.quota_errors == 1
    sleep.assert_not_called()


def test_other_error_raises_without_trying_next():
    brain = _brain({"m1": ValueError("boom")})
    result, error, _ = _run(brain)
    assert isinstance(error, ValueError)
    assert brain.client.models.calls == ["m1"]
    assert brain.quota_errors == 0


def test_all_429_counts_quota_error_once_and_raises_last_error():
    last = Exception("429 RESOURCE_EXHAUSTED last")
    outcomes = {m: QUOTA() for m in FULL_CHAIN}
    outcomes["fb"] = last
    brain = _brain(outcomes)
    result, error, sleep = _run(brain)
    assert error is last
    assert brain.client.models.calls == FULL_CHAIN
    assert brain.quota_errors == 1
    assert brain.ok_calls == 0
    sleep.assert_not_called()


def test_mixed_429_and_503_exhaustion_does_not_count_quota_error():
    outcomes = {"m1": QUOTA(), "m2": [UNAVAIL(), UNAVAIL()], "m3": QUOTA(), "fb": QUOTA()}
    brain = _brain(outcomes)
    result, error, _ = _run(brain)
    assert error is not None
    assert brain.quota_errors == 0


def test_stub_brain_loads_cascade_without_api_calls():
    cfg = AppConfig(
        timezone="UTC",
        agents={},
        models=ModelsConfig(fast="f", reasoning="r", cascade=["gemma-4-31b-it", "gemini-3.8-flash"]),
    )
    stub = StubGeminiBrain(cfg)
    assert stub.cascade == ["gemma-4-31b-it", "gemini-3.8-flash"]
    assert stub.fallback_model == cfg.models.fallback
    assert not hasattr(stub, "client")
    with pytest.raises(NotImplementedError):
        stub._generate_with_retry("f", "x", None)
