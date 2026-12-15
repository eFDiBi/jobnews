"""Unit tests for EnrichmentAgent. Requirements: 11.2, 11.3, 11.4, 11.7, 11.12"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from jobnews import enrichment as enr
from jobnews.db import TrackerDB
from jobnews.enrichment import EnrichmentAgent
from tests.unit.test_db_enrichment import _insert


class _Brain:
    def __init__(self, score):
        self.score = score

    def evaluate_jobs_batch(self, cv, jobs, min_score):
        return [SimpleNamespace(score=self.score) for _ in jobs]


class _Notifier:
    def __init__(self):
        self.calls = []

    async def login_needed(self):
        self.calls.append("login_needed")


@pytest.fixture
def db(tmp_path):
    return TrackerDB(tmp_path / "tracker.db")


def _agent(db, score=80, notifier=None):
    cfg = SimpleNamespace(enrichment_max_per_run=2, min_score=70)
    return EnrichmentAgent(db, _Brain(score), {}, cfg, notifier)


def _fake_enrich(mode):
    async def fake(jobs, max_to_visit=10):
        fake.calls.append((len(jobs), max_to_visit))
        for job in jobs:
            if mode == "wall":
                job["web_status_note"] = "No se pudo leer (requiere iniciar sesión en el portal)."
            else:
                job["enriched"] = "true"
                job["raw_description"] = "FULL POSTING"
                job["hiring_team_json"] = json.dumps([{"name": "Ann", "url": "https://x/in/ann"}])
        return jobs

    fake.calls = []
    return fake


def test_no_pending_does_not_open_browser(db, monkeypatch):
    fake = _fake_enrich("ok")
    monkeypatch.setattr(enr, "enrich_jobs_with_playwright", fake)
    asyncio.run(_agent(db).run())
    assert fake.calls == []


def test_enriches_up_to_max_and_saves(db, monkeypatch):
    fake = _fake_enrich("ok")
    monkeypatch.setattr(enr, "enrich_jobs_with_playwright", fake)
    ids = [_insert(db, n, state="pending") for n in range(3)]
    stats = asyncio.run(_agent(db, score=85).run())
    assert fake.calls == [(2, 2)]
    assert stats["enriched"] == 2
    assert [r["id"] for r in db.get_pending_enrichment(10)] == [ids[2]]
    assert db.get_by_id(ids[0])["status"] == "found"


def test_below_min_score_discards(db, monkeypatch):
    monkeypatch.setattr(enr, "enrich_jobs_with_playwright", _fake_enrich("ok"))
    app_id = _insert(db, 1, state="pending")
    asyncio.run(_agent(db, score=40).run())
    row = db.get_by_id(app_id)
    assert row["status"] == "discarded"
    assert row["enrichment_state"] == "done"


def test_login_wall_keeps_pending_and_notifies_once(db, monkeypatch):
    monkeypatch.setattr(enr, "enrich_jobs_with_playwright", _fake_enrich("wall"))
    ids = [_insert(db, n, state="pending") for n in range(2)]
    notifier = _Notifier()
    asyncio.run(_agent(db, notifier=notifier).run())
    assert notifier.calls == ["login_needed"]
    assert len(db.get_pending_enrichment(10)) == 2
    assert all(db.get_by_id(i)["status"] == "found" for i in ids)
