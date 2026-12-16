"""Property tests for ModelsConfig cascade handling."""
from hypothesis import given, settings, strategies as st

from jobnews.config import BLOCKED_MODELS, ModelsConfig

_valid = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789-.", min_size=1, max_size=20
).filter(lambda s: s.strip() and s not in BLOCKED_MODELS)
_blocked = st.sampled_from(sorted(BLOCKED_MODELS))


# Feature: free-tier-model-cascade, Property 3
@settings(max_examples=100)
@given(st.lists(st.one_of(_valid, _blocked), max_size=15))
def test_config_strips_blocked_entries(cascade):
    """**Validates: Requirements 2.1**"""
    cfg = ModelsConfig(fast="f", reasoning="r", cascade=list(cascade))
    assert cfg.cascade == [m for m in cascade if m not in BLOCKED_MODELS]
