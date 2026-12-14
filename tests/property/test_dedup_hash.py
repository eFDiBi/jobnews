"""Property tests for TrackerDB.compute_hash (dedup hash).

Property 1: idempotence. Property 2: collision resistance.
"""
import re

from hypothesis import assume, example, given, settings, strategies as st

from jobnews.db import TrackerDB

text = st.text(max_size=40)
# Heavily weighted toward the old field separator, plus ordinary characters.
pipe_text = st.text(alphabet="||||||||ab /?.", max_size=12)


def _normalise(company: str, role: str, url: str) -> tuple:
    """Mirror of the normalisation performed by TrackerDB.compute_hash."""
    clean_url = url.split("?")[0].rstrip("/").strip().lower()
    m = re.search(r"/jobs/view/(\d+)", clean_url)
    if m:
        clean_url = f"linkedin_job_{m.group(1)}"
    return (company.strip().lower(), role.strip().lower(), clean_url)


@settings(max_examples=200)
@given(company=text, role=text, url=text)
def test_property_1_hash_is_idempotent(company, role, url):
    """**Validates: Requirements 1.2**"""
    first = TrackerDB.compute_hash(company, role, url)
    assert all(TrackerDB.compute_hash(company, role, url) == first for _ in range(3))


@settings(max_examples=500)
@given(a=st.tuples(text, text, text), b=st.tuples(text, text, text))
def test_property_2_different_tuples_yield_different_hashes(a, b):
    """**Validates: Requirements 1.2**"""
    assume(_normalise(*a) != _normalise(*b))
    assert TrackerDB.compute_hash(*a) != TrackerDB.compute_hash(*b)


@settings(max_examples=500)
@given(a=st.tuples(pipe_text, pipe_text, pipe_text), b=st.tuples(pipe_text, pipe_text, pipe_text))
@example(a=("a|b", "c", "u"), b=("a", "b|c", "u"))
@example(a=("a|", "b", "u"), b=("a", "|b", "u"))
@example(a=("|a", "b", "u"), b=("", "|a|b", "u"))
@example(a=("a", "b", "|"), b=("a", "b|", ""))
@example(a=("", "|", ""), b=("|", "", ""))
@example(a=("", "", ""), b=("", "", "|"))
@example(a=("|", "|", "|"), b=("||", "", "|"))
def test_property_2_pipe_biased_no_collisions(a, b):
    """**Validates: Requirements 1.2**"""
    assume(_normalise(*a) != _normalise(*b))
    assert TrackerDB.compute_hash(*a) != TrackerDB.compute_hash(*b)
