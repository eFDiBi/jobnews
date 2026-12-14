"""--mode backtest prints a summary table and never writes to tracker.db."""
import asyncio

import pytest

from jobnews import cli, config as config_module
from jobnews.db import TrackerDB

JOBS = [
    {"company": "Acme", "role_title": "Engineering Manager", "url": "https://a/1",
     "source": "t", "raw_description": "lead squads"},
    {"company": "Globex Corporation", "role_title": "React Developer", "url": "https://a/2",
     "source": "t", "raw_description": "react"},
]


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "tracker.db"
    TrackerDB(path)
    monkeypatch.setattr(config_module, "DB_PATH", path)
    monkeypatch.setattr(config_module, "GOOGLE_TOKEN_PATH", tmp_path / "token.json")
    monkeypatch.chdir(tmp_path)
    return path


def test_format_table_aligned():
    out = cli.format_backtest_table(
        [{"company": "A", "role_title": "Long Role", "score": 9, "decision": "found"},
         {"company": "Bigger", "role_title": "R", "score": 100, "decision": "ignored"}]
    )
    lines = out.splitlines()
    assert lines[0].split() == ["company", "role", "score", "decision"]
    assert set(lines[1].replace(" ", "")) == {"-"}
    assert lines[2].split() == ["A", "Long", "Role", "9", "found"]
    assert lines[3].split() == ["Bigger", "R", "100", "ignored"]
    assert lines[2].index("Long") == lines[3].index("R") == lines[0].index("role")


def test_format_table_empty_has_header_only():
    assert len(cli.format_backtest_table([]).splitlines()) == 2


def test_backtest_prints_table_and_leaves_db_unchanged(db_path, capsys):
    before = db_path.read_bytes()
    app = cli.build_app(simulate=True, dry_run=True)
    try:
        rows = asyncio.run(cli.run_backtest(app, jobs=JOBS))
    finally:
        app.close()
    out = capsys.readouterr().out
    assert [(r["company"], r["decision"]) for r in rows] == [
        ("Acme", "found"), ("Globex Corporation", "ignored")]
    assert "Acme" in out and "Engineering Manager" in out and "86" in out and "found" in out
    assert "Globex Corporation" in out and "45" in out and "ignored" in out
    assert db_path.read_bytes() == before


def test_dispatch_backtest_uses_non_persistent_db(db_path, monkeypatch):
    captured = {}
    real_build = cli.build_app

    def spy(*a, **kw):
        captured.update(kw)
        return real_build(*a, **kw)

    async def fake_backtest(app, jobs=None, **kw):
        return await real_backtest(app, jobs=JOBS, **kw)

    real_backtest = cli.run_backtest
    monkeypatch.setattr(cli, "build_app", spy)
    monkeypatch.setattr(cli, "run_backtest", fake_backtest)
    before = db_path.read_bytes()
    args = cli.build_parser().parse_args(["--mode", "backtest", "--simulate"])
    assert asyncio.run(cli._dispatch(args)) == 0
    assert captured["dry_run"] is True
    assert db_path.read_bytes() == before
