"""Property test: run_one ignores max_daily_drafts and never touches other applications."""
import asyncio
import json
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

import jobnews.agents.tailor as tailor_mod
import jobnews.renderer as renderer_mod
from jobnews.agents.tailor import TailorAgent
from jobnews.config import AgentSchedule, AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"


def _evaluation() -> ScoutEvaluation:
    return ScoutEvaluation(
        score=85,
        detected_language="en",
        location_modality_details="Remote",
        job_key_extract="EM role",
        match_reasons=["a", "b", "c"],
        red_flags=[],
        decision="found",
    )


def _insert(db: TrackerDB, n: int) -> int:
    return db.insert_scouted_job(
        company=f"Company{n}",
        role_title=f"Engineering Manager {n}",
        url=f"https://example.com/job/{n}",
        source="test",
        raw_description="Lead engineering teams.",
        evaluation=_evaluation(),
    )


def _snapshot(db: TrackerDB, app_id: int) -> dict:
    with db._connect() as conn:
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        history = conn.execute(
            "SELECT * FROM status_history WHERE app_id = ? ORDER BY id", (app_id,)
        ).fetchall()
    return {"row": dict(row), "history": [tuple(h) for h in history]}


# Feature: telegram-on-demand-documents, Property 18
# **Validates: Requirements 10.3, 10.5**
@settings(max_examples=100, deadline=None)
@given(
    max_daily_drafts=st.integers(min_value=0, max_value=10),
    other_statuses=st.lists(
        st.sampled_from(["found", "drafted", "needs_human"]), min_size=0, max_size=4
    ),
    target_status=st.sampled_from(["found", "needs_human"]),
)
def test_run_one_ignores_daily_cap_and_isolates_other_applications(
    max_daily_drafts, other_statuses, target_status
):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)

        config = AppConfig(
            timezone="UTC",
            agents={
                "tailor": AgentSchedule(
                    days=["mon"], times=["09:00"], max_daily_drafts=max_daily_drafts
                )
            },
            models=ModelsConfig(fast="f", reasoning="r"),
        )
        db = TrackerDB(tmp_path / "tracker.db")

        target_id = _insert(db, 0)
        if target_status == "needs_human":
            db.update_status(target_id, "needs_human", "prior failure")

        other_ids = []
        for i, status in enumerate(other_statuses, start=1):
            oid = _insert(db, i)
            if status != "found":
                db.update_status(oid, status, "setup")
            other_ids.append(oid)
        before = {oid: _snapshot(db, oid) for oid in other_ids}

        brain = StubGeminiBrain(config)
        result = asyncio.run(TailorAgent(db, brain, cv_master, config).run_one(target_id))

        # The daily cap (even 0) does not block an explicit on-demand request.
        assert result.success, result
        assert db.get_by_id(target_id)["status"] == "drafted"
        # No other application changed (row fields or status history).
        for oid in other_ids:
            assert _snapshot(db, oid) == before[oid]
