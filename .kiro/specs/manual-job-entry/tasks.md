# Implementation Plan: Manual Job Entry

## Overview

Implementation language: Python (existing `jobnews` package, `pytest` and `hypothesis`). Work order: validation module, DB layer, service, Sync API and remote client, Telegram, CLI, then integration tests and docs.

## Tasks

- [x] 1. Create the validation module
  - [x] 1.1 Create `src/jobnews/manual_entry.py` with `ManualJobInput`, `ManualEntryError`, `ManualEntryResult`, `DuplicateJobError` and `normalise_input`
    - Strip company, role title and URL; require non-blank company, role title and description
    - Accept URL only when empty or `http`/`https` with a host
    - Accept brand color only when empty or a strict valid hex color
    - `ManualEntryError` carries the offending `field` name
    - _Requirements: 2.1, 2.2, 2.3, 2.5_
  - [x] 1.2 Write property test for normalisation
    - **Property 3: Normalisation trims and is idempotent**
    - **Validates: Requirements 2.5**
    - File: `tests/property/test_manual_entry_normalise.py`

- [x] 2. Extend the tracker DB
  - [x] 2.1 Add `TrackerDB.insert_manual_job` and `TrackerDB.find_by_hash` in `src/jobnews/db.py`
    - Single transaction inserting the `found` row (`source='manual'`, `enrichment_state` null) and one `status_history` row (`from_status=''`, note `manual entry`)
    - Leave `scout_score`, `scout_reasons_json` and `red_flags_json` null (the columns are nullable)
    - Return `None` on an existing `dedup_hash`, including when the `UNIQUE` constraint fires in a race
    - Roll back fully if either insert fails
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.1, 7.3_
  - [x] 2.2 Update `get_tailor_candidates` so manual rows come first and are not counted against `limit`
    - Keep the existing enrichment-timeout eligibility check
    - Non-manual rows keep the current score order and `limit`
    - Order manual rows by `id` ascending; `get_by_status` already sorts null scores last in `DESC` order on SQLite, so confirm it does not hide manual rows from other agents' queries
    - `TailorAgent.run` needs no change because it already passes `max_daily_drafts` as `limit`; confirm this with the test in 2.3
    - _Requirements: 4.2, 4.3_
  - [x] 2.3 Write property test for Tailor candidate selection
    - **Property 5: Tailor selection puts manual jobs first and uncapped**
    - **Validates: Requirements 4.2, 4.3**
    - File: `tests/property/test_tailor_candidates_manual.py`
  - [x] 2.4 Write unit test for atomic creation
    - Force a failure on the `status_history` insert and assert no `applications` row remains
    - _Requirements: 7.3_

- [x] 3. Implement the Manual Entry service
  - [x] 3.1 Implement `add_manual_job(db, raw)` in `src/jobnews/manual_entry.py`
    - Normalise, call `db.insert_manual_job`, and on `None` or `DuplicateJobError` return `created=False` with the existing id and status from `find_by_hash` or the error
    - Must not import or call Scout or the brain
    - _Requirements: 1.1, 1.6, 1.8, 2.4, 3.1, 3.2, 3.3_
  - [x] 3.2 Write property test for the created row shape
    - **Property 1: Created application has the manual shape**
    - **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7**
    - File: `tests/property/test_manual_entry_create.py`
  - [x] 3.3 Write property test for rejected input
    - **Property 2: Invalid input is rejected and leaves the DB unchanged**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4**
    - File: `tests/property/test_manual_entry_reject.py`
  - [x] 3.4 Write property test for duplicates
    - **Property 4: Duplicates are detected and change nothing**
    - **Validates: Requirements 3.1, 3.2, 3.3**
    - File: `tests/property/test_manual_entry_dedup.py`

- [x] 4. Checkpoint: local pipeline entry works
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Add the remote path for the worker role
  - [x] 5.1 Add `POST /applications/manual` to `src/jobnews/sync_api.py`
    - Re-run `normalise_input` server side
    - 201 `{id, status}` on creation, 409 `{detail: {id, status}}` on duplicate, 422 with `field: reason` on validation errors
    - _Requirements: 7.1, 7.3_
  - [x] 5.2 Add `RemoteTrackerDB.insert_manual_job` and `find_by_hash` handling in `src/jobnews/remote_db.py`
    - Map 201 to the new id, 409 to `DuplicateJobError`, 422 to `ManualEntryError`, transport failure to `SyncUnavailableError`
    - Make `ReadOnlyRemoteTrackerDB.insert_manual_job` raise `DryRunWriteError`
    - _Requirements: 7.1, 7.2_
  - [x] 5.3 Write unit tests for the endpoint and remote client
    - Starlette test client for 201, 409, 422; fake transport raising a connection error produces a failure, never success
    - _Requirements: 7.1, 7.2_

- [x] 6. Add the Telegram `/agregar` command
  - [x] 6.1 Add `AGREGAR_HELP`, `parse_agregar_text` and `format_agregar_message` to `src/jobnews/telegram_bot.py`
    - Accent- and case-insensitive keys `Empresa`, `Rol`, `URL`, `Color`, `Descripcion`
    - Description is the text after the `Descripcion:` key through the end of the message
    - Raise `ManualEntryError` naming the missing field
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  - [x] 6.2 Write property test for the parse/format round trip
    - **Property 6: Telegram message round trip**
    - **Validates: Requirements 6.1, 6.4, 6.5**
    - File: `tests/property/test_agregar_roundtrip.py`
  - [x] 6.3 Add `cmd_agregar`, register `CommandHandler("agregar", ...)`, and add the optional `run_tailor` constructor argument
    - Silent ignore for unauthorized chats
    - Empty input replies with `AGREGAR_HELP` and creates nothing
    - Missing field replies with the field name and the help text
    - Success replies with the id and status `found`, then starts `run_tailor()` as a background task
    - Duplicate or rejection replies with the reason; `run_tailor` is not called
    - Run `add_manual_job` through `asyncio.to_thread`
    - _Requirements: 6.1, 6.2, 6.3, 6.6, 6.7, 6.8, 6.9_
  - [x] 6.4 Fix the draft card for manual jobs in `send_draft_card` (`src/jobnews/telegram_bot.py`)
    - Show `Origen: manual` instead of `Score: None/100` when `scout_score` is null
    - Keep the existing card for scouted jobs unchanged
    - Handle null `scout_reasons_json` without error (already guarded by `or "[]"`; add a regression test)
    - _Requirements: 4.4, 4.5_
  - [x] 6.5 Write property test for unauthorized chats
    - **Property 7: Unauthorized chats never create applications**
    - **Validates: Requirements 6.9**
    - File: `tests/property/test_agregar_auth.py`
  - [x] 6.6 Write unit tests for `cmd_agregar` replies and the manual draft card
    - Help on empty input, missing-field reply, success reply, duplicate reply, `run_tailor` called once only on creation
    - Draft card for a manual job shows the origin and no `None`
    - _Requirements: 4.4, 6.2, 6.3, 6.6, 6.7, 6.8_

- [x] 7. Add the CLI entry point and daemon wiring
  - [x] 7.1 Add mode `add` and options `--company`, `--title`, `--url`, `--description`, `--description-file` (`-` for stdin), `--brand-color`, `--tailor-now` in `src/jobnews/cli.py`
    - `--description` and `--description-file` are mutually exclusive and one is required
    - Without `--tailor-now`, do not require `GEMINI_API_KEY` and do not build the brain
    - Print the id and exit 0 on creation; print the reason and exit 1 on rejection, duplicate or unreachable DB
    - With `--dry-run`, use the `DryRunTrackerDB` copy so nothing real is written
    - With `--tailor-now`, run the Tailor agent; under the worker role, print that Tailor runs in the cloud and exit 0
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 7.1, 7.2_
  - [x] 7.2 Pass `run_tailor` to the control plane in `run_daemon` and `setup_telegram`
    - Use the scheduler's `agent_locks["tailor"]` so a manual trigger never overlaps a scheduled run
    - _Requirements: 6.7_
  - [x] 7.3 Write unit tests for the CLI
    - Inline description, file, stdin, mutually exclusive options, exit codes for success, rejection and duplicate, dry-run leaves the DB file byte-identical, `--tailor-now` calls Tailor
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7_

- [x] 8. Checkpoint: all entry points work
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Integration tests and documentation
  - [x] 9.1 Write integration test for the full flow with the stub brain
    - Add a manual job, run Tailor, assert status `drafted`, a `draft_ready` notification, then an `approved` transition succeeds
    - Add a scouted `found` row and assert both are processed, with the manual one first
    - _Requirements: 4.1, 4.4, 4.5_
  - [x] 9.2 Document the feature in `README.md` and `GUIA_PUESTA_EN_MARCHA.md`
    - Telegram `/agregar` format with the example, CLI usage, and the note that worker-role jobs are tailored by the cloud process
    - _Requirements: 5.1, 6.2_

## Notes

- Tasks marked with `*` are optional tests and can be skipped for a faster first version.
- Each property test uses `hypothesis` with at least 100 examples and cites its design property number.
- `scout_score` is nullable in the schema, so manual rows store null and no migration is needed.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2", "2.1", "2.2"] },
  { "id": 2, "tasks": ["2.3", "2.4", "3.1", "5.1", "6.1"] },
  { "id": 3, "tasks": ["3.2", "3.3", "3.4", "5.2", "6.2", "6.3"] },
  { "id": 4, "tasks": ["4", "5.3", "6.4", "6.5", "7.1"] },
  { "id": 5, "tasks": ["6.6", "7.2", "7.3"] },
  { "id": 6, "tasks": ["8", "9.1", "9.2"] }
]
}
```
