# Design Document

## Overview

Manual Entry adds a second way into the pipeline. Scout creates `found` applications from Gmail alerts after scoring them. Manual Entry creates the same kind of `found` application from data the user types, with no scoring and no enrichment. Everything after that (Tailor, review, Apply, Inbox, Prep, Status) is unchanged.

Key decisions:

- **Reuse `found` as the entry state.** `TailorAgent` already reads `found` rows through `get_tailor_candidates`, so no new status or transition is needed.
- **One service, two front ends.** A small `manual_entry` module holds validation and creation. The CLI and the Telegram `/agregar` command only parse input and format output.
- **A new `TrackerDB.insert_manual_job` method.** `insert_scouted_job` requires a `ScoutEvaluation` and writes score and reasons that do not apply here. A dedicated method writes the row and its `status_history` entry in one transaction.
- **Manual jobs are prioritised in Tailor, not given a fake score.** `scout_score` stays null for manual rows. `get_tailor_candidates` returns manual rows first and does not count them against `max_daily_drafts`. Using a fake score of 100 would pollute score-based reports and would still be capped.
- **Remote path through the Sync API.** The worker role has no local DB, so a `POST /applications/manual` endpoint and `RemoteTrackerDB.insert_manual_job` mirror the local method.
- **Telegram triggers Tailor through an injected callback** that uses the scheduler's per-agent lock, so a manual trigger can never overlap a scheduled Tailor run.

Assumptions carried from the requirements: company, role title and description are required, the URL is optional, and manual jobs skip Scout scoring and enrichment.

## Architecture

```mermaid
flowchart TD
    U[User] -->|/agregar| TG[TelegramControlPlane.cmd_agregar]
    U -->|--mode add| CLI[cli._run_add]
    TG --> SVC[manual_entry.add_manual_job]
    CLI --> SVC
    SVC -->|validate| V[ManualJobInput.validate]
    SVC -->|local DB| DB[(TrackerDB.insert_manual_job)]
    SVC -->|worker role| RDB[RemoteTrackerDB.insert_manual_job]
    RDB -->|POST /applications/manual| API[Sync API]
    API --> DB
    DB -->|status found, source manual| TAILOR[TailorAgent]
    TG -->|run_tailor callback| TAILOR
    CLI -->|--tailor-now| TAILOR
    TAILOR -->|drafted| REST[Review, Apply, Inbox, Prep, Status]
```

Where each piece runs:

| Role | Where Manual Entry runs | Who tailors |
|---|---|---|
| standalone | Local process, direct `TrackerDB` | Same process, scheduled or on demand |
| cloud | Telegram bot in the cloud process, direct `TrackerDB` | Same process, on demand or next chained run |
| worker | CLI only, through the Sync API | Cloud process at its next Tailor run |

## Components and Interfaces

### `jobnews/manual_entry.py` (new)

```python
@dataclass(frozen=True)
class ManualJobInput:
    company: str
    role_title: str
    description: str
    url: str = ""
    brand_color: str = ""

class ManualEntryError(ValueError):
    field: str            # "company" | "role_title" | "description" | "url" | "brand_color"

@dataclass(frozen=True)
class ManualEntryResult:
    app_id: Optional[int]          # new id, or the existing id when duplicate
    created: bool
    existing_status: Optional[str] # set only when created is False

def normalise_input(raw: ManualJobInput) -> ManualJobInput
    """Strip whitespace from company, role_title, url. Raise ManualEntryError on invalid input."""

def add_manual_job(db, raw: ManualJobInput) -> ManualEntryResult
    """normalise_input, dedup check, insert. Never raises for duplicates."""
```

Validation rules:

- `company`, `role_title`, `description`: non-empty after `strip()`.
- `url`: empty, or parses with scheme `http` or `https` and a non-empty host.
- `brand_color`: empty, or accepted by the same hex check `_normalize_hex_color` uses (strict, without the fallback).

`add_manual_job` computes `db.compute_hash(company, role_title, url)`, and if `db.exists(hash)` returns the existing row's id and status without writing. Otherwise it calls `db.insert_manual_job`.

### `TrackerDB` changes

```python
def insert_manual_job(self, company, role_title, url, raw_description, brand_color="") -> Optional[int]:
    """One transaction: INSERT applications (status='found', source='manual',
    enrichment_state=NULL, scout_score=NULL) and INSERT status_history
    (from_status='', to_status='found', note='manual entry').
    Returns None if dedup_hash already exists."""

def find_by_hash(self, dedup_hash: str) -> Optional[Dict[str, Any]]: ...

def get_tailor_candidates(self, limit, timeout_hours, now):
    """Manual rows (source='manual') first, ordered by id, not counted against limit.
    Then other eligible rows by score, up to limit."""
```

`source` is a plain text column, so the literal `manual` needs no migration. `scout_score` must be nullable. The design checks this during implementation, and if the column is `NOT NULL` the method stores `0` and the ordering relies on `source`, not the score.

### Tailor changes

- `TailorAgent.run` passes `max_daily_drafts` as the limit for non-manual rows only (via `get_tailor_candidates`).
- `TailorAgent` holds no new state. Concurrency control stays in the scheduler lock (see below).

### Sync API and remote client

- `POST /applications/manual` with body `{company, role_title, description, url, brand_color}`.
  - 201 `{id, status: "found"}` on creation.
  - 409 `{detail: {id, status}}` on duplicate.
  - 422 `{detail: "<field>: <reason>"}` on validation errors (the server runs `normalise_input` again, so it never trusts the client).
- `RemoteTrackerDB.insert_manual_job` maps these responses to the same return values and exceptions as the local method. `ReadOnlyRemoteTrackerDB` rejects it like other writes.
- Unreachable server raises `SyncUnavailableError`. This is not retried after the request reached the server, which matches the existing transport policy, so a manual POST is never sent twice.

### CLI (`cli.py`)

New mode `add` in `MODES`, with options:

| Option | Meaning |
|---|---|
| `--company` | Required |
| `--title` | Role title, required (`--role` is already the deployment role) |
| `--url` | Optional |
| `--description` | Inline text |
| `--description-file` | Path, or `-` for stdin |
| `--brand-color` | Optional hex |
| `--tailor-now` | Run Tailor after creating |

`--description` and `--description-file` are mutually exclusive, and one of them is required. `--dry-run` uses the existing `DryRunTrackerDB` copy, so validation and the duplicate check run without touching the real DB. Exit code: 0 on creation, 1 on validation error, duplicate or unreachable DB.

`add` builds only what it needs. Without `--tailor-now` it needs only the DB (or the remote DB under the worker role), so it does not require `GEMINI_API_KEY`. With `--tailor-now` it builds the full app and runs `app.agents["tailor"].run_safe()`. Under the worker role `--tailor-now` prints that Tailor runs in the cloud, and exits 0 since the job was created.

### Telegram (`telegram_bot.py`)

`CommandHandler("agregar", self.cmd_agregar)`. The control plane gains an optional `run_tailor: Callable[[], Awaitable[Any]]` constructor argument.

Message format:

```
/agregar
Empresa: Acme
Rol: Engineering Manager
URL: https://acme.com/jobs/1
Color: #112233
Descripcion: <job description, any number of lines>
```

Field rules:

- `Empresa`, `Rol` and `Descripcion` are required. `URL` and `Color` are optional.
- Keys are matched case-insensitively and ignoring accents, so `Descripción`, `Descripcion`, `descripción` and `descripcion` are all accepted, and so are `empresa:`, `rol:`, `url:` and `color:`.
- `Descripcion` is the last field. Its value is the text on the same line after the colon plus every following line, so the description can have any number of lines and needs no terminator. Lines before it that are not a known `key: value` pair are ignored.
- No `---` separator is used.
- `parse_agregar_text(text) -> ManualJobInput` implements these rules and raises `ManualEntryError` naming the missing field. `format_agregar_message(ManualJobInput) -> str` is its inverse.

Help reply: `/agregar` with no text after the command (blank or whitespace only) replies with `AGREGAR_HELP`, a constant that contains the format above as a copy-ready template, marks which fields are required, and does not create anything. A message that has text but misses a required field replies with the specific error followed by the same help text.

`cmd_agregar` flow: authorize chat (silent ignore otherwise), return the help text if the message has no input, parse, `add_manual_job` in `asyncio.to_thread`, reply, then on creation schedule `run_tailor()` as a background task so the reply is not delayed. Tailor's own `draft_ready` notification sends the draft card.

### Daemon wiring

`run_daemon` builds the scheduler first, then passes `run_tailor = lambda: run_locked("tailor")` (using `scheduler.agent_locks["tailor"]`) to `setup_telegram`. Standalone and cloud both use this path.

## Data Models

No schema change. A manual application row:

| Column | Value |
|---|---|
| `status` | `found` |
| `source` | `manual` |
| `company`, `role_title`, `url` | Trimmed user input (`url` may be empty) |
| `raw_description` | User description |
| `scout_score`, `scout_reasons_json`, `red_flags_json` | Null, or empty defaults if the column is `NOT NULL` |
| `brand_color` | Normalised hex or null |
| `enrichment_state` | Null |
| `dedup_hash` | `compute_hash(company, role_title, url)` |

`status_history` gets one row: `from_status=''`, `to_status='found'`, `note='manual entry'`.

## Error Handling

| Situation | Behavior |
|---|---|
| Missing or blank field, bad URL, bad color | `ManualEntryError(field, reason)`. Nothing written. CLI exits 1. Telegram replies with the reason. Sync API answers 422. |
| Duplicate hash | `ManualEntryResult(created=False, app_id, existing_status)`. Nothing written. CLI exits 1. Telegram replies with id and status. Sync API answers 409. |
| DB write fails mid-insert | The single transaction rolls back, so no partial row or history entry exists. The caller gets `DatabaseError`. |
| Sync API unreachable | `SyncUnavailableError` is shown as a failure. Success is never reported. |
| Race between two identical submissions | `dedup_hash` is `UNIQUE`. `insert_manual_job` catches the integrity error and returns `None`, which the service reports as a duplicate. |
| Unauthorized Telegram chat | No reply, no DB access. |
| Tailor trigger fails | Logged. The application stays `found` and the next chained Tailor run picks it up. |

## Testing Strategy

Test libraries: `pytest` and `hypothesis` (already present in the repo), with at least 100 examples per property.

- **Property tests** (`tests/property/`): validation, normalisation, dedup, Telegram parse/format round trip, and Tailor candidate selection. See Correctness Properties.
- **Unit tests** (`tests/unit/`): `insert_manual_job` writes the expected columns and history row; CLI argument handling (mutually exclusive options, stdin, exit codes, dry-run leaves the DB file unchanged); `cmd_agregar` authorization and replies with a fake `update`/`context`; Sync API endpoint status codes via the Starlette test client; `RemoteTrackerDB.insert_manual_job` response mapping; Telegram `run_tailor` is called only on creation.
- **Integration tests** (`tests/integration/`): manual job through Tailor with the stub brain (`--simulate`) ends in `drafted` and sends `draft_ready`; the same job then proceeds through approve and the existing transitions; interrupted insert (simulated failure after the first statement) leaves no row.

## Correctness Properties

*A property is a statement that must hold for all valid inputs. Each one below is implemented as one `hypothesis` test with at least 100 examples. Criteria classified as examples, integration or edge cases (1.8, 4.1, 4.4, 4.5, 5.x, 6.2, 6.3, 6.6 to 6.8, 7.x) are covered by the unit and integration tests in the Testing Strategy.*

### Property 1: Created application has the manual shape

*For any* valid `ManualJobInput`, `add_manual_job` on an empty DB returns `created=True` with an id, and the stored row has status `found`, source `manual`, `enrichment_state` null, the trimmed company, role title and URL, the given description, the normalised brand color when one was given, and exactly one `status_history` row for that id with `to_status='found'`.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7**

### Property 2: Invalid input is rejected and leaves the DB unchanged

*For any* input in which company, role title or description is blank, or the URL is not `http`/`https` with a host, or the brand color is not a valid hex color, `add_manual_job` raises `ManualEntryError` naming the offending field, and the row count and `status_history` count are the same before and after the call.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

### Property 3: Normalisation trims and is idempotent

*For any* valid input padded with arbitrary leading and trailing whitespace on company, role title and URL, `normalise_input` returns those fields stripped, and applying `normalise_input` a second time returns the same value.

**Validates: Requirements 2.5**

### Property 4: Duplicates are detected and change nothing

*For any* valid input that was already added, or any variant of it that has the same Dedup Hash (different letter case, trailing slash, or query string on the URL), a second `add_manual_job` returns `created=False` with the id and current status of the first row, creates no row, and leaves the first row identical.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 5: Tailor selection puts manual jobs first and uncapped

*For any* set of eligible `found` applications with arbitrary sources and scores, and any positive `limit`, `get_tailor_candidates` returns every eligible manual application, followed by the eligible non-manual applications in score order truncated to `limit`, and no non-manual application appears before a manual one.

**Validates: Requirements 4.2, 4.3**

### Property 6: Telegram message round trip

*For any* valid `ManualJobInput` (including multi-line descriptions and descriptions that contain `key: value` lines), and for any casing of the keys and any of the accepted spellings of `Descripcion`, parsing the formatted message returns a value equal to `normalise_input(x)`.

**Validates: Requirements 6.1, 6.4, 6.5**

### Property 7: Unauthorized chats never create applications

*For any* chat id different from the configured allowed chat id, and any message text, `cmd_agregar` sends no reply and the application count in the DB is unchanged.

**Validates: Requirements 6.9**
