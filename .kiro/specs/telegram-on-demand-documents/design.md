# Design Document

## Overview

Today `TelegramControlPlane.send_documents` (`telegram_bot.py`) only reads existing artifacts: if the CV PDF or the cover letter inside `tailor_json` are missing, it replies with a generic "not available" message and does nothing else. `TailorAgent.run` (`agents/tailor.py`) only processes `found` applications in batch, has no per-application entry point, and `TrackerDB.save_tailor_draft` (`db.py`) writes `status='drafted'` through a raw `UPDATE` that never consults `TRANSITION_GRAPH`.

This feature adds an on-demand path: the `viewdocs:<id>` button and the new `/reintentar <id>` command both call a single `request_documents` entry point in the Control_Plane. That entry point either sends existing documents, rejects the request (not found, wrong status, cooldown, already running), or starts a background `On_Demand_Generation` that reuses a new single-application operation on `TailorAgent`. Generation acquires the same `Tailor_Lock` the scheduler uses, so scheduled and on-demand runs never call the Gemini_Client concurrently. Every reply is sent with `reply_to_message_id` pointing at the Request_Message.

The design resolves the state-machine question from the requirements: **`needs_human` does not gain a direct edge to `drafted` in `TRANSITION_GRAPH`.** See "State Machine Decision" below.

## Architecture

```mermaid
sequenceDiagram
    participant User
    participant CP as Control_Plane
    participant Lock as Tailor_Lock
    participant TA as Tailor_Agent
    participant Gemini as Gemini_Client
    participant DB as TrackerDB

    User->>CP: viewdocs:<id> / "/reintentar <id>"
    CP->>DB: get_by_id(app_id)
    alt documents already exist
        CP-->>User: CV + cover letter (reply)
    else status not in Draft_Stage_Status
        CP-->>User: "status does not allow generation" (reply)
    else generation already running/queued for app_id
        CP-->>User: "already in progress" (reply)
    else cooldown active after last failure
        CP-->>User: "try again in N min" (reply)
    else
        CP-->>User: Progress_Notice (reply)
        CP->>CP: spawn background task (registers in-progress mark)
        Note over CP,DB: request handling returns and the bot keeps serving other updates
        CP->>Lock: acquire (may wait if the scheduler holds it)
        Lock-->>CP: acquired
        CP->>TA: run_one(app_id)
        TA->>Gemini: tailor_cv(...)
        Gemini-->>TA: TailorOutput | None
        TA->>DB: validated save (found/needs_human -> drafted) or update_status(needs_human, reason)
        TA-->>CP: GenerationResult(success, reason)
        CP->>Lock: release
        CP->>CP: clear in-progress mark, record outcome/cooldown
        alt success
            CP-->>User: CV + cover letter (reply)
        else failure
            CP-->>User: failure reason (reply)
        end
    end
```

### Component placement

- **`telegram_bot.py`**: `request_documents` (shared by `viewdocs` callback and `/reintentar`), the in-progress/cooldown tracking table, the background task wrapper, and the reply-with-fallback helper.
- **`agents/tailor.py`**: `TailorAgent.run_one(app_id)`, extracted from `run()`'s per-row body so both paths share generation, veto-check and persistence logic.
- **`db.py`**: a new validated save path for the draft transition (`save_tailor_draft_validated`, see Data Models) used by both `run()` and `run_one()`; `TRANSITION_GRAPH` itself is unchanged.
- **`cli.py`**: wiring only — `run_one` needs the same `run_tailor`-style lock wrapper already built in `run_daemon`; no new wiring concepts, the existing `tailor_lock` and `set_run_tailor` hook are reused by passing a second callable (or a richer object) to the Control_Plane.

## State Machine Decision

`TRANSITION_GRAPH` in `db.py` is:

```python
"found":           {"drafted", "discarded", "needs_human"},
"needs_human":     {"discarded", "applied"},
```

`needs_human` has no edge to `drafted`, and two existing tests pin this: `test_transition_graph_unchanged` (`tests/unit/test_db_enrichment.py:160`) asserts the graph verbatim, and `test_needs_human_cannot_return_to_approved` (`tests/unit/test_db.py:435`) asserts `"approved" not in TRANSITION_GRAPH["needs_human"]`. Separately, `save_tailor_draft` (`db.py:471`) does not consult `TRANSITION_GRAPH` at all — it is a raw `UPDATE ... SET status = 'drafted'` regardless of the row's current status, which is how the scheduled Tailor run currently gets away with `found -> drafted` without a graph entry check, but it would just as silently let a `closed_rejected` or `applied` row be overwritten if ever called on one.

**Decision: do not add `drafted` to `TRANSITION_GRAPH["needs_human"]`.** Instead:

1. Introduce `save_tailor_draft_validated(app_id, tailored, pdf_path, report_path, resolved_brand_color, allowed_from=("found", "needs_human"))` in `db.py`. In one write transaction it reads the current status, raises `StateTransitionError` if it is not in `allowed_from`, and otherwise performs the same update `save_tailor_draft` does today (setting `status='drafted'`) plus a `status_history` row recording the real `from_status` (`found` or `needs_human`) so the audit trail stays accurate — it does not pretend the transition went through `TRANSITION_GRAPH`'s `found` edge.
2. `TailorAgent.run()` and `TailorAgent.run_one()` both call this validated save instead of the old unguarded one. `save_tailor_draft` is removed in favor of the validated version (its only caller is `TailorAgent`).
3. `TRANSITION_GRAPH["found"]` keeps its existing `drafted` edge, used by `update_status` elsewhere (e.g. tests, any future direct call) for the ordinary case. `TRANSITION_GRAPH["needs_human"]` keeps `{"discarded", "applied"}` unchanged, so every *other* caller of `update_status` (the `hold` button, `/manual` flow, Apply agent) keeps behaving exactly as before: a `needs_human` row still cannot be pushed to `approved`, `drafted`, or anywhere else through the generic transition function.
4. This satisfies Requirement 9: both `found` and `needs_human` applications end at `drafted` after a successful on-demand generation (9.1, 9.2), through a path dedicated to this one, well-defined recovery operation, while `TRANSITION_GRAPH` continues to reject `drafted` from any `Past_Draft_Status` (9.3) and from arbitrary `needs_human` buttons (9.4, and the two pinned tests keep passing unmodified).

Requirement 8.5 (failure leaves the application at `needs_human`) already works unchanged: `found -> needs_human` and `needs_human -> needs_human` both need a transition check only for the first; `update_status` already allows `found -> needs_human`, and a same-state write needs its own small accommodation — see Error Handling.

## Components and Interfaces

### `TailorAgent` (`agents/tailor.py`)

```python
@dataclass(frozen=True)
class GenerationResult:
    app_id: int
    success: bool
    failure_reason: str = ""      # "" when success is True
    failure_kind: str = ""        # "quota" | "veto" | "cascade_exhausted" | "exception" | ""
    violations: tuple[str, ...] = ()  # populated when failure_kind == "veto"

class TailorAgent(BaseAgent):
    async def run(self) -> List[int]: ...        # unchanged behavior, now delegates per-row work

    async def run_one(self, app_id: int) -> GenerationResult:
        """Generate Documents for one Application, ignoring max_daily_drafts.

        Looks up the row itself (so it SHALL NOT change any other Application);
        returns a failure result (failure_kind="not_found") if the row is
        missing, and a failure result (failure_kind="status_not_allowed") if
        the row's status is not "found" or "needs_human". Shares
        _tailor_with_retry, render_executive_cv_pdf, save_gaps_and_cover_report
        and save_tailor_draft_validated with run().
        """
```

`run()` is refactored to call a shared private helper (e.g. `_process_one(job_row, veto_phrases, max_pages) -> GenerationResult`) for its per-row body; `run_one` loads the single row, checks its status, and calls the same helper — this is what makes Requirement 10.2 ("same generation, veto check and persistence logic") structurally true rather than something that has to be kept in sync by convention.

### `TrackerDB` (`db.py`)

```python
def save_tailor_draft_validated(
    self, app_id: int, tailor_data: TailorOutput, pdf_path: str,
    gaps_report_path: str, resolved_brand_color: str,
    allowed_from: Sequence[str] = ("found", "needs_human"),
) -> None:
    """Same write as save_tailor_draft, but first checks the row's current
    status is in allowed_from inside the same transaction; raises
    StateTransitionError(app_id, current_status, "drafted") otherwise.
    Records a status_history row with the real current_status as from_status.
    """

def update_status(self, app_id, new_status, note="", expected_status=None) -> bool:
    ...  # unchanged signature; needs_human -> needs_human (re-saving a new
         # failure note) is handled by TailorAgent calling it with new_status
         # equal to the current status, which requires TRANSITION_GRAPH to
         # allow a state to transition to itself when new_status == current_status
         # (see Error Handling for the exact rule).
```

### `TelegramControlPlane` (`telegram_bot.py`)

```python
DRAFT_STAGE_STATUSES = ("found", "needs_human")

@dataclass
class _Generation:
    task: "asyncio.Task[Any]"
    started_at: float  # time.monotonic()

class TelegramControlPlane:
    def __init__(self, ..., run_one_tailor: Optional[Callable[[int], Awaitable[GenerationResult]]] = None):
        ...
        self._generations: Dict[int, _Generation] = {}        # app_id -> running/queued generation
        self._last_failure_at: Dict[int, float] = {}            # app_id -> monotonic time of last Generation_Failure
        self._cooldown_seconds: int = ...                        # from config, default 600

    def set_run_one_tailor(self, fn: Optional[Callable[[int], Awaitable[GenerationResult]]]) -> None:
        """Late-bind the single-application Tailor trigger, mirroring set_run_tailor."""

    async def request_documents(self, context_or_bot, chat_id, app_id: int, request_message, source: str) -> None:
        """Shared entry point for the viewdocs callback and /reintentar.
        source is "viewdocs" or "reintentar", used only for logging (Req 11.1/11.2).
        """

    async def cmd_reintentar(self, update, context) -> None: ...

    async def _reply_to(self, bot, chat_id, request_message, text: str) -> None:
        """reply_text with reply_to_message_id=request_message.message_id;
        on a Telegram 'message to reply to not found' error, resend without
        reply_to_message_id and log a warning (Requirement 4.4)."""

    def _generation_state(self, app_id: int) -> Literal["none", "running", "cooldown"]: ...
    def _remaining_cooldown_seconds(self, app_id: int) -> int: ...
```

`handle_callback`'s `viewdocs` branch and the new `cmd_reintentar` both resolve `(chat_id, app_id, request_message)` and call `request_documents`; the existing `_ACTIONS` dict and status-changing callbacks are untouched.

## Data Models

No new tables. `GenerationResult` (above) is a plain in-process dataclass, not persisted — the persisted outcome is entirely captured by the existing `applications.status`, `applications.notes` and `status_history` columns. In-flight tracking (`_generations`, `_last_failure_at`) is in-memory per process, acceptable because:
- the Tailor_Lock already serializes writes across processes that matter (the scheduler and this Control_Plane live in the same daemon process, per `cli.py`'s `run_daemon`);
- a process restart naturally clears stuck in-progress marks, and a restart mid-generation leaves the application in its original status (no draft saved), so a later request simply starts a fresh generation — consistent with Requirement 8.6 (failed/incomplete generations keep prior Documents unchanged).

`GenerationResult.failure_kind` values and their mapping to user-facing text (Requirement 8):

| failure_kind | Cause | Reply text covers |
|---|---|---|
| `cascade_exhausted` | `brain.tailor_cv` returns `None` after exhausting retries for non-quota reasons | generic failure + reason (8.1) |
| `quota` | Gemini_Client exhausted the Model_Cascade with Quota_Errors | quota-specific message (8.2) |
| `veto` | `validate_no_veto_phrases` found violations after retry | rejected-text message + phrases (8.3) |
| `exception` | Any other exception raised during generation | internal error message (8.4) |
| `status_not_allowed` | Row status not in `DRAFT_STAGE_STATUSES` | status-not-allowed message (Req 7.2), not a `Generation_Failure` — no cooldown, no `needs_human` write |
| `not_found` | Row does not exist | not-found message (Req 1.3) |
| `state_transition_rejected` | `save_tailor_draft_validated` raised `StateTransitionError` (defensive; should not occur given the `status_not_allowed` pre-check) | internal error message (8.4) + ERROR log (9.4) |

Only `cascade_exhausted`, `quota`, `veto`, `exception` and `state_transition_rejected` are `Generation_Failure`s that (a) move the application to `needs_human` with a descriptive note and (b) start the Generation_Cooldown; `status_not_allowed` and `not_found` are rejections before any generation starts and never touch the cooldown.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Existing documents are always sent, regardless of status

*For any* Application that has a CV file on disk and a non-empty cover letter in `tailor_json`, regardless of its current status, requesting its Documents SHALL send both the CV and the cover letter as Reply_Messages, and SHALL NOT start an On_Demand_Generation.

**Validates: Requirements 1.1, 1.2, 7.3**

### Property 2: Generation starts exactly for Draft_Stage_Status applications without Documents

*For any* Application in status `found` or `needs_human` that has no Documents, requesting its Documents SHALL start exactly one On_Demand_Generation, and the Progress_Notice SHALL be sent before that generation's completion is observed.

**Validates: Requirements 2.1, 2.2**

### Property 3: Request handling never blocks the event loop

*For any* in-flight On_Demand_Generation or Tailor_Lock wait of arbitrary duration, an unrelated command or callback issued while it is pending SHALL be handled and return without waiting for the generation or the lock wait to finish.

**Validates: Requirements 2.4, 5.3**

### Property 4: Successful generation always yields `drafted` and sends the Documents, from either starting status

*For any* Application in status `found` or `needs_human`, when `run_one` produces a successful `GenerationResult`, the Application's status SHALL become `drafted`, its stored CV path and cover letter SHALL match the generated output, and the Control_Plane SHALL send both as Reply_Messages to the original Request_Message.

**Validates: Requirements 2.5, 2.7, 9.1, 9.2**

### Property 5: The single-application operation and the batch run agree on outcome for the same input

*For any* job row and veto-phrase set, running the shared per-row generation logic directly SHALL produce the same persisted fields (tailored content, PDF/report paths, brand color) and the same veto outcome whether it is invoked through `run_one(app_id)` or as part of `run()`'s batch loop over a list containing that row.

**Validates: Requirements 2.6, 10.2**

### Property 6: `/reintentar` and the `viewdocs` button are equivalent for the same application state

*For any* Application state and chat, sending `/reintentar <id>` SHALL produce the same decision (send documents, start generation, reject with the same reason category) as pressing the `viewdocs:<id>` button would for an Application in that same state.

**Validates: Requirements 3.1**

### Property 7: Invalid `/reintentar` arguments always yield a usage reply and never start generation

*For any* string that is empty, non-numeric, or otherwise not a bare non-negative integer, sending `/reintentar <that string>` SHALL send a Reply_Message describing the command's correct usage and SHALL NOT start an On_Demand_Generation.

**Validates: Requirements 3.2**

### Property 8: Every reply of a Documents_Request is linked to its Request_Message

*For any* Documents_Request, whether triggered by the `viewdocs` button or by `/reintentar`, every message the Control_Plane sends as part of handling that request (Progress_Notice, CV, cover letter, or any rejection/error reply) SHALL carry `reply_to_message_id` set to the identifier of that request's triggering message.

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 9: The Tailor_Lock is held by at most one generation at a time

*For any* interleaving of a scheduled Tailor run and one or more On_Demand_Generations, at no point do both a scheduled run and an on-demand generation hold the Tailor_Lock simultaneously; each waits for the other to release it before calling the Gemini_Client.

**Validates: Requirements 5.1, 5.2**

### Property 10: Duplicate requests while a generation is in flight never start a second one

*For any* Application and any number of Documents_Requests arriving while a generation for that Application is running or queued, exactly one On_Demand_Generation SHALL be active for that Application, and every request beyond the first SHALL receive a Reply_Message stating that generation is already in progress.

**Validates: Requirements 6.1, 6.2**

### Property 11: The cooldown gate depends on outcome and elapsed time, not just recency

*For any* Application whose most recent completed On_Demand_Generation ended in a Generation_Failure at time T, a Documents_Request arriving at time T + d SHALL be rejected with the remaining time reported in minutes when d is less than the configured Generation_Cooldown, SHALL be allowed to start a new generation when d is greater than or equal to the cooldown, and a successful generation SHALL make the cooldown inapplicable to any later request for that Application regardless of elapsed time.

**Validates: Requirements 6.3, 6.4, 6.6**

### Property 12: Past_Draft_Status applications without Documents never generate, and the reply names the real status

*For any* Application whose status is not `found`, `needs_human`, or `drafted`, and which has no Documents, requesting its Documents SHALL NOT start an On_Demand_Generation, and the Reply_Message SHALL name that exact status.

**Validates: Requirements 7.1, 7.2**

### Property 13: `run_one` is a no-op for Past_Draft_Status applications

*For any* Application whose status is not `found` or `needs_human`, calling `run_one(app_id)` SHALL leave its status, `pdf_path`, `html_path`, `tailor_json` and `gaps_report_path` unchanged and SHALL return a failure result without calling the Gemini_Client.

**Validates: Requirements 7.4**

### Property 14: Any Generation_Failure is reported with a reason and demoted to `needs_human`, keeping prior Documents

*For any* simulated failure cause (cascade exhaustion, veto violations, or an injected exception) occurring during `run_one`, the Control_Plane SHALL send a Reply_Message stating the Documents were not generated together with a reason, the Application's status SHALL become `needs_human` with a note describing that reason, and any CV path or cover letter that existed before the attempt SHALL be unchanged afterward.

**Validates: Requirements 8.1, 8.4, 8.5, 8.6**

### Property 15: Veto violation replies list every detected phrase

*For any* non-empty set of veto phrases that the generated content triggers, the failure Reply_Message SHALL contain each of those phrases.

**Validates: Requirements 8.3**

### Property 16: The legacy "not yet uploaded" wording never appears for documents that were never generated

*For any* reply produced for an Application in `found` or `needs_human` with no Documents (whether the reply is the Progress_Notice, a rejection, or a failure message), the text SHALL NOT contain "puede que aún no se haya subido".

**Validates: Requirements 8.7**

### Property 17: A rejected validated-save transition is reported as an internal error and logged

*For any* Application whose status changes between the pre-check and the validated save (so `save_tailor_draft_validated` raises `StateTransitionError`), the Control_Plane SHALL send the same internal-error Reply_Message used for unexpected exceptions and SHALL log the rejected transition at ERROR level; the Application SHALL NOT be left in status `drafted`.

**Validates: Requirements 9.3, 9.4**

### Property 18: `run_one` ignores `max_daily_drafts` and never touches other applications

*For any* configured `max_daily_drafts` value (including 0) and any set of other applications already drafted today, calling `run_one(app_id)` for an eligible `app_id` SHALL proceed, and no application other than `app_id` SHALL have its status or stored artifacts changed by the call.

**Validates: Requirements 10.3, 10.5**

### Property 19: `run_one`'s returned result always matches the real outcome

*For any* simulated outcome of the underlying generation call (success, veto failure, cascade exhaustion, or exception), the `GenerationResult` returned by `run_one` SHALL have `success` and `failure_kind` consistent with that outcome.

**Validates: Requirements 10.4**

### Property 20: Secrets never reach a log record

*For any* log record emitted while handling a Documents_Request or an On_Demand_Generation, even when the underlying text (e.g. an exception message) happens to contain the configured `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN` or `SYNC_TOKEN` value, the emitted record SHALL NOT contain that value.

**Validates: Requirements 11.6**

### Consolidation Notes

The prework identified several groups of acceptance criteria that reduce to the same underlying check; they were consolidated as follows before finalizing the list above:
- 1.1/1.2/7.3 → Property 1 (one "existing documents" property parameterized over status).
- 2.5/2.7/9.1/9.2 → Property 4 (one "successful generation" property parameterized over starting status, since 9.1/9.2 are exactly 2.7 restated per starting status).
- 2.6/10.2 → Property 5 (same equivalence check, requirement cites both).
- 2.4/5.3 → Property 3 (both assert the event loop keeps serving other updates during a long tailor operation, one while generating, one while waiting on the lock).
- 5.1/5.2 → Property 9 (one mutual-exclusion invariant over the shared lock, stated for both directions).
- 6.1/6.2 → Property 10 (the "already in progress" reply is the direct consequence of the duplicate-start guard; one property covers both).
- 6.3/6.4/6.6 → Property 11 (all three describe one decision function: cooldown-gate(now, last_failure_at, cooldown_seconds)).
- 7.1/7.2 → Property 12 (the named-status reply is produced exactly when generation is refused for this reason).
- 8.1/8.4/8.5/8.6 → Property 14 (one property over "any failure", since the umbrella reporting/state/preservation behavior does not depend on which specific failure cause triggered it; 8.2's quota wording and 8.3's veto-phrase content are kept as their own checks — 8.2 as an example, 8.3 as Property 15 since the phrase list varies with input — rather than folded into Property 14, because they assert specific text/content, not the general outcome).
- 9.3/9.4 → Property 17 (the rejection-reporting behavior is one code path).

## Error Handling

- **Row not found** (`db.get_by_id` returns `None`): existing behavior in `send_documents` today; `request_documents` keeps the same "No encontré la postulación #N." reply and never starts generation.
- **Status outside `DRAFT_STAGE_STATUSES` and not `drafted`-with-documents**: reply names the actual status (Requirement 7.2) using the same Spanish-language style as other Control_Plane replies; no generation, no cooldown write, no status change.
- **Generation already running/queued**: looked up via `self._generations`; checked and inserted under a single `asyncio` lock-free check-then-set because the Control_Plane runs on one event loop thread (no `await` between the check and the task creation), so no two concurrent handlers can both pass the check for the same `app_id`.
- **Cooldown active**: `_remaining_cooldown_seconds(app_id)` compares `time.monotonic()` against `_last_failure_at[app_id]`; the reply reports `ceil(remaining_seconds / 60)` minutes. `_last_failure_at` is only set on a `Generation_Failure` outcome and is deleted on a success, implementing Requirement 6.6 directly (no entry ⇒ no cooldown check).
- **No `run_one_tailor` configured** (`set_run_one_tailor` never called, e.g. the daemon has no `tailor` agent wired): `request_documents` short-circuits before the status/cooldown checks with "generation is not available in this process" and never starts a background task (Requirement 5.5). This mirrors the existing `_run_tailor is None` guard pattern in `cmd_agregar`.
- **Gemini_Client exhausts the cascade with only quota errors**: `GenerationResult.failure_kind = "quota"`; the reply uses the fixed quota-exhausted wording (Requirement 8.2) instead of the generic failure reason.
- **Gemini_Client exhausts the cascade for other reasons, or `tailor_cv` raises inside `_generate_with_retry`'s final re-raise**: caught in `run_one`'s wrapper (mirroring `run()`'s existing `except Exception` per row), classified as `cascade_exhausted` or `exception`, and the application is moved to `needs_human` with a note built from the exception text — reusing the existing pattern in `run()`'s `except Exception` branch (`agents/tailor.py:148-153`).
- **Veto phrases detected after the retry**: same `_tailor_with_retry` used by `run()` today; `run_one` uses the returned `violations` list both for the `needs_human` note and for the Telegram reply (Requirement 8.3), listing every phrase.
- **`save_tailor_draft_validated` raises `StateTransitionError`**: can only happen if the row's status changed between `run_one`'s status pre-check and the save (e.g. a concurrent `/manual` → `discarded` action landed in between, since `run_one` does not hold any row-level lock across the whole Gemini call — only the Tailor_Lock, which guards Gemini concurrency, not arbitrary concurrent Telegram button presses on the same row). This is treated identically to an unexpected exception: internal-error reply, ERROR log with the rejected `(from_status, to_status)`, in-progress mark released, no cooldown change beyond the generic failure path, and the row is left exactly as the concurrent action set it (not forced to `needs_human`) since overwriting a `discarded`/`applied` row would itself be a correctness bug.
- **Needs-human re-save of a new failure note**: when `run_one` fails for an application that was already `needs_human` (retried via `/reintentar`), the note must be updated without a status change. `update_status(app_id, "needs_human", note)` is called with `new_status == current_status`; since `TRANSITION_GRAPH["needs_human"]` does not include `needs_human` itself, this requires one small, narrowly-scoped addition: `update_status` allows `new_status == current_status` unconditionally (a no-op transition that only updates `notes`/`updated_at` and still writes a `status_history` row), without widening `TRANSITION_GRAPH` for any other pair. This same-state allowance is generic (already implicitly needed for `found -> found` style note updates) and does not touch the `needs_human -> drafted` question decided above.
- **Telegram rejects a reply because the Request_Message no longer exists**: `_reply_to` catches the specific "message to reply to not found" `BadRequest`, logs a warning, and resends the identical content without `reply_to_message_id` (Requirement 4.4), following the same resilience pattern already used for other Telegram send failures in `_reply`/`_send_cv`/`_send_cover_letter`.
- **Unexpected exception anywhere else in the background task**: caught at the outermost level of the background task wrapper (never lets an exception escape into `asyncio`'s default unhandled-task-exception logging), reported as the generic internal-error reply, logged at ERROR with the stack trace (Requirement 11.5), and the in-progress mark for that `app_id` is always released in a `finally` block so a later request is never stuck behind a dead task (Requirement 8.4).

## Testing Strategy

**Unit and integration tests** cover the fixed-text and configuration-branch requirements that do not benefit from randomized input: the `/start` help text and command menu listing (3.3), the Progress_Notice and lock-queued wording (2.3, 5.4), the no-`run_one_tailor`-configured branch (5.5), the quota-specific and "file missing from storage" wording (8.2, 8.8), the reply-fallback-without-`reply_to_message_id` path (4.4), the Generation_Cooldown default-from-config behavior (6.5), the five INFO/ERROR logging call sites (11.1-11.5), and the documentation checks (12.1-12.3, extending the existing `tests/unit/test_docs.py` guide-consistency checks). These follow the project's existing style in `tests/unit/test_telegram_bot.py` and `tests/integration/test_tailor_agent.py` (fake bot/DB fixtures, `caplog`).

**Property-based tests** use `hypothesis`, the library already in use in this codebase (see `.hypothesis/` and `_st_p2`/`_st_p6`-style strategies in `tests/unit/test_telegram_bot.py`). Each property below is implemented as a single Hypothesis test, minimum 100 examples (`@settings(max_examples=100)` or higher, matching the file's existing convention), tagged with a comment referencing its design property number:

- Property 1 → generate random status/document-existence combinations; assert send-vs-generate decision.
- Property 2 → generate random `found`/`needs_human` rows without documents; assert generation starts and notice precedes completion (using a controllable fake `run_one_tailor` gated by an `asyncio.Event`).
- Property 3 → generate random delay durations for a fake generation; assert an unrelated `/status` call resolves before the delay elapses.
- Property 4 → generate random starting status (`found`/`needs_human`) and random `TailorOutput`-shaped content; assert resulting status and sent documents.
- Property 5 → generate random job rows and veto-phrase sets; compare `run_one` output fields against `run()`'s output for the same row.
- Property 6 → generate random application states; assert `/reintentar` and `viewdocs` produce the same decision category.
- Property 7 → generate random invalid argument strings (empty, alphabetic, floats, negative numbers, strings with embedded digits and letters); assert usage reply and no generation.
- Property 8 → generate random request sources and outcomes; assert every sent message's `reply_to_message_id`.
- Property 9 → generate random interleavings (via controlled `asyncio.Event`s) of a scheduled run and 1-3 on-demand generations; assert the lock's internal "held" flag is never true for two holders at once.
- Property 10 → generate random counts (2-10) of near-simultaneous requests for the same `app_id`; assert exactly one task was created and the rest got the "in progress" reply.
- Property 11 → generate random elapsed times and a random configured cooldown; assert the boundary and the post-success reset.
- Property 12 → generate random non-draft-stage, non-`drafted` statuses; assert no generation and the exact status appears in the reply.
- Property 13 → generate random Past_Draft_Status rows with random existing artifact values; call `run_one`; assert no field changed and no Gemini call.
- Property 14 → generate random injected failure causes; assert reply content category, resulting status/note, and unchanged prior artifacts.
- Property 15 → generate random non-empty subsets of `veto_phrases` injected into generated content; assert all appear in the reply.
- Property 16 → generate random reply scenarios for documents-never-generated applications; assert the forbidden substring is absent.
- Property 17 → simulate a status change between pre-check and save; assert internal-error reply, ERROR log, and final status unaffected by the save attempt.
- Property 18 → generate random `max_daily_drafts` values and random sets of other applications' statuses/artifacts; assert `run_one` proceeds and other rows are untouched.
- Property 19 → generate random simulated outcomes; assert `GenerationResult` fields match.
- Property 20 → generate random secret values and random text containing them at random positions; assert redacted log output never contains the secret.

Unit tests remain the primary tool for the small number of concrete examples per failure category (one example each for quota, veto, exception) and for wiring checks (`cli.py`'s `run_one_tailor` lock wrapper behaves like the existing `run_tailor` wrapper); property tests own the combinatorial state-and-timing space (status × documents × lock contention × cooldown × failure cause) where hand-picked examples would under-cover the boundary and interleaving cases that matter most for this feature (lock mutual exclusion, cooldown boundaries, and the state-machine guard).
