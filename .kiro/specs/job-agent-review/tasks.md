# Implementation Plan: Job Agent SDD/TDD Refactor

## Overview

This plan refactors the 3,170-line monolith `job_agents_phase2.py` into a testable, modular package. It follows a wave-based execution order: foundation first, then core modules, then persistence and LLM client, then agents, then CLI and observability, and finally the test suite.

## Tasks

- [x] 1.1 Create `src/jobnews/` directory with `__init__.py` and configure `src/` as the Python source root in `pyproject.toml` or `setup.cfg`.
  _Requirements: 1.1, 1.5_

- [x] 1.2 Create empty module stubs: `config.py`, `models.py`, `db.py`, `llm_client.py`, `google_workspace.py`, `renderer.py`, `security.py`, `logging_setup.py`, `cli.py`, and `agents/__init__.py`.
  _Requirements: 1.1_

- [x] 1.3 Add `pytest`, `pytest-cov`, `hypothesis`, and `python-json-logger` to development dependencies.
  _Requirements: 8.1, 8.3, 7.1_

- [x] 2.1 Move all Pydantic schema classes (`ExtractedJobPosting`, `ScoutEvaluation`, `TailorOutput`, `InboxClassification`, `PrepDossierOutput`, `ApplyFormPlan`, `BatchScoutEvaluationResponse`, etc.) to `models.py` with no imports from other internal modules.
  _Requirements: 1.2_

- [x] 2.2 Add `ConfigurationError` and `StateTransitionError` exception classes to `models.py`.
  _Requirements: 3.1, 4.1_

- [x] 3.1 Move all path constants (`DB_PATH`, `OUTPUT_DIR`, `GOOGLE_SCOPES`, `DEFAULT_BRAND_COLOR`, etc.) to `config.py`.
  _Requirements: 1.4_

- [x] 3.2 Implement `AppConfig`, `AgentSchedule`, and `ModelsConfig` Pydantic models in `config.py` with field validators for `times` (HH:MM), `days`, and `min_score` range.
  _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 3.3 Implement `load_config(path)` that validates against `AppConfig`, raises `ConfigurationError` on failure, and never overwrites an existing file.
  _Requirements: 3.5_

- [x] 4.1 Move `wrap_untrusted_text`, `validate_no_veto_phrases`, and `_normalize_hex_color` to `security.py`.
  _Requirements: 1.1, 5.2, 5.5_

- [x] 5.1 Implement `configure_logging(mode)` in `logging_setup.py` selecting JSON formatter for `once`/`daemon` modes and human-readable formatter for `demo`/`backtest` modes.
  _Requirements: 7.1_

- [x] 5.2 Add `RotatingFileHandler` (10 MB, 3 backups) for `daemon.log` inside `configure_logging`.
  _Requirements: 7.5_

- [x] 6.1 Move `TrackerDB` to `db.py`; remove module-level side effects (no DB creation on import).
  _Requirements: 1.3, 4.1_

- [x] 6.2 Add `TRANSITION_GRAPH` dict and enforce it in `update_status`, raising `StateTransitionError` and logging a `WARNING` on blocked transitions.
  _Requirements: 4.1, 4.3_

- [x] 6.3 Add `status_history` table migration in `_init_schema`; implement `get_transition_history(app_id)`.
  _Requirements: 4.4_

- [x] 6.4 Raise `DatabaseError` (a `RuntimeError` subclass) in `_init_schema` on SQLite errors, logging the DB path.
  _Requirements: 6.2_

- [x] 6.5 Enforce `token.json` file permissions to `0o600` after writing OAuth credentials in `GoogleWorkspaceBridge._authenticate`.
  _Requirements: 5.1_

- [x] 7.1 Move `GeminiBrain` to `llm_client.py`; remove module-level side effects.
  _Requirements: 1.3_

- [x] 7.2 Extract all `if not self.client:` simulation branches into `StubGeminiBrain` subclass; implement `make_gemini_brain(config, *, simulate)` factory.
  _Requirements: 2.4, 2.5_

- [x] 7.3 Add structured `logging.info` after every agent decision (agent name, app_id, company, role_title, decision, score).
  _Requirements: 7.2_

- [x] 7.4 Catch exhausted-retry exceptions in each `evaluate_jobs_batch`, `tailor_cv`, and other public methods; return a safe default output and log rather than re-raising.
  _Requirements: 6.1_

- [x] 8.1 Implement `BaseAgent` in `agents/base.py` with injected `db`, `brain`, `cv_master`, and `config` constructor parameters.
  _Requirements: 2.1, 2.2, 2.3_

- [x] 8.2 Create `agents/scout.py` extending `BaseAgent`; move Scout pipeline logic from `job_agents_phase2.py`.
  _Requirements: 1.1, 2.1_

- [x] 8.3 Create `agents/tailor.py` extending `BaseAgent`; move Tailor logic including veto-phrase retry and HTML+PDF path persistence.
  _Requirements: 9.4, 9.5_

- [x] 8.4 Create `agents/inbox.py` extending `BaseAgent`; inject `GoogleWorkspaceBridge` as a constructor parameter.
  _Requirements: 2.3_

- [x] 8.5 Create `agents/prep.py`, `agents/apply.py`, and `agents/status.py` extending `BaseAgent`.
  _Requirements: 1.1_

- [x] 8.6 Wrap every APScheduler job callback in `agents/*.py` with try/except; log exception with agent name and timestamp without re-raising to the scheduler.
  _Requirements: 6.4_

- [x] 9.1 Move `render_executive_cv_pdf`, `sanitize_ats_text`, and `_build_font_css` to `renderer.py`.
  _Requirements: 1.1_

- [x] 9.2 Apply `sanitize_ats_text` to all `TailorOutput` string fields before rendering HTML or PDF.
  _Requirements: 9.1_

- [x] 9.3 Add page-height assertion post-render; log a `WARNING` when the HTML exceeds 2 × 1122 px.
  _Requirements: 9.2_

- [x] 9.4 Persist the HTML output path in `TrackerDB` alongside the PDF path so WeasyPrint failure falls back to HTML gracefully.
  _Requirements: 9.5, 6.3_

- [x] 10.1 Implement `cli.py` with `argparse`, wiring all dependencies (config, db, brain, workspace bridge) through constructor injection.
  _Requirements: 2.1, 2.2, 2.3_

- [x] 10.2 Enforce `GEMINI_API_KEY` check for `--mode once` and `--mode daemon`; exit with code 1 and clear message if absent.
  _Requirements: 10.1_

- [x] 10.3 Implement `--dry-run` flag: execute agent logic, log decisions, make no writes to DB, Gmail, or filesystem.
  _Requirements: 10.3_

- [x] 10.4 Implement `--reset-db` with explicit y/n confirmation prompt before schema drop.
  _Requirements: 10.5_

- [x] 10.5 Log scheduled run times for every enabled agent at `INFO` level before entering the daemon event loop.
  _Requirements: 10.4_

- [x] 10.6 Make `--mode backtest` print a summary table (company, role, score, decision) without writing to `TrackerDB`.
  _Requirements: 10.2_

- [x] 11.1 Wrap each `agent.run()` call with an elapsed-time check; log a `WARNING` if it exceeds `agent_timeout_seconds` from config (default 120).
  _Requirements: 7.4_

- [x] 12.1 Write `tests/unit/test_db.py` covering `TrackerDB` CRUD, the dedup hash (`TrackerDB.compute_hash`), legal/illegal state transitions, and `get_transition_history`.
  _Requirements: 8.1, 4.1, 4.4_

- [x] 12.2 Write `tests/unit/test_security.py` covering `validate_no_veto_phrases` (all veto phrases), `_normalize_hex_color`, `sanitize_ats_text`, and `wrap_untrusted_text`.
  _Requirements: 8.1, 8.4_

- [x] 12.3 Write `tests/unit/test_config.py` covering `AppConfig` validation for invalid `times`, `days`, out-of-range `min_score`, and missing `models` fields.
  _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 13.1 Write `tests/integration/test_scout_agent.py` using `StubGeminiBrain` and a temporary-file DB (`tmp_path`; `TrackerDB` opens a new connection per call, so `:memory:` does not work); assert `found` or `ignored` state is set correctly.
  _Requirements: 8.2_

- [x] 13.2 Write `tests/integration/test_tailor_agent.py` asserting `drafted` state, artefact paths, and veto-phrase retry triggered when stub returns a violation.
  _Requirements: 8.2, 9.4_

- [x] 13.3 Write `tests/integration/test_inbox_agent.py` asserting an interview email moves an `applied` application to `interview` (passing through `replied`, as `TRANSITION_GRAPH` has no direct `applied` → `interview` edge; both transitions appear in `status_history`) and that a Gmail draft is created.
  _Requirements: 8.2_

- [x] 13.4 Write `tests/integration/test_apply_agent.py` using a Playwright mock; assert `needs_human` on sensitive field detection. (optional)
  _Requirements: 8.2, 5.3_

- [x] 14.1 Write `tests/property/test_dedup_hash.py` with `hypothesis` asserting idempotence (Property 1) and collision resistance (Property 2). Minimum 100 iterations.
  _Requirements: 8.3_

- [x] 14.2 Write `tests/property/test_security.py` with `hypothesis` asserting `sanitize_ats_text` Latin-1 bound (Property 3), `_normalize_hex_color` total function (Property 4), and `wrap_untrusted_text` bounded output (Property 5). Minimum 100 iterations each.
  _Requirements: 8.3_

- [x] 15.1 Add `pytest.ini` or `pyproject.toml` section configuring `pytest-cov` with `--cov-fail-under=80` for `db.py` and `llm_client.py`. (optional)
  _Requirements: 8.5_

- [x] 16.1 Fix the `TrackerDB.compute_hash` collision: fields are joined with an unescaped `|`, so `('a|b','c','u')` and `('a','b|c','u')` hash the same. Use an unambiguous encoding (for example `json.dumps([company_norm, role_norm, url_norm])`) while keeping the existing normalisation and the 24-character SHA-256 output.
  _Requirements: 8.3_

- [x] 16.2 Add an idempotent rehash migration for existing rows, since 16.1 changes every stored `dedup_hash`. Back up the DB file before migrating, recompute `dedup_hash` for all `applications` rows in one transaction, guard it with `PRAGMA user_version` so it runs once, and resolve any rows that collide after rehashing (keep the oldest, log the rest at `WARNING`). Run it from `_init_schema`, never on import, and skip it in `--dry-run`.
  _Requirements: 8.3, 6.2_

- [x] 16.3 Add tests for the migration and extend `tests/property/test_dedup_hash.py` with a `|`-biased strategy and pinned `@example` cases for the collision in 16.1; add a migration test in `tests/unit/test_db.py` (old-style hashes are rewritten, the backup file exists, a second run changes nothing).
  _Requirements: 8.1, 8.3_

- [x] 16.4 Declare runtime dependencies in `pyproject.toml` under `[project].dependencies` (at least `pydantic`, `pyyaml`, `tenacity`, `google-genai`, `google-api-python-client`, `google-auth-oauthlib`, `weasyprint`, `apscheduler`, `playwright`), based on the imports actually used in `src/jobnews/`. Check the list against the installed versions in `.venv`.
  _Requirements: 1.1_

- [x] 16.5 Add `src/jobnews/__main__.py` so `python -m jobnews` runs `cli.main()` and exits with its return code; add a test that `python -m jobnews --help` exits with code 0.
  _Requirements: 10.1_

- [x] 16.6 Replace the duplicated code in `job_agents_phase2.py` with a thin entry point that delegates to `jobnews.cli.main`, once the new package has been checked against the old behaviour (`--mode demo` with `--simulate`). Keep the original file as `job_agents_phase2.py.bak` or in version control before removing code.
  _Requirements: 1.1_

- [x] 16.7 Bring `jobnews.cli` to parity with `job_agents_phase2.py` before 16.6: add `--mode login` (open Chromium with the persistent profile in `BROWSER_PROFILE_DIR` for a manual LinkedIn login), `--max-emails N` (default 25) and `--enrich-top N` for backtest (Playwright reads the full description of the top N jobs), write the ranked backtest report file and print its path (skipped in `--dry-run`), and make `once` run agents in the old order (scout, tailor, apply, inbox, prep) and print the status report at the end. Add tests for each.
  _Requirements: 10.1, 10.2_

- [x] 16.8 Port the Telegram control plane from `job_agents_phase2.py` (`TelegramControlPlane`, around lines 2743-3097) into the package (e.g. `src/jobnews/telegram_bot.py`) with constructor injection: the inline Approve, Discard and Submit buttons (routing every status change through `TrackerDB.update_status` and `TRANSITION_GRAPH`, catching `StateTransitionError`), the `/status`, `/revisar`, `/postular` and `/entrevistas` commands, the `TELEGRAM_CHAT_ID` authorization check, and the alerts the old daemon sent. Start it from `--mode daemon` alongside the scheduler when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set (log a warning and run without it otherwise); send nothing in `--dry-run`. Set the `httpx`, `httpcore` and `telegram` loggers to `WARNING` in `configure_logging` so bot tokens in request URLs never reach the logs. Add `python-telegram-bot` to `[project].dependencies`. Add tests with a fake Telegram client (no network).
  _Requirements: 4.1, 5.1, 10.1_

- [x] 16.9 Match the old daemon's schedule in `--mode daemon` (`job_agents_phase2.py` around lines 3060-3081): run Apply on a fixed interval (default every 15 minutes, configurable via an optional `apply_interval_minutes` setting), run Prep right after each Inbox run, and run Tailor right after each Scout run, so that agents without their own entry in `config.yaml` (currently `apply` and `prep`) still run. Avoid running an agent twice when it also has its own cron entry, prevent overlapping runs of the same agent, include these jobs in the schedule log from 10.5, and add tests.
  _Requirements: 10.4, 6.4_

- [x] 16.10 Replace the old setup guide `gu_a_de_puesta_en_marcha_celular_pc.md` with a new `GUIA_PUESTA_EN_MARCHA.md` (Spanish, same voseo tone) that matches the current code: `pip install -e .`, `python -m jobnews` as the entry point (the `job_agents_phase2.py` shim still works), all modes and flags, the first-run `tracker.db` hash migration and its backup, and the Telegram commands and buttons. Add a section with numbered steps to revoke the Telegram bot token in @BotFather, update `TELEGRAM_BOT_TOKEN` where it is stored, restart and verify the daemon, and clean up anything holding the old token. Use placeholders for all secrets. Delete the old guide only after the new one is written and checked, and update any references to it.
  _Requirements: 5.1, 10.1_

## Notes

- Tasks 1.1–5.2 can be executed in a single session as they create new files and do not touch the existing monolith.
- Tasks 6.1–7.4 extract code from `job_agents_phase2.py`; keep the original file runnable until task 10.1 wires the new CLI.
- Property tests in 14.1–14.2 map one-to-one to the five design correctness properties.
- Optional tasks (marked `*`) are independent improvements that do not block the core pipeline.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3"] },
    { "id": 1, "tasks": ["2.1", "2.2", "3.1", "3.2", "3.3", "4.1", "5.1", "5.2"] },
    { "id": 2, "tasks": ["6.1", "6.2", "6.3", "6.4", "6.5", "7.1", "7.2", "7.3", "7.4"] },
    { "id": 3, "tasks": ["8.1", "8.2", "8.3", "8.4", "8.5", "8.6", "9.1", "9.2", "9.3", "9.4", "12.1", "12.2", "12.3"] },
    { "id": 4, "tasks": ["10.1", "10.2", "10.3", "10.4", "10.5", "10.6", "11.1", "13.1", "13.2", "13.3", "13.4", "14.1", "14.2"] },
    { "id": 5, "tasks": ["15.1", "16.1", "16.4", "16.5"] },
    { "id": 6, "tasks": ["16.2"] },
    { "id": 7, "tasks": ["16.3", "16.7"] },
    { "id": 8, "tasks": ["16.8", "16.9"] },
    { "id": 9, "tasks": ["16.6"] },
    { "id": 10, "tasks": ["16.10"] }
  ]
}
```
