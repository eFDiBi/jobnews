"""Unit tests for the CLI `--mode add` (Requirements 5.1-5.7)."""
import asyncio
import io
import sqlite3
from types import SimpleNamespace

import pytest

from jobnews import cli
from jobnews import config as config_module
from jobnews.db import TrackerDB

BASE = ["--mode", "add", "--company", "Acme", "--title", "EM"]


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "tracker.db"
    TrackerDB(path)
    monkeypatch.setattr(config_module, "DB_PATH", path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("JOBNEWS_ROLE", raising=False)
    return path


def run(argv):
    args = cli.build_parser().parse_args(argv)
    return asyncio.run(cli.run_add_mode(args))


def rows(path):
    con = sqlite3.connect(path)
    try:
        return con.execute(
            "SELECT status, source, raw_description, company FROM applications"
        ).fetchall()
    finally:
        con.close()


def test_inline_description_creates_found_row(db_path, capsys):
    assert run([*BASE, "--description", "Lead teams"]) == 0
    assert rows(db_path) == [("found", "manual", "Lead teams", "Acme")]
    assert capsys.readouterr().out.strip().isdigit()


def test_description_from_file(db_path, tmp_path):
    f = tmp_path / "d.txt"
    f.write_text("From file", encoding="utf-8")
    assert run([*BASE, "--description-file", str(f)]) == 0
    assert rows(db_path)[0][2] == "From file"


def test_description_from_stdin(db_path, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("From stdin"))
    assert run([*BASE, "--description-file", "-"]) == 0
    assert rows(db_path)[0][2] == "From stdin"


def test_description_and_file_are_mutually_exclusive(db_path):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args([*BASE, "--description", "x", "--description-file", "-"])
    assert exc.value.code == 2
    assert rows(db_path) == []


def test_missing_description_exits_1(db_path, capsys):
    assert run(BASE) == 1
    assert "--description" in capsys.readouterr().err
    assert rows(db_path) == []


def test_unreadable_file_exits_1(db_path, tmp_path):
    assert run([*BASE, "--description-file", str(tmp_path / "missing.txt")]) == 1


def test_rejection_exits_1_and_writes_nothing(db_path, capsys):
    assert run([*BASE, "--description", "   "]) == 1
    assert "Rejected" in capsys.readouterr().err
    assert rows(db_path) == []


def test_invalid_url_rejected(db_path):
    assert run([*BASE, "--description", "d", "--url", "ftp://x.com"]) == 1
    assert rows(db_path) == []


def test_duplicate_exits_1_with_existing_id(db_path, capsys):
    assert run([*BASE, "--description", "d"]) == 0
    capsys.readouterr()
    assert run([*BASE, "--description", "d"]) == 1
    err = capsys.readouterr().err
    assert "Duplicate" in err and "found" in err
    assert len(rows(db_path)) == 1


def test_dry_run_leaves_db_file_byte_identical(db_path, capsys):
    assert run([*BASE, "--description", "d"]) == 0
    capsys.readouterr()
    before = db_path.read_bytes()
    assert run([*BASE, "--title", "Other", "--description", "d2", "--dry-run"]) == 0
    assert db_path.read_bytes() == before
    assert "DRY-RUN" in capsys.readouterr().err
    # duplicate check still runs against the real data
    assert run([*BASE, "--description", "d", "--dry-run"]) == 1
    assert db_path.read_bytes() == before


def test_tailor_now_runs_tailor_after_creation(db_path, monkeypatch):
    calls = []

    class FakeTailor:
        async def run_safe(self):
            calls.append("tailor")

    def fake_build_app(config, **kw):
        return SimpleNamespace(
            db=TrackerDB(db_path), agents={"tailor": FakeTailor()}, close=lambda: None
        )

    monkeypatch.setattr(cli, "build_app", fake_build_app)
    assert run([*BASE, "--description", "d", "--tailor-now"]) == 0
    assert calls == ["tailor"]
    assert len(rows(db_path)) == 1


def test_tailor_not_run_on_duplicate(db_path, monkeypatch):
    calls = []

    class FakeTailor:
        async def run_safe(self):
            calls.append("tailor")

    monkeypatch.setattr(
        cli, "build_app",
        lambda config, **kw: SimpleNamespace(
            db=TrackerDB(db_path), agents={"tailor": FakeTailor()}, close=lambda: None
        ),
    )
    assert run([*BASE, "--description", "d"]) == 0
    assert run([*BASE, "--description", "d", "--tailor-now"]) == 1
    assert calls == []


def test_worker_role_tailor_now_prints_cloud_message(db_path, monkeypatch, capsys):
    inserted = []

    class FakeRemote:
        def __init__(self, url, token):
            pass

        def compute_hash(self, *a):
            return "h"

        def exists(self, h):
            return False

        def insert_manual_job(self, company, role_title, url, description, brand_color=""):
            inserted.append(company)
            return 42

    monkeypatch.setattr(cli, "load_config", lambda p: SimpleNamespace(sync_url="http://x"))
    monkeypatch.setenv("SYNC_TOKEN", "tok")
    monkeypatch.setattr("jobnews.remote_db.RemoteTrackerDB", FakeRemote)
    monkeypatch.setattr(
        cli, "build_app", lambda *a, **k: pytest.fail("worker must not build the app")
    )
    assert run([*BASE, "--description", "d", "--tailor-now", "--role", "worker"]) == 0
    out = capsys.readouterr().out
    assert "cloud" in out
    assert inserted == ["Acme"]
