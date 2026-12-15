# Implementation Plan: Telegram "Ver CV y Carta" button

## Overview

Implementation is in Python. Add a `cover_letter` module, add callback helpers and a `viewdocs` branch to the Telegram Control Plane, and extend the draft card keyboard. Tests extend `tests/unit/test_telegram_bot.py` and add `tests/unit/test_cover_letter.py`, using Hypothesis for properties.

## Tasks

- [x] 1. Create the cover letter module
  - [x] 1.1 Implement `src/jobnews/cover_letter.py`
    - Add `build_cover_letter_html` with `html.escape`, paragraph and line-break handling, and an A4 one-page template
    - Add `cover_letter_filename` using the company sanitizing rule from `agents/tailor.py`, the app id and an 8-character SHA-256 prefix of the text
    - Add `ensure_cover_letter_pdf` that reuses an existing file, renders with WeasyPrint through `artifact_path`, and returns `None` with a type-only warning when WeasyPrint is missing or fails
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_
  - [x] 1.2 Write property test for cover letter text fidelity
    - **Property 4: Cover letter text fidelity**
    - **Validates: Requirements 3.3, 3.4**
  - [x] 1.3 Write property test for cover letter file naming
    - **Property 5: Cover letter file naming**
    - **Validates: Requirements 3.2**
  - [x] 1.4 Write example tests for rendering
    - Stub WeasyPrint and assert the file is written under `OUTPUT_DIR` and reused on a second call
    - Assert `None` is returned when WeasyPrint is unavailable
    - _Requirements: 3.1, 3.5_

- [x] 2. Add callback helpers and the draft card button
  - [x] 2.1 Add `TELEGRAM_MAX_UPLOAD_BYTES`, `encode_viewdocs` and `parse_callback` to `telegram_bot.py`
    - `parse_callback` raises `ValueError` for any data that is not `<action>:<integer>`
    - _Requirements: 1.3, 4.6_
  - [x] 2.2 Add the "Ver CV y Carta" row to the keyboard in `send_draft_card`
    - Keep the approve and discard row unchanged
    - _Requirements: 1.1, 1.2, 1.3_
  - [x] 2.3 Write property test for the draft card keyboard
    - **Property 1: Draft card keyboard**
    - **Validates: Requirements 1.1, 1.2, 1.3**
  - [x] 2.4 Write property test for the callback data round trip
    - **Property 2: Callback data round trip**
    - **Validates: Requirements 1.3, 4.6**

- [x] 3. Implement document delivery in the Control Plane
  - [x] 3.1 Implement `send_documents`, `_send_cv`, `_send_cover_letter` and `_reply`
    - Load the row with `db.get_by_id`, resolve the CV through `artifact_path`, check existence and size, and send through the redacting bot with captions
    - Send the CV first, then the letter, with each step isolated so one failure never blocks the other
    - Use the `.txt` fallback through `io.BytesIO` when `ensure_cover_letter_pdf` returns `None`
    - Use the HTML caption note when the CV suffix is not `.pdf`
    - Log a warning with the exception type only when an upload fails
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.7, 2.8, 2.9, 3.5, 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 6.2, 6.3, 7.1, 7.2, 7.3_
  - [x] 3.2 Route `viewdocs` in `handle_callback`
    - Keep the authorization check and `query.answer()` first, then call `send_documents` and return before the status-transition logic
    - Ignore malformed data as the handler does today
    - _Requirements: 2.6, 2.7, 2.8, 4.6, 6.1_
  - [x] 3.3 Write property test for the delivery matrix
    - **Property 3: Delivery matrix**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.9, 4.2, 4.3, 4.4, 4.5**
  - [x] 3.4 Write property test for authorization
    - **Property 6: Authorization**
    - **Validates: Requirements 6.1**
  - [x] 3.5 Write property test for artifact path confinement
    - **Property 7: Artifact path confinement**
    - **Validates: Requirements 6.2**
  - [x] 3.6 Write example tests for fixed scenarios
    - Application not found, HTML CV caption, `.txt` fallback content, the draft card message not edited, and cloud and standalone reading from `OUTPUT_DIR`
    - _Requirements: 2.8, 3.5, 4.1, 5.1, 5.2, 7.1, 7.2, 7.3_

- [x] 4. Checkpoint
  - Run the full test suite and ask the user if questions arise.

- [x] 5. Add an optional PDF integration test
  - Render a real cover letter with WeasyPrint when installed, assert the file starts with `%PDF`, and skip otherwise
  - _Requirements: 3.1_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "2.2", "3.1"] },
    { "id": 2, "tasks": ["2.3", "2.4", "3.2"] },
    { "id": 3, "tasks": ["3.3", "3.4", "3.5", "3.6", "5"] },
    { "id": 4, "tasks": ["4"] }
  ]
}
```
