"""Atomicity of TrackerDB.insert_manual_job.

**Validates: Requirements 7.3**
"""

import sqlite3

import pytest

from jobnews.db import TrackerDB


def test_status_history_failure_leaves_no_application_row(tmp_path):
    db_path = tmp_path / "tracker.db"
    db = TrackerDB(db_path)

    # Force the status_history insert to fail via a real trigger.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TRIGGER fail_status_history BEFORE INSERT ON status_history
            BEGIN
                SELECT RAISE(ABORT, 'forced status_history failure');
            END
            """
        )

    with pytest.raises(sqlite3.Error):
        db.insert_manual_job("Acme", "Engineer", "https://acme.example/job/1", "desc")

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM status_history").fetchone()[0] == 0
    assert db.find_by_hash(db.compute_hash("Acme", "Engineer", "https://acme.example/job/1")) is None
