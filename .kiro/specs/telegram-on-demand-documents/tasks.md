# Implementation Plan: Telegram On-Demand Documents

## Overview

Add on-demand generation of the CV and cover letter to the Telegram Control_Plane. The work adds a cooldown setting, a validated draft save in `db.py`, a single-application `run_one` operation in `agents/tailor.py`, a shared `request_documents` entry point (used by the `viewdocs` button and the new `/reintentar` command) in `telegram_bot.py`, daemon wiring in `cli.py`, and guide updates. `TRANSITION_GRAPH` stays unchanged. Language: Python (pytest, Hypothesis).

## Tasks

- [x] 1. Add the Generation_Cooldown setting
  - [x] 1.1 Add the cooldown setting (default 600 seconds, rejects values below 0) to the Telegram or Tailor section of the config model in `src/jobnews/config.py`
    - Expose it so the Control_Plane can read it at construction time
    - _Requirements: 6.5_
  - [x] 1.2 Write example tests for the default value, a custom value and an invalid value in `tests/unit/test_config.py`
    - _Requirements: 6.5_

- [x] 2. Add the validated draft save and same-state note update in `src/jobnews/db.py`
  - [x] 2.1 Implement `TrackerDB.save_tailor_draft_validated` and the same-state allowance in `update_status`
    - Read the current status and write the update in one transaction, raise `StateTransitionError` when the status is not in `allowed_from` (default `found`, `needs_human`)
    - Record a `status_history` row with the real `from_status`
    - Allow `new_status == current_status` in `update_status` (note and `updated_at` only), leave `TRANSITION_GRAPH` unchanged
    - Replace the callers of `save_tailor_draft` and remove the old method
    - _Requirements: 8.5, 9.1, 9.2, 9.3_
  - [x] 2.2 Write unit tests in `tests/unit/test_db.py` for the validated save
    - Cover `found` and `needs_human` success, rejection from `applied`, `discarded` and `closed_rejected`, the `status_history` row, and the same-state note update
    - Confirm `test_transition_graph_unchanged` and `test_needs_human_cannot_return_to_approved` still pass unmodified
    - _Requirements: 9.1, 9.2, 9.3_

- [x] 3. Checkpoint - config and database layer
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement single-application generation in `src/jobnews/agents/tailor.py`
  - [x] 4.1 Add the `GenerationResult` dataclass and extract the per-row body of `run()` into a shared helper `_process_one`
    - The helper covers `_tailor_with_retry`, PDF render, gaps report, veto check, `save_tailor_draft_validated` and the existing `needs_human` demotion on failure
    - Classify outcomes into `failure_kind` values `quota`, `veto`, `cascade_exhausted`, `exception`, `state_transition_rejected`, and keep `run()` behavior identical
    - _Requirements: 2.6, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 10.2_
  - [x] 4.2 Implement `TailorAgent.run_one(app_id)`
    - Load only the requested row, return `not_found` or `status_not_allowed` results without calling the Gemini_Client, skip the `max_daily_drafts` check, and change no other Application
    - Return a `GenerationResult` that matches the real outcome
    - Never write `needs_human` over a row changed concurrently when `StateTransitionError` is raised
    - _Requirements: 2.6, 2.7, 7.4, 9.1, 9.2, 9.3, 10.1, 10.2, 10.3, 10.4, 10.5_
  - [x] 4.3 Write property test for Property 5: single-application operation and batch run agree
    - Add to `tests/integration/test_tailor_run_one_equivalence.py`
    - **Property 5: The single-application operation and the batch run agree on outcome for the same input**
    - **Validates: Requirements 2.6, 10.2**
  - [x] 4.4 Write property test for Property 13: `run_one` is a no-op for Past_Draft_Status applications
    - Add to `tests/integration/test_tailor_run_one_past_draft.py`
    - **Property 13: `run_one` is a no-op for Past_Draft_Status applications**
    - **Validates: Requirements 7.4**
  - [x] 4.5 Write property test for Property 18: `run_one` ignores `max_daily_drafts` and never touches other applications
    - Add to `tests/integration/test_tailor_run_one_isolation.py`
    - **Property 18: `run_one` ignores `max_daily_drafts` and never touches other applications**
    - **Validates: Requirements 10.3, 10.5**
  - [x] 4.6 Write property test for Property 19: `run_one` result matches the real outcome
    - Add to `tests/integration/test_tailor_run_one_result.py`
    - **Property 19: `run_one`'s returned result always matches the real outcome**
    - **Validates: Requirements 10.4**
  - [x] 4.7 Write unit tests for `run_one` in `tests/unit/test_tailor_run_one_examples.py`
    - One example each for quota, veto, exception, `not_found` and `status_not_allowed`, plus the `needs_human` note written on failure and prior Documents kept
    - _Requirements: 8.2, 8.3, 8.4, 8.5, 8.6, 10.4_

- [x] 5. Checkpoint - Tailor_Agent
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement the on-demand path in the Control_Plane
  - [x] 6.1 Add the request pipeline to `TelegramControlPlane` in `src/jobnews/telegram_bot.py`
    - Add `DRAFT_STAGE_STATUSES`, `_Generation`, `_generations`, `_last_failure_at`, the cooldown read from config, `set_run_one_tailor`, `_generation_state`, `_remaining_cooldown_seconds` and `_reply_to` (falls back without `reply_to_message_id` and logs a warning when Telegram reports the message missing)
    - Implement `request_documents` decisions in order: not found, documents exist (send, any status), no `run_one_tailor` configured, status not allowed (name the status), already in progress, cooldown active (remaining minutes, rounded up), start generation
    - Check and register the in-progress mark with no `await` between them
    - Use fixed Spanish wording that never contains "puede que aún no se haya subido" for never-generated Documents, and keep that wording only for a missing file in storage
    - _Requirements: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 4.1, 4.2, 4.3, 4.4, 5.5, 6.1, 6.2, 6.3, 6.4, 6.5, 7.1, 7.2, 7.3, 8.7, 8.8_
  - [x] 6.2 Implement the background generation task in `src/jobnews/telegram_bot.py`
    - Send the Progress_Notice (queued wording when the lock is busy), run generation without blocking the event loop, then send the CV and cover letter as Reply_Messages on success
    - Map each `failure_kind` to its reply text (quota, veto with every phrase listed, internal error), set `_last_failure_at` on failure and clear it on success
    - Catch every exception at the outermost level, log it at ERROR with the stack trace, and release the in-progress mark in a `finally` block
    - Add INFO logs for the request, the decision, the document sent and the outcome with elapsed seconds, and never log CV text, cover letter text or secrets
    - _Requirements: 2.2, 2.4, 2.5, 2.7, 5.1, 5.3, 5.4, 6.6, 8.1, 8.2, 8.3, 8.4, 9.4, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6_
  - [x] 6.3 Add the `/reintentar` command and route the `viewdocs` callback through `request_documents`
    - Implement `cmd_reintentar` with a usage reply for missing or non-numeric arguments, register the handler, and list the command in the `/start` help and the command menu
    - Replace the `viewdocs` branch of `handle_callback` and keep other callbacks untouched
    - _Requirements: 3.1, 3.2, 3.3, 4.1, 4.2_
  - [x] 6.4 Wire the single-application trigger in `src/jobnews/cli.py`
    - Build a `run_one_tailor` wrapper that acquires the existing `tailor_lock` (the same lock `run_tailor` uses) before calling `TailorAgent.run_one`, and pass it with `set_run_one_tailor`
    - _Requirements: 5.1, 5.2, 5.5, 10.1_
  - [x] 6.5 Write property test for Property 1: existing documents are always sent
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 1: Existing documents are always sent, regardless of status**
    - **Validates: Requirements 1.1, 1.2, 7.3**
  - [x] 6.6 Write property test for Property 2: generation starts exactly for Draft_Stage_Status applications without Documents
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 2: Generation starts exactly for Draft_Stage_Status applications without Documents**
    - **Validates: Requirements 2.1, 2.2**
  - [x] 6.7 Write property test for Property 6: `/reintentar` and `viewdocs` are equivalent
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 6: `/reintentar` and the `viewdocs` button are equivalent for the same application state**
    - **Validates: Requirements 3.1**
  - [x] 6.8 Write property test for Property 7: invalid `/reintentar` arguments yield a usage reply
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 7: Invalid `/reintentar` arguments always yield a usage reply and never start generation**
    - **Validates: Requirements 3.2**
  - [x] 6.9 Write property test for Property 8: every reply is linked to its Request_Message
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 8: Every reply of a Documents_Request is linked to its Request_Message**
    - **Validates: Requirements 4.1, 4.2, 4.3**
  - [x] 6.10 Write property test for Property 12: Past_Draft_Status applications never generate and the reply names the status
    - Add to `tests/unit/test_telegram_on_demand_requests.py`
    - **Property 12: Past_Draft_Status applications without Documents never generate, and the reply names the real status**
    - **Validates: Requirements 7.1, 7.2**
  - [x] 6.11 Write property test for Property 3: request handling never blocks the event loop
    - Add to `tests/unit/test_telegram_on_demand_concurrency.py`
    - **Property 3: Request handling never blocks the event loop**
    - **Validates: Requirements 2.4, 5.3**
  - [x] 6.12 Write property test for Property 9: the Tailor_Lock has at most one holder
    - Add to `tests/unit/test_telegram_on_demand_concurrency.py`
    - **Property 9: The Tailor_Lock is held by at most one generation at a time**
    - **Validates: Requirements 5.1, 5.2**
  - [x] 6.13 Write property test for Property 10: duplicate requests never start a second generation
    - Add to `tests/unit/test_telegram_on_demand_concurrency.py`
    - **Property 10: Duplicate requests while a generation is in flight never start a second one**
    - **Validates: Requirements 6.1, 6.2**
  - [x] 6.14 Write property test for Property 11: the cooldown gate depends on outcome and elapsed time
    - Add to `tests/unit/test_telegram_on_demand_concurrency.py`
    - **Property 11: The cooldown gate depends on outcome and elapsed time, not just recency**
    - **Validates: Requirements 6.3, 6.4, 6.6**
  - [x] 6.15 Write property test for Property 4: successful generation yields `drafted` and sends the Documents
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 4: Successful generation always yields `drafted` and sends the Documents, from either starting status**
    - **Validates: Requirements 2.5, 2.7, 9.1, 9.2**
  - [x] 6.16 Write property test for Property 14: any Generation_Failure is reported and demoted to `needs_human`
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 14: Any Generation_Failure is reported with a reason and demoted to `needs_human`, keeping prior Documents**
    - **Validates: Requirements 8.1, 8.4, 8.5, 8.6**
  - [x] 6.17 Write property test for Property 15: veto replies list every detected phrase
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 15: Veto violation replies list every detected phrase**
    - **Validates: Requirements 8.3**
  - [x] 6.18 Write property test for Property 16: the legacy "not yet uploaded" wording never appears for never-generated Documents
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 16: The legacy "not yet uploaded" wording never appears for documents that were never generated**
    - **Validates: Requirements 8.7**
  - [x] 6.19 Write property test for Property 17: a rejected validated-save transition is reported and logged
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 17: A rejected validated-save transition is reported as an internal error and logged**
    - **Validates: Requirements 9.3, 9.4**
  - [x] 6.20 Write property test for Property 20: secrets never reach a log record
    - Add to `tests/unit/test_telegram_on_demand_failures.py`
    - **Property 20: Secrets never reach a log record**
    - **Validates: Requirements 11.6**
  - [x] 6.21 Write example tests in `tests/unit/test_telegram_on_demand_examples.py`
    - Cover the `/start` help and command menu entries, Progress_Notice and queued wording, the no-`run_one_tailor` branch, the quota wording, the missing-file-in-storage wording, the reply fallback without `reply_to_message_id`, the cooldown default from config, and the INFO and ERROR log call sites using `caplog`
    - Cover the `cli.py` wrapper acquiring the same `tailor_lock` as `run_tailor`
    - _Requirements: 2.3, 3.3, 4.4, 5.4, 5.5, 6.5, 8.2, 8.8, 11.1, 11.2, 11.3, 11.4, 11.5_

- [x] 7. Update documentation
  - [x] 7.1 Document `/reintentar <id>`, on-demand generation from `viewdocs`, the Generation_Cooldown and the failure messages in `docs/GUIA_USUARIO.md`
    - _Requirements: 12.1_
  - [x] 7.2 Add the Requirement 11 log messages to the troubleshooting section of `docs/GUIA_USUARIO.md` and document the cooldown setting and its default in `docs/GUIA_CONFIGURACION.md`
    - _Requirements: 12.2, 12.3_
  - [x] 7.3 Extend the guide-consistency checks in `tests/unit/test_docs.py`
    - Assert the guides mention `/reintentar`, the cooldown setting name with its default, and the log messages
    - _Requirements: 12.1, 12.2, 12.3_

- [x] 8. Final checkpoint
  - Run the full test suite, ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Each property test runs at least 100 Hypothesis examples and carries a comment `Feature: telegram-on-demand-documents, Property N`.
- `TRANSITION_GRAPH` is not modified. The `needs_human` to `drafted` recovery goes only through `save_tailor_draft_validated`.
- Requirements 8.8 and 3.3 and the logging requirements are covered by example tests, not property tests, as decided in the design.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1"] },
    { "id": 1, "tasks": ["1.2", "2.2"] },
    { "id": 2, "tasks": ["3"] },
    { "id": 3, "tasks": ["4.1"] },
    { "id": 4, "tasks": ["4.2"] },
    { "id": 5, "tasks": ["4.3", "4.4", "4.5", "4.6", "4.7"] },
    { "id": 6, "tasks": ["5"] },
    { "id": 7, "tasks": ["6.1"] },
    { "id": 8, "tasks": ["6.2"] },
    { "id": 9, "tasks": ["6.3", "6.4", "7.1"] },
    { "id": 10, "tasks": ["6.5", "6.11", "6.15", "6.21", "7.2"] },
    { "id": 11, "tasks": ["6.6", "6.12", "6.16", "7.3"] },
    { "id": 12, "tasks": ["6.7", "6.13", "6.17"] },
    { "id": 13, "tasks": ["6.8", "6.14", "6.18"] },
    { "id": 14, "tasks": ["6.9", "6.19"] },
    { "id": 15, "tasks": ["6.10", "6.20"] },
    { "id": 16, "tasks": ["8"] }
  ]
}
```
