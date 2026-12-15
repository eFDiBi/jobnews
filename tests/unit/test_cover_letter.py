"""Tests for jobnews.cover_letter."""

import html
import re

from hypothesis import given, settings, strategies as st

from jobnews.cover_letter import build_cover_letter_html

# Text rich in HTML special characters, quotes, and line breaks.
_letter_text = st.text(
    alphabet=st.sampled_from(list("abcXYZ019 <>&\"'\n\t.,;áñ")),
    max_size=200,
)


def _extract_text(doc: str) -> str:
    """Plain text of the letter body: <p> blocks joined by blank lines, <br> as newline."""
    body = doc.split("<body>", 1)[1].rsplit("</body>", 1)[0]
    paragraphs = re.findall(r"<p>(.*?)</p>", body, flags=re.DOTALL)
    return "\n\n".join(
        html.unescape(p.replace("<br>\n", "\n")) for p in paragraphs
    )


def _lines(text: str):
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


# Feature: telegram-pdf-on-demand, Property 4: Cover letter text fidelity
@settings(max_examples=100)
@given(text=_letter_text, company=_letter_text, role=_letter_text)
def test_property_cover_letter_text_fidelity(text, company, role):
    """**Validates: Requirements 3.3, 3.4**"""
    doc = build_cover_letter_html(text, company, role)
    extracted = _extract_text(doc)

    # No added or removed words, in the same order.
    assert extracted.split() == text.split()
    # Line breaks preserved: same non-blank lines in the same order.
    assert _lines(extracted) == _lines(text)
    # Special characters are escaped inside the body: no raw markup from the text.
    body = doc.split("<body>", 1)[1].rsplit("</body>", 1)[0]
    stripped = re.sub(r"</?p>|<br>", "", body)
    assert "<" not in stripped and ">" not in stripped


# Feature: telegram-pdf-on-demand, Property 5: Cover letter file naming
# **Validates: Requirements 3.2**
@settings(max_examples=100)
@given(
    id_a=st.integers(min_value=0, max_value=10**9),
    id_b=st.integers(min_value=0, max_value=10**9),
    company=st.text(max_size=60),
    text=st.text(max_size=200),
)
def test_property_cover_letter_file_naming(id_a, id_b, company, text):
    from jobnews.cover_letter import cover_letter_filename

    name = cover_letter_filename(id_a, company, text)
    assert str(id_a) in name
    assert "/" not in name and "\\" not in name
    assert name.endswith(".pdf")
    if id_a != id_b:
        assert name != cover_letter_filename(id_b, company, text)


# --- Task 1.4: rendering example tests (Requirements 3.1, 3.5) ---------------
import builtins as _builtins
import sys as _sys
import types as _types
from pathlib import Path as _Path


def _stub_weasyprint(monkeypatch):
    calls = []

    class _HTML:
        def __init__(self, string=None, **kwargs):
            self.string = string

        def write_pdf(self, target=None, **kwargs):
            calls.append(target)
            _Path(target).write_bytes(b"%PDF-stub")

    monkeypatch.setitem(_sys.modules, "weasyprint", _types.SimpleNamespace(HTML=_HTML))
    return calls


def test_ensure_cover_letter_pdf_writes_under_output_dir_and_reuses(tmp_path, monkeypatch):
    from jobnews import config
    from jobnews.cover_letter import cover_letter_filename, ensure_cover_letter_pdf

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    calls = _stub_weasyprint(monkeypatch)

    first = ensure_cover_letter_pdf(7, "Acme Inc", "Engineer", "Hola\n\nMundo")
    assert first == tmp_path / cover_letter_filename(7, "Acme Inc", "Hola\n\nMundo")
    assert first.read_bytes() == b"%PDF-stub"
    assert len(calls) == 1

    second = ensure_cover_letter_pdf(7, "Acme Inc", "Engineer", "Hola\n\nMundo")
    assert second == first
    assert len(calls) == 1  # reused, not re-rendered


def test_ensure_cover_letter_pdf_returns_none_when_weasyprint_unavailable(tmp_path, monkeypatch):
    from jobnews import config
    from jobnews.cover_letter import ensure_cover_letter_pdf

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.delitem(_sys.modules, "weasyprint", raising=False)
    real_import = _builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "weasyprint":
            raise ImportError("no weasyprint")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(_builtins, "__import__", fake_import)

    assert ensure_cover_letter_pdf(8, "Acme", "Engineer", "Texto") is None
    assert list(tmp_path.iterdir()) == []
