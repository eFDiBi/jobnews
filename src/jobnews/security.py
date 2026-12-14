"""Security utilities: wrap_untrusted_text, validate_no_veto_phrases, _normalize_hex_color."""

import re
from typing import Any, List

DEFAULT_BRAND_COLOR: str = "#0050C3"


def wrap_untrusted_text(raw_text: str, max_chars: int = 14000) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw_text or "")
    cleaned = cleaned.replace("</untrusted_external_data>", "[TAG_REMOVED]")
    return f"<untrusted_external_data>\n{cleaned[:max_chars]}\n</untrusted_external_data>"


def validate_no_veto_phrases(tailor_output: Any, veto_phrases: List[str]) -> List[str]:
    full_blob = " ".join(
        [
            tailor_output.tailored_headline,
            tailor_output.tailored_summary,
            " ".join(tailor_output.adapted_metrics),
            tailor_output.cover_letter,
            " ".join(b for exp in tailor_output.selected_experience for b in exp.bullets),
        ]
    ).lower()

    violations = []
    for phrase in veto_phrases:
        if phrase.strip().lower() in full_blob:
            violations.append(phrase)
    return violations


def _normalize_hex_color(raw_color: str, fallback: str = DEFAULT_BRAND_COLOR) -> str:
    """Return an uppercase #RRGGBB hex color, expanding 3-digit shorthand.

    Accepts:
      - 6-digit form  ``#RRGGBB``  → returned as-is (uppercased).
      - 3-digit form  ``#RGB``     → expanded to ``#RRGGBB`` (uppercased).
    Any other value returns *fallback*.
    """
    candidate = (raw_color or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", candidate):
        return candidate.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", candidate):
        r, g, b = candidate[1], candidate[2], candidate[3]
        return f"#{r}{r}{g}{g}{b}{b}".upper()
    return fallback
