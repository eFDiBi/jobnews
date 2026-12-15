"""Optional integration test: render a real cover letter PDF with WeasyPrint.

Skipped when WeasyPrint (or its native Pango libraries) is not available.
"""
import pytest

from jobnews import config
from jobnews.cover_letter import cover_letter_filename, ensure_cover_letter_pdf


def _weasyprint_usable() -> bool:
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


@pytest.mark.skipif(not _weasyprint_usable(), reason="WeasyPrint not installed or its native libs are missing")
def test_real_cover_letter_pdf_starts_with_pdf_magic(tmp_path, monkeypatch):
    """**Validates: Requirements 3.1**"""
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    text = "Estimado equipo,\n\nMe interesa el puesto <Backend> & su stack.\n\nSaludos."

    path = ensure_cover_letter_pdf(7, "ACME Corp", "Backend Engineer", text)

    assert path is not None
    assert path.parent == tmp_path
    assert path.name == cover_letter_filename(7, "ACME Corp", text)
    assert path.read_bytes().startswith(b"%PDF")
