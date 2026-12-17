"""Property test: TailorAgent.run_one is a no-op for Past_Draft_Status applications."""
import asyncio
import json
import sqlite3
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st

from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
CV_MASTER = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))

PAST_DRAFT_STATUSES = sorted(TrackerDB.VALID_STATES - {"found", "needs_human"})
_ARTIFACT_COLS = ("status", "pdf_path", "html_path", "tailor_json", "gaps_report_path")

_maybe_text = st.one_of(st.none(), st.text(min_size=1, max_size=40))


class _CountingBrain(StubGeminiBrain):
    def __init__(self, config):
        super().__init__(config)
        self.calls = 0

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        self.calls += 1
        return super().tailor_cv(cv_master, job_row, max_pages=max_pages)


# Feature: telegram-on-demand-documents, Property 13: run_one is a no-op for Past_Draft_Status applications
# **Validates: Requirements 7.4**
@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(PAST_DRAFT_STATUSES),
    pdf_path=_maybe_text,
    html_path=_maybe_text,
    tailor_json=_maybe_text,
    gaps_report_path=_maybe_text,
)
def test_property_13_run_one_noop_for_past_draft_status(
    status, pdf_path, html_path, tailor_json, gaps_report_path
):
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tracker.db"
        db = TrackerDB(db_path)
        config = AppConfig(
            timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r")
        )
        app_id = db.insert_scouted_job(
            company="Acme",
            role_title="Engineering Manager",
            url="https://example.com/job/1",
            source="test",
            raw_description="Lead engineering teams.",
            evaluation=ScoutEvaluation(
                score=85,
                detected_language="en",
                location_modality_details="Remote",
                job_key_extract="EM role",
                match_reasons=["a", "b", "c"],
                red_flags=[],
                decision="found",
            ),
        )
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "UPDATE applications SET status=?, pdf_path=?, html_path=?, "
                "tailor_json=?, gaps_report_path=? WHERE id=?",
                (status, pdf_path, html_path, tailor_json, gaps_report_path, app_id),
            )
            conn.commit()
        finally:
            conn.close()

        before = db.get_by_id(app_id)
        history_before = db.get_transition_history(app_id)
        brain = _CountingBrain(config)
        agent = TailorAgent(db, brain, CV_MASTER, config)

        result = asyncio.run(agent.run_one(app_id))

        after = db.get_by_id(app_id)
        assert result.success is False
        assert result.failure_reason
        assert brain.calls == 0
        for col in _ARTIFACT_COLS:
            assert after[col] == before[col], col
        assert after["status"] == status
        assert db.get_transition_history(app_id) == history_before
