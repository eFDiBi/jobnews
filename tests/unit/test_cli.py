"""Unit tests for the CLI GEMINI_API_KEY guard. No real DB/Gmail is touched."""
import pytest

from jobnews import cli


@pytest.fixture
def dispatched(monkeypatch):
    """Replace _dispatch so no dependencies are built; record calls."""
    calls = []

    async def fake_dispatch(args):
        calls.append(args.mode)
        return 0

    monkeypatch.setattr(cli, "_dispatch", fake_dispatch)
    monkeypatch.setattr(cli, "configure_logging", lambda mode: None)
    return calls


@pytest.mark.parametrize("mode", ["once", "daemon"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_key_exits_1(monkeypatch, capsys, dispatched, mode, value):
    if value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", value)
    assert cli.main(["--mode", mode]) == 1
    assert "GEMINI_API_KEY" in capsys.readouterr().err
    assert dispatched == []


@pytest.mark.parametrize("mode", ["once", "daemon"])
def test_key_present_proceeds(monkeypatch, dispatched, mode):
    monkeypatch.setenv("GEMINI_API_KEY", "abc")
    assert cli.main(["--mode", mode]) == 0
    assert dispatched == [mode]


@pytest.mark.parametrize("mode", ["once", "daemon"])
def test_simulate_skips_check(monkeypatch, dispatched, mode):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cli.main(["--mode", mode, "--simulate"]) == 0
    assert dispatched == [mode]


@pytest.mark.parametrize("mode", ["demo", "backtest"])
def test_demo_and_backtest_do_not_require_key(monkeypatch, dispatched, mode):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cli.main(["--mode", mode]) == 0
    assert dispatched == [mode]


# --- --reset-db (task 10.4) -------------------------------------------------
import sqlite3
from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation


def _seeded_db(tmp_path):
    path = tmp_path / "t.db"
    db = TrackerDB(path)
    ev = ScoutEvaluation(
        score=80, detected_language="en", location_modality_details="Remote",
        job_key_extract="x", match_reasons=["a", "b", "c"], red_flags=[], decision="found",
    )
    db.insert_scouted_job("Acme", "EM", "https://a/1", "t", "desc", ev)
    return path


def _count(path, table="applications"):
    with sqlite3.connect(path) as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.parametrize("answer", ["y", "YES", " Yes "])
def test_reset_db_confirmed_wipes_and_recreates(tmp_path, answer):
    path = _seeded_db(tmp_path)
    assert _count(path) == 1
    assert cli.reset_db(path, confirm=lambda _p: answer) is True
    assert _count(path) == 0
    assert _count(path, "status_history") == 0


@pytest.mark.parametrize("answer", ["n", "", "maybe", "yy"])
def test_reset_db_declined_keeps_data(tmp_path, answer):
    path = _seeded_db(tmp_path)
    assert cli.reset_db(path, confirm=lambda _p: answer) is False
    assert _count(path) == 1


def test_reset_db_eof_aborts(tmp_path):
    path = _seeded_db(tmp_path)

    def eof(_p):
        raise EOFError

    assert cli.reset_db(path, confirm=eof) is False
    assert _count(path) == 1


def test_reset_db_dry_run_does_not_modify(tmp_path, capsys):
    path = _seeded_db(tmp_path)
    assert cli.reset_db(path, dry_run=True, confirm=lambda _p: "y") is False
    assert _count(path) == 1
    assert "DRY-RUN" in capsys.readouterr().out


def test_main_reset_db_runs_before_pipeline_and_abort_skips_it(monkeypatch, tmp_path, dispatched):
    path = _seeded_db(tmp_path)
    monkeypatch.setattr(cli.config_module, "DB_PATH", path)
    assert cli.main(["--mode", "demo", "--reset-db"], confirm=lambda _p: "n") == 1
    assert dispatched == [] and _count(path) == 1
    assert cli.main(["--mode", "demo", "--reset-db"], confirm=lambda _p: "y") == 0
    assert dispatched == ["demo"] and _count(path) == 0


def test_main_reset_db_dry_run_keeps_db_and_skips_pipeline(monkeypatch, tmp_path, dispatched):
    path = _seeded_db(tmp_path)
    monkeypatch.setattr(cli.config_module, "DB_PATH", path)
    monkeypatch.setattr(cli, "configure_logging", lambda mode, **kw: None)
    assert cli.main(["--mode", "demo", "--reset-db", "--dry-run"], confirm=lambda _p: "y") == 0
    assert dispatched == [] and _count(path) == 1
import logging
from jobnews.config import AgentSchedule


def _cfg(**agents):
    from types import SimpleNamespace
    return SimpleNamespace(timezone="America/Argentina/Buenos_Aires", agents=agents)


def test_log_schedule_one_info_record_per_scheduled_agent(caplog):
    cfg = _cfg(
        scout=AgentSchedule(days=["mon", "fri"], times=["08:00", "18:30"]),
        tailor=AgentSchedule(enabled=False, days=["mon"], times=["09:00"]),
        inbox=AgentSchedule(days=["tue"], times=["10:15"]),
    )
    with caplog.at_level(logging.INFO, logger=cli.logger.name):
        cli.log_schedule(cfg)
    text = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert len(text) == 4  # scout, apply (default interval), inbox, prep (chained)
    assert "scout" in text[0] and "08:00" in text[0] and "18:30" in text[0]
    assert "mon,fri" in text[0] and "Buenos_Aires" in text[0]
    assert "apply" in text[1] and "15 minutes" in text[1]
    assert "inbox" in text[2] and "10:15" in text[2]
    assert "prep: after inbox" in text[3] or "Agent prep scheduled: after inbox" in text[3]
    assert not any("tailor" in t for t in text)
