"""render_executive_cv_pdf, sanitize_ats_text, _build_font_css."""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from jobnews.config import DEFAULT_BRAND_COLOR, FONTS_DIR, OUTPUT_DIR
from jobnews.doc_language import section_label
from jobnews.models import TailorOutput
from jobnews.security import _normalize_hex_color

logger = logging.getLogger(__name__)

try:
    import weasyprint
    WEASYPRINT_AVAILABLE = True
except ImportError:
    weasyprint = None  # type: ignore[assignment]
    WEASYPRINT_AVAILABLE = False


def sanitize_ats_text(text: str) -> str:
    """
    Elimina símbolos Unicode decorativos no soportados por ATS (cuadros □, flechas, estrellas, emojis)
    y normaliza guiones/espacios manteniendo caracteres seguros (ASCII + acentos latinos).
    """
    if not text:
        return ""
    replacements = {
        "\u25a1": "-",  # □
        "\u25a0": "-",  # ■
        "\u25aa": "-",  # ▪
        "\u25b8": "-",  # ▸
        "\u25ba": "-",  # ►
        "\u2022": "-",  # •
        "\u2713": "-",  # ✓
        "\u2714": "-",  # ✔
        "\u2192": "->", # →
        "\u2013": "-",  # –
        "\u2014": "-",  # —
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
    }
    cleaned = text
    for bad, safe in replacements.items():
        cleaned = cleaned.replace(bad, safe)
    # Filtra cualquier carácter fuera de Latin-1 Supplement (mantiene ASCII + áéíóúñüçãõ...)
    cleaned = "".join(ch for ch in cleaned if ord(ch) <= 0x00FF)
    return re.sub(r"\s+", " ", cleaned).strip()


def _build_font_css() -> tuple[str, str]:
    """
    Detecta archivos .ttf de 'Plus Jakarta Sans' en la carpeta fonts/.
    Si existen, registra @font-face y usa 'Plus Jakarta Sans'; si no, usa 'Helvetica'.
    """
    ttf_files = sorted(FONTS_DIR.glob("*Plus*Jakarta*Sans*.ttf")) or sorted(FONTS_DIR.glob("*.ttf"))
    if not ttf_files:
        return "", "'Helvetica', Arial, sans-serif"

    regular_ttf = next((f for f in ttf_files if "regular" in f.name.lower()), ttf_files[0])
    bold_ttf = next((f for f in ttf_files if "bold" in f.name.lower() or "semibold" in f.name.lower()), regular_ttf)

    font_faces = f"""
    @font-face {{
      font-family: 'Plus Jakarta Sans';
      src: url('{regular_ttf.resolve().as_uri()}') format('truetype');
      font-weight: 400;
      font-style: normal;
    }}
    @font-face {{
      font-family: 'Plus Jakarta Sans';
      src: url('{bold_ttf.resolve().as_uri()}') format('truetype');
      font-weight: 700;
      font-style: normal;
    }}
    """
    return font_faces, "'Plus Jakarta Sans', 'Helvetica', Arial, sans-serif"


def _sanitize_tailor_output(tailored: TailorOutput) -> TailorOutput:
    """Return a copy of TailorOutput with all string fields sanitized via sanitize_ats_text."""
    data = tailored.model_dump()

    def _sanitize(obj):
        if isinstance(obj, str):
            return sanitize_ats_text(obj)
        if isinstance(obj, list):
            return [_sanitize(item) for item in obj]
        if isinstance(obj, dict):
            return {k: _sanitize(v) for k, v in obj.items()}
        return obj

    return TailorOutput.model_validate(_sanitize(data))


def render_executive_cv_pdf(
    app_id: int,
    company: str,
    cv_master: Dict[str, Any],
    tailored: TailorOutput,
    explicit_brand_color: str = "",
    max_pages: int = 2,
) -> Tuple[Path, Optional[Path]]:
    tailored = _sanitize_tailor_output(tailored)
    basics = cv_master["basics"]
    safe_company = re.sub(r"[^a-zA-Z0-9_-]", "_", company)[:30]
    timestamp = datetime.now().strftime("%Y%m%d")
    base_filename = f"CV_Federico_Bazan_{safe_company}_{app_id}_{timestamp}"

    # Prioriza color indicado explícitamente; si no hay, usa el extraído del logo o fallback #0050C3
    accent_color = (
        _normalize_hex_color(explicit_brand_color, fallback="")
        or _normalize_hex_color(tailored.brand_color_hex, fallback=DEFAULT_BRAND_COLOR)
    )
    font_face_css, font_family_stack = _build_font_css()

    full_name = sanitize_ats_text(basics["full_name"])
    headline = tailored.tailored_headline
    contact_line = sanitize_ats_text(
        f"{basics['location']} | {basics['email']} | {basics['linkedin_url']}"
    )
    summary_text = tailored.tailored_summary

    metrics_html = "".join(f"<li>{m}</li>" for m in tailored.adapted_metrics)
    skills_html = " | ".join(tailored.selected_skills)
    lang = tailored.document_language
    edu_entries = tailored.tailored_education or cv_master.get("education", [])
    edu_html = "".join(f"<li>{sanitize_ats_text(e)}</li>" for e in edu_entries)
    if tailored.tailored_languages:
        lang_entries = [(l.language, l.level) for l in tailored.tailored_languages]
    else:
        lang_entries = [(l["language"], l["level"]) for l in basics.get("languages", [])]
    langs_html = " | ".join(
        f"<strong>{sanitize_ats_text(name)}:</strong> {sanitize_ats_text(level)}"
        for name, level in lang_entries
    )

    exp_blocks = []
    for exp in tailored.selected_experience:
        bullets = "".join(f"<li>{b}</li>" for b in exp.bullets)
        exp_blocks.append(
            f"""
            <div class="exp-item">
                <div class="exp-header">
                    <div>
                        <span class="role-title">{exp.role_title}</span> - <span class="company-name">{exp.company}</span>
                    </div>
                    <div class="exp-meta">{exp.period} | {exp.location}</div>
                </div>
                <ul class="exp-bullets">{bullets}</ul>
            </div>
            """
        )
    experience_html = "".join(exp_blocks)

    # Reglas estrictas:
    # - Color de marca aplicado ÚNICAMENTE en .name (header principal) y .section-title
    # - Todo el cuerpo (texto, subtítulo, empresas, bullets) en negro/gris neutro para máxima compatibilidad ATS
    # - Márgenes y espaciado estándar claros y legibles (máx. 2 páginas)
    html_content = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<style>
  {font_face_css}
  @page {{
    size: A4;
    margin: 18mm 18mm 18mm 18mm;
  }}
  body {{
    font-family: {font_family_stack};
    color: #111827;
    font-size: 9.8pt;
    line-height: 1.45;
    margin: 0;
    padding: 0;
  }}
  .header {{
    border-bottom: 1.5px solid #d1d5db;
    padding-bottom: 10px;
    margin-bottom: 14px;
  }}
  .name {{
    font-size: 20pt;
    font-weight: 700;
    color: {accent_color};
    margin: 0 0 4px 0;
    letter-spacing: -0.2px;
  }}
  .headline {{
    font-size: 10.5pt;
    font-weight: 600;
    color: #111827;
    margin: 0 0 6px 0;
  }}
  .contact-bar {{
    font-size: 8.8pt;
    color: #374151;
  }}
  .section-title {{
    font-size: 10.5pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: {accent_color};
    border-bottom: 1px solid #d1d5db;
    padding-bottom: 3px;
    margin: 14px 0 8px 0;
  }}
  .summary {{
    margin: 0 0 10px 0;
    color: #111827;
    text-align: left;
  }}
  .metrics-list {{
    margin: 0 0 10px 0;
    padding-left: 18px;
    color: #111827;
  }}
  .metrics-list li {{
    margin-bottom: 4px;
  }}
  .exp-item {{
    margin-bottom: 11px;
    page-break-inside: avoid;
  }}
  .exp-header {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 3px;
  }}
  .role-title {{
    font-weight: 700;
    color: #111827;
    font-size: 10pt;
  }}
  .company-name {{
    font-weight: 600;
    color: #111827;
  }}
  .exp-meta {{
    font-size: 8.6pt;
    color: #4b5563;
  }}
  .exp-bullets {{
    margin: 3px 0 0 0;
    padding-left: 18px;
    color: #111827;
  }}
  .exp-bullets li {{
    margin-bottom: 3.5px;
  }}
  .skills-text {{
    font-size: 9.5pt;
    color: #111827;
    margin: 0 0 8px 0;
  }}
  .edu-list {{
    margin: 0 0 8px 0;
    padding-left: 18px;
    font-size: 9.5pt;
    color: #111827;
  }}
  .edu-list li {{
    margin-bottom: 3px;
  }}
</style>
</head>
<body>
  <div class="header">
    <h1 class="name">{full_name}</h1>
    <div class="headline">{headline}</div>
    <div class="contact-bar">{contact_line}</div>
  </div>

  <div class="section-title">{section_label(lang, "profile")}</div>
  <p class="summary">{summary_text}</p>

  <div class="section-title">{section_label(lang, "metrics")}</div>
  <ul class="metrics-list">{metrics_html}</ul>

  <div class="section-title">{section_label(lang, "experience")}</div>
  {experience_html}

  <div class="section-title">{section_label(lang, "skills")}</div>
  <p class="skills-text">{skills_html}</p>

  <div class="section-title">{section_label(lang, "education")}</div>
  <ul class="edu-list">{edu_html}</ul>

  <div class="section-title">{section_label(lang, "languages")}</div>
  <p class="skills-text">{langs_html}</p>
</body>
</html>
"""

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    html_path = OUTPUT_DIR / f"{base_filename}.html"
    html_path.write_text(html_content, encoding="utf-8")

    PAGE_HEIGHT_PX = 1122  # 297 mm at 96 dpi
    MAX_HEIGHT_PX = 2 * PAGE_HEIGHT_PX

    if WEASYPRINT_AVAILABLE:
        try:
            _doc_check = weasyprint.HTML(string=html_content).render()
            if len(_doc_check.pages) > max_pages:
                logger.warning(
                    "Rendered HTML may exceed 2-page limit",
                    extra={
                        "pages": len(_doc_check.pages),
                        "max_pages": max_pages,
                        "max_height_px": MAX_HEIGHT_PX,
                    },
                )
        except Exception:
            pass  # pre-check failure is non-fatal; PDF render will catch the real error
    else:
        block_count = (
            html_content.count("<li>")
            + html_content.count("<p>")
            + html_content.count("<tr>")
        )
        if block_count > 60:
            logger.warning(
                "Rendered HTML may exceed 2-page limit",
                extra={"block_elements": block_count, "threshold": 60, "max_height_px": MAX_HEIGHT_PX},
            )

    if WEASYPRINT_AVAILABLE:
        pdf_path = OUTPUT_DIR / f"{base_filename}.pdf"
        try:
            doc = weasyprint.HTML(string=html_content).render()
            if len(doc.pages) > max_pages:
                logger.warning(
                    f"CV #{app_id} ocupó {len(doc.pages)} páginas (máximo configurado: {max_pages}). "
                    f"Recortando salida a {max_pages} página(s)."
                )
                doc.copy(doc.pages[:max_pages]).write_pdf(str(pdf_path))
            else:
                doc.write_pdf(str(pdf_path))
            logger.info(
                f"PDF ATS generado ({min(len(doc.pages), max_pages)} pág., color {accent_color}): {pdf_path.name}"
            )
            return html_path, pdf_path
        except Exception as exc:
            logger.warning(
                "WeasyPrint falló para app_id=%s; HTML disponible en %s. Error: %s",
                app_id,
                html_path,
                exc,
            )
            return html_path, None

    logger.info(f"CV HTML ATS generado (instalar WeasyPrint para PDF directo): {html_path.name}")
    return html_path, None
