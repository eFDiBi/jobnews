# Implementation Plan

- [x] 1. Add the language module and extend the data model
  - [x] 1.1 Create `src/jobnews/doc_language.py` with `SUPPORTED_LANGUAGES`, `DEFAULT_LANGUAGE`, `normalize_language`, `SECTION_LABELS` (es, en, pt; keys profile, metrics, experience, skills, education, languages) and `section_label`
    - Keep labels within U+00FF so ATS sanitization leaves them unchanged
    - _Requirements: 1.3, 1.4, 3.1, 3.3, 3.4_
  - [x] 1.2 Extend `TailorOutput` in `src/jobnews/models.py` with `document_language` (default `es`, normalizing validator), `tailored_education` and `tailored_languages` (new `LanguageEntry` model), all with defaults
    - _Requirements: 1.1, 1.4, 1.5, 6.1, 6.3_
  - [ ]* 1.3 Write property test for language normalization (Property 1)
    - **Property 1: Language normalization is total and idempotent**
    - **Validates: Requirements 1.3, 1.4, 3.4, 4.3**
  - [ ]* 1.4 Write property test for TailorOutput language validity and round trip, including payloads without the new fields (Property 2)
    - **Property 2: TailorOutput carries a valid language and round-trips**
    - **Validates: Requirements 1.4, 1.5, 6.1, 6.3**

- [x] 2. Make the LLM produce language-consistent output
  - [x] 2.1 Update the `tailor_cv` system prompt in `src/jobnews/llm_client.py`: add the language rule (detect `es`/`en`/`pt`, `es` otherwise), write all CV text, letter greeting and closing, `tailored_education` and `tailored_languages` in that language, and add the faithful-translation exception to rule 1
    - _Requirements: 1.1, 1.2, 2.1, 2.2, 2.3, 2.4, 4.1_
  - [x] 2.2 Set `document_language` in the simulated client `tailor_cv` from the posting title and description
    - _Requirements: 6.2_
  - [x] 2.3 Extend `validate_no_veto_phrases` in `src/jobnews/security.py` to scan `tailored_education` and `tailored_languages`
    - _Requirements: 2.6_
  - [ ]* 2.4 Write property test for veto validation over the new fields (Property 6)
    - **Property 6: Veto validation covers translated sections**
    - **Validates: Requirements 2.6**
  - [ ]* 2.5 Write example tests for prompt content and the simulated client language
    - _Requirements: 1.1, 1.2, 2.1, 2.2, 2.3, 2.4, 4.1, 6.2_

- [x] 3. Checkpoint
  - Run `uv run pytest` and confirm the existing suite and the new tests pass; ask the user if questions arise.

- [x] 4. Render both documents in the Document_Language
  - [x] 4.1 Update `render_executive_cv_pdf` in `src/jobnews/renderer.py` to use `section_label`, set `<html lang>`, and use `tailored_education` / `tailored_languages` with fallback to `cv_master`
    - _Requirements: 2.5, 3.1, 3.2, 3.3, 3.4_
  - [x] 4.2 Add a `lang` parameter (default `es`) to `build_cover_letter_html` and `ensure_cover_letter_pdf` in `src/jobnews/cover_letter.py`; keep the body path unchanged
    - _Requirements: 4.2, 4.3, 4.4_
  - [x] 4.3 Pass the stored `document_language` from `tailor_json` to `ensure_cover_letter_pdf` in `_send_cover_letter` in `src/jobnews/telegram_bot.py`
    - _Requirements: 5.2, 6.1_
  - [ ]* 4.4 Write property test for CV labels and `lang` attribute (Property 3)
    - **Property 3: CV labels and lang attribute follow the Document_Language**
    - **Validates: Requirements 3.1, 3.2, 3.3**
  - [ ]* 4.5 Write property test for translated sections and `cv_master` fallback (Property 4)
    - **Property 4: Translated sections replace, or fall back to, cv_master**
    - **Validates: Requirements 2.5, 6.3**
  - [ ]* 4.6 Write property test for cover letter wrapper language and body preservation (Property 5)
    - **Property 5: Cover letter wrapper preserves the body and sets the language**
    - **Validates: Requirements 4.2, 4.3, 4.4**

- [x] 5. Integration coverage and final checkpoint
  - [x] 5.1 Extend `tests/integration/test_tailor_agent.py`: fake brain returns `en`; assert `tailor_json` stores `en`, CV HTML and letter HTML both have `lang="en"`, and Gaps_Report headings stay Spanish
    - _Requirements: 1.5, 5.1, 5.3_
  - [x] 5.2 Add a Telegram test with fakes asserting the stored language reaches `ensure_cover_letter_pdf`, and a legacy `tailor_json` without the field renders with `es`
    - _Requirements: 5.2, 6.1_
  - [x] 5.3 Checkpoint
    - Run `uv run pytest` and confirm everything passes; ask the user if questions arise.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2", "1.3"] },
  { "id": 2, "tasks": ["1.4", "2.1", "2.2", "2.3", "4.1", "4.2"] },
  { "id": 3, "tasks": ["2.4", "2.5", "4.3", "4.4", "4.5", "4.6"] },
  { "id": 4, "tasks": ["3"] },
  { "id": 5, "tasks": ["5.1", "5.2"] },
  { "id": 6, "tasks": ["5.3"] }
]
}
```
