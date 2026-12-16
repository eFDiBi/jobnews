"""Property tests for build_cascade_chain: blocked-model exclusion."""
from hypothesis import given, settings, strategies as st

from jobnews.config import BLOCKED_MODELS, FREE_TIER_CASCADE, build_cascade_chain

# Mix blocked, free-tier and arbitrary model names so every branch is exercised.
_model = st.one_of(
    st.sampled_from(sorted(BLOCKED_MODELS)),
    st.sampled_from(FREE_TIER_CASCADE),
    st.text(min_size=1, max_size=20),
)


# Feature: free-tier-model-cascade, Property 1: Chain excludes blocked models
# **Validates: Requirements 2.3, 2.4**
@settings(max_examples=200)
@given(requested=_model, cascade=st.lists(_model, max_size=10), fallback=_model)
def test_property_1_chain_excludes_blocked_models(requested, cascade, fallback):
    chain = build_cascade_chain(requested, cascade, fallback)
    assert not (set(chain) & BLOCKED_MODELS)
