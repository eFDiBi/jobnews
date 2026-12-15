# Implementation Plan: Cloud Hybrid Deployment

## Overview

Implementation language: Python 3.12 (existing codebase under `src/jobnews/`, tests under `tests/`, Hypothesis for property tests). Work proceeds from foundations (roles, database) to cloud behavior, the Sync API, the Mac worker, security and health, backups, and deployment artifacts. The default `standalone` role must keep behaving exactly as today.

## Tasks

- [x] 1. Foundations: roles, configuration and database
  - [x] 1.1 Add roles and configuration options
    - Create `roles.py` with `Role` enum and `resolve_role(cli_flag, env, cfg_role)` using precedence flag, `JOBNEWS_ROLE`, `config.yaml`, then `standalone`
    - Add `--role` flag and new modes `worker`, `backup` and `restore` to `cli.py` argument parsing
    - Add `JOBNEWS_DATA_DIR` and `JOBNEWS_SECRETS_DIR` overrides in `config.py`, with unchanged defaults
    - Add optional `AppConfig` fields: `role`, `enrichment_timeout_hours`, `enrichment_interval_minutes`, `enrichment_max_per_run`, `backup_keep`, `sync_url`, `cost_ceiling_usd`
    - Ensure the `worker` role never builds the Telegram bot
    - _Requirements: 2.6, 2.7, 10.1_
  - [x] 1.2 Extend `TrackerDB` for enrichment and concurrency safety
    - Open SQLite in WAL mode with `busy_timeout=5000`
    - Add nullable columns `enrichment_state`, `enriched_at`, `enrichment_json` via the existing `ALTER TABLE` migration pattern
    - Add `enrichment_state` parameter to `insert_scouted_job`
    - Add `get_pending_enrichment`, `save_enrichment` and `get_tailor_candidates`, plus the pure function `tailor_eligible`
    - Add `expected_status` compare-and-set to `update_status` and a `StaleStatusError`
    - Keep `TRANSITION_GRAPH` unchanged
    - _Requirements: 3.6, 10.2, 11.1, 11.3, 11.4, 11.5, 11.6_
  - [ ]* 1.3 Write property test for Tailor eligibility
    - **Property 18: Tailor eligibility respects the enrichment timeout**
    - **Validates: Requirements 11.5, 11.6**

- [x] 2. Cloud role behavior
  - [x] 2.1 Wire the cloud role into agents and scheduler
    - Register Scout, Tailor, Inbox, Prep and Status (no Apply) for the `cloud` role, plus Telegram
    - Pass `enrich=False` to `ScoutAgent` in cloud role, log that enrichment was deferred, and store accepted jobs with `enrichment_state='pending'`
    - Guard every browser launch site so the cloud role never calls `launch_persistent_context`
    - Ensure the Scout cron trigger honors configured times (such as 08:00) in the configured time zone
    - _Requirements: 1.1, 1.2, 2.1, 2.2, 2.3, 2.4, 2.5, 11.1, 11.9, 11.15_
  - [ ]* 2.2 Write property test for no browser in cloud role
    - **Property 1: Cloud role never launches the persistent browser**
    - **Validates: Requirements 2.1**
  - [ ]* 2.3 Write property test for cloud Scout pending marking
    - **Property 15: Cloud Scout marks accepted jobs pending**
    - **Validates: Requirements 11.1, 11.8**
  - [x] 2.4 Make Tailor honor the enrichment gate
    - Use `get_tailor_candidates` instead of `get_by_status("found")`
    - Set `enrichment_state='skipped'` when processing a `pending` application at or past the timeout
    - _Requirements: 11.5, 11.6_

- [x] 3. Checkpoint - ensure all tests pass
  - Run the full existing suite in `standalone` role and the new tests; ask the user if questions arise.

- [x] 4. Sync API
  - [x] 4.1 Implement `sync_api.py`
    - FastAPI app with routes for applications, pending enrichment, transitions, enrichment, ready-to-submit, files, heartbeat, notify, and allow-listed state keys
    - Bearer token check with `hmac.compare_digest`; bind address from `SYNC_BIND`
    - File routes accept only names matching `^[A-Za-z0-9._-]{1,200}$`, cap uploads at 25 MB, and resolve inside `OUTPUT_DIR`
    - Map `StaleStatusError` to 409 and illegal transitions to 422
    - Start uvicorn as a task inside the Cloud_Daemon
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_
  - [x] 4.2 Add the artifact path resolver
    - Implement `artifact_path(stored)` resolving to `OUTPUT_DIR / Path(stored).name`
    - Use it in `telegram_bot.py` when sending screenshots and PDFs
    - _Requirements: 3.2, 3.5_
  - [ ]* 4.3 Write property test for artifact round trip
    - **Property 3: Artifact upload and download round trip**
    - **Validates: Requirements 3.2, 3.5**
  - [ ]* 4.4 Write property test for concurrent transitions
    - **Property 4: Concurrent transitions stay valid and are never silently lost**
    - **Validates: Requirements 3.6**

- [x] 5. Local_Worker
  - [x] 5.1 Implement the remote client
    - Create `remote_db.py` with `RemoteTrackerDB`, `RemoteNotifier`, `FileSync` and `SyncUnavailableError`
    - Use `httpx` with a 10 s timeout and retries for connection errors only
    - Add `httpx` to declared dependencies
    - _Requirements: 3.1, 3.3, 3.4, 3.5, 3.7_
  - [ ]* 5.2 Write property test for remote versus direct equivalence
    - **Property 2: Remote client is equivalent to the direct database**
    - **Validates: Requirements 3.1, 3.4**
  - [x] 5.3 Implement `EnrichmentAgent`
    - Return without opening a browser when there are no pending items
    - Process up to `enrichment_max_per_run`, call `enrich_jobs_with_playwright`, rescore with the brain, call `save_enrichment`
    - Discard (`found` to `discarded`, `expected_status="found"`) when the score is below `min_score`
    - On a sign-in wall, leave the item `pending` and send one `login_needed` notification
    - _Requirements: 11.2, 11.3, 11.4, 11.7, 11.12_
  - [ ]* 5.4 Write property test for enrichment batch selection
    - **Property 16: Enrichment batch selection**
    - **Validates: Requirements 11.2**
  - [ ]* 5.5 Write property test for rescore and discard
    - **Property 17: Rescore decides discard**
    - **Validates: Requirements 11.3, 11.4**
  - [x] 5.6 Adapt `ApplyAgent` for the worker
    - Download the CV before filling the form, upload the screenshot before `save_ready_to_submit`
    - Abort the run without status changes when `SyncUnavailableError` is raised
    - Make `--dry-run` use a read-only remote client that rejects mutating calls
    - _Requirements: 2.2, 3.3, 3.5, 3.7, 10.3_
  - [ ]* 5.7 Write property test for sync failure safety
    - **Property 5: Sync failure leaves statuses unchanged**
    - **Validates: Requirements 3.7**
  - [ ]* 5.8 Write property test for dry-run
    - **Property 14: Dry-run performs no remote writes**
    - **Validates: Requirements 10.3**
  - [x] 5.9 Implement the worker loop
    - Create `worker.py` with `is_due(last_run, now, interval)`, a 60-second tick, `fcntl.flock` lock, heartbeat, Apply every 5 minutes, and Enrichment every `enrichment_interval_minutes` (default 15) with an immediate run at start
    - Wire `--mode worker` and prevent concurrent Enrichment runs
    - _Requirements: 2.2, 3.3, 11.10, 11.11, 11.14_

- [x] 6. Checkpoint - ensure all tests pass
  - Run the Sync API integration tests with a stub browser layer and the full suite; ask the user if questions arise.

- [x] 7. Security, Telegram and health
  - [x] 7.1 Implement secret handling
    - Add `SecretRedactingFilter` in `security.py` and attach it to log handlers and to outgoing notifier text
    - Add `check_secret_perms` and run it at cloud startup
    - Read secrets from environment and `JOBNEWS_SECRETS_DIR` only
    - Persist refreshed Google tokens; on `RefreshError`, record `google_auth_invalid`, send one Telegram message and skip Gmail and Calendar until `token.json` changes
    - Keep the missing-Telegram-variables behavior
    - _Requirements: 4.1, 4.2, 4.3, 4.5, 4.6, 4.7_
  - [ ]* 7.2 Write property test for secret redaction
    - **Property 6: Secrets never appear in log or notification text**
    - **Validates: Requirements 4.2**
  - [x] 7.3 Harden Telegram polling
    - Catch `telegram.error.Conflict`, log, and retry with `backoff_delay(attempt, base=2, cap=300)`
    - Keep `_is_authorized` behavior and verify commands read from the Shared_State
    - _Requirements: 5.2, 5.3, 5.4_
  - [ ]* 7.4 Write property test for backoff
    - **Property 7: Polling backoff is non-decreasing and capped**
    - **Validates: Requirements 5.2**
  - [ ]* 7.5 Write property test for chat authorization
    - **Property 8: Only the configured chat is served**
    - **Validates: Requirements 5.4**
  - [x] 7.6 Implement health and quota tracking
    - Create `health.py` with `is_stale`, `stale_agents`, `worker_unsynced` and `next_streak`
    - Write `agent_last_ok:<name>` in `run_safe`; log failures with agent name and error
    - Send the startup message with the role; run the stale-agent check every 30 minutes
    - Add last worker sync and the 48-hour warning to `/status`
    - Skip work and log on Gemini quota errors; alert at the third consecutive failing run
    - _Requirements: 8.2, 8.4, 9.1, 9.2, 9.3, 9.4, 9.5_
  - [ ]* 7.7 Write property test for quota alert streak
    - **Property 11: Quota alert fires exactly at the third consecutive failure**
    - **Validates: Requirements 8.4**
  - [ ]* 7.8 Write property test for stale-agent detection
    - **Property 12: Stale-agent detection**
    - **Validates: Requirements 9.3**
  - [ ]* 7.9 Write property test for worker staleness warning
    - **Property 13: Worker staleness warning**
    - **Validates: Requirements 9.5**

- [x] 8. Backup and restore
  - [x] 8.1 Implement `backup.py`
    - `make_backup` with the sqlite3 backup API and gzip, `restore_backup` with integrity check and atomic replace, `select_backups_to_delete`
    - Schedule the daily 03:30 cloud job, upload with `rclone copyto`, prune using `backup_keep`
    - On failure, log and send a Telegram message
    - Implement `--mode backup` and `--mode restore --file`, refusing restore while the daemon is active
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  - [ ]* 8.2 Write property test for backup round trip
    - **Property 9: Backup and restore round trip**
    - **Validates: Requirements 6.1, 6.4**
  - [ ]* 8.3 Write property test for retention
    - **Property 10: Retention keeps exactly the newest backups**
    - **Validates: Requirements 6.3**

- [x] 9. Deployment artifacts and documentation
  - [x] 9.1 Create the `deploy/` directory
    - `install_cloud.sh` (user, apt packages, venv, `pip install -e ".[cloud]"`, swap on small VMs, no `playwright install`)
    - `jobnews-daemon.service` with `Restart=always`, `RestartSec=10`, `EnvironmentFile`
    - `update.sh`, `migrate_to_cloud.sh`, `jobnews.env.example` and `com.jobnews.worker.plist` (`RunAtLoad`, `KeepAlive`)
    - _Requirements: 1.3, 1.4, 1.5, 7.2, 7.3, 11.10_
  - [x] 9.2 Write `GUIA_NUBE_HIBRIDA.md` in Spanish
    - VM creation, Tailscale, install, secrets, token transfer, first start, worker setup with launchd, backup and restore, free-tier limits and how to avoid exceeding them, cost table, billing alert, and returning to standalone
    - _Requirements: 1.6, 3.8, 4.4, 7.1, 7.4, 7.5, 8.1, 8.3, 11.13_
  - [x] 9.3 Update packaging and ignore rules
    - Add extra `cloud = ["fastapi", "uvicorn"]` to `pyproject.toml`
    - Add `deploy/*.env` and any secrets file pattern to `.gitignore`
    - _Requirements: 4.1, 4.8_

- [x] 10. Final checkpoint - regression and acceptance
  - Add a snapshot test asserting `TRANSITION_GRAPH` is unchanged
  - Run the complete suite in `standalone` role and confirm all previously passing tests still pass
  - _Requirements: 10.1, 10.2, 10.4_

## Notes

- Tasks marked with `*` are optional property tests and can be skipped for a faster first version.
- Each property test uses Hypothesis with at least 100 examples and a comment `# Feature: cloud-hybrid-deployment, Property N`.
- Checkpoints (3, 6, 10) are the points where the existing suite must still pass in the `standalone` role.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3", "2.1", "2.4", "4.1", "7.1", "7.3", "7.6", "8.1", "9.3"] },
    { "id": 2, "tasks": ["2.2", "2.3", "4.2", "4.3", "4.4", "5.1", "7.2", "7.4", "7.5", "7.7", "7.8", "7.9", "8.2", "8.3"] },
    { "id": 3, "tasks": ["3", "5.2", "5.3", "5.6"] },
    { "id": 4, "tasks": ["5.4", "5.5", "5.7", "5.8", "5.9"] },
    { "id": 5, "tasks": ["6", "9.1"] },
    { "id": 6, "tasks": ["9.2"] },
    { "id": 7, "tasks": ["10"] }
  ]
}
```
