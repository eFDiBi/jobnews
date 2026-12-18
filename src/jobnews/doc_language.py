"""Document language codes, normalization and ATS-safe section labels.

This module has no internal imports so ``models.py`` can use it without cycles.
Labels are kept within U+00FF (no accents are used, for ATS safety).
"""

import re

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


_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset(
        "the and of to in for with you we our will is are be or on at by from this that your have has "
        "as an it who their about team experience work role skills ability strong".split()
    ),
    "es": frozenset(
        "el los las del con una por para que se su sus como más al lo y en de la un es son "
        "experiencia equipo trabajo años nuestro nuestra puesto buscamos".split()
    ),
    "pt": frozenset(
        "os em uma não você nós são do da dos das ao com para que se seu sua como mais e de um "
        "experiência equipe trabalho anos nosso nossa vaga buscamos".split()
    ),
}
# Words shared between languages carry no signal; drop them from every set.
_SHARED = frozenset(
    w for w in set().union(*_STOPWORDS.values()) if sum(w in s for s in _STOPWORDS.values()) > 1
)
_DISTINCT = {code: words - _SHARED for code, words in _STOPWORDS.items()}


def detect_language(text: object, min_hits: int = 3, margin: float = 1.5) -> str | None:
    """Best-guess language code ('es', 'en', 'pt') of ``text``, or None if inconclusive.

    Counts language-distinctive stopwords. Requires at least ``min_hits`` hits and a
    winner that beats the runner-up by ``margin``; otherwise returns None so callers
    can fall back to another signal instead of guessing.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    tokens = re.findall(r"[^\W\d_]+", text.lower())
    scores = {code: sum(1 for t in tokens if t in words) for code, words in _DISTINCT.items()}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, best_n), (_, second_n) = ranked[0], ranked[1]
    if best_n < min_hits or best_n < second_n * margin:
        return None
    return best


def section_label(lang: str, key: str) -> str:
    """Return the section title for ``lang`` (normalized) and ``key``.

    Raises KeyError if ``key`` is unknown.
    """
    return SECTION_LABELS[normalize_language(lang)][key]
