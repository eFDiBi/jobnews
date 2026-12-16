"""Property test for build_cascade_chain ordering and uniqueness."""

from hypothesis import given, settings, strategies as st

from jobnews.config import BLOCKED_MODELS, build_cascade_chain

# Small pool so that duplicates between requested, cascade and fallback are common.
_OPEN = [f"model-{i}" for i in range(6)]
_ANY = st.sampled_from(_OPEN + sorted(BLOCKED_MODELS))
_NON_BLOCKED = st.sampled_from(_OPEN)


def _dedup(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# Feature: free-tier-model-cascade, Property 2
# **Validates: Requirements 3.1, 3.2, 3.3, 3.4**
@settings(max_examples=200)
@given(requested=_NON_BLOCKED, cascade=st.lists(_ANY, max_size=12), fallback=_ANY)
def test_chain_ordering_and_uniqueness(requested, cascade, fallback):
    chain = build_cascade_chain(requested, cascade, fallback)

    # 3.1: starts with the requested model
    assert chain[0] == requested

    # 3.3: no duplicates
    assert len(chain) == len(set(chain))

    # 3.2: relative order of non-blocked cascade entries is preserved
    expected = _dedup(m for m in cascade if m not in BLOCKED_MODELS and m != requested)
    actual = [m for m in chain[1:] if m in set(expected)]
    assert actual == expected

    # 3.4: fallback is last when not blocked and not already present before it
    if fallback not in BLOCKED_MODELS:
        assert fallback in chain
        if fallback != requested and fallback not in cascade:
            assert chain[-1] == fallback
