"""Integration: manual job -> Tailor (stub brain) -> drafted -> approved."""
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
from jobnews.manual_entry import ManualJobInput, add_manual_job
from jobnews.models import ScoutEvaluation
from jobnews.notifier import NullNotifier

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"


class _RecordingNotifier(NullNotifier):
    def __init__(self):
        self.drafts = []

    async def draft_ready(self, item):
        self.drafts.append(item["id"])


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
    return db, config, cv_master


def _add_manual(db, company="ManualCo"):
    result = add_manual_job(
        db,
        ManualJobInput(
            company=company,
            role_title="Head of Engineering",
            description="Lead a platform team.",
            url="https://manual.example.com/job/1",
        ),
    )
    assert result.created
    return result.app_id


def _add_scouted(db):
    return db.insert_scouted_job(
        company="ScoutCo",
        role_title="Engineering Manager",
        url="https://example.com/job/2",
        source="test",
        raw_description="Lead engineering teams.",
        evaluation=ScoutEvaluation(
            score=90,
            detected_language="en",
            location_modality_details="Remote",
            job_key_extract="EM role",
            match_reasons=["a", "b", "c"],
            red_flags=[],
            decision="found",
        ),
    )


def _run(db, config, cv_master, notifier):
    brain = StubGeminiBrain(config)
    agent = TailorAgent(db, brain, cv_master, config, notifier=notifier)
    return asyncio.run(agent.run())


def test_manual_job_drafted_notified_and_approvable(env):
    db, config, cv_master = env
    app_id = _add_manual(db)
    notifier = _RecordingNotifier()

    assert _run(db, config, cv_master, notifier) == [app_id]

    assert db.get_by_id(app_id)["status"] == "drafted"
    assert notifier.drafts == [app_id]

    db.update_status(app_id, "approved", "ok", expected_status="drafted")
    assert db.get_by_id(app_id)["status"] == "approved"


def test_manual_job_processed_before_scouted(env):
    db, config, cv_master = env
    scouted_id = _add_scouted(db)
    manual_id = _add_manual(db)  # inserted after, must still go first
    notifier = _RecordingNotifier()

    drafted = _run(db, config, cv_master, notifier)

    assert drafted == [manual_id, scouted_id]
    assert notifier.drafts == [manual_id, scouted_id]
    assert db.get_by_id(manual_id)["status"] == "drafted"
    assert db.get_by_id(scouted_id)["status"] == "drafted"
