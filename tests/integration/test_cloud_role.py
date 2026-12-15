"""Cloud role wiring: no Apply, no browser, deferred enrichment, 08:00 cron (Req 1, 2, 11)."""
import asyncio
import logging
from unittest.mock import MagicMock

import pytest

from jobnews import cli, roles
from jobnews.agents import scout as scout_module
from jobnews.agents.scout import ScoutAgent
from jobnews.config import AgentSchedule, AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.roles import Role

DAYS = ["mon", "tue", "wed", "thu", "fri"]


def _config(tz="America/Argentina/Buenos_Aires"):
    return AppConfig(
        timezone=tz,
        agents={
            "scout": AgentSchedule(days=DAYS, times=["08:00"]),
            "inbox": AgentSchedule(days=DAYS, times=["11:00"]),
            "status": AgentSchedule(days=DAYS, times=["18:00"]),
        },
        models=ModelsConfig(fast="f", reasoning="r"),
        min_score=70,
    )


@pytest.fixture(autouse=True)
def _reset_role():
    yield
    roles.set_active_role(Role.STANDALONE)


def _job(title, url):
    return {"company": "Acme", "role_title": title, "url": url, "source": "t",
            "raw_description": title}


def _scout(db, jobs, enrich):
    cfg = _config()
    return ScoutAgent(db, StubGeminiBrain(cfg), {}, cfg, MagicMock(),
                      injected_jobs=jobs, enrich=enrich)


def test_cloud_scout_marks_accepted_pending_without_browser(tmp_path, monkeypatch, caplog):
    roles.set_active_role(Role.CLOUD)

    async def boom(*a, **k):
        raise AssertionError("browser path must not run")

    monkeypatch.setattr(scout_module, "enrich_jobs_with_playwright", boom)
    db = TrackerDB(tmp_path / "t.db")
    jobs = [_job("Engineering Manager", "https://example.com/1"),
            _job("Chef", "https://example.com/2")]
    with caplog.at_level(logging.INFO):
        ids = asyncio.run(_scout(db, jobs, enrich=False).run())
    assert len(ids) == 1
    row = db.get_by_id(ids[0])
    assert row["status"] == "found" and row["enrichment_state"] == "pending"
    assert any("diferido al Local_Worker" in r.getMessage() for r in caplog.records)


def test_standalone_scout_leaves_enrichment_state_null(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    ids = asyncio.run(_scout(db, [_job("Engineering Manager", "")], enrich=True).run())
    assert db.get_by_id(ids[0])["enrichment_state"] is None


def test_enrich_function_never_launches_in_cloud(monkeypatch):
    roles.set_active_role(Role.CLOUD)
    monkeypatch.setattr(scout_module, "PLAYWRIGHT_AVAILABLE", True)
    jobs = [_job("EM", "https://example.com/1")]
    assert asyncio.run(scout_module.enrich_jobs_with_playwright(jobs)) is jobs


def test_login_refused_in_cloud(tmp_path):
    from jobnews import browser
    roles.set_active_role(Role.CLOUD)
    assert asyncio.run(browser.run_login_session(tmp_path)) is False


def test_cloud_apply_agent_is_inert():
    from jobnews.agents.apply import ApplyAgent
    roles.set_active_role(Role.CLOUD)
    db = MagicMock()
    agent = ApplyAgent(db, MagicMock(), {}, _config())
    assert asyncio.run(agent.run()) == {"ready": [], "blocked": []}
    db.get_by_status.assert_not_called()


def test_build_app_cloud_has_no_apply_and_schedules_scout_0800(tmp_path, monkeypatch):
    from jobnews import config as config_module
    monkeypatch.setattr(config_module, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(cli, "load_config", lambda p: _config())
    monkeypatch.setattr(cli, "load_cv_master", lambda *a, **k: {})
    monkeypatch.setattr(cli, "GoogleWorkspaceBridge", lambda *a, **k: MagicMock())
    app = cli.build_app(simulate=True, role=Role.CLOUD)
    try:
        assert set(app.agents) == {"scout", "tailor", "inbox", "prep", "status"}
        assert app.agents["scout"].enrich is False
        assert roles.get_active_role() is Role.CLOUD
        jobs = {j.id: j for j in cli.build_scheduler(app).get_jobs()}
        assert "apply@interval" not in jobs
        trig = jobs["scout@08:00"].trigger
        assert str(trig.timezone) == "America/Argentina/Buenos_Aires"
        fields = {f.name: str(f) for f in trig.fields}
        assert fields["hour"] == "8" and fields["minute"] == "0"
    finally:
        app.close()
