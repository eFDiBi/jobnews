"""Unit tests for TrackerDB enrichment columns, Tailor gating and compare-and-set updates.

Requirements: 3.6, 10.2, 11.1, 11.3, 11.4, 11.5, 11.6
"""

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jobnews.db import TRANSITION_GRAPH, StaleStatusError, TrackerDB, tailor_eligible
from jobnews.models import ScoutEvaluation, StateTransitionError


def _evaluation(score: int = 80, decision: str = "found") -> ScoutEvaluation:
    return ScoutEvaluation(
        score=score,
        detected_language="en",
        location_modality_details="Remote",
        job_key_extract="Backend role",
        match_reasons=["A", "B", "C"],
        red_flags=[],
        decision=decision,
    )


def _insert(db: TrackerDB, n: int, state=None, decision: str = "found", score: int = 80) -> int:
    app_id = db.insert_scouted_job(
        company=f"Co{n}",
        role_title="Engineer",
        url=f"https://example.com/job/{n}",
        source="test",
        raw_description="desc",
        evaluation=_evaluation(score=score, decision=decision),
        enrichment_state=state,
    )
    assert app_id is not None
    return app_id


def _set_created_at(db: TrackerDB, app_id: int, when: datetime) -> None:
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("UPDATE applications SET created_at = ? WHERE id = ?", (when.isoformat(), app_id))


@pytest.fixture
def db(tmp_path: Path) -> TrackerDB:
    return TrackerDB(tmp_path / "tracker.db")


def test_wal_mode_and_busy_timeout(db: TrackerDB) -> None:
    with db._connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_migration_adds_enrichment_columns_to_existing_db(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE applications (id INTEGER PRIMARY KEY AUTOINCREMENT, dedup_hash TEXT UNIQUE NOT NULL,"
            " company TEXT NOT NULL, role_title TEXT NOT NULL, url TEXT, source TEXT,"
            " raw_description TEXT NOT NULL, status TEXT NOT NULL, scout_score INTEGER,"
            " scout_reasons_json TEXT, red_flags_json TEXT, tailor_json TEXT, pdf_path TEXT,"
            " gaps_report_path TEXT, notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
    TrackerDB(path)
    with sqlite3.connect(path) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(applications)")}
    assert {"enrichment_state", "enriched_at", "enrichment_json"} <= cols


def test_insert_defaults_to_null_state(db: TrackerDB) -> None:
    app_id = _insert(db, 1)
    assert db.get_by_id(app_id)["enrichment_state"] is None


def test_insert_found_with_pending_state(db: TrackerDB) -> None:
    app_id = _insert(db, 1, state="pending")
    assert db.get_by_id(app_id)["enrichment_state"] == "pending"


def test_ignored_job_is_never_pending(db: TrackerDB) -> None:
    app_id = _insert(db, 1, state="pending", decision="ignored")
    assert db.get_by_id(app_id)["enrichment_state"] is None


def test_get_pending_enrichment_filters_and_limits(db: TrackerDB) -> None:
    pending = [_insert(db, i, state="pending") for i in range(3)]
    _insert(db, 10)
    _insert(db, 11, state="done")
    assert [r["id"] for r in db.get_pending_enrichment(limit=10)] == pending
    assert len(db.get_pending_enrichment(limit=2)) == 2


def test_save_enrichment_stores_data_and_marks_done(db: TrackerDB) -> None:
    app_id = _insert(db, 1, state="pending")
    db.save_enrichment(app_id, {"description": "full text", "hiring_team": []}, new_score=42)
    row = db.get_by_id(app_id)
    assert row["enrichment_state"] == "done"
    assert row["enriched_at"]
    assert '"new_score": 42' in row["enrichment_json"]
    assert '"full text"' in row["enrichment_json"]
    assert row["status"] == "found"
    assert db.get_pending_enrichment(limit=10) == []


def test_tailor_eligible_rules() -> None:
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    timeout = timedelta(hours=24)
    assert tailor_eligible(None, now, now, timeout)
    assert tailor_eligible("done", now, now, timeout)
    assert tailor_eligible("skipped", now, now, timeout)
    assert not tailor_eligible("pending", now - timedelta(hours=23), now, timeout)
    assert tailor_eligible("pending", now - timedelta(hours=24), now, timeout)


def test_get_tailor_candidates_holds_back_young_pending(db: TrackerDB) -> None:
    now = datetime.now(timezone.utc)
    young = _insert(db, 1, state="pending", score=90)
    old = _insert(db, 2, state="pending", score=70)
    _set_created_at(db, old, now - timedelta(hours=25))
    legacy = _insert(db, 3, score=80)
    _insert(db, 4, decision="ignored")
    ids = [r["id"] for r in db.get_tailor_candidates(limit=10, timeout_hours=24, now=now)]
    assert ids == [legacy, old]
    assert young not in ids
    assert len(db.get_tailor_candidates(limit=1, timeout_hours=24, now=now)) == 1


def test_update_status_cas_success_records_history(db: TrackerDB) -> None:
    app_id = _insert(db, 1)
    assert db.update_status(app_id, "discarded", "low score", expected_status="found") is True
    assert db.get_by_id(app_id)["status"] == "discarded"
    assert db.get_transition_history(app_id)[-1]["to_status"] == "discarded"


def test_update_status_cas_mismatch_raises_and_changes_nothing(db: TrackerDB) -> None:
    app_id = _insert(db, 1)
    db.update_status(app_id, "drafted")
    with pytest.raises(StaleStatusError):
        db.update_status(app_id, "discarded", expected_status="found")
    assert db.get_by_id(app_id)["status"] == "drafted"
    assert len(db.get_transition_history(app_id)) == 1


def test_update_status_cas_missing_row_raises(db: TrackerDB) -> None:
    with pytest.raises(StaleStatusError):
        db.update_status(999, "drafted", expected_status="found")


def test_update_status_without_cas_keeps_old_behavior(db: TrackerDB) -> None:
    assert db.update_status(999, "drafted") is False
    app_id = _insert(db, 1)
    with pytest.raises(StateTransitionError):
        db.update_status(app_id, "applied")


def test_transition_graph_unchanged() -> None:
    assert TRANSITION_GRAPH == {
        "found": {"drafted", "discarded", "needs_human"},
        "ignored": set(),
        "drafted": {"approved", "discarded", "needs_human"},
        "discarded": set(),
        "approved": {"ready_to_submit", "needs_human"},
        "ready_to_submit": {"applied", "needs_human"},
        "needs_human": {"approved", "discarded"},
        "applied": {"replied", "closed_rejected", "needs_human"},
        "replied": {"interview", "closed_rejected"},
        "interview": {"prep_ready", "offer", "closed_rejected"},
        "prep_ready": {"offer", "closed_rejected"},
        "offer": {"closed_rejected"},
        "closed_rejected": set(),
    }
