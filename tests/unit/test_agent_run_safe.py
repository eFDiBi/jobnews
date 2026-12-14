"""Unit tests for BaseAgent.run_safe (Task 8.6)."""
import asyncio
import logging
import types
from datetime import datetime

import pytest

from jobnews.agents.base import BaseAgent


class _Boom(BaseAgent):
    async def run(self):
        raise RuntimeError("boom")


class _Ok(BaseAgent):
    async def run(self, value=1):
        return value


def test_run_safe_swallows_and_logs(caplog):
    agent = _Boom(None, None, {}, None)
    with caplog.at_level(logging.ERROR, logger="jobnews.agents.base"):
        assert asyncio.run(agent.run_safe()) is None
    rec = caplog.records[-1]
    assert rec.agent == "_Boom"
    assert rec.exc_info is not None
    assert datetime.fromisoformat(rec.timestamp).utcoffset().total_seconds() == 0


def test_run_still_raises():
    with pytest.raises(RuntimeError):
        asyncio.run(_Boom(None, None, {}, None).run())


def test_run_safe_returns_result_and_forwards_args():
    assert asyncio.run(_Ok(None, None, {}, None).run_safe(value=5)) == 5


class _Cfg:
    agent_timeout_seconds = 5


def _fake_clock(monkeypatch, elapsed):
    ticks = iter([100.0, 100.0 + elapsed])
    # Patch the module's `time` reference only, so asyncio's own clock is untouched.
    fake = types.SimpleNamespace(monotonic=lambda: next(ticks))
    monkeypatch.setattr("jobnews.agents.base.time", fake)


def test_slow_run_logs_warning_without_cancelling(caplog, monkeypatch):
    _fake_clock(monkeypatch, 7.5)
    with caplog.at_level(logging.WARNING, logger="jobnews.agents.base"):
        assert asyncio.run(_Ok(None, None, {}, _Cfg()).run_safe(value=3)) == 3
    rec = caplog.records[-1]
    assert rec.levelno == logging.WARNING
    assert rec.agent == "_Ok"
    assert rec.elapsed_seconds == 7.5
    assert rec.timeout_seconds == 5
    assert "_Ok" in rec.getMessage() and "7.5" in rec.getMessage()


def test_slow_run_warns_even_when_run_raises(caplog, monkeypatch):
    _fake_clock(monkeypatch, 9.0)
    with caplog.at_level(logging.WARNING, logger="jobnews.agents.base"):
        assert asyncio.run(_Boom(None, None, {}, _Cfg()).run_safe()) is None
    assert any(r.levelno == logging.WARNING and r.agent == "_Boom" for r in caplog.records)


def test_fast_run_does_not_warn(caplog, monkeypatch):
    _fake_clock(monkeypatch, 1.0)
    with caplog.at_level(logging.WARNING, logger="jobnews.agents.base"):
        asyncio.run(_Ok(None, None, {}, _Cfg()).run_safe())
    assert not caplog.records
