"""`/postulaciones` and `--mode applied`: where I applied (date, company, role)."""
import asyncio
import types

import pytest

from jobnews import cli, config as config_module, telegram_bot
from jobnews.db import TrackerDB
from tests.unit.test_telegram_on_demand_requests import CHAT, RequestMessage, insert_app, make_plane


def _applied_db(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db = TrackerDB(tmp_path / "t.db")
    a = insert_app(db, "found", name="Acme")
    b = insert_app(db, "found", name="Beta")
    insert_app(db, "found", name="Never")
    for app_id in (a, b):
        db.update_status(app_id, "drafted")
        db.update_status(app_id, "needs_human")
        db.update_status(app_id, "applied")
    db.update_status(a, "replied")  # later status must not hide it
    return db


def _applied_db_limit(tmp_path):
    return _applied_db(tmp_path / "again").get_applied_applications(limit=1)


def test_db_lists_only_applied_with_date(tmp_path):
    rows = _applied_db(tmp_path).get_applied_applications()
    assert sorted(r["company"] for r in rows) == ["Acme", "Beta"]
    assert all(r["applied_at"] for r in rows)
    assert len(_applied_db_limit(tmp_path)) == 1


def test_cli_prints_rows(tmp_path, monkeypatch, capsys):
    _applied_db(tmp_path)
    monkeypatch.setattr(config_module, "DB_PATH", tmp_path / "t.db")
    args = cli.build_parser().parse_args(["--mode", "applied"])
    assert cli.run_applied_mode(args) == 0
    out = capsys.readouterr().out
    assert "DATE\tCOMPANY\tROLE" in out and "Acme\tEM" in out and "Never" not in out


def test_cli_empty(tmp_path, monkeypatch, capsys):
    TrackerDB(tmp_path / "e.db")
    monkeypatch.setattr(config_module, "DB_PATH", tmp_path / "e.db")
    args = cli.build_parser().parse_args(["--mode", "applied"])
    assert cli.run_applied_mode(args) == 0
    assert "No applications" in capsys.readouterr().out


class _Msg(RequestMessage):
    def __init__(self):
        super().__init__(1)
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(text)


@pytest.mark.parametrize("chat,expect_reply", [(int(CHAT), True), (999, False)])
def test_bot_command(tmp_path, chat, expect_reply):
    pytest.importorskip("telegram")
    plane = make_plane(_applied_db(tmp_path))
    msg = _Msg()
    update = types.SimpleNamespace(effective_chat=types.SimpleNamespace(id=chat), message=msg)
    asyncio.run(plane.cmd_postulaciones(update, types.SimpleNamespace()))
    if expect_reply:
        assert "Acme | EM" in msg.replies[0] and "Never" not in msg.replies[0]
    else:
        assert msg.replies == []
