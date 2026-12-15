"""Small exponential-backoff helper."""
from __future__ import annotations


def backoff_delay(attempt: int, base: float = 2, cap: float = 300) -> float:
    """Delay in seconds before retry number ``attempt`` (0-based): base**attempt, capped.

    Non-decreasing in ``attempt`` and never above ``cap``.
    """
    attempt = max(0, int(attempt))
    if base <= 1:
        return float(min(1.0, cap))
    delay = 1.0
    for _ in range(attempt):
        delay *= base
        if delay >= cap:
            return float(cap)
    return float(min(delay, cap))
