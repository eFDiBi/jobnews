# Requirements Document

## Introduction

The Gemini Client currently uses one primary model (`models.fast` or `models.reasoning`) and a single `models.fallback` model, used only after repeated 503 errors. When the Free Tier quota of a model is exhausted (HTTP 429), the client waits and retries the same model.

This feature replaces the single fallback with an ordered Model Cascade made only of Free Tier models. Each Free Tier model has its own quota pool, so moving to the next model lets the job continue. Models that the Gemini API Free Tier does not serve (limit 0) are excluded.

Free Tier models, in rank order:

| Rank | Model ID | Note |
|---|---|---|
| 1 | `gemini-4-hydrogen` | Best intelligence and agent capability |
| 2 | `gemini-3.8-flash` | Supports free context caching |
| 3 | `gemini-3.6-flash` | Separate quota pool |
| 4 | `gemini-3-flash-preview` | Stricter preview RPM |
| 5 | `gemma-4-31b-it` | High daily RPD allowance |
| 6 | `gemma-4-26b-a4b-it` | Fast MoE inference |
| 7 | `gemini-3.5-flash-lite` | Lowest latency |
| 8 | `gemini-3.1-flash-lite` | Separate Flash-Lite pool |

Excluded models: `gemini-4-carbon`, `gemini-4-neon`, `gemini-3.1-pro-preview` (paid only, limit 0) and `gemini-3.7-flash` (Vertex/Cloud, not in the AI Studio free list).

## Glossary

- **Gemini_Client**: The `GeminiBrain` class in `llm_client.py` that calls the Gemini API.
- **Model_Cascade**: The ordered list of Free Tier model IDs configured in `models.cascade`.
- **Cascade_Chain**: The ordered list of models the Gemini_Client tries for one call. It starts with the requested model, followed by the remaining Model_Cascade entries and the legacy fallback.
- **Requested_Model**: The model passed to a call, taken from `models.fast` or `models.reasoning`.
- **Blocked_Model**: A model ID in the fixed exclusion list: `gemini-4-carbon`, `gemini-4-neon`, `gemini-3.1-pro-preview`, `gemini-3.7-flash`.
- **Models_Config**: The `ModelsConfig` class in `config.py` that holds the `models` section of `config.yaml`.
- **Legacy_Fallback**: The existing `models.fallback` setting.
- **Quota_Error**: An API error containing HTTP 429 or `RESOURCE_EXHAUSTED`.
- **Unavailable_Error**: An API error containing HTTP 503 or `UNAVAILABLE`.
- **Not_Found_Error**: An API error containing HTTP 404 or `NOT_FOUND` for a model.
- **Billing_Error**: An API error containing HTTP 402 or the text `prepayment credits`.

## Requirements

### Requirement 1: Default Free Tier cascade

**User Story:** As the operator of a free proof of concept, I want a default cascade made only of Free Tier models, so that quota exhaustion on one model does not stop the work.

#### Acceptance Criteria

1. THE Models_Config SHALL provide a `cascade` setting whose default value is, in order, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3-flash-preview`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`.
2. THE Models_Config SHALL keep `fast`, `reasoning`, `fallback` and `min_seconds_between_calls` with their current meaning.
3. WHEN `config.yaml` has no `models.cascade` key, THE Models_Config SHALL load with the default Model_Cascade.
4. WHEN `config.yaml` sets `models.cascade`, THE Models_Config SHALL use the configured list instead of the default.

### Requirement 2: Exclusion of non-free models

**User Story:** As the operator, I want paid-only models kept out of the cascade, so that no call is wasted on a model whose free limit is 0.

#### Acceptance Criteria

1. IF `models.cascade` contains a Blocked_Model, THEN THE Models_Config SHALL remove it from the Model_Cascade and log a warning naming the removed model.
2. IF `models.cascade` contains an empty or whitespace-only entry, THEN THE Models_Config SHALL reject the configuration with a validation error.
3. THE Gemini_Client SHALL exclude every Blocked_Model from the Cascade_Chain, including when the Blocked_Model is the Legacy_Fallback.
4. IF the Requested_Model is a Blocked_Model, THEN THE Gemini_Client SHALL log a warning and start the Cascade_Chain at the first non-blocked cascade entry.

### Requirement 3: Cascade chain construction

**User Story:** As the operator, I want a predictable order of models per call, so that I can reason about which model answers.

#### Acceptance Criteria

1. THE Gemini_Client SHALL build the Cascade_Chain with the Requested_Model first.
2. THE Gemini_Client SHALL follow the Requested_Model with the Model_Cascade entries in their configured order, skipping the Requested_Model.
3. WHERE the Legacy_Fallback is not already in the Cascade_Chain, THE Gemini_Client SHALL append it at the end.
4. THE Gemini_Client SHALL list each model at most once in the Cascade_Chain.

### Requirement 4: Switching on quota exhaustion

**User Story:** As the operator, I want the client to move to the next model when a model's quota is exhausted, so that waiting time stays short.

#### Acceptance Criteria

1. WHEN a call fails with a Quota_Error, THE Gemini_Client SHALL retry the same request on the next model in the Cascade_Chain without sleeping for the retry delay.
2. WHEN a call fails with a Not_Found_Error, THE Gemini_Client SHALL retry the same request on the next model in the Cascade_Chain and log a warning naming the missing model.
3. WHEN a call succeeds on any model, THE Gemini_Client SHALL return that response and increment `ok_calls` by one.
4. WHEN a call succeeds on a model other than the Requested_Model, THE Gemini_Client SHALL log the model that answered.
5. IF every model in the Cascade_Chain fails with a Quota_Error, THEN THE Gemini_Client SHALL increment `quota_errors` by one, log the Free Tier exhaustion message and raise the last error.
6. THE Gemini_Client SHALL try each model in the Cascade_Chain at most once per Quota_Error pass.

### Requirement 5: Switching on server unavailability

**User Story:** As the operator, I want transient 503 errors retried briefly before switching, so that a short outage does not burn through the cascade.

#### Acceptance Criteria

1. WHEN a call fails with an Unavailable_Error, THE Gemini_Client SHALL retry the same model up to 2 attempts in total, waiting `8.0 * attempt` seconds between attempts.
2. IF the second attempt on a model also fails with an Unavailable_Error, THEN THE Gemini_Client SHALL move to the next model in the Cascade_Chain.
3. IF every model in the Cascade_Chain fails with an Unavailable_Error, THEN THE Gemini_Client SHALL raise the last error without incrementing `quota_errors`.

### Requirement 6: Billing and other errors

**User Story:** As the operator, I want billing and unrelated errors to behave as they do today, so that the cascade does not hide real problems.

#### Acceptance Criteria

1. WHEN a call fails with a Billing_Error, THE Gemini_Client SHALL increment `quota_errors`, log the billing message and raise the error without trying another model.
2. IF a call fails with an error that is not a Quota_Error, Unavailable_Error, Not_Found_Error or Billing_Error, THEN THE Gemini_Client SHALL raise the error without trying another model.
3. WHILE calling the API, THE Gemini_Client SHALL keep at least `min_seconds_between_calls` seconds between consecutive API requests, including requests sent to a different model.

### Requirement 7: Documentation and stub parity

**User Story:** As the operator, I want the guides to describe the cascade, so that I can configure and troubleshoot it.

#### Acceptance Criteria

1. THE configuration guide SHALL document `models.cascade`, its default value, the excluded models and the interaction with `models.fallback`.
2. THE user guide SHALL document the cascade log messages in the troubleshooting section.
3. THE `StubGeminiBrain` class SHALL load the cascade settings without making API calls.
