"""Integration tests for TailorAgent: found -> drafted, veto retry, needs_human."""
import asyncio
import json
from pathlib import Path

import pytest

import jobnews.agents.tailor as tailor_mod
import jobnews.renderer as renderer_mod
from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
VETO = "resultados extraordinarios"


class _VetoBrain(StubGeminiBrain):
    """Returns a veto-phrase violation for the first `bad_calls` calls, then clean output."""

    def __init__(self, config, bad_calls: int):
        super().__init__(config)
        self.bad_calls = bad_calls
        self.calls = 0

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        self.calls += 1
        out = super().tailor_cv(cv_master, job_row, max_pages=max_pages)
        if self.calls <= self.bad_calls:
            out = out.model_copy(update={"cover_letter": out.cover_letter + f"\nCon {VETO}."})
        return out


@pytest.fixture
def env(tmp_path, monkeypatch):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
    config = AppConfig(
        timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r")
    )
    db = TrackerDB(tmp_path / "tracker.db")
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    assert VETO in cv_master["veto_phrases"]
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
    return db, config, cv_master, app_id, out_dir


def _run(db, brain, cv_master, config):
    return asyncio.run(TailorAgent(db, brain, cv_master, config).run())


def test_found_to_drafted_with_artefacts(env):
    db, config, cv_master, app_id, out_dir = env
    brain = _VetoBrain(config, bad_calls=0)
    assert db.get_by_id(app_id)["status"] == "found"

    assert _run(db, brain, cv_master, config) == [app_id]

    row = db.get_by_id(app_id)
    assert row["status"] == "drafted"
    assert brain.calls == 1
    html_files = list(out_dir.glob("*.html"))
    assert html_files
    assert list(out_dir.glob("Analisis_Gaps_Carta_*.md"))
    for key in ("cv_pdf_path", "cv_html_path", "cover_letter_path"):
        if key in row and row[key]:
            assert Path(row[key]).exists(), key
    persisted = [v for v in row.values() if isinstance(v, str) and str(out_dir) in v]
    assert persisted and all(Path(p).exists() for p in persisted)


def test_veto_violation_triggers_one_retry_then_drafted(env):
    db, config, cv_master, app_id, out_dir = env
    brain = _VetoBrain(config, bad_calls=1)

    assert _run(db, brain, cv_master, config) == [app_id]

    assert brain.calls == 2
    assert db.get_by_id(app_id)["status"] == "drafted"


def test_persistent_veto_violation_needs_human(env):
    db, config, cv_master, app_id, out_dir = env
    brain = _VetoBrain(config, bad_calls=99)

    assert _run(db, brain, cv_master, config) == []

    assert brain.calls == TailorAgent.MAX_ATTEMPTS
    assert db.get_by_id(app_id)["status"] == "needs_human"
    assert not list(out_dir.glob("*.html"))


def _set_pending(db, app_id, age_hours):
    from datetime import datetime, timedelta, timezone

    created = (datetime.now(timezone.utc) - timedelta(hours=age_hours)).isoformat()
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET enrichment_state='pending', created_at=? WHERE id=?",
            (created, app_id),
        )
        conn.commit()


def test_young_pending_is_held_back(env):
    db, config, cv_master, app_id, _ = env
    _set_pending(db, app_id, age_hours=1)
    brain = _VetoBrain(config, bad_calls=0)

    assert _run(db, brain, cv_master, config) == []

    row = db.get_by_id(app_id)
    assert row["status"] == "found" and row["enrichment_state"] == "pending"
    assert brain.calls == 0


def test_timed_out_pending_is_processed_and_marked_skipped(env):
    db, config, cv_master, app_id, _ = env
    _set_pending(db, app_id, age_hours=config.enrichment_timeout_hours + 1)
    brain = _VetoBrain(config, bad_calls=0)

    assert _run(db, brain, cv_master, config) == [app_id]

    row = db.get_by_id(app_id)
    assert row["status"] == "drafted" and row["enrichment_state"] == "skipped"
