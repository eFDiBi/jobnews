"""Health tracking: stale agents, Local_Worker sync age and Gemini quota streaks.

The decision functions are pure (no clock, no I/O) so they can be tested directly.
The small async helpers below them wire those decisions to ``agent_state``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

logger = logging.getLogger(__name__)

STALE_FACTOR = 2
WORKER_STALE_AFTER = timedelta(hours=48)
QUOTA_ALERT_STREAK = 3
HEALTH_CHECK_MINUTES = 30
SCAN_DAYS = 8  # long enough to span a weekend gap in weekday-only schedules

AGENT_OK_PREFIX = "agent_last_ok:"
WORKER_SYNC_KEY = "worker_last_sync"
QUOTA_STREAK_KEY = "quota_fail_streak"

Notify = Callable[[str], Awaitable[None]]


# -- pure decisions ---------------------------------------------------------

def is_stale(last_success: datetime, interval: timedelta, now: datetime) -> bool:
    """True when more than ``STALE_FACTOR`` times the expected interval has passed."""
    return (now - last_success) > STALE_FACTOR * interval


def stale_agents(
    last_runs: Mapping[str, datetime],
    intervals: Mapping[str, timedelta],
    now: datetime,
) -> List[str]:
    """Sorted names of agents whose last success is stale. Agents without an interval are skipped."""
    return sorted(
        name for name, last in last_runs.items()
        if name in intervals and is_stale(last, intervals[name], now)
    )


def worker_unsynced(last_sync: Optional[datetime], now: datetime, approved_count: int) -> bool:
    """Warn when applications await the worker and it has not synced for over 48 hours."""
    if approved_count <= 0:
        return False
    return last_sync is None or (now - last_sync) > WORKER_STALE_AFTER


def next_streak(prev: int, quota_failed: bool) -> Tuple[int, bool]:
    """Return ``(new_streak, alert)``; the alert fires only when the streak becomes 3."""
    new = prev + 1 if quota_failed else 0
    return new, new == QUOTA_ALERT_STREAK


# -- helpers ----------------------------------------------------------------

def agent_key(agent_class_name: str) -> str:
    """``ScoutAgent`` -> ``scout``."""
    name = agent_class_name[:-5] if agent_class_name.endswith("Agent") else agent_class_name
    return name.lower()


def parse_ts(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 string to an aware UTC datetime; None if missing or invalid."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def record_agent_ok(db: Any, agent_class_name: str, now: Optional[datetime] = None) -> None:
    """Write ``agent_last_ok:<name>``; a state-store failure never breaks the run."""
    if db is None or not hasattr(db, "set_state"):
        return
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    try:
        db.set_state(AGENT_OK_PREFIX + agent_key(agent_class_name), stamp)
    except Exception as exc:
        logger.warning("Could not record last success of %s: %s", agent_class_name, exc)


def is_quota_error(exc: BaseException) -> bool:
    text = str(exc)
    return "429" in text or "RESOURCE_EXHAUSTED" in text


def update_quota_streak(db: Any, quota_failed: bool) -> bool:
    """Persist the streak after a scheduled run. Returns True when an alert is due."""
    if db is None or not hasattr(db, "get_state"):
        return False
    try:
        prev = int(db.get_state(QUOTA_STREAK_KEY) or 0)
    except (TypeError, ValueError):
        prev = 0
    streak, alert = next_streak(prev, quota_failed)
    try:
        db.set_state(QUOTA_STREAK_KEY, str(streak))
    except Exception as exc:
        logger.warning("Could not persist quota streak: %s", exc)
        return False
    return alert


def expected_intervals(scheduler: Any, now: datetime) -> Dict[str, timedelta]:
    """Largest gap between consecutive fire times per agent over the next ``SCAN_DAYS`` days.

    Chained agents (tailor after scout, prep after inbox) inherit their parent's interval.
    """
    horizon = now + timedelta(days=SCAN_DAYS)
    fires: Dict[str, List[datetime]] = {}
    for job in scheduler.get_jobs():
        trigger = getattr(job, "trigger", None)
        if trigger is None or not getattr(job, "name", None):
            continue
        prev: Optional[datetime] = None
        cursor = now
        for _ in range(2000):
            nxt = trigger.get_next_fire_time(prev, cursor)
            if nxt is None or nxt > horizon:
                break
            fires.setdefault(job.name, []).append(nxt)
            prev = cursor = nxt
    out: Dict[str, timedelta] = {}
    for name, times in fires.items():
        times.sort()
        if len(times) >= 2:
            out[name] = max(b - a for a, b in zip(times, times[1:]))
    for child, parent in (("tailor", "scout"), ("prep", "inbox")):
        if parent in out and child not in out:
            out[child] = out[parent]
    out.pop("backup", None)
    out.pop("health", None)
    return out


async def check_stale_agents(
    db: Any,
    scheduler: Any,
    baseline: datetime,
    notify: Optional[Notify],
    alerted: Dict[str, str],
    now: Optional[datetime] = None,
) -> List[str]:
    """Alert once per stale episode for each agent. ``baseline`` stands in for a missing last success."""
    now = now or datetime.now(timezone.utc)
    intervals = expected_intervals(scheduler, now)
    last_runs: Dict[str, datetime] = {}
    for name in intervals:
        last_runs[name] = parse_ts(db.get_state(AGENT_OK_PREFIX + name)) or baseline
    stale = stale_agents(last_runs, intervals, now)
    for name in list(alerted):
        if name not in stale:
            del alerted[name]  # recovered; a later stall alerts again
    for name in stale:
        stamp = last_runs[name].isoformat()
        if alerted.get(name) == stamp:
            continue
        alerted[name] = stamp
        logger.error("Agent %s has not completed a run within 2x its interval (last ok %s)", name, stamp)
        if notify is not None:
            try:
                await notify(f"*AGENTE SIN ACTIVIDAD:* `{name}` no completó una corrida en más de 2 veces su intervalo.")
            except Exception as exc:
                logger.error("Could not send stale-agent message (%s)", type(exc).__name__)
    return stale


def register_health_job(scheduler: Any, app: Any) -> None:
    """Add the 30-minute stale-agent check (cloud role) to an APScheduler instance."""
    from apscheduler.triggers.interval import IntervalTrigger

    baseline = datetime.now(timezone.utc)
    alerted: Dict[str, str] = {}

    def _sender() -> Optional[Notify]:
        plane = getattr(app, "telegram", None)
        return plane.send_text if plane is not None else None

    async def job() -> None:
        try:
            await check_stale_agents(app.db, scheduler, baseline, _sender(), alerted)
        except Exception:
            logger.exception("Stale-agent check failed")

    scheduler.add_job(
        job,
        IntervalTrigger(minutes=HEALTH_CHECK_MINUTES),
        id="health@30m",
        name="health",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=None,
    )


def worker_status_lines(db: Any, now: Optional[datetime] = None) -> List[str]:
    """``/status`` lines: last Local_Worker sync and the 48-hour warning."""
    now = now or datetime.now(timezone.utc)
    last = parse_ts(db.get_state(WORKER_SYNC_KEY))
    approved = int(db.get_funnel_counts().get("approved", 0))
    lines = [
        "",
        "*Local_Worker:*",
        "- Última sincronización: " + (last.strftime("%Y-%m-%d %H:%M UTC") if last else "nunca"),
    ]
    if worker_unsynced(last, now, approved):
        lines.append(
            f"- *ATENCIÓN:* el worker no sincroniza hace más de 48 h y hay {approved} postulación(es) en `approved`."
        )
    return lines


def worker_status_text(db: Any) -> str:
    """Extra ``/status`` text, only in the cloud role (standalone output is unchanged)."""
    from jobnews.roles import Role, get_active_role

    if get_active_role() is not Role.CLOUD:
        return ""
    try:
        return "\n".join(worker_status_lines(db))
    except Exception as exc:
        logger.warning("Could not build worker sync status: %s", exc)
        return ""
