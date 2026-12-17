# Design Document

## Overview

The Tailor LLM call already receives the full posting, so it also decides the language. A new `document_language` field in `TailorOutput` carries the result (`es`, `en`, `pt`). Two optional fields, `tailored_education` and `tailored_languages`, carry the translated static CV sections that today come untranslated from `cv_master.json`. A small module `jobnews/doc_language.py` holds the supported codes, normalization and the Section_Labels table. The CV renderer and the cover letter renderer read the language from the stored `TailorOutput`.

Key decisions:

- **One LLM call, one language.** The language is a field of the same structured output as the CV and the letter, so both documents always share it (Req 5.1). No second detection call and no extra quota use.
- **Normalize in code, not only in the prompt.** `normalize_language()` maps missing or unsupported values to `es` (Req 1.3, 1.4, 3.4, 4.3, 6.1). A Pydantic validator on the field applies it, so older `tailor_json` rows load unchanged.
- **Labels are a static table**, not LLM output, so section titles stay ATS-safe and deterministic (Req 3.1, 3.3).
- **Translation allowed, new facts not.** Prompt rule 1 ("do not summarize or expand") gets an explicit exception for faithful translation (Req 2.2).
- **No DB schema change.** The language lives inside `tailor_json`. The Telegram path already loads `tailor_json` to get the letter text.

## Architecture

```mermaid
flowchart LR
    P[Job posting] --> L[LLM_Client.tailor_cv]
    M[cv_master.json] --> L
    L -->|TailorOutput with document_language| T[TailorAgent]
    T --> V[validate_no_veto_phrases]
    V --> R[render_executive_cv_pdf]
    T --> G[save_gaps_and_cover_report]
    T --> D[(tailor_json)]
    D --> B[Telegram _send_cover_letter]
    B --> C[ensure_cover_letter_pdf lang]
    R --> CVPDF[CV PDF in Document_Language]
    C --> CLPDF[Letter PDF in Document_Language]
```

## Components and Interfaces

### `jobnews/doc_language.py` (new)

```python
SUPPORTED_LANGUAGES = ("es", "en", "pt")
DEFAULT_LANGUAGE = "es"

def normalize_language(value: object) -> str:
    """Lowercase, strip, keep the primary subtag ('en-US' -> 'en'); return DEFAULT_LANGUAGE if not supported."""

SECTION_LABELS: dict[str, dict[str, str]]  # lang -> key -> label
# keys: profile, metrics, experience, skills, education, languages

def section_label(lang: str, key: str) -> str: ...
```

Labels contain only characters up to U+00FF, matching `sanitize_ats_text`.

| key | es | en | pt |
|---|---|---|---|
| profile | Perfil Ejecutivo | Executive Profile | Perfil Executivo |
| metrics | Impacto y Metricas Clave | Key Impact and Metrics | Impacto e Metricas-Chave |
| experience | Experiencia Profesional | Professional Experience | Experiencia Profissional |
| skills | Competencias y Dominios | Skills and Expertise | Competencias e Dominios |
| education | Educacion y Formacion | Education and Training | Educacao e Formacao |
| languages | Idiomas | Languages | Idiomas |

### `models.py`

`TailorOutput` gains:

```python
document_language: str = Field(default="es", description="es, en o pt: idioma del aviso.")
tailored_education: List[str] = Field(default_factory=list, description="education de cv_master traducida al idioma del documento.")
tailored_languages: List[LanguageEntry] = Field(default_factory=list, description="basics.languages traducido al idioma del documento.")

@field_validator("document_language", mode="before")
def _normalize(cls, v): return normalize_language(v)
```

`LanguageEntry` is a new model with `language: str` and `level: str`. `models.py` currently imports no internal modules. `doc_language.py` also has no internal imports, so `models.py` imports `normalize_language` from it without creating a cycle, and the module docstring of `models.py` is updated accordingly.

### `llm_client.py`

- `tailor_cv` system prompt: add rule 8 "IDIOMA": detect the posting language, set `document_language` to `es`, `en` or `pt` (`es` for any other), write headline, summary, metrics, role titles, bullets, skills, cover letter (greeting and closing included), `tailored_education` and `tailored_languages` in that language.
- Rule 1 gets the exception: translating approved text is allowed; facts, figures, names, dates and technologies must not change. Proper nouns (companies, products, universities) stay as written.
- Simulated client `tailor_cv`: sets `document_language` using the same simple heuristic as its `detected_language` ("manager" in the title gives `en`, else `es`) and leaves the translated fields empty.

### `renderer.py`

- `render_executive_cv_pdf` reads `lang = tailored.document_language`.
- Section titles come from `section_label(lang, key)`.
- `<html lang="{lang}">`.
- Education entries: `tailored.tailored_education or cv_master["education"]`. Language entries: `tailored.tailored_languages or cv_master["basics"]["languages"]`. Both go through `sanitize_ats_text`.

### `cover_letter.py`

- `build_cover_letter_html(text, company, role_title, lang="es")` sets `<html lang>` from `normalize_language(lang)`. The body path is untouched (Req 4.4).
- `ensure_cover_letter_pdf(..., lang="es")` passes it through. The filename stays the same, so a cached PDF is reused. This is safe because the language is fixed when the text is generated. Old cached PDFs keep `lang="es"`, which only affects the HTML attribute.

### `telegram_bot.py`

`_send_cover_letter` reads `data.get("document_language")` from the already parsed `tailor_json` and passes it to `ensure_cover_letter_pdf` (Req 5.2).

### `agents/tailor.py`

No flow change. `validate_no_veto_phrases` in `security.py` also scans `tailored_education` and the language entries, so veto checks cover translated text (Req 2.6). The Gaps_Report keeps Spanish headings and writes the letter as stored (Req 5.3).

## Data Models

`tailor_json` gains `document_language`, `tailored_education` and `tailored_languages`. All have defaults, so rows saved before this change deserialize with `es` and empty lists (Req 6.1, 6.3). No SQL migration.

## Error Handling

- Missing, empty or unsupported `document_language` becomes `es` through the validator. No exception is raised.
- A model reply without the translated sections is accepted; the renderer falls back to `cv_master` text.
- Unknown label key in `section_label` raises `KeyError` (programmer error, covered by tests).
- Rendering failures keep the existing handling (HTML fallback, warning log).

## Testing Strategy

Property-based tests use Hypothesis, which the repo already uses (`.hypothesis/`). Each runs at least 100 examples. Example tests cover LLM prompt content and the Telegram wiring with fakes; no real model call is made in tests.

## Correctness Properties

### Property 1: Language normalization is total and idempotent

*For any* input value (string, None or other), `normalize_language` returns one of `es`, `en`, `pt`, and `normalize_language(normalize_language(x)) == normalize_language(x)`. Inputs outside the supported set, including empty strings, map to `es`; supported codes in any case or with a region subtag map to their primary code.

**Validates: Requirements 1.3, 1.4, 3.4, 4.3**

### Property 2: TailorOutput carries a valid language and round-trips

*For any* valid `TailorOutput` with an arbitrary `document_language` value, the stored value is in `{es, en, pt}`, and `model_validate_json(model_dump_json(x))` equals `x`. Payloads without the three new fields load with `es` and empty lists.

**Validates: Requirements 1.4, 1.5, 6.1, 6.3**

### Property 3: CV labels and lang attribute follow the Document_Language

*For any* supported language and any `TailorOutput` using it, the rendered CV HTML has `<html lang="L">`, contains all six labels of `L`, and contains no label of another language that differs from the label of `L`. Every label is unchanged by `sanitize_ats_text`.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 4: Translated sections replace, or fall back to, cv_master

*For any* `TailorOutput`, the rendered CV education and language entries equal the sanitized `tailored_education` and `tailored_languages` when those are non-empty, and the sanitized `cv_master` entries otherwise.

**Validates: Requirements 2.5, 6.3**

### Property 5: Cover letter wrapper preserves the body and sets the language

*For any* letter text and any language value, the HTML from `build_cover_letter_html` has `lang` equal to `normalize_language(value)`, and the body text, once the HTML is unescaped and the tags removed, equals the input text with normalized paragraph breaks.

**Validates: Requirements 4.2, 4.3, 4.4**

### Property 6: Veto validation covers translated sections

*For any* `TailorOutput` and any veto phrase placed in `tailored_education` or in a `tailored_languages` entry, `validate_no_veto_phrases` reports a violation.

**Validates: Requirements 2.6**

Examples and integration tests (not properties):

- Prompt contains the language rule, the translation exception and the translated-sections instruction (Req 1.1, 1.2, 2.1 to 2.4, 4.1).
- Simulated client sets `document_language` from title (Req 6.2).
- Fake brain returns `en`; the persisted `tailor_json` has `en`; the CV HTML and letter HTML both have `lang="en"` (Req 1.5, 5.1).
- Telegram `_send_cover_letter` passes the stored language to the renderer (Req 5.2).
- Gaps_Report headings stay Spanish while the letter text is unchanged (Req 5.3).
