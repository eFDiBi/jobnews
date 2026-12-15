"""Unit tests for health.py (Requirements 8.4, 9.3, 9.5)."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from jobnews import health
from jobnews.agents.base import BaseAgent
from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)


def test_is_stale_boundary():
    iv = timedelta(hours=1)
    assert not health.is_stale(NOW - timedelta(hours=2), iv, NOW)
    assert health.is_stale(NOW - timedelta(hours=2, seconds=1), iv, NOW)


def test_stale_agents_lists_only_stale():
    iv = {"scout": timedelta(hours=1), "inbox": timedelta(hours=1)}
    last = {"scout": NOW - timedelta(hours=5), "inbox": NOW - timedelta(minutes=10)}
    assert health.stale_agents(last, iv, NOW) == ["scout"]


def test_worker_unsynced():
    assert not health.worker_unsynced(None, NOW, 0)
    assert health.worker_unsynced(None, NOW, 1)
    assert not health.worker_unsynced(NOW - timedelta(hours=48), NOW, 1)
    assert health.worker_unsynced(NOW - timedelta(hours=49), NOW, 1)


def test_next_streak_alerts_only_at_third():
    streak, alerts = 0, []
    for failed in [True, True, True, True, False, True, True, True]:
        streak, alert = health.next_streak(streak, failed)
        alerts.append(alert)
    assert alerts == [False, False, True, False, False, False, False, True]


class _Brain:
    quota_errors = 0
    ok_calls = 0


class QuotaAgent(BaseAgent):
    def __init__(self, db, brain, notifier=None, fail_quota=True):
        super().__init__(db, brain, {}, SimpleNamespace(agent_timeout_seconds=120), notifier)
        self.fail_quota = fail_quota

    async def run(self):
        if self.fail_quota:
            self.brain.quota_errors += 1
        return "ok"


class _Notifier:
    def __init__(self):
        self.texts = []

    async def status_report(self, text):
        self.texts.append(text)


def test_run_safe_records_last_ok_and_alerts_on_third_quota_run(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    notifier = _Notifier()
    agent = QuotaAgent(db, _Brain(), notifier)
    for _ in range(3):
        asyncio.run(agent.run_safe())
    assert health.parse_ts(db.get_state("agent_last_ok:quota")) is not None
    assert db.get_state("quota_fail_streak") == "3"
    assert len(notifier.texts) == 1
    agent.fail_quota = False
    agent.brain.ok_calls += 1  # a healthy Gemini run resets the streak
    agent.run = _healthy(agent)
    asyncio.run(agent.run_safe())
    assert db.get_state("quota_fail_streak") == "0"


def _healthy(agent):
    async def run():
        agent.brain.ok_calls += 1
        return "ok"
    return run


def test_worker_status_lines_warns_when_approved_and_no_sync(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    text = "\n".join(health.worker_status_lines(db, NOW))
    assert "nunca" in text and "ATENCIÓN" not in text
    ev = ScoutEvaluation(score=90, detected_language="en", location_modality_details="x",
                         job_key_extract="x", match_reasons=["a", "b", "c"], red_flags=[],
                         decision="found")
    app_id = db.insert_scouted_job("Co", "Role", "http://x/1", "t", "desc", ev)
    db.update_status(app_id, "drafted")
    db.update_status(app_id, "approved")
    assert db.get_funnel_counts().get("approved") == 1
    text = "\n".join(health.worker_status_lines(db, NOW))
    assert "ATENCIÓN" in text
    db.set_state("worker_last_sync", NOW.isoformat())
    text = "\n".join(health.worker_status_lines(db, NOW + timedelta(hours=1)))
    assert "ATENCIÓN" not in text
