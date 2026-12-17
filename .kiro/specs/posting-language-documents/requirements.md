# Requirements Document

## Introduction

Today the Tailor agent asks the LLM to write the cover letter "in the language of the posting", but nothing enforces it, and the CV is not language-aware at all: the tailored text follows whatever language the model picks, while the CV section titles, the education lines and the languages section are always rendered in Spanish. The cover letter PDF is always marked as Spanish.

This feature makes the CV and the cover letter of every application use the same language as the job posting. The language is decided once per generation, stored with the draft, and used by the CV renderer, the cover letter renderer and the Telegram delivery path. Supported document languages are Spanish, English and Portuguese, matching `search_languages` in `cv_master.json`.

Assumptions: a posting in an unsupported language, or one whose language cannot be determined, produces documents in Spanish (the candidate's native language). Translation of approved facts from `cv_master.json` is allowed, but no new facts may be added.

## Glossary

- **Tailor_Agent**: The pipeline stage that generates the tailored CV and cover letter for an application (`TailorAgent`).
- **LLM_Client**: The component that calls the language model for tailoring (`tailor_cv`).
- **CV_Renderer**: The component that renders the tailored CV as HTML and PDF (`render_executive_cv_pdf`).
- **Cover_Letter_Renderer**: The component that renders the stored cover letter text as a PDF (`ensure_cover_letter_pdf`).
- **Document_Language**: The language code of the generated documents for one application. One of `es`, `en` or `pt`.
- **Posting_Language**: The Document_Language that corresponds to the language in which the job posting is written.
- **Tailor_Output**: The structured result of tailoring (`TailorOutput`), persisted as `tailor_json` for the application.
- **CV_Master**: The approved source of candidate facts (`cv_master.json`), written in Spanish.
- **Section_Labels**: The fixed CV section titles rendered by the CV_Renderer (profile, key impact and metrics, experience, skills, education, languages).
- **Gaps_Report**: The Markdown report with fit analysis and the suggested cover letter (`save_gaps_and_cover_report`).

## Requirements

### Requirement 1: Determine the Document Language from the posting

**User Story:** As a job seeker, I want the system to detect the language of each job posting, so that my documents match it.

#### Acceptance Criteria

1. WHEN the Tailor_Agent generates documents for an application, THE LLM_Client SHALL return a Document_Language in the Tailor_Output.
2. THE LLM_Client SHALL set the Document_Language to the Posting_Language when the posting is written in Spanish, English or Portuguese.
3. IF the posting is written in a language other than Spanish, English or Portuguese, THEN THE Tailor_Agent SHALL use `es` as the Document_Language.
4. IF the Tailor_Output contains a Document_Language that is missing or not one of `es`, `en` or `pt`, THEN THE Tailor_Agent SHALL use `es` as the Document_Language.
5. WHEN the Tailor_Agent persists a draft, THE Tailor_Agent SHALL store the Document_Language in the Tailor_Output saved as `tailor_json`.

### Requirement 2: Tailored CV content in the Document Language

**User Story:** As a job seeker, I want the text of my CV written in the posting's language, so that recruiters and ATS read it in one consistent language.

#### Acceptance Criteria

1. THE LLM_Client SHALL instruct the model to write the headline, summary, adapted metrics, experience role titles, experience bullets and skills in the Document_Language.
2. WHERE the Document_Language differs from the language of the CV_Master, THE LLM_Client SHALL instruct the model to translate approved facts faithfully without adding, removing or changing facts, figures, names, dates or technologies.
3. THE LLM_Client SHALL instruct the model to return the education entries from the CV_Master translated to the Document_Language.
4. THE LLM_Client SHALL instruct the model to return the candidate language entries from the CV_Master, with language names and proficiency levels, translated to the Document_Language.
5. WHEN the Tailor_Output contains no translated education entries or no translated language entries, THE CV_Renderer SHALL render the corresponding entries from the CV_Master unchanged.
6. THE Tailor_Agent SHALL apply the veto phrase validation to the translated text in the Tailor_Output.

### Requirement 3: CV rendering in the Document Language

**User Story:** As a job seeker, I want the CV layout labels to match the CV text language, so that the document reads as one language.

#### Acceptance Criteria

1. THE CV_Renderer SHALL render each of the Section_Labels in the Document_Language.
2. THE CV_Renderer SHALL set the `lang` attribute of the CV HTML document to the Document_Language.
3. THE CV_Renderer SHALL render the Section_Labels using only characters that survive ATS sanitization.
4. WHEN the Tailor_Output has no Document_Language, THE CV_Renderer SHALL render the CV in Spanish.

### Requirement 4: Cover letter in the Document Language

**User Story:** As a job seeker, I want my cover letter in the posting's language, so that it fits the application.

#### Acceptance Criteria

1. THE LLM_Client SHALL instruct the model to write the cover letter in the Document_Language, including greeting and closing.
2. THE Cover_Letter_Renderer SHALL set the `lang` attribute of the cover letter HTML document to the Document_Language of the application.
3. WHEN the stored Tailor_Output of an application has no Document_Language, THE Cover_Letter_Renderer SHALL set the `lang` attribute to `es`.
4. THE Cover_Letter_Renderer SHALL keep the cover letter body text unchanged.

### Requirement 5: Consistency across documents of one application

**User Story:** As a job seeker, I want the CV and the cover letter of one application to always share a language, so that I never send a mixed pair.

#### Acceptance Criteria

1. THE Tailor_Agent SHALL generate the CV and the cover letter of one application from a single Tailor_Output with a single Document_Language.
2. WHEN the Telegram bot sends the documents of an application, THE Cover_Letter_Renderer SHALL use the Document_Language stored with that application.
3. THE Tailor_Agent SHALL write the Gaps_Report headings in Spanish and the cover letter text inside the Gaps_Report in the Document_Language.

### Requirement 6: Backward compatibility and offline mode

**User Story:** As a job seeker, I want existing drafts and the dry-run mode to keep working, so that the change does not break my current data.

#### Acceptance Criteria

1. WHEN an application created before this feature is loaded, THE Cover_Letter_Renderer SHALL render it without error and with the `lang` attribute `es`.
2. WHEN the simulated LLM client in dry-run mode generates a Tailor_Output, THE simulated LLM client SHALL set the Document_Language from the posting title and description.
3. IF the model response lacks translated education entries or language entries, THEN THE Tailor_Agent SHALL accept the Tailor_Output.
