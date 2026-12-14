"""Property-based tests for sanitization and security helpers."""

import re

from hypothesis import given, settings, strategies as st

from jobnews.renderer import sanitize_ats_text
from jobnews.security import _normalize_hex_color, wrap_untrusted_text

OPEN_TAG = "<untrusted_external_data>\n"
CLOSE_TAG = "\n</untrusted_external_data>"
CLOSE_TAG_BARE = "</untrusted_external_data>"

# Text biased toward the interesting cases: injection tags, control chars, non-Latin-1.
_fragments = st.sampled_from(
    [CLOSE_TAG_BARE, "</untrusted_", "external_data>", "\x00", "\x0b", "\u2192", "\u2014", "\U0001F600", "\u00a0"]
)
_text = st.lists(st.one_of(st.text(), _fragments), max_size=12).map("".join)


@settings(max_examples=200)
@given(text=_text)
def test_property_3_sanitize_ats_text_is_latin1(text):
    """**Validates: Requirements 3**  Output only contains chars with ord <= 255."""
    out = sanitize_ats_text(text)
    assert isinstance(out, str)
    assert all(ord(ch) <= 255 for ch in out)


@settings(max_examples=200)
@given(raw=st.one_of(st.text(), st.from_regex(r"#?[0-9a-fA-F]{0,8}", fullmatch=True), st.none()))
def test_property_4_normalize_hex_color_is_total(raw):
    """**Validates: Requirements 4**  Never raises; always returns #RRGGBB."""
    out = _normalize_hex_color(raw)
    assert isinstance(out, str)
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", out)


@settings(max_examples=200)
@given(text=_text, max_chars=st.integers(min_value=0, max_value=200))
def test_property_5_wrap_untrusted_text_is_bounded_and_tag_safe(text, max_chars):
    """**Validates: Requirements 5**  Bounded content, intact wrapper, no injected closing tag."""
    out = wrap_untrusted_text(text, max_chars)
    assert out.startswith(OPEN_TAG)
    assert out.endswith(CLOSE_TAG)
    content = out[len(OPEN_TAG):-len(CLOSE_TAG)]
    assert len(content) <= max_chars
    assert CLOSE_TAG_BARE not in content
    assert out.count(CLOSE_TAG_BARE) == 1
