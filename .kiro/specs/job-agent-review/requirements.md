# Requirements Document

## Introduction

`job_agents_phase2.py` is a 3,170-line single-file Python multi-agent system that automates a job-search pipeline: it ingests job alerts from Gmail and RSS feeds, scores them against a master CV profile using Gemini LLMs, tailors CVs and cover letters per application, manages a SQLite state machine, generates PDF/HTML artefacts, drafts Gmail replies, and runs a Telegram bot with an APScheduler daemon. The system handles sensitive personal and professional data and executes partially autonomous actions on behalf of the user.

The goal of this spec is to identify and address the structural, testability, security, and observability weaknesses found during a code review using Software Design Document (SDD) and Test-Driven Development (TDD) principles, and to produce a prioritised improvement plan.

## Glossary

| Term | Definition |
|------|-----------|
| **System** | The `job_agents_phase2.py` Python multi-agent job-search pipeline |
| **GeminiBrain** | The LLM client wrapper class responsible for all Gemini API calls |
| **TrackerDB** | The SQLite persistence layer managing application state machine |
| **GoogleWorkspaceBridge** | The connector class for Gmail read/draft and Google Calendar free/busy |
| **TailorOutput** | The Pydantic model that represents a fully tailored CV and cover letter |
| **ScoutEvaluation** | The Pydantic model that represents a scored job evaluation |
| **Agent** | A logical pipeline stage (Scout, Tailor, Inbox, Prep, Apply, Status) |
| **dedup_hash** | A 24-character SHA-256 derived key used to prevent duplicate applications |
| **Veto phrase** | A banned expression that must never appear in generated CV text |
| **Brand color** | The hex colour used to style the PDF CV for a specific company |
| **State** | One of the 13 string values in `TrackerDB.VALID_STATES` |
| **Simulation mode** | Fallback execution path used when API keys or optional libraries are absent |
| **SDD** | Software Design Document — a structured specification of architecture and contracts |
| **TDD** | Test-Driven Development — writing tests before or alongside production code |

## Requirements

---

### Requirement 1: Modular Architecture

**User Story:** As a developer maintaining this system, I want the code split into well-defined modules with clear boundaries, so that each component can be developed, tested, and replaced independently.

#### Acceptance Criteria

1.1 THE System SHALL be decomposed into at least five separate Python modules: `config`, `models`, `db`, `llm_client`, and `agents`, each with a single primary responsibility.

1.2 THE System SHALL define all Pydantic schema classes in a dedicated `models` module that imports nothing from other internal modules.

1.3 THE System SHALL expose no module-level side effects (file creation, DB initialisation, logging configuration) during import; all side effects SHALL be deferred to explicit initialisation functions or class constructors.

1.4 THE System SHALL define constants (`DB_PATH`, `OUTPUT_DIR`, `GOOGLE_SCOPES`, etc.) in a single `config` module; no other module SHALL re-define them.

1.5 WHERE the system is split into modules, THE System SHALL provide a `__init__.py` for each package so that imports remain stable across refactors.

---

### Requirement 2: Dependency Injection and Testability

**User Story:** As a developer writing tests, I want all external dependencies (Gemini API, Gmail API, Calendar API, Playwright, SQLite) injected rather than hard-wired, so that every agent function can be unit-tested without network calls or file I/O.

#### Acceptance Criteria

2.1 THE System SHALL accept a `GeminiBrain` instance (or compatible interface) as a constructor argument in every agent class, rather than instantiating it internally.

2.2 THE System SHALL accept a `TrackerDB` instance (or compatible interface) as a constructor argument in every agent class, rather than constructing a singleton.

2.3 THE System SHALL accept a `GoogleWorkspaceBridge` instance (or compatible interface) as a constructor argument in every agent that uses Gmail or Calendar.

2.4 WHEN a dependency is absent (not injected), THE System SHALL raise a `ValueError` with a descriptive message rather than silently falling back to simulation mode inside business logic.

2.5 THE System SHALL define simulation/stub behaviour exclusively in test helpers or factory functions, not embedded in production `if not self.client:` branches scattered across method bodies.

---

### Requirement 3: Configuration Validation

**User Story:** As an operator deploying the system, I want the YAML configuration to be validated at startup, so that misconfiguration is caught early with actionable error messages.

#### Acceptance Criteria

3.1 WHEN the System starts, THE System SHALL validate `config.yaml` against a typed Pydantic schema (`AppConfig`) and raise a `ConfigurationError` listing all invalid fields if validation fails.

3.2 THE System SHALL validate that every agent `times` entry matches the pattern `HH:MM` and that `days` values are in `{mon, tue, wed, thu, fri, sat, sun}`.

3.3 IF `min_score` is not in the range [0, 100], THEN THE System SHALL raise a `ConfigurationError` with a message indicating the allowed range.

3.4 THE System SHALL validate that the `models.fast` and `models.reasoning` fields are non-empty strings.

3.5 THE System SHALL write a validated, normalised copy of the configuration back to `config.yaml` only when the file did not previously exist; existing user-authored files SHALL never be silently overwritten.

---

### Requirement 4: State Machine Integrity

**User Story:** As an operator, I want the application state machine to enforce legal transitions, so that an application can never move to an invalid or regressive state without explicit human approval.

#### Acceptance Criteria

4.1 THE System SHALL define a directed acyclic transition graph for `TrackerDB.VALID_STATES` and reject any `update_status` call that violates the graph with a `StateTransitionError`.

4.2 WHEN `update_status` is called with an unknown status string, THE System SHALL raise a `ValueError` (current behaviour is correct and SHALL be preserved).

4.3 THE System SHALL log a `WARNING` with the application ID, previous state, and attempted state whenever a transition is blocked.

4.4 THE System SHALL provide a `get_transition_history(app_id)` method on `TrackerDB` that returns all recorded status changes with timestamps, enabling audit.

4.5 WHILE an application is in state `needs_human`, THE System SHALL not apply any automated status transition until a human explicitly approves via Telegram or CLI.

---

### Requirement 5: Secure Handling of Sensitive Data

**User Story:** As the user whose personal data is processed, I want the system to never log, persist, or transmit sensitive fields (email body content, Gmail auth tokens, personal identifiers) in plain text to non-secure sinks.

#### Acceptance Criteria

5.1 THE System SHALL never write Gmail OAuth tokens to `token.json` without file permissions set to `0o600` (owner read/write only).

5.2 THE System SHALL sanitise and truncate email bodies before writing them to `raw_description` in SQLite, applying `wrap_untrusted_text` with a configurable `max_chars` limit (default 14 000).

5.3 IF a field detected in an application form matches any of the patterns `dni`, `pasaporte`, `passport`, `cbu`, `cuenta bancaria`, or `salary`, THEN THE System SHALL set `needs_human: true` and SHALL NOT auto-fill that field. List of terms must be configurable.

5.4 THE System SHALL never log API keys, OAuth tokens, or private email body content at `INFO` level or above; only redacted summaries SHALL appear in logs.

5.5 WHERE `brand_color` is extracted from an untrusted LLM response, THE System SHALL validate it against `_normalize_hex_color` before persisting or applying it.

---

### Requirement 6: Error Handling and Resilience

**User Story:** As an operator running the daemon 24/7, I want every agent stage to handle errors gracefully so that one failure does not crash the entire pipeline or lose unprocessed jobs.

#### Acceptance Criteria

6.1 WHEN a Gemini API call raises an exception after all retries are exhausted, THE System SHALL log the error, mark the affected application as `needs_human`, and continue processing the remaining items in the batch.

6.2 WHEN `TrackerDB._init_schema` encounters a database corruption or locked-file error, THE System SHALL raise a `DatabaseError` and log the path, rather than silently continuing with a broken schema.

6.3 IF WeasyPrint fails to render a PDF, THEN THE System SHALL save the HTML artefact, update the application record with the HTML path, and notify the user via Telegram before continuing.

6.4 THE System SHALL wrap every APScheduler job callback in a try/except that catches all exceptions, logs them with the agent name and timestamp, and does not propagate to the scheduler.

6.5 WHEN Playwright fails to load a job application page, THE System SHALL mark the application `needs_human` with a note containing the exception type and URL.

---

### Requirement 7: Observability and Structured Logging

**User Story:** As an operator, I want structured, queryable logs, so that I can diagnose failures, track agent performance, and audit automated actions after the fact.

#### Acceptance Criteria

7.1 THE System SHALL emit log records as JSON (using `python-json-logger` or equivalent) in production mode (`--mode daemon` and `--mode once`), and as the current human-readable format in development modes (`--mode demo`, `--mode backtest`).

7.2 WHEN any agent produces a decision (scout score, tailor draft, inbox classification), THE System SHALL log a structured record containing: `agent`, `app_id`, `company`, `role_title`, `decision`, `score` (if applicable), and `timestamp`.

7.3 THE System SHALL expose a `get_funnel_counts()` result in every Status agent run and include it in the Telegram status message.

7.4 IF any agent stage takes longer than a configurable `agent_timeout_seconds` (default 120), THEN THE System SHALL log a `WARNING` with agent name and elapsed time.

7.5 THE System SHALL write a rotating log file (max 50 MB, 3 backups) alongside `daemon.log` using `RotatingFileHandler`.

---

### Requirement 8: Test Coverage

**User Story:** As a developer, I want a comprehensive test suite covering critical paths, so that regressions are caught before deployment.

#### Acceptance Criteria

8.1 THE System SHALL include a `tests/` directory with a `pytest` test suite covering at least the following units: `TrackerDB` CRUD operations, `dedup_hash` computation, `validate_no_veto_phrases`, `_normalize_hex_color`, `sanitize_ats_text`, and `wrap_untrusted_text`.

8.2 THE System SHALL include at least one integration test per agent (Scout, Tailor, Inbox, Prep, Apply, Status) that uses a mock `GeminiBrain` returning a fixed `ScoutEvaluation` / `TailorOutput` / etc., and asserts the correct state transition in `TrackerDB`.

8.3 THE System SHALL include property-based tests (using `hypothesis`) for `dedup_hash` verifying that identical `(company, role_title, url)` inputs always produce the same hash, and that distinct inputs produce distinct hashes with high probability.

8.4 IF a veto phrase appears in any generated text field, THEN `validate_no_veto_phrases` SHALL return a non-empty list; THE System SHALL have a test that asserts this invariant for all phrases in `cv_master.veto_phrases`.

8.5 THE System SHALL achieve ≥ 80% line coverage on `TrackerDB` and `GeminiBrain` (simulation-mode paths) as measured by `pytest-cov`.

---

### Requirement 9: CV Rendering Quality and ATS Safety

**User Story:** As the job applicant, I want every generated CV to be free of ATS-hostile characters and to respect the two-page limit, so that my applications are not rejected by automated screening.

#### Acceptance Criteria

9.1 THE System SHALL apply `sanitize_ats_text` to every string field in `TailorOutput` before rendering HTML or PDF.

9.2 WHEN `max_pages` is set to 2, THE System SHALL assert that the rendered HTML does not exceed a configurable page-height threshold (default: 2 × 297 mm at 96 dpi = 2 × 1122 px) and log a WARNING if it does.

9.3 THE System SHALL validate `brand_color_hex` from `TailorOutput` using `_normalize_hex_color` before injecting it into CSS; invalid values SHALL fall back to `DEFAULT_BRAND_COLOR` without raising an exception.

9.4 IF `validate_no_veto_phrases` returns a non-empty list after tailoring, THEN THE System SHALL retry the `tailor_cv` call once with an explicit instruction to remove the violations, and SHALL mark the application `needs_human` if violations persist after the retry.

9.5 THE System SHALL save both the HTML and PDF paths in `TrackerDB` so that the HTML is always available as a fallback when WeasyPrint is unavailable.

---

### Requirement 10: CLI and Daemon Operations

**User Story:** As an operator, I want clear CLI modes with safe defaults and explicit confirmation for destructive or autonomous actions, so that accidental runs do not cause unintended side effects.

#### Acceptance Criteria

10.1 THE System SHALL require the `GEMINI_API_KEY` environment variable to be set when `--mode once` or `--mode daemon` is invoked, and SHALL exit with a non-zero code and a clear error message if it is absent.

10.2 WHEN `--mode backtest` is run, THE System SHALL print a summary table of scores and decisions without writing any new rows to `TrackerDB`.

10.3 THE System SHALL accept a `--dry-run` flag for `--mode once` that executes all agent logic and logs decisions but makes no writes to `TrackerDB`, Gmail, or the filesystem.

10.4 WHEN `--mode daemon` is started, THE System SHALL log the scheduled run times for every enabled agent at `INFO` level before entering the event loop.

10.5 THE System SHALL provide a `--reset-db` flag that prompts for confirmation before dropping and re-creating the database schema, preventing accidental data loss.
