"""/regenerar: replaces existing documents instead of resending them. No network."""
import asyncio
import json
import types

import pytest

pytest.importorskip("telegram")

from jobnews import telegram_bot  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402

from tests.unit.test_telegram_on_demand_requests import (  # noqa: E402
    CHAT, RecordingBot, RequestMessage, insert_app, make_plane,
)


class _Spy:
    def __init__(self):
        self.calls = []

    async def __call__(self, app_id, regenerate=False, feedback=""):
        self.calls.append((app_id, regenerate, feedback))
        return types.SimpleNamespace(success=True, failure_kind="", failure_reason="", violations=())


class _Cmd(RequestMessage):
    def __init__(self, message_id, text):
        super().__init__(message_id)
        self.text = text


def _run(plane, bot, text):
    update = types.SimpleNamespace(
        effective_chat=types.SimpleNamespace(id=int(CHAT)), message=_Cmd(1, text)
    )

    async def go():
        await plane.cmd_regenerar(update, types.SimpleNamespace(bot=bot))
        for _ in range(50):
            await asyncio.sleep(0)

    asyncio.run(go())


def _setup(tmp_path, status):
    db = TrackerDB(tmp_path / "t.db")
    app_id = insert_app(
        db, status, pdf_path="/x/cv.pdf", tailor_json=json.dumps({"cover_letter": "Hola"})
    )
    spy = _Spy()
    plane = make_plane(db, spy)
    bot = RecordingBot()
    plane.application.bot = bot
    return app_id, spy, plane, bot


def test_regenerar_generates_even_when_documents_exist(tmp_path):
    app_id, spy, plane, bot = _setup(tmp_path, "drafted")
    _run(plane, bot, f"/regenerar {app_id}")
    assert spy.calls == [(app_id, True, "")]


@pytest.mark.parametrize("status", ["approved", "applied", "discarded"])
def test_regenerar_rejects_statuses_past_draft(tmp_path, status):
    app_id, spy, plane, bot = _setup(tmp_path, status)
    _run(plane, bot, f"/regenerar {app_id}")
    assert spy.calls == []
    assert "no permite" in bot.sent[0][1]["text"]


@pytest.mark.parametrize("text", ["/regenerar", "/regenerar abc", "/regenerar abc 12 más liderazgo"])
def test_regenerar_usage_on_bad_arguments(tmp_path, text):
    _, spy, plane, bot = _setup(tmp_path, "drafted")
    _run(plane, bot, text)
    assert spy.calls == []
    assert bot.sent[0][1]["text"] == telegram_bot.REGENERAR_USAGE


def test_regenerar_is_in_the_command_menu():
    assert "regenerar" in [name for name, _ in telegram_bot.BOT_COMMANDS]


def test_regenerar_passes_feedback_to_the_tailor(tmp_path):
    app_id, spy, plane, bot = _setup(tmp_path, "drafted")
    _run(plane, bot, f"/regenerar {app_id} Destacá más liderazgo\ny acortá la carta")
    assert spy.calls == [(app_id, True, "Destacá más liderazgo\ny acortá la carta")]


class _BotUser:
    """Like telegram.User: its send shortcuts take no ``chat_id``."""

    async def send_message(self, text, **kw):
        raise AssertionError("sent through Bot.bot (the bot's User) instead of the Bot")

    send_document = send_message


class _BotWithUser(RecordingBot):
    """Like telegram.Bot, which exposes its own User as ``.bot``."""

    bot = _BotUser()


def test_regenerar_delivers_through_the_bot_not_its_user(tmp_path):
    app_id, _, plane, _ = _setup(tmp_path, "drafted")
    bot = _BotWithUser()
    _run(plane, bot, f"/regenerar {app_id}")
    texts = [kw.get("text") or kw.get("caption") for _, kw in bot.sent]
    assert texts[0].startswith("Generando")
    assert len(texts) == 3  # progress notice + CV outcome + cover letter
    assert any(kind == "document" for kind, _ in bot.sent)


def test_regenerar_rejects_feedback_over_the_limit(tmp_path):
    app_id, spy, plane, bot = _setup(tmp_path, "drafted")
    _run(plane, bot, f"/regenerar {app_id} " + "x" * (telegram_bot.MAX_FEEDBACK_CHARS + 1))
    assert spy.calls == []
    assert "máximo" in bot.sent[0][1]["text"]
