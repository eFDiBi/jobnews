"""Unit tests for the Local_Worker loop (task 5.9)."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given, settings, strategies as st

from jobnews import cli
from jobnews.remote_db import SyncUnavailableError
from jobnews.worker import (
    Worker, WorkerAlreadyRunningError, is_due, run_loop, worker_lock,
)

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


@settings(max_examples=100)
@given(st.integers(0, 10_000), st.integers(1, 10_000))
def test_is_due_iff_interval_elapsed(elapsed, interval):
    assert is_due(T0, T0 + timedelta(seconds=elapsed), timedelta(seconds=interval)) == (elapsed >= interval)


def test_is_due_never_ran():
    assert is_due(None, T0, timedelta(hours=1))


class FakeDB:
    def __init__(self):
        self.beats = 0

    def heartbeat(self):
        self.beats += 1


class FakeAgent:
    def __init__(self, exc=None):
        self.runs = 0
        self.exc = exc

    async def run(self):
        self.runs += 1
        if self.exc:
            raise self.exc


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def make(apply_exc=None, **kw):
    clock = Clock()
    db, ap, en = FakeDB(), FakeAgent(apply_exc), FakeAgent()
    return Worker(db, ap, en, clock=clock, **kw), db, ap, en, clock


def test_first_tick_runs_everything_then_schedule():
    w, db, ap, en, clock = make()
    asyncio.run(w.tick())
    assert (db.beats, ap.runs, en.runs) == (1, 1, 1)
    clock.now = T0 + timedelta(seconds=60)
    asyncio.run(w.tick())
    assert (db.beats, ap.runs, en.runs) == (2, 1, 1)
    clock.now = T0 + timedelta(minutes=5)
    asyncio.run(w.tick())
    assert (ap.runs, en.runs) == (2, 1)
    clock.now = T0 + timedelta(minutes=15)  # e.g. after the Mac slept
    asyncio.run(w.tick())
    assert (ap.runs, en.runs) == (3, 2)


def test_sync_unavailable_is_caught_and_retried_next_tick():
    w, db, ap, en, clock = make(apply_exc=SyncUnavailableError("down"))
    asyncio.run(w.tick())
    assert en.runs == 1  # other tasks unaffected
    clock.now = T0 + timedelta(seconds=60)
    asyncio.run(w.tick())
    assert ap.runs == 2  # retried at next tick, not after 5 minutes


def test_enrichment_never_overlaps():
    started = []

    class Slow(FakeAgent):
        async def run(self):
            started.append(1)
            await asyncio.sleep(0.05)

    clock = Clock()
    w = Worker(FakeDB(), FakeAgent(), Slow(), clock=clock)

    async def go():
        await asyncio.gather(w._enrichment(), w._enrichment())

    asyncio.run(go())
    assert len(started) == 1


def test_lock_is_exclusive(tmp_path):
    p = tmp_path / "worker.lock"
    with worker_lock(p):
        with pytest.raises(WorkerAlreadyRunningError):
            with worker_lock(p):
                pass
    with worker_lock(p):
        pass


def test_run_loop_max_ticks(tmp_path):
    w, db, ap, en, _ = make()

    async def nosleep(_):
        return None

    asyncio.run(run_loop(w, lock_path=tmp_path / "l", max_ticks=1, sleep=nosleep))
    assert en.runs == 1


def test_build_worker_requires_sync_settings(tmp_path):
    from jobnews.models import ConfigurationError
    with pytest.raises(ConfigurationError):
        cli.build_worker(cli.config_module.CONFIG_PATH, simulate=True, environ={})
