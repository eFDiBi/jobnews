"""Local_Worker loop (``--mode worker``).

A 60-second tick compares wall-clock timestamps with ``is_due``. After the Mac sleeps, the
elapsed time already exceeds each interval, so the catch-up runs on the next tick.

Tasks (design "Worker scheduling"):
  * heartbeat   every tick (60 s)  -> ``POST /heartbeat``
  * apply       every 5 minutes
  * enrichment  every ``enrichment_interval_minutes`` (default 15), immediately at start

A ``fcntl.flock`` lock on ``worker.lock`` prevents two worker processes. Tasks run one after
another inside the loop and Enrichment is additionally guarded by an ``asyncio.Lock``, so two
Enrichment runs can never overlap. ``SyncUnavailableError`` ends only the task that raised it
and leaves its schedule untouched, so it is retried on the next tick.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional

from jobnews import config as config_module
from jobnews.remote_db import SyncUnavailableError

try:  # fcntl is POSIX only; the worker targets macOS/Linux.
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
HEARTBEAT_INTERVAL = timedelta(seconds=60)
APPLY_INTERVAL = timedelta(minutes=5)
LOCK_FILE_NAME = "worker.lock"


class WorkerAlreadyRunningError(RuntimeError):
    """Another worker process holds the lock."""


def is_due(last_run: Optional[datetime], now: datetime, interval: timedelta) -> bool:
    """True when the task never ran or at least ``interval`` has elapsed since ``last_run``."""
    if last_run is None:
        return True
    return now - last_run >= interval


@contextlib.contextmanager
def worker_lock(path: Optional[Path] = None) -> Iterator[Path]:
    """Hold an exclusive non-blocking ``flock`` for the life of the worker process."""
    lock_path = Path(path) if path is not None else config_module.DATA_DIR / LOCK_FILE_NAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+")
    try:
        if fcntl is not None:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise WorkerAlreadyRunningError(f"another worker holds {lock_path}") from exc
        yield lock_path
    finally:
        if fcntl is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()


class Worker:
    """Schedules heartbeat, Apply and Enrichment on a polling tick."""

    def __init__(
        self,
        db: Any,
        apply_agent: Any,
        enrichment_agent: Any,
        *,
        enrichment_interval_minutes: int = 15,
        apply_interval: timedelta = APPLY_INTERVAL,
        heartbeat: bool = True,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.db = db
        self.apply_agent = apply_agent
        self.enrichment_agent = enrichment_agent
        self.enrichment_interval = timedelta(minutes=max(1, int(enrichment_interval_minutes)))
        self.apply_interval = apply_interval
        self.heartbeat_enabled = heartbeat
        self._clock = clock
        self._enrichment_lock = asyncio.Lock()
        self.last_run: Dict[str, Optional[datetime]] = {"heartbeat": None, "apply": None, "enrichment": None}

    async def _run_task(self, name: str, coro_factory: Callable[[], Any]) -> bool:
        """Run one task. Returns True when the schedule should advance."""
        try:
            await coro_factory()
            return True
        except SyncUnavailableError as exc:
            logger.warning("[Worker] %s: sync API unavailable, retrying next tick: %s", name, exc)
            return False
        except Exception as exc:
            logger.exception("[Worker] %s failed: %s", name, exc)
            return True

    async def _heartbeat(self) -> None:
        await asyncio.to_thread(self.db.heartbeat)

    async def _apply(self) -> None:
        await self.apply_agent.run()

    async def _enrichment(self) -> None:
        if self._enrichment_lock.locked():
            logger.info("[Worker] Enrichment already running; skipped")
            return
        async with self._enrichment_lock:
            await self.enrichment_agent.run()

    async def tick(self) -> Dict[str, bool]:
        """Run every task that is due now. Returns which tasks ran."""
        ran: Dict[str, bool] = {}
        tasks = (
            ("heartbeat", HEARTBEAT_INTERVAL, self._heartbeat, self.heartbeat_enabled),
            ("apply", self.apply_interval, self._apply, True),
            ("enrichment", self.enrichment_interval, self._enrichment, True),
        )
        for name, interval, factory, enabled in tasks:
            if not enabled:
                continue
            now = self._clock()
            if not is_due(self.last_run[name], now, interval):
                continue
            ran[name] = True
            if await self._run_task(name, factory):
                self.last_run[name] = now
        return ran


async def run_loop(
    worker: Worker,
    *,
    lock_path: Optional[Path] = None,
    tick_seconds: float = TICK_SECONDS,
    max_ticks: Optional[int] = None,
    sleep: Callable[[float], Any] = asyncio.sleep,
) -> None:
    """Acquire the lock and tick until cancelled (or ``max_ticks`` ticks have run)."""
    with worker_lock(lock_path):
        logger.info("[Worker] started (tick=%ss)", tick_seconds)
        ticks = 0
        while max_ticks is None or ticks < max_ticks:
            await worker.tick()
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                break
            await sleep(tick_seconds)
