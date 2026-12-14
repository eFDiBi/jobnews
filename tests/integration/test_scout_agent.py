"""Integration test for ScoutAgent with StubGeminiBrain and a real SQLite file (Req 8.2).

Jobs are injected via ``injected_jobs`` and use the ``ejemplo-jobs.latam`` URL
host (or no URL), so the agent never reaches Playwright, Gmail or RSS.
"""
import asyncio
from unittest.mock import MagicMock

import pytest

from jobnews.agents.scout import ScoutAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain

# StubGeminiBrain scores titles containing leadership keywords at 86, others at 45.
MATCH_SCORE = 86
NO_MATCH_SCORE = 45


def _config(min_score: int = 70) -> AppConfig:
    return AppConfig(
        timezone="UTC",
        agents={},
        models=ModelsConfig(fast="gemini-flash", reasoning="gemini-pro"),
        min_score=min_score,
    )


def _job(company: str, title: str, url: str = "") -> dict:
    return {
        "company": company,
        "role_title": title,
        "url": url,
        "source": "test",
        "raw_description": f"{title} at {company}",
    }


@pytest.fixture
def db(tmp_path) -> TrackerDB:
    # TrackerDB opens a new connection per call, so ":memory:" is unusable.
    return TrackerDB(tmp_path / "tracker.db")


def _run_scout(db: TrackerDB, config: AppConfig, jobs: list) -> list:
    agent = ScoutAgent(
        db=db,
        brain=StubGeminiBrain(config),
        cv_master={},
        config=config,
        workspace=MagicMock(),  # never used when injected_jobs is set
        injected_jobs=jobs,
    )
    return asyncio.run(agent.run())


def _status_of(db: TrackerDB, company: str, title: str, url: str = "") -> str:
    row_id = db.get_by_status("found", limit=100) + db.get_by_status("ignored", limit=100)
    h = db.compute_hash(company, title, url)
    for row in row_id:
        if row["dedup_hash"] == h:
            return row["status"]
    raise AssertionError(f"{company}/{title} not stored")


def test_scores_at_or_above_min_score_stored_as_found_others_ignored(db):
    config = _config(min_score=70)
    jobs = [
        _job("Acme", "Engineering Manager", "https://ejemplo-jobs.latam/1"),
        _job("Globex", "Product Director"),
        _job("Initech", "Graphic Designer", "https://ejemplo-jobs.latam/3"),
        _job("Umbrella", "Barista"),
    ]

    found_ids = _run_scout(db, config, jobs)

    assert len(found_ids) == 2
    found = db.get_by_status("found", limit=100)
    ignored = db.get_by_status("ignored", limit=100)
    assert {r["company"] for r in found} == {"Acme", "Globex"}
    assert {r["company"] for r in ignored} == {"Initech", "Umbrella"}
    assert all(r["scout_score"] >= 70 for r in found)
    assert all(r["scout_score"] < 70 for r in ignored)
    assert sorted(r["id"] for r in found) == sorted(found_ids)


def test_min_score_above_match_score_marks_everything_ignored(db):
    config = _config(min_score=MATCH_SCORE + 1)
    jobs = [_job("Acme", "Engineering Manager"), _job("Initech", "Barista")]

    found_ids = _run_scout(db, config, jobs)

    assert found_ids == []
    assert db.get_by_status("found", limit=100) == []
    assert len(db.get_by_status("ignored", limit=100)) == 2


def test_score_equal_to_min_score_is_found(db):
    config = _config(min_score=MATCH_SCORE)

    found_ids = _run_scout(db, config, [_job("Acme", "Program Manager")])

    assert len(found_ids) == 1
    assert _status_of(db, "Acme", "Program Manager") == "found"


def test_already_stored_jobs_are_not_reinserted(db):
    config = _config(min_score=70)
    jobs = [_job("Acme", "Engineering Manager"), _job("Initech", "Barista")]

    first = _run_scout(db, config, jobs)
    second = _run_scout(db, config, jobs)

    assert len(first) == 1
    assert second == []
    assert len(db.get_by_status("found", limit=100)) == 1
    assert len(db.get_by_status("ignored", limit=100)) == 1
