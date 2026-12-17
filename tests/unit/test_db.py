"""Unit tests for TrackerDB: CRUD, dedup_hash, state transitions, and transition history.

Requirements: 8.1, 4.1, 4.4
"""

from pathlib import Path

import pytest

from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation, StateTransitionError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_evaluation(score: int = 80, decision: str = "found") -> ScoutEvaluation:
    return ScoutEvaluation(
        score=score,
        detected_language="en",
        location_modality_details="Remote",
        job_key_extract="Backend engineer role, Python, AWS",
        match_reasons=["Reason A", "Reason B", "Reason C"],
        red_flags=[],
        decision=decision,
    )


def _insert(db: TrackerDB, company: str = "Acme", role: str = "Engineer", url: str = "https://example.com/job/1") -> int:
    app_id = db.insert_scouted_job(
        company=company,
        role_title=role,
        url=url,
        source="test",
        raw_description="Some job description",
        evaluation=_make_evaluation(),
    )
    assert app_id is not None, "insert_scouted_job returned None (duplicate?)"
    return app_id


# ---------------------------------------------------------------------------
# Fixture
#
# TrackerDB._connect() opens a NEW sqlite3.connect() on each call, so a bare
# ":memory:" string gives every call a fresh empty database (the schema
# created in __init__ disappears immediately).  We use a temporary file on
# disk instead — it is fully isolated per test and auto-deleted by pytest's
# tmp_path fixture, giving the same isolation as an in-memory DB.
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path: Path) -> TrackerDB:
    return TrackerDB(tmp_path / "test_tracker.db")


# ---------------------------------------------------------------------------
# 1. CRUD – insert and retrieve
# ---------------------------------------------------------------------------

class TestCRUD:
    def test_insert_and_retrieve_by_id(self, db: TrackerDB) -> None:
        app_id = _insert(db, company="Globant", role="Senior Backend Engineer", url="https://globant.com/job/42")

        row = db.get_by_id(app_id)
        assert row is not None
        assert row["company"] == "Globant"
        assert row["role_title"] == "Senior Backend Engineer"
        assert row["url"] == "https://globant.com/job/42"
        assert row["source"] == "test"
        assert row["scout_score"] == 80

    def test_insert_returns_none_on_duplicate(self, db: TrackerDB) -> None:
        _insert(db, company="Acme", role="Dev", url="https://acme.com/1")
        # Same company/role/url → duplicate hash → should return None
        result = db.insert_scouted_job(
            company="Acme",
            role_title="Dev",
            url="https://acme.com/1",
            source="test",
            raw_description="Duplicate attempt",
            evaluation=_make_evaluation(),
        )
        assert result is None

    def test_get_by_status_returns_matching_row(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        rows = db.get_by_status("found")
        ids = [r["id"] for r in rows]
        assert app_id in ids

    def test_get_by_id_returns_none_for_missing(self, db: TrackerDB) -> None:
        assert db.get_by_id(9999) is None


# ---------------------------------------------------------------------------
# 2. dedup_hash – determinism and sensitivity
# ---------------------------------------------------------------------------

class TestDedupHash:
    def test_same_inputs_produce_same_hash(self) -> None:
        h1 = TrackerDB.compute_hash("Acme", "Engineer", "https://acme.com/job/1")
        h2 = TrackerDB.compute_hash("Acme", "Engineer", "https://acme.com/job/1")
        assert h1 == h2

    def test_different_company_produces_different_hash(self) -> None:
        h1 = TrackerDB.compute_hash("Acme", "Engineer", "https://example.com/job")
        h2 = TrackerDB.compute_hash("Globant", "Engineer", "https://example.com/job")
        assert h1 != h2

    def test_different_role_produces_different_hash(self) -> None:
        h1 = TrackerDB.compute_hash("Acme", "Engineer", "https://example.com/job")
        h2 = TrackerDB.compute_hash("Acme", "Manager", "https://example.com/job")
        assert h1 != h2

    def test_different_url_produces_different_hash(self) -> None:
        h1 = TrackerDB.compute_hash("Acme", "Engineer", "https://example.com/job/1")
        h2 = TrackerDB.compute_hash("Acme", "Engineer", "https://example.com/job/2")
        assert h1 != h2

    def test_pipe_in_fields_does_not_collide(self) -> None:
        assert TrackerDB.compute_hash("a|b", "c", "u") != TrackerDB.compute_hash("a", "b|c", "u")

    def test_legacy_hash_preserves_old_collision(self) -> None:
        from jobnews.db import _legacy_compute_hash

        assert _legacy_compute_hash("a|b", "c", "u") == _legacy_compute_hash("a", "b|c", "u")

    def test_hash_is_24_hex_chars(self) -> None:
        h = TrackerDB.compute_hash("Acme", "Engineer", "")
        assert len(h) == 24
        assert all(c in "0123456789abcdef" for c in h)


# ---------------------------------------------------------------------------
# 3. Legal state transition
# ---------------------------------------------------------------------------

class TestLegalTransition:
    def test_found_to_drafted_succeeds(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        result = db.update_status(app_id, "drafted")
        assert result is True
        row = db.get_by_id(app_id)
        assert row["status"] == "drafted"

    def test_legal_transition_recorded_in_history(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        db.update_status(app_id, "drafted")
        history = db.get_transition_history(app_id)
        assert len(history) == 1
        assert history[0]["from_status"] == "found"
        assert history[0]["to_status"] == "drafted"


# ---------------------------------------------------------------------------
# 4. Illegal state transition
# ---------------------------------------------------------------------------

class TestIllegalTransition:
    def test_found_to_applied_raises(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        with pytest.raises(StateTransitionError):
            db.update_status(app_id, "applied")

    def test_illegal_transition_does_not_change_status(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        with pytest.raises(StateTransitionError):
            db.update_status(app_id, "applied")
        row = db.get_by_id(app_id)
        assert row["status"] == "found"

    def test_illegal_transition_not_recorded_in_history(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        with pytest.raises(StateTransitionError):
            db.update_status(app_id, "applied")
        assert db.get_transition_history(app_id) == []


# ---------------------------------------------------------------------------
# 5. Unknown status raises ValueError
# ---------------------------------------------------------------------------

class TestUnknownStatus:
    def test_unknown_status_raises_value_error(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        with pytest.raises(ValueError, match="inválido"):
            db.update_status(app_id, "banana")

    def test_unknown_status_raises_not_state_transition_error(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        # Should be a plain ValueError, NOT a StateTransitionError subclass instance
        exc = None
        try:
            db.update_status(app_id, "completely_unknown")
        except ValueError as e:
            exc = e
        assert exc is not None
        assert not isinstance(exc, StateTransitionError)


# ---------------------------------------------------------------------------
# 6. get_transition_history – two transitions in order
# ---------------------------------------------------------------------------

class TestTransitionHistory:
    def test_two_transitions_returned_in_order(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        db.update_status(app_id, "drafted")       # found → drafted
        db.update_status(app_id, "approved")      # drafted → approved

        history = db.get_transition_history(app_id)
        assert len(history) == 2
        assert history[0]["from_status"] == "found"
        assert history[0]["to_status"] == "drafted"
        assert history[1]["from_status"] == "drafted"
        assert history[1]["to_status"] == "approved"

    def test_history_empty_before_any_transition(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        assert db.get_transition_history(app_id) == []

    def test_history_contains_changed_at_field(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        db.update_status(app_id, "drafted")
        history = db.get_transition_history(app_id)
        assert "changed_at" in history[0]
        assert history[0]["changed_at"]  # non-empty timestamp


# ---------------------------------------------------------------------------
# 7. Initial status is "found"
# ---------------------------------------------------------------------------

class TestInitialStatus:
    def test_freshly_inserted_application_has_status_found(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        row = db.get_by_id(app_id)
        assert row["status"] == "found"

    def test_decision_ignored_sets_status_ignored(self, db: TrackerDB) -> None:
        """When evaluation.decision is 'ignored', status is stored as 'ignored'."""
        app_id = db.insert_scouted_job(
            company="LowScore Corp",
            role_title="Intern",
            url="https://lowscore.com/job/1",
            source="test",
            raw_description="Not relevant",
            evaluation=_make_evaluation(score=10, decision="ignored"),
        )
        assert app_id is not None
        row = db.get_by_id(app_id)
        assert row["status"] == "ignored"


# ---------------------------------------------------------------------------
# Dedup-hash migration (user_version < DEDUP_HASH_VERSION)
# ---------------------------------------------------------------------------

import sqlite3  # noqa: E402

from jobnews.db import DEDUP_HASH_VERSION, _legacy_compute_hash  # noqa: E402


def _backups(path: Path) -> list:
    return sorted(path.parent.glob(path.name + ".bak-*"))


def _make_legacy_db(path: Path, jobs: list) -> None:
    """Build a DB whose hashes are v1 and user_version is 0."""
    db = TrackerDB(path)
    for company, role, url in jobs:
        _insert(db, company=company, role=role, url=url)
    conn = sqlite3.connect(path)
    for row in conn.execute("SELECT id, company, role_title, url FROM applications").fetchall():
        conn.execute(
            "UPDATE applications SET dedup_hash = ? WHERE id = ?",
            (_legacy_compute_hash(row[1], row[2], row[3]), row[0]),
        )
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    conn.close()


def _user_version(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


class TestDedupHashMigration:
    def test_legacy_hashes_rewritten_and_backup_has_old_content(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        _make_legacy_db(path, [("Acme", "Eng", "https://a.com/1"), ("Beta", "Dev", "https://b.com/2")])

        TrackerDB(path)

        conn = sqlite3.connect(path)
        hashes = [r[0] for r in conn.execute("SELECT dedup_hash FROM applications ORDER BY id")]
        conn.close()
        assert hashes == [
            TrackerDB.compute_hash("Acme", "Eng", "https://a.com/1"),
            TrackerDB.compute_hash("Beta", "Dev", "https://b.com/2"),
        ]
        assert _user_version(path) == DEDUP_HASH_VERSION

        backups = _backups(path)
        assert len(backups) == 1
        bconn = sqlite3.connect(backups[0])
        old = bconn.execute("SELECT dedup_hash FROM applications WHERE id = 1").fetchone()[0]
        bconn.close()
        assert old == _legacy_compute_hash("Acme", "Eng", "https://a.com/1")

    def test_second_run_is_noop(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        _make_legacy_db(path, [("Acme", "Eng", "https://a.com/1")])
        TrackerDB(path)
        before = sqlite3.connect(path).execute("SELECT dedup_hash FROM applications").fetchall()

        TrackerDB(path)

        after = sqlite3.connect(path).execute("SELECT dedup_hash FROM applications").fetchall()
        assert before == after
        assert len(_backups(path)) == 1

    def test_collision_keeps_oldest_and_loses_no_rows(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        # Same company/role/url after normalisation (case + trailing slash).
        _make_legacy_db(
            path,
            [("Acme", "Eng", "https://a.com/1"), ("Other", "Eng", "https://a.com/2")],
        )
        # Make row 2 normalise to the same v2 hash as row 1 (old, looser hashing let this in).
        conn = sqlite3.connect(path)
        conn.execute(
            "UPDATE applications SET company = 'ACME', role_title = 'eng', url = 'https://a.com/1/' WHERE id = 2"
        )
        conn.commit()
        conn.close()

        TrackerDB(path)

        conn = sqlite3.connect(path)
        rows = conn.execute("SELECT id, dedup_hash FROM applications ORDER BY id").fetchall()
        conn.close()
        assert len(rows) == 2
        winner = TrackerDB.compute_hash("Acme", "Eng", "https://a.com/1")
        assert rows[0] == (1, winner)
        assert rows[1] == (2, f"{winner}-dup2")

    def test_fresh_db_sets_version_without_backup(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        TrackerDB(path)
        assert _user_version(path) == DEDUP_HASH_VERSION
        assert _backups(path) == []

    def test_reset_schema_keeps_version_consistent(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        db = TrackerDB(path)
        db.reset_schema()
        assert _user_version(path) == DEDUP_HASH_VERSION
        assert _backups(path) == []


class TestDedupHashMigrationEdgeCases:
    def test_new_hash_equal_to_other_rows_old_hash_does_not_trip_unique(self, tmp_path: Path) -> None:
        path = tmp_path / "t.db"
        _make_legacy_db(
            path,
            [
                ("Acme", "Eng", "https://a.com/1"),
                ("Beta", "Dev", "https://b.com/2"),
                ("Gamma", "Ops", "https://c.com/3"),
            ],
        )
        new1 = TrackerDB.compute_hash("Acme", "Eng", "https://a.com/1")
        new2 = TrackerDB.compute_hash("Beta", "Dev", "https://b.com/2")
        # Swap: each of rows 1 and 2 currently holds the other's *new* hash.
        conn = sqlite3.connect(path)
        conn.execute("UPDATE applications SET dedup_hash = 'tmp' WHERE id = 1")
        conn.execute("UPDATE applications SET dedup_hash = ? WHERE id = 2", (new1,))
        conn.execute("UPDATE applications SET dedup_hash = ? WHERE id = 1", (new2,))
        conn.commit()
        conn.close()

        TrackerDB(path)

        conn = sqlite3.connect(path)
        rows = conn.execute("SELECT id, dedup_hash FROM applications ORDER BY id").fetchall()
        conn.close()
        assert rows == [
            (1, new1),
            (2, new2),
            (3, TrackerDB.compute_hash("Gamma", "Ops", "https://c.com/3")),
        ]
        assert _user_version(path) == DEDUP_HASH_VERSION

    def test_backup_failure_raises_database_error_and_leaves_hashes_untouched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import jobnews.db as db_mod

        path = tmp_path / "t.db"
        _make_legacy_db(path, [("Acme", "Eng", "https://a.com/1")])
        conn = sqlite3.connect(path)
        before = conn.execute("SELECT id, dedup_hash FROM applications").fetchall()
        conn.close()

        class _FakeNow:
            def strftime(self, fmt: str) -> str:
                return "FIXED"

        class _FakeDatetime:
            @staticmethod
            def now(tz=None) -> _FakeNow:
                return _FakeNow()

        monkeypatch.setattr(db_mod, "datetime", _FakeDatetime)
        # A directory squatting on the backup file name makes the backup unwritable.
        (tmp_path / "t.db.bak-v0-FIXED").mkdir()

        with pytest.raises(db_mod.DatabaseError):
            TrackerDB(path)

        conn = sqlite3.connect(path)
        after = conn.execute("SELECT id, dedup_hash FROM applications").fetchall()
        conn.close()
        assert after == before
        assert _user_version(path) == 0


def test_needs_human_cannot_return_to_approved():
    """A blocked application must never be picked up again by Apply."""
    from jobnews.db import TRANSITION_GRAPH
    assert "approved" not in TRANSITION_GRAPH["needs_human"]


# ---------------------------------------------------------------------------
# save_tailor_draft_validated and same-state note update
# Requirements: 9.1, 9.2, 9.3
# ---------------------------------------------------------------------------

def _make_tailor_output():
    from jobnews.models import FitAnalysis, TailorOutput

    return TailorOutput(
        brand_color_hex="#0050C3",
        tailored_headline="Engineer",
        tailored_summary="Summary.",
        selected_metric_ids=["M01"],
        adapted_metrics=["Metric"],
        selected_experience=[],
        selected_skills=["Python"],
        cover_letter="Dear Hiring Manager.",
        fit_analysis=FitAnalysis(strengths=["A"], gaps=[]),
    )


def _force_status(db: TrackerDB, app_id: int, status: str) -> None:
    conn = sqlite3.connect(db.db_path)
    try:
        conn.execute("UPDATE applications SET status = ? WHERE id = ?", (status, app_id))
        conn.commit()
    finally:
        conn.close()


class TestSaveTailorDraftValidated:
    @pytest.mark.parametrize("start", ["found", "needs_human"])
    def test_success_from_allowed_status(self, db: TrackerDB, start: str) -> None:
        app_id = _insert(db)
        _force_status(db, app_id, start)

        db.save_tailor_draft_validated(app_id, _make_tailor_output(), "/tmp/cv.pdf", "/tmp/gaps.md", "#112233")

        row = db.get_by_id(app_id)
        assert row["status"] == "drafted"
        assert row["pdf_path"] == "/tmp/cv.pdf"
        assert row["gaps_report_path"] == "/tmp/gaps.md"
        assert row["tailor_json"]
        assert row["brand_color"] == "#112233"

    @pytest.mark.parametrize("start", ["applied", "discarded", "closed_rejected"])
    def test_rejected_from_past_draft_status(self, db: TrackerDB, start: str) -> None:
        app_id = _insert(db)
        _force_status(db, app_id, start)

        with pytest.raises(StateTransitionError):
            db.save_tailor_draft_validated(app_id, _make_tailor_output(), "/tmp/cv.pdf", "/tmp/gaps.md", "#112233")

        row = db.get_by_id(app_id)
        assert row["status"] == start
        assert row["pdf_path"] is None
        assert row["tailor_json"] is None
        assert db.get_transition_history(app_id) == []

    def test_missing_row_rejected(self, db: TrackerDB) -> None:
        with pytest.raises(StateTransitionError):
            db.save_tailor_draft_validated(9999, _make_tailor_output(), "/tmp/cv.pdf", "/tmp/gaps.md", "#112233")

    def test_status_history_row_records_real_from_status(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        _force_status(db, app_id, "needs_human")

        db.save_tailor_draft_validated(app_id, _make_tailor_output(), "/tmp/cv.pdf", "/tmp/gaps.md", "#112233")

        history = db.get_transition_history(app_id)
        assert len(history) == 1
        assert history[0]["from_status"] == "needs_human"
        assert history[0]["to_status"] == "drafted"

    def test_graph_still_rejects_needs_human_to_drafted(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        _force_status(db, app_id, "needs_human")
        with pytest.raises(StateTransitionError):
            db.update_status(app_id, "drafted")


class TestSameStateNoteUpdate:
    def test_needs_human_to_needs_human_updates_note_and_history(self, db: TrackerDB) -> None:
        app_id = _insert(db)
        db.update_status(app_id, "needs_human", "first failure")

        assert db.update_status(app_id, "needs_human", "second failure") is True

        row = db.get_by_id(app_id)
        assert row["status"] == "needs_human"
        assert row["notes"] == "second failure"
        history = db.get_transition_history(app_id)
        assert history[-1]["from_status"] == "needs_human"
        assert history[-1]["to_status"] == "needs_human"
        assert history[-1]["note"] == "second failure"
