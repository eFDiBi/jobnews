"""Property tests for TrackerDB.get_tailor_candidates with manual jobs.

Property 5: Tailor selection puts manual jobs first and uncapped.

**Validates: Requirements 4.2, 4.3**
"""
import asyncio
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from hypothesis import given, settings, strategies as st

from jobnews.agents.tailor import TailorAgent
from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
TIMEOUT_HOURS = 24.0

# (is_manual, score, enrichment gate): "none" = eligible, "old" = pending past timeout
# (eligible), "young" = pending within timeout (held back).
rows_strategy = st.lists(
    st.tuples(
        st.booleans(),
        st.integers(min_value=0, max_value=100),
        st.sampled_from(["none", "old", "young"]),
    ),
    max_size=15,
)


def _evaluation(score: int) -> ScoutEvaluation:
    return ScoutEvaluation(
        score=score,
        detected_language="en",
        location_modality_details="Remote",
        job_key_extract="Role",
        match_reasons=["A", "B", "C"],
        red_flags=[],
        decision="found",
    )


def _populate(db: TrackerDB, rows):
    """Insert rows; return (eligible manual ids, eligible non-manual [(score, id)])."""
    manual_ids, scored = [], []
    for n, (is_manual, score, gate) in enumerate(rows):
        state = None if gate == "none" else "pending"
        if is_manual:
            app_id = db.insert_manual_job(f"Co{n}", "Engineer", f"https://example.com/{n}", "desc")
        else:
            app_id = db.insert_scouted_job(
                company=f"Co{n}",
                role_title="Engineer",
                url=f"https://example.com/{n}",
                source="test",
                raw_description="desc",
                evaluation=_evaluation(score),
                enrichment_state=state,
            )
        assert app_id is not None
        if is_manual:
            # Manual rows never carry an enrichment state; the gate does not apply.
            manual_ids.append(app_id)
            continue
        if gate != "none":
            age = timedelta(hours=TIMEOUT_HOURS + 1) if gate == "old" else timedelta(hours=1)
            with sqlite3.connect(db.db_path) as conn:
                conn.execute(
                    "UPDATE applications SET created_at = ? WHERE id = ?",
                    ((NOW - age).isoformat(), app_id),
                )
        if gate != "young":
            scored.append((score, app_id))
    return manual_ids, scored


@settings(max_examples=100, deadline=None)
@given(rows=rows_strategy, limit=st.integers(min_value=1, max_value=10))
def test_manual_first_uncapped_then_scored_capped(rows, limit):
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "tracker.db")
        manual_ids, scored = _populate(db, rows)

        result = db.get_tailor_candidates(limit=limit, timeout_hours=TIMEOUT_HOURS, now=NOW)

    ids = [r["id"] for r in result]
    expected_scored = [i for _, i in sorted(scored, key=lambda t: (-t[0], t[1]))][:limit]

    # Every eligible manual job, uncapped, ordered by id, before any non-manual job.
    assert ids[: len(manual_ids)] == sorted(manual_ids)
    assert [r["source"] for r in result[: len(manual_ids)]] == ["manual"] * len(manual_ids)
    # Non-manual jobs follow in score order, truncated to limit.
    assert ids[len(manual_ids):] == expected_scored
    assert all(r["source"] != "manual" for r in result[len(manual_ids):])


class _RecordingDB:
    def __init__(self):
        self.calls = []

    def get_tailor_candidates(self, limit, timeout_hours, now):
        self.calls.append(limit)
        return []


@settings(max_examples=100, deadline=None)
@given(max_drafts=st.integers(min_value=1, max_value=50))
def test_tailor_run_passes_max_daily_drafts_as_limit(max_drafts):
    db = _RecordingDB()
    config = SimpleNamespace(
        agents={"tailor": SimpleNamespace(model_extra={"max_daily_drafts": max_drafts})},
        enrichment_timeout_hours=TIMEOUT_HOURS,
    )
    agent = TailorAgent(db, None, {}, config)

    assert asyncio.run(agent.run()) == []
    assert db.calls == [max_drafts]
