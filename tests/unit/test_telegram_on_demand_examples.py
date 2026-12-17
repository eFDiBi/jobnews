"""Example tests for the on-demand document path: fixed wording, branches and log call sites.

Covers Requirements 2.3, 3.3, 4.4, 5.4, 5.5, 6.5, 8.2, 8.8, 11.1-11.5. No network.
"""
import asyncio
import json
import logging
import types

import pytest

pytest.importorskip("telegram")

from jobnews import cli, telegram_bot  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402

TOKEN = "123456:FAKE-SECRET-TOKEN"
CHAT = "4242"
REQUEST_ID = 77


# ---------------------------------------------------------------- fakes
class RecordingBot:
    def __init__(self):
        self.messages = []
        self.documents = []

    async def send_message(self, **kw):
        self.messages.append(kw)

    async def send_document(self, **kw):
        kw["document"] = "<file>"
        self.documents.append(kw)


class FakeApplication:
    def __init__(self):
        self.bot = RecordingBot()
        self.handlers = []

    def add_handler(self, h):
        self.handlers.append(h)


class BadRequest(Exception):
    """Same class name python-telegram-bot uses; matched by name."""


class Result:
    def __init__(self, success=True, failure_kind="", failure_reason="", violations=()):
        self.success = success
        self.failure_kind = failure_kind
        self.failure_reason = failure_reason
        self.violations = violations


def request_message():
    return types.SimpleNamespace(message_id=REQUEST_ID)


def seed(db, status="found", name="Acme"):
    ev = ScoutEvaluation(
        score=88, detected_language="es", location_modality_details="Remoto",
        job_key_extract="x", match_reasons=["r1", "r2", "r3"], red_flags=[], decision="found",
    )
    app_id = db.insert_scouted_job(name, "EM", f"https://x/{name}", "t", "desc", ev)
    if status == "needs_human":
        db.update_status(app_id, "needs_human", "seed")
    return app_id


@pytest.fixture
def db(tmp_path):
    return TrackerDB(tmp_path / "t.db")


@pytest.fixture
def plane(db):
    p = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication()
    )
    p.build_application()
    return p


async def _request(plane, app_id, source="viewdocs", wait=True):
    await plane.request_documents(
        types.SimpleNamespace(bot=plane.application.bot), int(CHAT), app_id,
        request_message(), source=source,
    )
    if wait:
        await _drain(plane)


async def _drain(plane):
    tasks = [g.task for g in plane._generations.values()]
    if tasks:
        await asyncio.gather(*tasks)


def texts(plane):
    return [m["text"] for m in plane.application.bot.messages]


# ---------------------------------------------------------------- 3.3 /start and menu
def test_start_help_lists_reintentar():
    assert "/reintentar" in telegram_bot.build_start_help()


def test_cmd_start_replies_with_reintentar(plane):
    msg = types.SimpleNamespace(replies=[])

    async def reply_text(text, **kw):
        msg.replies.append(text)

    msg.reply_text = reply_text
    upd = types.SimpleNamespace(effective_chat=types.SimpleNamespace(id=int(CHAT)), message=msg)
    asyncio.run(plane.cmd_start(upd, None))
    assert "/reintentar" in msg.replies[0]


def test_command_menu_contains_reintentar_in_same_format():
    names = [name for name, _ in telegram_bot.BOT_COMMANDS]
    assert "reintentar" in names
    for name, description in telegram_bot.BOT_COMMANDS:
        assert name == name.lower() and description


def test_command_menu_is_published_with_reintentar(plane):
    published = []

    async def set_my_commands(commands):
        published.append(list(commands))

    app = types.SimpleNamespace(bot=types.SimpleNamespace(set_my_commands=set_my_commands))
    asyncio.run(plane._publish_command_menu(app))
    assert "reintentar" in [name for name, _ in published[0]]


# ---------------------------------------------------------------- 2.3 / 5.4 notices
def test_progress_notice_wording_and_reply_link(plane, db):
    app_id = seed(db)

    async def run_one(_id):
        return Result(success=False, failure_kind="exception")

    plane.set_run_one_tailor(run_one)
    asyncio.run(_request(plane, app_id))
    first = plane.application.bot.messages[0]
    assert "Generando" in first["text"]
    assert "varios minutos" in first["text"]
    assert "en cola" not in first["text"]
    assert first["reply_to_message_id"] == REQUEST_ID


def test_queued_notice_when_tailor_lock_is_busy(plane, db):
    app_id = seed(db)

    async def run_one(_id):
        return Result(success=False, failure_kind="exception")

    async def go():
        lock = asyncio.Lock()
        plane.set_run_one_tailor(run_one)
        plane.set_tailor_lock(lock)
        async with lock:
            await _request(plane, app_id)

    asyncio.run(go())
    first = plane.application.bot.messages[0]["text"]
    assert "otra generación en curso" in first
    assert "en cola" in first


# ---------------------------------------------------------------- 5.5 no run_one_tailor
def test_no_run_one_tailor_replies_unavailable_and_starts_nothing(plane, db):
    app_id = seed(db)
    asyncio.run(_request(plane, app_id))
    assert plane._generations == {}
    assert len(plane.application.bot.messages) == 1
    sent = plane.application.bot.messages[0]
    assert "no está disponible en este proceso" in sent["text"]
    assert sent["reply_to_message_id"] == REQUEST_ID


# ---------------------------------------------------------------- 8.2 quota wording
def test_quota_failure_wording(plane, db):
    app_id = seed(db)

    async def run_one(_id):
        return Result(success=False, failure_kind="quota", failure_reason="429")

    plane.set_run_one_tailor(run_one)
    asyncio.run(_request(plane, app_id))
    last = texts(plane)[-1]
    assert "cuota gratuita de Gemini está agotada" in last
    assert "más tarde" in last


# ---------------------------------------------------------------- 8.8 missing file in storage
def test_missing_cv_file_in_storage_wording(plane, db, tmp_path, monkeypatch):
    from jobnews import config

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    app_id = seed(db)
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET pdf_path = ?, tailor_json = ? WHERE id = ?",
            ("/other/machine/missing.pdf", json.dumps({"cover_letter": "Hola"}), app_id),
        )
    asyncio.run(_request(plane, app_id))
    msg = texts(plane)[0]
    assert "no está disponible" in msg
    assert "puede que aún no se haya subido" in msg


# ---------------------------------------------------------------- 4.4 reply fallback
def test_reply_falls_back_without_reply_to_message_id(plane, caplog):
    bot = plane.application.bot
    calls = []

    async def send_message(**kw):
        calls.append(kw)
        if "reply_to_message_id" in kw:
            raise BadRequest("Message to be replied not found")

    bot.send_message = send_message
    with caplog.at_level(logging.WARNING, logger=telegram_bot.logger.name):
        asyncio.run(plane._reply_to(bot, int(CHAT), request_message(), "hola"))
    assert len(calls) == 2
    assert calls[0]["reply_to_message_id"] == REQUEST_ID
    assert "reply_to_message_id" not in calls[1]
    assert calls[1]["text"] == "hola" and calls[1]["chat_id"] == int(CHAT)
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_reply_other_errors_are_not_swallowed_by_fallback(plane):
    bot = plane.application.bot

    async def send_message(**kw):
        raise BadRequest("Chat not found")

    bot.send_message = send_message
    with pytest.raises(BadRequest):
        asyncio.run(plane._reply_to(bot, int(CHAT), request_message(), "hola"))


# ---------------------------------------------------------------- 6.5 cooldown default
def test_cooldown_default_when_setting_absent(db):
    for config in (None, types.SimpleNamespace()):
        p = telegram_bot.TelegramControlPlane(db, None, {}, config, TOKEN, CHAT)
        assert p._cooldown_seconds == 600


def test_cooldown_read_from_config(db):
    cfg = types.SimpleNamespace(generation_cooldown_seconds=120)
    p = telegram_bot.TelegramControlPlane(db, None, {}, cfg, TOKEN, CHAT)
    assert p._cooldown_seconds == 120


# ---------------------------------------------------------------- 11.x logging
def _records(caplog, level):
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def test_request_and_decision_logged_at_info(plane, db, caplog):
    app_id = seed(db, "needs_human")

    async def run_one(_id):
        return Result(success=False, failure_kind="exception")

    plane.set_run_one_tailor(run_one)
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, app_id, source="reintentar"))
    info = _records(caplog, logging.INFO)
    request_line = next(m for m in info if "Solicitud de documentos" in m)
    assert f"#{app_id}" in request_line
    assert "reintentar" in request_line
    assert CHAT in request_line
    assert "needs_human" in request_line
    assert any(f"#{app_id}" in m and "iniciar_generación" in m for m in info)


def test_each_decision_is_logged(plane, db, caplog):
    applied = seed(db, name="Other")
    with db._connect() as conn:
        conn.execute("UPDATE applications SET status = 'applied' WHERE id = ?", (applied,))
    plane.set_run_one_tailor(lambda _id: asyncio.sleep(0))
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, applied, wait=False))
    assert any("estado_no_permitido" in m for m in _records(caplog, logging.INFO))


def test_outcome_logged_with_reason_and_elapsed(plane, db, caplog):
    app_id = seed(db)

    async def run_one(_id):
        return Result(success=False, failure_kind="veto", failure_reason="frase vetada", violations=("x",))

    plane.set_run_one_tailor(run_one)
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, app_id))
    line = next(m for m in _records(caplog, logging.INFO) if "generación fallida" in m)
    assert f"#{app_id}" in line and "veto" in line and "frase vetada" in line and " s)" in line


def test_success_outcome_logged_with_elapsed(plane, db, caplog, monkeypatch):
    app_id = seed(db)

    async def run_one(_id):
        return Result(success=True)

    async def no_send(*a, **k):
        return None

    monkeypatch.setattr(plane, "send_documents", no_send)
    plane.set_run_one_tailor(run_one)
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, app_id))
    line = next(m for m in _records(caplog, logging.INFO) if "generación exitosa" in m)
    assert f"#{app_id}" in line and " s)" in line


def test_document_sent_logged_for_cv_and_letter(plane, db, tmp_path, monkeypatch, caplog):
    from jobnews import config

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    app_id = seed(db)
    (tmp_path / "cv.pdf").write_bytes(b"%PDF-fake")
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET pdf_path = ?, tailor_json = ? WHERE id = ?",
            ("/other/cv.pdf", json.dumps({"cover_letter": "SECRET LETTER BODY"}), app_id),
        )
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, app_id))
    info = _records(caplog, logging.INFO)
    assert any(f"#{app_id}" in m and "(cv)" in m for m in info)
    assert any(f"#{app_id}" in m and "(carta)" in m for m in info)
    assert "SECRET LETTER BODY" not in caplog.text


def test_exception_logged_at_error_with_stack_trace(plane, db, caplog):
    app_id = seed(db)

    async def run_one(_id):
        raise RuntimeError("boom")

    plane.set_run_one_tailor(run_one)
    with caplog.at_level(logging.INFO, logger=telegram_bot.logger.name):
        asyncio.run(_request(plane, app_id))
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert f"#{app_id}" in errors[0]
    assert "Traceback" in errors[0] and "RuntimeError" in errors[0]
    assert app_id not in plane._generations


# ---------------------------------------------------------------- cli wrapper shares the lock
def test_cli_run_one_tailor_uses_same_tailor_lock_as_run_tailor(monkeypatch):
    events = []

    class Tailor:
        async def run_safe(self):
            events.append("run_safe")
            return []

        async def run_one(self, app_id):
            events.append(("run_one", app_id))
            return Result()

    class Sched:
        def __init__(self, lock):
            self.agent_locks = {"tailor": lock}

        def start(self):
            pass

        def shutdown(self, wait=False):
            pass

    class Plane:
        run_tailor = run_one_tailor = lock = None

        def set_run_tailor(self, fn):
            self.run_tailor = fn

        def set_run_one_tailor(self, fn):
            self.run_one_tailor = fn

        def set_tailor_lock(self, lock):
            self.lock = lock

        async def start(self):
            return False

        async def stop(self):
            pass

    async def go():
        lock = asyncio.Lock()
        plane = Plane()
        monkeypatch.setattr(cli, "build_scheduler", lambda app: Sched(lock))
        monkeypatch.setattr(cli, "log_schedule", lambda *a, **k: None)
        app = types.SimpleNamespace(config=None, telegram=plane, agents={"tailor": Tailor()})
        daemon = asyncio.create_task(cli.run_daemon(app))
        await asyncio.sleep(0.05)
        assert plane.lock is lock
        assert plane.run_one_tailor is not None and plane.run_tailor is not None

        # Lock held (e.g. by a scheduled run): both wrappers wait for it.
        async with lock:
            one = asyncio.create_task(plane.run_one_tailor(5))
            full = asyncio.create_task(plane.run_tailor())
            await asyncio.sleep(0.05)
            assert not one.done() and not full.done()
            assert events == []
        await asyncio.gather(one, full)
        assert ("run_one", 5) in events and "run_safe" in events

        # While run_one_tailor holds the lock, the lock is observably taken.
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_run_one(app_id):
            started.set()
            await release.wait()
            return Result()

        app.agents["tailor"].run_one = slow_run_one
        task = asyncio.create_task(plane.run_one_tailor(9))
        await started.wait()
        assert lock.locked()
        release.set()
        await task
        assert not lock.locked()
        daemon.cancel()
        with pytest.raises(asyncio.CancelledError):
            await daemon

    asyncio.run(go())
