"""Example tests for TailorAgent.run_one: failure kinds, needs_human note, prior Documents kept.

**Validates: Requirements 8.2, 8.3, 8.4, 8.5, 8.6, 10.4**
"""
import asyncio
import json
import types
from pathlib import Path

import pytest

from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
VETO = "resultados extraordinarios"


class _Brain(StubGeminiBrain):
    """Configurable brain: mode in {"ok", "quota", "veto", "boom"}."""

    def __init__(self, config, mode: str):
        super().__init__(config)
        self.mode = mode
        self.calls = 0
        self.quota_errors = 0

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        self.calls += 1
        self.last_feedback = job_row.get("regeneration_feedback")
        if self.mode == "quota":
            self.quota_errors += 1
            return None
        if self.mode == "boom":
            raise RuntimeError("kaboom")
        out = super().tailor_cv(cv_master, job_row, max_pages=max_pages)
        if self.mode == "veto":
            out = out.model_copy(update={"cover_letter": out.cover_letter + f"\nCon {VETO}."})
        return out


def _draft_then_regenerate(env, mode, tmp_path, monkeypatch, regenerate=True, feedback=""):
    """Draft the row with an ok brain, then run_one again with a brain in ``mode``."""
    import jobnews.agents.tailor as tailor_mod
    import jobnews.renderer as renderer_mod

    monkeypatch.setattr(tailor_mod, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(renderer_mod, "OUTPUT_DIR", tmp_path)
    db, config, app_id = env
    cv = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    ok = TailorAgent(db, _Brain(config, "ok"), cv, config)
    assert asyncio.run(ok.run_one(app_id)).success
    before = db.get_by_id(app_id)
    assert before["status"] == "drafted"
    brain = _Brain(config, mode)
    agent = TailorAgent(db, brain, cv, config)
    result = asyncio.run(agent.run_one(app_id, regenerate=regenerate, feedback=feedback))
    return result, before, db.get_by_id(app_id), brain


def test_run_one_rejects_drafted_without_regenerate(env, tmp_path, monkeypatch):
    result, before, after, brain = _draft_then_regenerate(env, "ok", tmp_path, monkeypatch, regenerate=False)
    assert result.failure_kind == "status_not_allowed" and brain.calls == 0
    assert after == before


def test_regenerate_replaces_documents_of_a_drafted_row(env, tmp_path, monkeypatch):
    result, before, after, brain = _draft_then_regenerate(env, "ok", tmp_path, monkeypatch)
    assert result.success and brain.calls == 1
    assert after["status"] == "drafted"


def test_regenerate_feedback_reaches_the_brain_only_when_regenerating(env, tmp_path, monkeypatch):
    _, _, _, brain = _draft_then_regenerate(env, "ok", tmp_path, monkeypatch, feedback="  más liderazgo ")
    assert brain.last_feedback == "más liderazgo"


def test_feedback_is_ignored_without_regenerate(env, tmp_path, monkeypatch):
    db, config, app_id = env
    brain = _Brain(config, "ok")
    cv = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    asyncio.run(TailorAgent(db, brain, cv, config).run_one(app_id, feedback="x"))
    assert brain.last_feedback is None


def test_gemini_prompt_includes_feedback():
    from jobnews.llm_client import GeminiBrain
    from jobnews.models import FitAnalysis, TailorOutput

    seen = {}

    def fake_generate(model, contents, config_obj):
        seen["prompt"] = contents
        out = TailorOutput(
            brand_color_hex="#0050C3", tailored_headline="h", tailored_summary="s",
            selected_metric_ids=[], adapted_metrics=[], selected_experience=[],
            selected_skills=[], cover_letter="c", fit_analysis=FitAnalysis(strengths=[], gaps=[]),
        )
        return types.SimpleNamespace(text=out.model_dump_json())

    brain = GeminiBrain.__new__(GeminiBrain)
    brain.reasoning_model = "r"
    brain._generate_with_retry = fake_generate
    row = {"company": "A", "role_title": "T", "raw_description": "d", "regeneration_feedback": "más liderazgo"}
    brain.tailor_cv({"preferences": {}}, row)
    assert "<user_feedback>\nmás liderazgo\n</user_feedback>" in seen["prompt"]
    del row["regeneration_feedback"]
    brain.tailor_cv({"preferences": {}}, row)
    assert "user_feedback" not in seen["prompt"]


@pytest.mark.parametrize("mode", ["quota", "veto", "boom"])
def test_failed_regenerate_keeps_status_and_previous_documents(env, mode, tmp_path, monkeypatch):
    result, before, after, _ = _draft_then_regenerate(env, mode, tmp_path, monkeypatch)
    assert not result.success
    assert after["status"] == "drafted"
    assert after["pdf_path"] == before["pdf_path"]
    assert after["tailor_json"] == before["tailor_json"]


@pytest.fixture
def env(tmp_path):
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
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
    return db, config, app_id


def _run_one(db, config, brain, app_id):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    return asyncio.run(TailorAgent(db, brain, cv_master, config).run_one(app_id))


def test_quota_failure(env):
    db, config, app_id = env
    result = _run_one(db, config, _Brain(config, "quota"), app_id)
    assert (result.success, result.failure_kind, result.app_id) == (False, "quota", app_id)
    assert db.get_by_id(app_id)["status"] == "needs_human"


def test_veto_failure_lists_violations(env):
    db, config, app_id = env
    result = _run_one(db, config, _Brain(config, "veto"), app_id)
    assert not result.success and result.failure_kind == "veto"
    assert VETO in result.violations
    assert VETO in result.failure_reason
    assert db.get_by_id(app_id)["status"] == "needs_human"


def test_exception_failure(env):
    db, config, app_id = env
    result = _run_one(db, config, _Brain(config, "boom"), app_id)
    assert not result.success and result.failure_kind == "exception"
    assert "kaboom" in result.failure_reason
    assert db.get_by_id(app_id)["status"] == "needs_human"


def test_not_found_does_not_call_brain(env):
    db, config, app_id = env
    brain = _Brain(config, "ok")
    result = _run_one(db, config, brain, app_id + 999)
    assert not result.success and result.failure_kind == "not_found"
    assert brain.calls == 0


def test_status_not_allowed_does_not_call_brain_or_write(env):
    db, config, app_id = env
    db.update_status(app_id, "discarded", "x")
    before = db.get_by_id(app_id)
    brain = _Brain(config, "ok")
    result = _run_one(db, config, brain, app_id)
    assert not result.success and result.failure_kind == "status_not_allowed"
    assert "discarded" in result.failure_reason
    assert brain.calls == 0
    assert db.get_by_id(app_id) == before


def test_failure_writes_needs_human_note(env):
    db, config, app_id = env
    result = _run_one(db, config, _Brain(config, "boom"), app_id)
    row = db.get_by_id(app_id)
    assert row["status"] == "needs_human"
    assert row["notes"] == result.failure_reason
    assert "kaboom" in row["notes"]


def test_regenerate_feedback_reaches_the_brain_only_when_regenerating(env, tmp_path, monkeypatch):
    _, _, _, brain = _draft_then_regenerate(env, "ok", tmp_path, monkeypatch, feedback="  más liderazgo ")
    assert brain.last_feedback == "más liderazgo"


def test_feedback_is_ignored_without_regenerate(env, tmp_path, monkeypatch):
    db, config, app_id = env
    brain = _Brain(config, "ok")
    cv = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    asyncio.run(TailorAgent(db, brain, cv, config).run_one(app_id, feedback="x"))
    assert brain.last_feedback is None


def test_gemini_prompt_includes_feedback():
    from jobnews.llm_client import GeminiBrain
    from jobnews.models import FitAnalysis, TailorOutput

    seen = {}

    def fake_generate(model, contents, config_obj):
        seen["prompt"] = contents
        out = TailorOutput(
            brand_color_hex="#0050C3", tailored_headline="h", tailored_summary="s",
            selected_metric_ids=[], adapted_metrics=[], selected_experience=[],
            selected_skills=[], cover_letter="c", fit_analysis=FitAnalysis(strengths=[], gaps=[]),
        )
        return types.SimpleNamespace(text=out.model_dump_json())

    brain = GeminiBrain.__new__(GeminiBrain)
    brain.reasoning_model = "r"
    brain._generate_with_retry = fake_generate
    row = {"company": "A", "role_title": "T", "raw_description": "d", "regeneration_feedback": "más liderazgo"}
    brain.tailor_cv({"preferences": {}}, row)
    assert "<user_feedback>\nmás liderazgo\n</user_feedback>" in seen["prompt"]
    del row["regeneration_feedback"]
    brain.tailor_cv({"preferences": {}}, row)
    assert "user_feedback" not in seen["prompt"]


@pytest.mark.parametrize("mode", ["quota", "veto", "boom"])
def test_failure_keeps_prior_documents(env, mode):
    db, config, app_id = env
    db.update_status(app_id, "needs_human", "previous")
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET tailor_json=?, pdf_path=?, gaps_report_path=? WHERE id=?",
            ('{"prior": true}', "/tmp/prior.pdf", "/tmp/prior.md", app_id),
        )
        conn.commit()

    result = _run_one(db, config, _Brain(config, mode), app_id)

    assert not result.success
    row = db.get_by_id(app_id)
    assert row["status"] == "needs_human"
    assert row["tailor_json"] == '{"prior": true}'
    assert row["pdf_path"] == "/tmp/prior.pdf"
    assert row["gaps_report_path"] == "/tmp/prior.md"
