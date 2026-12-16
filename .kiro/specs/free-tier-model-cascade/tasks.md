# Implementation Plan: Free Tier Model Cascade

## Overview

Replace the single fallback model with an ordered Free Tier cascade in `config.py` and `llm_client.py`, add tests, and update the guides. Language: Python (pytest, Hypothesis).

## Tasks

- [x] 1. Add cascade configuration
  - [x] 1.1 Add `FREE_TIER_CASCADE`, `BLOCKED_MODELS` and the `cascade` field to `ModelsConfig` in `src/jobnews/config.py`
    - Reject blank entries, strip blocked entries with a warning, keep `fast`, `reasoning`, `fallback` unchanged
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2_
  - [x] 1.2 Add the pure function `build_cascade_chain(requested, cascade, fallback)` in `src/jobnews/config.py`
    - _Requirements: 2.3, 2.4, 3.1, 3.2, 3.3, 3.4_
  - [x] 1.3 Write example tests for defaults, missing `cascade` key, custom cascade and blank entry in `tests/unit/test_config.py`
    - _Requirements: 1.1, 1.3, 1.4, 2.2_
  - [x] 1.4 Write property test for Property 1: Chain excludes blocked models
    - **Property 1: Chain excludes blocked models**
    - **Validates: Requirements 2.3, 2.4**
  - [x] 1.5 Write property test for Property 2: Chain ordering and uniqueness
    - **Property 2: Chain ordering and uniqueness**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4**
  - [x] 1.6 Write property test for Property 3: Config strips blocked entries
    - **Property 3: Config strips blocked entries**
    - **Validates: Requirements 2.1**

- [x] 2. Checkpoint - config layer
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Implement cascade retry loop
  - [x] 3.1 Add `_classify_error` helper and rewrite `GeminiBrain._generate_with_retry` in `src/jobnews/llm_client.py` to iterate over the Cascade_Chain
    - 429 and 404 advance immediately, 503 retries once after `8 * attempt` s then advances, 402 and other errors raise
    - Count `quota_errors` once only when the whole chain failed with Quota_Errors
    - Log `[Gemini-Cascade]` on switch and when a non-requested model answers
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 5.1, 5.2, 5.3, 6.1, 6.2, 6.3_
  - [x] 3.2 Store `self.cascade` in `GeminiBrain.__init__` and `StubGeminiBrain.__init__`, and include the cascade in the connection log line
    - _Requirements: 7.3_
  - [x] 3.3 Write example tests with a fake client for 404, 503, 402, other errors, all-429 accounting and Stub construction in `tests/unit/test_llm_client_cascade.py`
    - _Requirements: 4.2, 4.4, 5.1, 5.2, 5.3, 6.1, 6.2, 7.3_
  - [x] 3.4 Write property test for Property 4: First success wins and each model is tried once on quota errors
    - **Property 4: First success wins and each model is tried once on quota errors**
    - **Validates: Requirements 4.1, 4.3, 4.5, 4.6**
  - [x] 3.5 Write property test for Property 5: Pacing across models
    - **Property 5: Pacing across models**
    - **Validates: Requirements 6.3**

- [x] 4. Update documentation
  - [x] 4.1 Document `models.cascade`, the default list, excluded models and `models.fallback` interaction in `docs/GUIA_CONFIGURACION.md`
    - _Requirements: 7.1_
  - [x] 4.2 Add `[Gemini-Cascade]` messages to the troubleshooting table in `docs/GUIA_USUARIO.md`
    - _Requirements: 7.2_

- [x] 5. Final checkpoint
  - Run the full test suite, ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Each property test runs at least 100 Hypothesis examples and carries a comment `Feature: free-tier-model-cascade, Property N`.
- The Free Tier model list comes from the table supplied by the user and was not checked against Google's current documentation.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2"] },
  { "id": 2, "tasks": ["1.3", "1.4", "1.5", "1.6", "3.1"] },
  { "id": 3, "tasks": ["2", "3.2"] },
  { "id": 4, "tasks": ["3.3", "3.4", "3.5", "4.1", "4.2"] },
  { "id": 5, "tasks": ["5"] }
]
}
```
