# Design Document

## Overview

This design splits the Job Agent System into three roles that share one codebase:

| Role | Where | Runs | Needs |
|---|---|---|---|
| `standalone` (default) | Mac | Everything, exactly as today | Nothing new |
| `cloud` | Free-tier VM | Scout (no enrichment), Tailor, Inbox, Prep, Status, Telegram bot, Sync API, backups | Gemini key, Telegram token, Google token |
| `worker` | Mac | Enrichment, Apply, LinkedIn login | LinkedIn browser profile, Gemini key, Sync token |

### Key decisions

1. **SQLite stays, hosted on the VM.** `tracker.db` lives on the Cloud_Host and is the single source of truth. This avoids rewriting `db.py` for a hosted Postgres. The Local_Worker never opens the file. It talks to a small authenticated Sync API.
2. **Sync via an HTTP API reachable only over Tailscale.** The API binds to the VM's Tailscale address, so no public port is open. A bearer token adds a second layer. Syncing a SQLite file with Drive/Dropbox/Syncthing was rejected because two writers corrupt or fork the file.
3. **`RemoteTrackerDB` mirrors the subset of `TrackerDB` the worker uses.** `ApplyAgent` and the new `EnrichmentAgent` keep calling `self.db.<method>`, so existing agent code changes very little.
4. **Enrichment is a separate marker, not a new status.** A new `enrichment_state` column (`pending`, `done`, `skipped`, or NULL) is added. `TRANSITION_GRAPH` is untouched (Requirement 10.2).
5. **Tailor gates on enrichment with a timeout.** Tailor skips `pending` applications younger than `enrichment_timeout_hours` (default 24) and then proceeds without enrichment.
6. **The worker is a polling loop based on wall-clock "due" checks.** A 60-second tick compares timestamps, so after the Mac sleeps the next tick is already due and the catch-up runs at once. No wake hooks are needed beyond starting the process at login with launchd.
7. **Provider: Oracle Cloud Always Free (primary), Google Cloud e2-micro (fallback).** Oracle's free Arm allowance was reportedly reduced to 2 OCPUs and 12 GB of RAM in 2026 ([dev.to](https://dev.to/karthik_yk/oracles-famous-free-4-core24gb-arm-tier-is-now-2-core12gb-check-the-docs-2jln), [whatsthehost](https://www.whatsthehost.com/free-vps-hosting/)), which is still ample for this workload. Oracle says accounts idle for 30 days or more may be treated as abandoned ([Oracle FAQ](https://www.oracle.com/ua/cloud/free/faq/)), which a daily-running daemon avoids. The guide must tell the user to re-check the current limits at deployment time. The design does not depend on the provider: any Linux VM with systemd works. Content was rephrased for compliance with licensing restrictions.
8. **No Docker.** A systemd service plus a Python venv uses less RAM, which matters on a 1 GB fallback VM.
9. **Backups go off-box with `rclone` and encryption.** The DB contains personal data, so the backup is encrypted (`rclone crypt`) before upload to a free destination such as Google Drive.

## Architecture

```mermaid
flowchart LR
  subgraph Cloud["Cloud_Host (free VM, systemd)"]
    D[Cloud_Daemon<br/>Scout / Tailor / Inbox / Prep / Status]
    T[Telegram bot]
    API[Sync API<br/>FastAPI on Tailscale IP]
    DB[(tracker.db<br/>WAL)]
    FS[(output_applications/)]
    BK[Backup job]
    D --> DB
    T --> DB
    API --> DB
    API --> FS
    D --> FS
    BK --> DB
  end
  subgraph Mac["Mac (launchd at login)"]
    W[Local_Worker loop]
    E[EnrichmentAgent]
    A[ApplyAgent]
    P[(playwright_profile<br/>LinkedIn session)]
    W --> E
    W --> A
    E --> P
    A --> P
  end
  W -- "HTTPS-less, Tailscale + bearer" --> API
  T <--> TG[Telegram]
  D --> G[Gmail / Calendar / Gemini]
  W --> GM[Gemini]
  BK --> RC[rclone crypt remote]
```

### Application lifecycle across roles

```mermaid
sequenceDiagram
  participant C as Cloud Scout (08:00)
  participant DB as tracker.db
  participant W as Local_Worker (Mac)
  participant TL as Cloud Tailor
  participant U as User (Telegram)
  C->>DB: insert found + enrichment_state=pending
  alt Mac awake / wakes later
    W->>DB: GET pending
    W->>W: enrich with LinkedIn session + rescore
    W->>DB: enrichment done (or found->discarded)
  else Mac off for 24h
    TL->>DB: pending age >= timeout, treat as skipped
  end
  TL->>DB: found -> drafted
  U->>DB: approve (drafted -> approved)
  W->>DB: GET approved, download CV
  W->>W: fill form, screenshot
  W->>DB: upload screenshot, approved -> ready_to_submit
  DB-->>U: Telegram card with screenshot
  U->>DB: ready_to_submit -> applied
```

### Worker scheduling

`worker` mode runs a loop with a 60-second tick. Each tick evaluates `is_due(last_run, now, interval)` per task. Timestamps use wall-clock time, so after a sleep the elapsed time exceeds the interval and the task runs on the next tick.

| Task | Default interval | Notes |
|---|---|---|
| Heartbeat (`POST /heartbeat`) | 60 s | Updates `worker_last_sync` on the cloud |
| Apply | 5 min | Satisfies Requirement 3.3 while the Mac is awake |
| Enrichment | 15 min (`enrichment_interval_minutes`) | Runs immediately at process start |

A file lock (`worker.lock`, `fcntl.flock`) prevents two worker processes or overlapping enrichment runs. A run with no `pending` items never opens a browser.

## Components and Interfaces

### 1. Roles and configuration (`roles.py`, `config.py`)

```python
class Role(str, Enum):
    STANDALONE = "standalone"
    CLOUD = "cloud"
    WORKER = "worker"

def resolve_role(cli_flag: str | None, env: Mapping[str, str], cfg_role: str | None) -> Role
```

Precedence: `--role` flag, then `JOBNEWS_ROLE`, then `config.yaml` `role`, then `standalone`. A new `--mode worker` runs the worker loop. A new `--mode backup` and `--mode restore` support Requirement 6.

`config.py` adds optional environment overrides: `JOBNEWS_DATA_DIR` (DB, outputs, logs) and `JOBNEWS_SECRETS_DIR` (`token.json`, `credentials.json`). When unset, paths equal today's `BASE_DIR`-based values (Requirement 10.1). New `AppConfig` fields, all optional with defaults: `role`, `enrichment_timeout_hours=24`, `enrichment_interval_minutes=15`, `enrichment_max_per_run=10`, `backup_keep=14`, `sync_url`, `cost_ceiling_usd=0`.

Agents per role: `cloud` registers Scout, Tailor, Inbox, Prep, Status and no Apply. `worker` registers no scheduled agents. It runs only the worker loop. The `cloud` role passes `enrich=False` to `ScoutAgent` and never imports the browser launcher (Requirement 2.1).

### 2. Database changes (`db.py`)

New nullable columns added with the existing `ALTER TABLE ... ADD COLUMN` migration pattern: `enrichment_state TEXT`, `enriched_at TEXT`, `enrichment_json TEXT`. SQLite opens in WAL mode with `busy_timeout=5000` so the daemon and the Sync API (separate threads) can share the file.

New or extended methods:

```python
insert_scouted_job(..., enrichment_state: str | None = None) -> int | None
get_pending_enrichment(limit: int) -> list[dict]
save_enrichment(app_id: int, data: dict, new_score: int, state: str = "done") -> None
get_tailor_candidates(limit: int, timeout_hours: float, now: datetime) -> list[dict]
update_status(app_id, new_status, note="", expected_status: str | None = None) -> bool
```

`expected_status` makes the update a compare-and-set inside one transaction. If the current status differs, the call raises `StaleStatusError` (mapped to HTTP 409). `get_tailor_candidates` implements the pure predicate `tailor_eligible(state, created_at, now, timeout)`:

```python
def tailor_eligible(state: str | None, since: datetime, now: datetime, timeout: timedelta) -> bool:
    return state != "pending" or (now - since) >= timeout
```

When Tailor processes a `pending` application past the timeout, it sets `enrichment_state='skipped'`. Rows with `enrichment_state IS NULL` (all pre-existing rows and standalone runs) are always eligible, so standalone behavior is unchanged.

### 3. Sync API (`sync_api.py`, extra `cloud`)

FastAPI app run by uvicorn as a task inside the Cloud_Daemon process, bound to the Tailscale IP from `SYNC_BIND`. Every route requires `Authorization: Bearer <SYNC_TOKEN>`, compared with `hmac.compare_digest`.

| Route | Purpose |
|---|---|
| `GET /applications?status=&limit=` | List by status (worker gets `approved`) |
| `GET /applications/{id}` | Fetch one application |
| `GET /enrichment/pending?limit=` | Pending enrichment items |
| `POST /applications/{id}/transition` | Body `{from_status, to_status, note}`; 409 on mismatch, 422 on illegal transition |
| `POST /applications/{id}/enrichment` | Save enrichment data, new score, set `done` |
| `POST /applications/{id}/ready` | Wraps `save_ready_to_submit` |
| `GET /files/{name}`, `PUT /files/{name}` | Artifact download and upload |
| `POST /heartbeat` | Sets `worker_last_sync` |
| `POST /notify` | Body `{kind, ids}` or `{text}`; cloud sends the Telegram message |
| `GET /state/{key}`, `PUT /state/{key}` | Only the keys on an allow-list |

File routes accept only names matching `^[A-Za-z0-9._-]{1,200}$` (no path separators), cap uploads at 25 MB, and resolve inside `OUTPUT_DIR`. Artifact paths stored in the DB may be absolute paths from the Mac. A helper `artifact_path(stored: str) -> Path` always resolves to `OUTPUT_DIR / Path(stored).name`. This keeps existing rows valid after the one-time data migration, and Telegram's screenshot sender uses the helper.

### 4. Remote client (`remote_db.py`)

`RemoteTrackerDB(base_url, token, http=httpx.Client)` implements `get_by_status`, `get_by_id`, `update_status`, `save_ready_to_submit`, `get_pending_enrichment`, `save_enrichment`, `get_state`, `set_state`. Calls use a 10 s timeout and 3 retries with backoff for connection errors only. Non-idempotent POSTs are not retried after a response was received. If all retries fail it raises `SyncUnavailableError`.

`RemoteNotifier(Notifier)` forwards `POST /notify`, so the worker has no Telegram dependency (Requirement 2.7).

`FileSync` provides `download(name) -> Path` and `upload(path)`, writing to the worker's local `output_applications/` cache.

### 5. Worker (`worker.py`, `enrichment.py`)

`EnrichmentAgent.run()`:

1. Return immediately if `get_pending_enrichment` is empty (no browser).
2. Take up to `enrichment_max_per_run` items and call the existing `enrich_jobs_with_playwright`.
3. For each enriched job, rescore with the brain, then `save_enrichment`. If `score < min_score`, call `update_status(found -> discarded, expected_status="found")`.
4. If the page shows a sign-in wall (the existing `sign in` markers), leave the item `pending` and send one `notify` asking for `--mode login`.

`worker.run_loop()`: acquires the lock, runs tasks per the table above, and catches `SyncUnavailableError` per task. A failed Apply run stops before any status change (Requirement 3.7). ApplyAgent downloads each approved application's CV first and uploads the screenshot before calling `save_ready_to_submit`.

### 6. Secrets and logging (`security.py`)

- `SecretRedactingFilter` is attached to all log handlers and to the notifier's outgoing text. It replaces the values of `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `SYNC_TOKEN`, plus any string matching the Telegram token shape, with `***`.
- At startup in cloud role, `check_secret_perms(path)` verifies mode `0600` (or stricter) for `token.json`, `credentials.json`, and the env file, and logs an error if looser.
- Cloud secrets live in `/etc/jobnews/` (owner `jobnews`, mode 0600). systemd loads `EnvironmentFile=/etc/jobnews/jobnews.env`.
- Google auth: on refresh success the token is written back to `JOBNEWS_SECRETS_DIR/token.json`. On `RefreshError`, the workspace bridge records `google_auth_invalid=<token mtime>` in `agent_state`, sends one Telegram message, and Gmail/Calendar work is skipped until the `token.json` mtime changes.
- `.gitignore` already excludes `credentials.json`, `token.json`, `tracker.db*` and `playwright_profile/`. A `deploy/*.env` pattern is added.

### 7. Telegram and health (`telegram_bot.py`, `health.py`)

- Polling conflicts (`telegram.error.Conflict`) are caught, logged, and retried using `backoff_delay(attempt, base=2, cap=300)`.
- `_is_authorized` is unchanged.
- At startup the daemon sends `"Cloud_Daemon started (role=cloud)"`.
- A cloud job every 30 minutes calls `stale_agents(last_runs, intervals, now)` and alerts for each agent where `now - last_success > 2 * interval`. `last_success` comes from `agent_state` (`agent_last_ok:<name>`), written by `run_safe`. The expected interval is the gap between consecutive trigger fire times computed from the CronTrigger, so weekday-only schedules are handled.
- `/status` appends `Last worker sync: <time>` and a warning when `worker_unsynced(last_sync, now, approved_count)` is true: `approved_count > 0 and (last_sync is None or now - last_sync > 48h)`.
- Gemini quota: `next_streak(prev, quota_failed)` updates `quota_fail_streak` in `agent_state` per scheduled run. One alert is sent exactly when the streak becomes 3. A quota error skips the affected work and logs, with no state change.

### 8. Backup (`backup.py`)

```python
def make_backup(db_path: Path, dest_dir: Path, now: datetime) -> Path   # sqlite3 backup API, gzip
def restore_backup(backup: Path, db_path: Path) -> None                # gunzip, integrity_check, atomic replace
def select_backups_to_delete(names: list[str], keep: int) -> list[str] # names embed UTC timestamps
```

A cloud cron job at 03:30 runs `make_backup`, uploads with `rclone copyto <file> <remote>:jobnews-backups/`, then prunes with `select_backups_to_delete`. Failure logs the error and sends a Telegram message. Restore runs with `python -m jobnews --mode restore --file <path>` and refuses to run while the daemon is active.

### 9. Deployment artifacts (`deploy/`)

- `install_cloud.sh`: creates user `jobnews`, installs apt packages (Python 3.12, `libpango-1.0-0`, `libpangoft2-1.0-0`, rclone, Tailscale), creates the venv, runs `pip install -e ".[cloud]"`, and does not run `playwright install`. On a 1 GB VM it creates 1 GB of swap.
- `jobnews-daemon.service`: `Restart=always`, `RestartSec=10`, `EnvironmentFile`, `User=jobnews`, `WorkingDirectory=/opt/jobnews` (Requirements 1.3, 1.4).
- `update.sh`: `git pull`, `pip install -e`, `systemctl restart`; data in `/var/lib/jobnews` is untouched (Requirement 7.3).
- `com.jobnews.worker.plist`: launchd agent with `RunAtLoad` and `KeepAlive`.
- `migrate_to_cloud.sh`: stops the local daemon, makes a local backup, then copies `tracker.db`, `output_applications/`, `cv_master.json`, `config.yaml`, `fonts/`, `token.json`, `credentials.json` to the VM with `scp`.
- `GUIA_NUBE_HIBRIDA.md` (Spanish): VM creation, Tailscale, install, secrets, first start, worker setup, backup/restore, free-tier limits and how to stay under them, expected cost table, billing alert, and how to return to standalone.

### Expected monthly cost

| Resource | Cost |
|---|---|
| Oracle Always Free VM (or GCP e2-micro) | 0 USD, subject to current provider terms |
| Tailscale Personal | 0 USD |
| rclone to Google Drive (free quota) | 0 USD |
| Gemini free tier | 0 USD within quota |
| **Total** | **0 USD** |

If the user raises `cost_ceiling_usd`, the guide explains how to set a provider billing alert at that value.

## Data Models

```sql
-- applications: new nullable columns
enrichment_state TEXT   -- NULL | 'pending' | 'done' | 'skipped'
enriched_at      TEXT   -- ISO-8601 UTC
enrichment_json  TEXT   -- {description, hiring_team, brand_color, new_score}

-- agent_state keys (existing table)
worker_last_sync          -- ISO-8601 UTC
agent_last_ok:<agent>     -- ISO-8601 UTC
quota_fail_streak         -- integer as text
google_auth_invalid       -- token.json mtime when invalidated
```

```python
class TransitionRequest(BaseModel):
    from_status: str
    to_status: str
    note: str = ""

class EnrichmentResult(BaseModel):
    description: str
    hiring_team: list[dict] = []
    brand_color: str | None = None
    new_score: int  # 0..100

class NotifyRequest(BaseModel):
    kind: Literal["ready_to_submit", "text", "login_needed"]
    ids: list[int] = []
    text: str | None = None
```

## Error Handling

| Situation | Behavior |
|---|---|
| Sync API unreachable from worker | `SyncUnavailableError`; the task ends with no status change; logged; retried on the next tick |
| Concurrent change (stale `from_status`) | HTTP 409; the worker logs and skips that application |
| Illegal transition | HTTP 422; no change; existing `StateTransitionError` semantics |
| LinkedIn session expired during enrichment | Item stays `pending`; one `login_needed` notification per run |
| Enrichment times out (24 h) | Tailor processes it and sets `skipped` |
| Google refresh token revoked | Telegram message, Gmail/Calendar skipped until `token.json` changes |
| Gemini quota (429) | Work skipped and logged; retried next run; alert after 3 consecutive failing runs |
| Telegram polling conflict | Log, exponential backoff capped at 300 s |
| Backup fails | Logged and Telegram message; previous backups kept |
| Secret file permissions too open | Error logged at startup naming the file (value never logged) |
| Missing Telegram variables | Daemon runs without Telegram, as today |
| Oversized or badly named upload | HTTP 413 or 422 |

## Testing Strategy

- **Property-based tests** with Hypothesis (already a dev dependency), at least 100 examples per property (`@settings(max_examples=100)` or more). Each test has a comment `# Feature: cloud-hybrid-deployment, Property N: <text>`.
- **Example tests** for wiring: roles register the right agents, 08:00 cron trigger, startup message, `/status` content, token refresh and revocation with mocked Google auth, `.gitignore` contents, file permission check.
- **Integration tests**: Sync API run in-process with FastAPI `TestClient` against a temp SQLite DB, with `RemoteTrackerDB` pointed at it. A stub Playwright layer simulates enrichment and Apply, including the sign-in wall.
- **Smoke checks** (manual, in the guide): systemd restarts after `kill`, reboot autostart, launchd start at login, Tailscale reachability, `rclone` upload.
- **Regression**: the full existing test suite must pass unchanged in `standalone` role (Requirements 10.1, 10.4). A snapshot test asserts `TRANSITION_GRAPH` is unchanged (Requirement 10.2).
- Not property-tested: infrastructure scripts, systemd/launchd files, documentation, and provider cost behavior.

### Prework summary (acceptance criteria classification)

- **PROPERTY**: 2.1, 3.1, 3.2, 3.6, 3.7, 4.2, 5.2, 5.4, 6.1, 6.3, 6.4, 8.4, 9.3, 9.5, 10.3, 11.1, 11.2, 11.4, 11.5, 11.6.
- **EXAMPLE**: 1.1, 1.2, 1.5, 2.2 to 2.7, 3.3 to 3.5, 4.1, 4.3, 4.5 to 4.8, 5.3, 6.5, 8.2, 9.1, 9.2, 9.4, 10.1, 10.2, 11.3, 11.7 to 11.11, 11.14, 11.15.
- **EDGE_CASE**: 11.12 (no pending items means no browser launch).
- **INTEGRATION**: 6.2 (off-box upload).
- **SMOKE**: 1.3, 1.4 (systemd settings).
- **Not testable** (documentation or provider cost): 1.6, 3.8, 4.4, 5.1, 7.1 to 7.5, 8.1, 8.3, 10.4, 11.13.

## Correctness Properties

*A property is a characteristic that should hold for every valid execution. Each property below maps to one Hypothesis test.*

### Property 1: Cloud role never launches the persistent browser

*For any* sequence of agent runs in the `cloud` role (any jobs, any schedule), the browser launcher for the LinkedIn profile is never invoked.

**Validates: Requirements 2.1**

### Property 2: Remote client is equivalent to the direct database

*For any* sequence of the supported operations (`get_by_status`, `get_by_id`, `update_status`, `save_ready_to_submit`, `get_state`, `set_state`), applying it through `RemoteTrackerDB` against the Sync API yields the same results and final database state as applying it directly to `TrackerDB`.

**Validates: Requirements 3.1, 3.4**

### Property 3: Artifact upload and download round trip

*For any* valid file name and byte content up to the size limit, uploading the file and then downloading it returns identical bytes, and any name containing a path separator or characters outside the allowed set is rejected.

**Validates: Requirements 3.2, 3.5**

### Property 4: Concurrent transitions stay valid and are never silently lost

*For any* application and any pair of transition requests applied in either order, the final status is reachable by `TRANSITION_GRAPH` from the starting status, every accepted request appears in `status_history`, and every rejected request is reported to its caller (409 or 422).

**Validates: Requirements 3.6**

### Property 5: Sync failure leaves statuses unchanged

*For any* Apply run in which the Sync API becomes unreachable after any number of successful calls, no application's status in the database differs from its status before the run, other than changes whose API response was received.

**Validates: Requirements 3.7**

### Property 6: Secrets never appear in log or notification text

*For any* message text (including text that embeds the configured secret values) passed through the redaction filter, the output contains none of the configured secret values and none of the Telegram-token-shaped substrings.

**Validates: Requirements 4.2**

### Property 7: Polling backoff is non-decreasing and capped

*For any* number of consecutive polling conflicts, `backoff_delay(n)` is at least `backoff_delay(n-1)` and never exceeds the cap.

**Validates: Requirements 5.2**

### Property 8: Only the configured chat is served

*For any* chat id different from the configured `TELEGRAM_CHAT_ID`, and for any chat id when the configured value is empty, the authorization check returns false.

**Validates: Requirements 5.4**

### Property 9: Backup and restore round trip

*For any* database contents, creating a backup and restoring it into a new path produces a database with identical rows in every table and a passing integrity check.

**Validates: Requirements 6.1, 6.4**

### Property 10: Retention keeps exactly the newest backups

*For any* list of backup names with distinct timestamps and any `keep >= 1`, `select_backups_to_delete` returns exactly the names outside the newest `keep`, and deleting them leaves the `min(keep, len)` newest.

**Validates: Requirements 6.3**

### Property 11: Quota alert fires exactly at the third consecutive failure

*For any* sequence of run outcomes (quota failure or not), an alert is emitted at a run if and only if that run is the third consecutive quota failure of its streak, and never at other runs.

**Validates: Requirements 8.4**

### Property 12: Stale-agent detection

*For any* last-success time, expected interval, and current time, `is_stale` is true if and only if the elapsed time exceeds twice the interval.

**Validates: Requirements 9.3**

### Property 13: Worker staleness warning

*For any* last-sync time (or none), current time, and approved count, the warning is shown if and only if the approved count is greater than zero and the last sync is absent or older than 48 hours.

**Validates: Requirements 9.5**

### Property 14: Dry-run performs no remote writes

*For any* sequence of worker operations executed with `--dry-run`, no mutating request (POST, PUT, DELETE) reaches the Sync API.

**Validates: Requirements 10.3**

### Property 15: Cloud Scout marks accepted jobs pending

*For any* job accepted by the cloud-role Scout (decision `found`), the stored application has `enrichment_state='pending'`. Jobs with decision `ignored` are not marked `pending`. In standalone role the state stays NULL.

**Validates: Requirements 11.1, 11.8**

### Property 16: Enrichment batch selection

*For any* set of applications with mixed enrichment states and any `max_per_run = N`, a worker enrichment run processes exactly `min(N, number of pending)` applications and only applications whose state was `pending`.

**Validates: Requirements 11.2**

### Property 17: Rescore decides discard

*For any* rescored value and `min_score`, after enrichment the application is `discarded` if and only if the value is below `min_score`; otherwise it stays `found`. Both cases end with `enrichment_state='done'`.

**Validates: Requirements 11.3, 11.4**

### Property 18: Tailor eligibility respects the enrichment timeout

*For any* enrichment state, creation time, current time, and timeout, `tailor_eligible` is false if and only if the state is `pending` and the age is below the timeout. After Tailor processes a `pending` application at or past the timeout, its state is `skipped`.

**Validates: Requirements 11.5, 11.6**
