"""Document language codes, normalization and ATS-safe section labels.

This module has no internal imports so ``models.py`` can use it without cycles.
Labels are kept within U+00FF (no accents are used, for ATS safety).
"""

SUPPORTED_LANGUAGES: tuple[str, ...] = ("es", "en", "pt")
DEFAULT_LANGUAGE = "es"

SECTION_LABELS: dict[str, dict[str, str]] = {
    "es": {
        "profile": "Perfil Ejecutivo",
        "metrics": "Impacto y Metricas Clave",
        "experience": "Experiencia Profesional",
        "skills": "Competencias y Dominios",
        "education": "Educacion y Formacion",
        "languages": "Idiomas",
    },
    "en": {
        "profile": "Executive Profile",
        "metrics": "Key Impact and Metrics",
        "experience": "Professional Experience",
        "skills": "Skills and Expertise",
        "education": "Education and Training",
        "languages": "Languages",
    },
    "pt": {
        "profile": "Perfil Executivo",
        "metrics": "Impacto e Metricas-Chave",
        "experience": "Experiencia Profissional",
        "skills": "Competencias e Dominios",
        "education": "Educacao e Formacao",
        "languages": "Idiomas",
    },
}


def normalize_language(value: object) -> str:
    """Lowercase, strip, keep the primary subtag ('en-US' -> 'en').

    Returns DEFAULT_LANGUAGE for anything that is not a supported code.
    Total for any input and idempotent.
    """
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    primary = value.strip().lower().replace("_", "-").split("-", 1)[0].strip()
    return primary if primary in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def section_label(lang: str, key: str) -> str:
    """Return the section title for ``lang`` (normalized) and ``key``.

    Raises KeyError if ``key`` is unknown.
    """
    return SECTION_LABELS[normalize_language(lang)][key]
