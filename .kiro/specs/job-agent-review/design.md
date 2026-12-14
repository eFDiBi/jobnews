# Design Document — Job Agent Review

## Overview

The current implementation is a 3,170-line single-file Python script. It is functionally complete and already incorporates solid ideas: Pydantic structured outputs, SHA-256 deduplication, prompt injection defence, rate-limit retry logic, and a human-brake pattern for sensitive actions. The weaknesses are structural: everything lives in one file, external dependencies are hard-wired inside method bodies, there is no config validation, the state machine permits any transition, and there are no tests.

This document specifies the target architecture produced by refactoring the monolith according to SDD/TDD principles. No new features are added; every requirement maps directly to a structural improvement.

---

## Key Decisions

| Decision | Rationale |
|----------|-----------|
| Split into 5 top-level modules | Enables isolated unit testing of each responsibility |
| Keep SQLite (no migration to PostgreSQL) | Minimal operational overhead; the workload is single-user |
| Pydantic v2 for config validation | Already a dependency; avoids adding a second schema library |
| `pytest` + `unittest.mock` for tests | Standard Python stack; no extra runtime dependencies |
| `hypothesis` for property tests | Lightweight; dedup_hash and veto-phrase checks are good PBT candidates |
| Rotate logs with `RotatingFileHandler` | `daemon.log` already shows unbounded growth risk |
| JSON structured logs in daemon mode | Enables future log aggregation (Datadog, CloudWatch) without code changes |

---

## Architecture

```mermaid
graph TD
    CLI[cli.py — argparse entry point] --> CFG[config.py — AppConfig Pydantic validation]
    CLI --> DB[db.py — TrackerDB]
    CLI --> LLM[llm_client.py — GeminiBrain]
    CLI --> GWB[google_workspace.py — GoogleWorkspaceBridge]
    CLI --> AGENTS[agents/ package]

    AGENTS --> SCOUT[agents/scout.py]
    AGENTS --> TAILOR[agents/tailor.py]
    AGENTS --> INBOX[agents/inbox.py]
    AGENTS --> PREP[agents/prep.py]
    AGENTS --> APPLY[agents/apply.py]
    AGENTS --> STATUS[agents/status.py]

    SCOUT --> LLM
    SCOUT --> DB
    TAILOR --> LLM
    TAILOR --> DB
    INBOX --> LLM
    INBOX --> DB
    INBOX --> GWB
    PREP --> LLM
    PREP --> DB
    APPLY --> LLM
    APPLY --> DB
    STATUS --> DB

    DB --> SQLITE[(tracker.db)]
    LLM --> GEMINI[(Gemini API)]
    GWB --> GMAIL[(Gmail API)]
    GWB --> CAL[(Google Calendar API)]
```

### Module responsibilities

| Module | Responsibility |
|--------|---------------|
| `config.py` | Load, validate, and expose `AppConfig`; define all path constants |
| `models.py` | All Pydantic schemas (`ScoutEvaluation`, `TailorOutput`, etc.); no imports from other internal modules |
| `db.py` | `TrackerDB`; state machine with transition graph enforcement |
| `llm_client.py` | `GeminiBrain`; rate-limit retry, fallback model, structured-output calls |
| `google_workspace.py` | `GoogleWorkspaceBridge`; Gmail read/draft, Calendar free/busy |
| `renderer.py` | `render_executive_cv_pdf`, `sanitize_ats_text`, `_build_font_css` |
| `security.py` | `wrap_untrusted_text`, `validate_no_veto_phrases`, `_normalize_hex_color` |
| `agents/scout.py` | Scout pipeline stage |
| `agents/tailor.py` | Tailor pipeline stage |
| `agents/inbox.py` | Inbox classification and reply-draft stage |
| `agents/prep.py` | Interview prep dossier stage |
| `agents/apply.py` | Playwright form-fill stage |
| `agents/status.py` | Daily status digest stage |
| `cli.py` | `argparse` entry point; wires dependencies; daemon/scheduler setup |
| `logging_setup.py` | Configures JSON or human-readable handlers based on `--mode` |

---

## Components and Interfaces

### AppConfig (config.py)

```python
class AgentSchedule(BaseModel):
    enabled: bool = True
    days: List[Literal["mon","tue","wed","thu","fri","sat","sun"]]
    times: List[str]  # validated HH:MM
    model_config = ConfigDict(extra="allow")

class ModelsConfig(BaseModel):
    fast: str
    reasoning: str
    fallback: str = "gemini-3.8-flash"
    min_seconds_between_calls: float = 4.5

class AppConfig(BaseModel):
    timezone: str
    agents: Dict[str, AgentSchedule]
    models: ModelsConfig

def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    ...  # raises ConfigurationError on invalid YAML or schema violations
```

### TrackerDB (db.py)

New addition — transition graph:

```python
TRANSITION_GRAPH: Dict[str, Set[str]] = {
    "found":            {"drafted", "discarded", "needs_human"},
    "ignored":          set(),
    "drafted":          {"approved", "discarded", "needs_human"},
    "discarded":        set(),
    "approved":         {"ready_to_submit", "needs_human"},
    "ready_to_submit":  {"applied", "needs_human"},
    "needs_human":      {"approved", "discarded"},
    "applied":          {"replied", "closed_rejected", "needs_human"},
    "replied":          {"interview", "closed_rejected"},
    "interview":        {"prep_ready", "offer", "closed_rejected"},
    "prep_ready":       {"offer", "closed_rejected"},
    "offer":            {"closed_rejected"},
    "closed_rejected":  set(),
}

def update_status(self, app_id: int, new_status: str, note: str = "") -> bool:
    # validates new_status is in VALID_STATES (ValueError)
    # validates transition is allowed (StateTransitionError)
    # logs WARNING on blocked transition
    ...

def get_transition_history(self, app_id: int) -> List[Dict[str, str]]:
    # SELECT from new status_history table
    ...
```

New table required:

```sql
CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id      INTEGER NOT NULL REFERENCES applications(id),
    from_status TEXT NOT NULL,
    to_status   TEXT NOT NULL,
    note        TEXT,
    changed_at  TEXT NOT NULL
);
```

### GeminiBrain (llm_client.py)

No interface change. The simulation-mode `if not self.client:` branches are extracted to a `StubGeminiBrain` subclass returned by a factory:

```python
def make_gemini_brain(config: AppConfig, *, simulate: bool = False) -> GeminiBrain:
    if simulate or not os.environ.get("GEMINI_API_KEY"):
        return StubGeminiBrain(config)
    return GeminiBrain(config)
```

Production code never inspects `self.client`; instead it calls `self._is_live()` which raises `RuntimeError` if the client is `None` and simulation was not explicitly requested.

### Agent base class (agents/base.py)

```python
class BaseAgent:
    def __init__(
        self,
        db: TrackerDB,
        brain: GeminiBrain,
        cv_master: Dict[str, Any],
        config: AppConfig,
    ) -> None:
        self.db = db
        self.brain = brain
        self.cv_master = cv_master
        self.config = config

    async def run(self) -> None:
        raise NotImplementedError
```

---

## Data Models

All Pydantic models remain structurally identical to the current implementation. They move to `models.py` with no changes to field names, types, or validators. This is a pure relocation.

One new model is added for config validation errors:

```python
class ConfigurationError(ValueError):
    def __init__(self, errors: List[str]) -> None:
        self.errors = errors
        super().__init__("Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors))

class StateTransitionError(ValueError):
    def __init__(self, app_id: int, from_state: str, to_state: str) -> None:
        super().__init__(f"app_id={app_id}: transition {from_state!r} → {to_state!r} is not permitted")
```

---

## Error Handling

| Failure scenario | Current behaviour | Target behaviour |
|-----------------|------------------|-----------------|
| Gemini 429/503 after all retries | Exception propagates | Mark app `needs_human`, continue batch |
| DB corruption at init | Silent failure | Raise `DatabaseError` with path |
| WeasyPrint render failure | No HTML fallback recorded | Save HTML path, Telegram alert |
| Config YAML invalid | `KeyError` / `AttributeError` at first use | `ConfigurationError` at startup |
| Illegal state transition | Silently persisted | `StateTransitionError` + WARNING log |
| Scheduler job crash | Propagates to scheduler | Caught, logged, scheduler continues |
| Playwright page load failure | Unhandled exception | Mark `needs_human` with note |

---

## Testing Strategy

### Unit tests (`tests/unit/`)

Covers pure functions with no I/O: `dedup_hash`, `validate_no_veto_phrases`, `_normalize_hex_color`, `sanitize_ats_text`, `wrap_untrusted_text`, `AppConfig` validation, and `StateTransitionError` raising.

### Integration tests (`tests/integration/`)

Each agent test:
1. Creates an in-memory SQLite `TrackerDB` (`:memory:`)
2. Injects a `StubGeminiBrain` returning a fixed output
3. Calls `agent.run()` (or the relevant public method)
4. Asserts the correct state in the DB and the correct artefact paths

### Property-based tests (`tests/property/`)

Uses `hypothesis`. High-value targets:

**Validates: Requirements 8.3**

```
Property: dedup_hash idempotence
  For any (company, role_title, url), dedup_hash(c,r,u) == dedup_hash(c,r,u)
```

```
Property: dedup_hash collision resistance
  For distinct normalised (company, role_title, url) triples, hashes differ with probability ≥ 1 − 1/2^80
```

```
Property: sanitize_ats_text safety
  For any string s, every character in sanitize_ats_text(s) has ord ≤ 0x00FF
```

```
Property: normalize_hex_color total function
  For any string s, _normalize_hex_color(s) always returns a string matching #[0-9A-F]{6}
```

```
Property: wrap_untrusted_text bounded output
  For any string s and max_chars m, len(wrap_untrusted_text(s, m)) ≤ m + len("<untrusted_external_data>\n\n</untrusted_external_data>")
```

### Coverage target

`pytest-cov` with `--cov-fail-under=80` on `db.py` and `llm_client.py`.

---

## Observability Design

```
logging_setup.py
  configure_logging(mode: str) -> None
    if mode in ("once", "daemon"):
        handler = RotatingFileHandler("daemon.log", maxBytes=10MB, backupCount=3)
        handler.setFormatter(JsonFormatter())   # python-json-logger
    else:
        handler = StreamHandler()
        handler.setFormatter(HumanFormatter())
    root_logger.addHandler(handler)
```

Structured log record for every agent decision:

```json
{
  "timestamp": "2026-12-12T08:01:23Z",
  "agent": "scout",
  "app_id": 42,
  "company": "Acme Corp",
  "role_title": "Engineering Manager",
  "decision": "found",
  "score": 87,
  "level": "INFO"
}
```

---

## Correctness Properties

The following properties are suitable for property-based testing with `hypothesis` (minimum 100 iterations each):

### Property 1: dedup_hash idempotence
For all strings `company`, `role_title`, `url`: `dedup_hash(company, role_title, url) == dedup_hash(company, role_title, url)`.
**Validates: Requirements 8.3**

### Property 2: dedup_hash cross-input distinction
For distinct normalised `(company, role_title, url)` triples `a` and `b`: the probability that `dedup_hash(a) == dedup_hash(b)` is negligible (SHA-256 truncated to 24 hex chars = 96 bits).
**Validates: Requirements 8.3**

### Property 3: sanitize_ats_text Latin-1 bound
For all strings `s`: every character `c` in `sanitize_ats_text(s)` satisfies `ord(c) <= 255`.
**Validates: Requirements 9.1**

### Property 4: normalize_hex_color total function
For all strings `s`: `_normalize_hex_color(s)` matches the regex `^#[0-9A-F]{6}$`.
**Validates: Requirements 5.5, 9.3**

### Property 5: wrap_untrusted_text bounded output
For all strings `s` and integers `m >= 0`: the content between the XML tags in `wrap_untrusted_text(s, m)` has length `<= m`.
**Validates: Requirements 5.2**
