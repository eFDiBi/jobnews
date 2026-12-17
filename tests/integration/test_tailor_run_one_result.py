"""Property test: TailorAgent.run_one returns a result matching the real outcome."""
import asyncio
import json
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import jobnews.agents.tailor as tailor_mod
import jobnews.renderer as renderer_mod
from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
VETO = "resultados extraordinarios"

OUTCOMES = ["success", "veto", "cascade_exhausted", "quota_none", "exception", "quota_exception"]


class _OutcomeBrain(StubGeminiBrain):
    """Simulates one outcome of the underlying generation call."""

    def __init__(self, config, outcome: str, detail: str):
        super().__init__(config)
        self.outcome = outcome
        self.detail = detail

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        if self.outcome == "exception":
            raise RuntimeError(f"boom {self.detail}")
        if self.outcome == "quota_exception":
            raise RuntimeError(f"429 RESOURCE_EXHAUSTED {self.detail}")
        if self.outcome == "cascade_exhausted":
            return None
        if self.outcome == "quota_none":
            self.quota_errors = getattr(self, "quota_errors", 0) + 1
            return None
        out = super().tailor_cv(cv_master, job_row, max_pages=max_pages)
        if self.outcome == "veto":
            out = out.model_copy(update={"cover_letter": out.cover_letter + f"\nCon {VETO}."})
        return out


# Feature: telegram-on-demand-documents, Property 19
# **Validates: Requirements 10.4**
@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
@given(
    outcome=st.sampled_from(OUTCOMES),
    detail=st.text(alphabet="abcdefghij ", max_size=12),
    start_status=st.sampled_from(["found", "needs_human"]),
)
def test_run_one_result_matches_real_outcome(outcome, detail, start_status):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)

        db = TrackerDB(tmp_path / "tracker.db")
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
        if start_status == "needs_human":
            db.update_status(app_id, "needs_human", "prior failure")

        brain = _OutcomeBrain(config, outcome, detail)
        result = asyncio.run(TailorAgent(db, brain, cv_master, config).run_one(app_id))

        assert result.app_id == app_id
        final_status = db.get_by_id(app_id)["status"]

        if outcome == "success":
            assert result.success is True
            assert result.failure_kind == ""
            assert result.failure_reason == ""
            assert result.violations == ()
            assert final_status == "drafted"
        else:
            assert result.success is False
            assert result.failure_reason
            assert final_status == "needs_human"
            expected_kind = {
                "veto": "veto",
                "cascade_exhausted": "cascade_exhausted",
                "quota_none": "quota",
                "exception": "exception",
                "quota_exception": "quota",
            }[outcome]
            assert result.failure_kind == expected_kind
            if outcome == "veto":
                assert result.violations
                assert any(VETO in v for v in result.violations)
            else:
                assert result.violations == ()
