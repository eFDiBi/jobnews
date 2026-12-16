# Design Document

## Overview

`GeminiBrain._generate_with_retry` currently switches to one `models.fallback` model only after repeated 503 errors, and waits 38 seconds on a 429. This design replaces that with an ordered Cascade_Chain of Free Tier models. Each Free Tier model has its own quota, so a 429 moves to the next model at once.

Key decisions:

- **Config:** add `models.cascade: List[str]` to `ModelsConfig`, defaulting to the eight Free Tier models in rank order. `fallback` stays for backward compatibility and is appended to the chain when it is not already present.
- **Blocked list:** a module constant `BLOCKED_MODELS` in `config.py` holds `gemini-4-carbon`, `gemini-4-neon`, `gemini-3.1-pro-preview` and `gemini-3.7-flash`. They are stripped from the cascade at config load (with a warning) and again when the chain is built.
- **Pure chain builder:** `build_cascade_chain(requested, cascade, fallback)` is a pure function in `config.py`. It holds all ordering rules and is the target of property tests.
- **No sleep on 429:** a Quota_Error advances to the next model immediately. A 503 retries the same model once (8 s wait), then advances.
- **Requested model stays first:** `fast` and `reasoning` keep their meaning. The default config value `gemini-3.5-flash-lite` is rank 7, so users may want to set `fast` to `gemini-4-hydrogen`. This design does not change `config.yaml` values for `fast`/`reasoning`.

## Architecture

```mermaid
flowchart TD
    A[_generate_with_retry model, contents] --> B[build_cascade_chain]
    B --> C{next model in chain?}
    C -- no --> X[raise last error]
    C -- yes --> D[pace: min_seconds_between_calls]
    D --> E[generate_content]
    E -- success --> F[ok_calls += 1, return]
    E -- 402 --> G[quota_errors += 1, raise]
    E -- 429 or 404 --> C
    E -- 503 --> H{second 503 on this model?}
    H -- no --> I[sleep 8s x attempt] --> D
    H -- yes --> C
    E -- other --> Y[raise]
```

When the chain is exhausted, the client increments `quota_errors` once only if every failure was a Quota_Error (Requirement 4.5, 5.3).

## Components and Interfaces

### `config.py`

```python
FREE_TIER_CASCADE: List[str] = [
    "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash",
    "gemini-3-flash-preview", "gemma-4-31b-it", "gemma-4-26b-a4b-it",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
]
BLOCKED_MODELS: frozenset[str] = frozenset({
    "gemini-4-carbon", "gemini-4-neon",
    "gemini-3.1-pro-preview", "gemini-3.7-flash",
})

class ModelsConfig(BaseModel):
    fast: str
    reasoning: str
    fallback: str = "gemini-3.8-flash"
    cascade: List[str] = Field(default_factory=lambda: list(FREE_TIER_CASCADE))
    min_seconds_between_calls: float = 4.5

    # validator: reject blank entries (ValueError); strip BLOCKED_MODELS with logger.warning

def build_cascade_chain(requested: str, cascade: Sequence[str], fallback: str) -> List[str]: ...
```

`build_cascade_chain` returns `[requested] + cascade (minus requested) + [fallback]`, then drops duplicates (keeping the first occurrence) and Blocked_Models. If `requested` is blocked, a warning is logged and the chain starts at the first non-blocked cascade entry.

### `llm_client.py`

- `GeminiBrain.__init__` and `StubGeminiBrain.__init__` store `self.cascade = config.models.cascade`.
- `_generate_with_retry(model, contents, config_obj, max_retries=4)` keeps its signature. The `max_retries` argument now bounds 503 attempts per model (capped at 2 by Requirement 5.1), and the loop runs over the chain.
- Error classification moves to a small helper `_classify_error(exc) -> Literal["billing","quota","unavailable","not_found","other"]`, using the same string checks as the current code plus `404`/`NOT_FOUND`.
- Log tags: `[Gemini-Cascade]` when switching model and when a non-requested model answers.

### Docs

`docs/GUIA_CONFIGURACION.md` (the `models.*` table) and `docs/GUIA_USUARIO.md` (troubleshooting table) gain the `models.cascade` entry and cascade log messages.

## Data Models

`config.yaml` (optional section, shown with defaults):

```yaml
models:
  fast: "gemini-4-hydrogen"
  reasoning: "gemini-4-hydrogen"
  cascade:
    - gemini-4-hydrogen
    - gemini-3.8-flash
    - gemini-3.6-flash
    - gemini-3-flash-preview
    - gemma-4-31b-it
    - gemma-4-26b-a4b-it
    - gemini-3.5-flash-lite
    - gemini-3.1-flash-lite
```

No database changes.

## Error Handling

| Error | Action |
|---|---|
| 402 Billing_Error | Count in `quota_errors`, log, raise immediately |
| 429 Quota_Error | Next model, no sleep. Chain exhausted: `quota_errors += 1`, raise last error |
| 404 Not_Found_Error | Warn naming the model, next model |
| 503 Unavailable_Error | Retry same model after `8 * attempt` s, then next model. Chain exhausted: raise, no `quota_errors` |
| Other | Raise immediately |
| Blank cascade entry | `ValidationError` at config load |
| Blocked entry in cascade | Removed with warning |

Callers already catch exceptions from `_generate_with_retry` and return empty results, so no caller changes are needed.

## Testing Strategy

- **Property tests** (Hypothesis, already used in the repo, minimum 100 examples each) for the chain builder and for the retry loop with a fake client.
- **Example tests** for the default list, config loading with and without `cascade`, blank entry rejection, blocked-entry stripping, 429/404/503/402/other error paths, `quota_errors` accounting and pacing across models. The fake client and `time.sleep` are patched.
- **Documentation:** reviewed manually.

## Correctness Properties

### Property 1: Chain excludes blocked models

*For any* requested model, cascade list and fallback, the result of `build_cascade_chain` contains no Blocked_Model.

**Validates: Requirements 2.3, 2.4**

### Property 2: Chain ordering and uniqueness

*For any* non-blocked requested model, cascade list and fallback, the chain starts with the requested model, contains no duplicates, preserves the relative order of the non-blocked cascade entries, and ends with the fallback when the fallback is not blocked and not already in the chain.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4**

### Property 3: Config strips blocked entries

*For any* cascade list that mixes valid and blocked models, `ModelsConfig(...).cascade` equals the input with the blocked entries removed and the order of the rest unchanged.

**Validates: Requirements 2.1**

### Property 4: First success wins and each model is tried once on quota errors

*For any* sequence of per-model outcomes where each model either succeeds or raises a Quota_Error, the client returns the response of the first succeeding model in the chain, calls each model at most once, and never sleeps for the retry delay. If no model succeeds, it raises and increments `quota_errors` exactly once.

**Validates: Requirements 4.1, 4.3, 4.5, 4.6**

### Property 5: Pacing across models

*For any* sequence of calls across a chain, the monotonic gap between consecutive API requests is at least `min_seconds_between_calls`.

**Validates: Requirements 6.3**

## Requirement Coverage

| Requirement | Covered by |
|---|---|
| 1.1 to 1.4 | `ModelsConfig.cascade`, example tests |
| 2.1 | Property 3 |
| 2.2 | Config validator, example test |
| 2.3, 2.4 | Property 1 |
| 3.1 to 3.4 | Property 2 |
| 4.1, 4.3, 4.5, 4.6 | Property 4 |
| 4.2, 4.4 | Example tests |
| 5.1 to 5.3 | Example tests (patched sleep) |
| 6.1, 6.2 | Example tests |
| 6.3 | Property 5 |
| 7.1, 7.2 | Documentation review |
| 7.3 | Example test on `StubGeminiBrain` |
