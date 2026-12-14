"""--dry-run must not change the DB file, the output dir, or create log/token files."""
import asyncio
import logging

import pytest

from jobnews import cli, config as config_module
from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation
from jobnews.logging_setup import configure_logging


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    db_path = tmp_path / "tracker.db"
    token = tmp_path / "token.json"
    for mod in ("jobnews.config", "jobnews.renderer", "jobnews.google_workspace",
                "jobnews.agents.prep", "jobnews.agents.tailor", "jobnews.agents.apply"):
        monkeypatch.setattr(f"{mod}.OUTPUT_DIR", out, raising=False)
    monkeypatch.setattr(config_module, "DB_PATH", db_path)
    monkeypatch.setattr(config_module, "GOOGLE_TOKEN_PATH", token)
    monkeypatch.setattr("jobnews.google_workspace.GOOGLE_TOKEN_PATH", token, raising=False)
    monkeypatch.setattr("jobnews.google_workspace.GOOGLE_CREDS_PATH", tmp_path / "none.json")
    monkeypatch.chdir(tmp_path)
    return tmp_path, db_path, out, token


def _seed(db_path):
    db = TrackerDB(db_path)
    for job in cli.DEMO_JOBS:
        ev = ScoutEvaluation(
            score=90, detected_language="es", location_modality_details="Remoto",
            job_key_extract="seed", match_reasons=["a", "b", "c"],
            red_flags=[], decision="found",
        )
        db.insert_scouted_job(
            job["company"], job["role_title"], job["url"], job["source"],
            job["raw_description"], ev,
        )


def test_dry_run_once_leaves_db_output_and_files_untouched(sandbox):
    tmp_path, db_path, out, token = sandbox
    _seed(db_path)
    before_bytes, before_mtime = db_path.read_bytes(), db_path.stat().st_mtime_ns
    before_files = sorted(p.name for p in tmp_path.rglob("*"))

    app = cli.build_app(simulate=True, injected_jobs=cli.DEMO_JOBS, dry_run=True)
    try:
        results = asyncio.run(cli.run_once(app))
        assert "scout" in results
        # mutations did happen, but on the temp copy
        assert app.db.db_path != db_path
    finally:
        app.close()

    assert db_path.read_bytes() == before_bytes
    assert db_path.stat().st_mtime_ns == before_mtime
    assert list(out.iterdir()) == []
    assert not token.exists()
    assert not (tmp_path / "daemon.log").exists()
    assert sorted(p.name for p in tmp_path.rglob("*")) == before_files
    # module-level patches restored
    assert cli.config_module.OUTPUT_DIR == out


def test_dry_run_does_not_create_missing_db(sandbox):
    tmp_path, db_path, out, _ = sandbox
    assert not db_path.exists()
    app = cli.build_app(simulate=True, injected_jobs=cli.DEMO_JOBS, dry_run=True)
    try:
        asyncio.run(cli.run_once(app))
    finally:
        app.close()
    assert not db_path.exists()
    assert list(out.iterdir()) == []


def test_configure_logging_without_file_handler(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = logging.getLogger()
    saved = list(root.handlers)
    try:
        configure_logging("once", file_logging=False)
        logging.getLogger("x").info("hi")
        assert not (tmp_path / "daemon.log").exists()
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in saved:
            root.addHandler(h)


def test_dry_run_workspace_draft_only_logs(caplog):
    ws = cli.DryRunWorkspace("UTC")
    with caplog.at_level(logging.INFO):
        assert ws.create_gmail_draft("a@b.c", "hi", "body") == "dry-run-draft"
    assert "DRY-RUN" in caplog.text
