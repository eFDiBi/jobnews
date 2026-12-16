"""Property tests for GeminiBrain._generate_with_retry cascade behavior."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from hypothesis import given, settings, strategies as st

from jobnews.llm_client import GeminiBrain


class _FakeModels:
    def __init__(self, outcomes):
        self.outcomes = outcomes  # model name -> True (success) / False (quota error)
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        if self.outcomes[model]:
            return f"response-{model}"
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")


def _make_brain(models, outcomes):
    brain = GeminiBrain.__new__(GeminiBrain)
    brain.fast_model = models[0]
    brain.reasoning_model = models[0]
    brain.cascade = list(models[1:])
    brain.fallback_model = models[-1]
    brain.min_interval = 0.0
    brain._last_call_ts = 0.0
    brain.quota_errors = 0
    brain.ok_calls = 0
    brain.client = SimpleNamespace(models=_FakeModels(outcomes))
    return brain


# Feature: free-tier-model-cascade, Property 4
# **Validates: Requirements 4.1, 4.3, 4.5, 4.6**
@settings(max_examples=100, deadline=None)
@given(outcomes=st.lists(st.booleans(), min_size=1, max_size=8))
def test_first_success_wins_each_model_once_no_sleep(outcomes):
    models = [f"model-{i}" for i in range(len(outcomes))]
    brain = _make_brain(models, dict(zip(models, outcomes)))

    with patch("jobnews.llm_client.time.sleep") as sleep:
        if any(outcomes):
            first = outcomes.index(True)
            result = brain._generate_with_retry(models[0], "prompt", None)
            assert result == f"response-{models[first]}"
            assert brain.client.models.calls == models[: first + 1]
            assert brain.quota_errors == 0
        else:
            with pytest.raises(RuntimeError):
                brain._generate_with_retry(models[0], "prompt", None)
            assert brain.client.models.calls == models
            assert brain.quota_errors == 1

    assert len(set(brain.client.models.calls)) == len(brain.client.models.calls)
    sleep.assert_not_called()
