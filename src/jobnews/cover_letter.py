"""Render the stored cover letter text as a one-page A4 PDF on demand."""

import hashlib
import html
import logging
import re
from pathlib import Path
from typing import Optional

from jobnews.config import artifact_path
from jobnews.doc_language import normalize_language

logger = logging.getLogger(__name__)

_TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
@page {{ size: A4; margin: 25mm 22mm; }}
body {{ font-family: Helvetica, Arial, "DejaVu Sans", sans-serif; font-size: 11pt; line-height: 1.45; color: #222; }}
p {{ margin: 0 0 12pt 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def build_cover_letter_html(
    text: str, company: str, role_title: str, lang: str = "es"
) -> str:
    """HTML for the letter. The text is escaped and no words are added to the body."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = [b for b in re.split(r"\n\s*\n", normalized) if b.strip()]
    paragraphs = [
        "<p>" + html.escape(block.strip("\n")).replace("\n", "<br>\n") + "</p>"
        for block in blocks
    ]
    title = html.escape(f"{role_title} - {company}".strip(" -"))
    return _TEMPLATE.format(lang=html.escape(normalize_language(lang)), title=title, body="\n".join(paragraphs))


def cover_letter_filename(app_id: int, company: str, text: str) -> str:
    """``Carta_<safe_company>_<app_id>_<hash8>.pdf``; hash8 is SHA-256 of the text."""
    safe_company = re.sub(r"[^a-zA-Z0-9_-]", "_", company or "")[:30]
    hash8 = hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:8]
    return f"Carta_{safe_company}_{app_id}_{hash8}.pdf"


def ensure_cover_letter_pdf(
    app_id: int, company: str, role_title: str, text: str, lang: str = "es"
) -> Optional[Path]:
    """Return the letter PDF path, rendering it if needed; None when rendering is unavailable."""
    path = artifact_path(cover_letter_filename(app_id, company, text))
    if path.exists():
        return path

    try:
        import weasyprint
    except ImportError:
        logger.warning("WeasyPrint no disponible; carta sin PDF (app_id=%s)", app_id)
        return None

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        weasyprint.HTML(
            string=build_cover_letter_html(text, company, role_title, lang)
        ).write_pdf(str(path))
    except Exception as exc:
        logger.warning(
            "Fallo al renderizar la carta (app_id=%s): %s", app_id, type(exc).__name__
        )
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return path
