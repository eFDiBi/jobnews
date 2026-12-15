"""Telegram control plane, notifier, daemon wiring and token-safe logging. No network."""
import asyncio
import logging
import types

import pytest

pytest.importorskip("telegram")

from jobnews import cli, telegram_bot  # noqa: E402
from jobnews.agents.tailor import TailorAgent  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.logging_setup import configure_logging  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402
from jobnews.notifier import NullNotifier  # noqa: E402

TOKEN = "123456:FAKE-SECRET-TOKEN"
CHAT = "4242"


# ---------------------------------------------------------------- fakes
class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, **kw):
        self.sent.append(("message", kw))

    async def send_photo(self, **kw):
        kw["photo"] = "<file>"
        self.sent.append(("photo", kw))


class FakeUpdater:
    def __init__(self, calls):
        self.calls = calls

    async def start_polling(self, **kwargs):
        self.calls.append("polling")

    async def stop(self):
        self.calls.append("updater.stop")


class FakeApplication:
    def __init__(self):
        self.handlers = []
        self.calls = []
        self.bot = FakeBot()
        self.updater = FakeUpdater(self.calls)

    def add_handler(self, h):
        self.handlers.append(h)

    async def initialize(self):
        self.calls.append("initialize")

    async def start(self):
        self.calls.append("start")

    async def stop(self):
        self.calls.append("stop")

    async def shutdown(self):
        self.calls.append("shutdown")


class FakeMessage:
    def __init__(self, chat_id, text="card text", caption=None):
        self.chat_id = chat_id
        self.text = text
        self.caption = caption
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(text)


class FakeQuery:
    def __init__(self, chat_id, data, caption=None):
        self.message = FakeMessage(chat_id, caption=caption)
        self.data = data
        self.answers = []
        self.edits = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))

    async def edit_message_text(self, text, parse_mode=None):
        self.edits.append(("text", text))

    async def edit_message_caption(self, caption, parse_mode=None):
        self.edits.append(("caption", caption))


def cmd_update(chat_id):
    return types.SimpleNamespace(
        effective_chat=types.SimpleNamespace(id=chat_id), message=FakeMessage(chat_id)
    )


def cb_update(chat_id, data, caption=None):
    return types.SimpleNamespace(callback_query=FakeQuery(chat_id, data, caption))


# ---------------------------------------------------------------- fixtures
@pytest.fixture
def db(tmp_path):
    return TrackerDB(tmp_path / "t.db")


def seed(db, status, name="Acme"):
    ev = ScoutEvaluation(
        score=88, detected_language="es", location_modality_details="Remoto",
        job_key_extract="x", match_reasons=["r1", "r2", "r3"], red_flags=[], decision="found",
    )
    app_id = db.insert_scouted_job(name, "EM", f"https://x/{name}", "t", "desc", ev)
    path = {
        "found": [], "drafted": ["drafted"], "approved": ["drafted", "approved"],
        "ready_to_submit": ["drafted", "approved", "ready_to_submit"],
        "applied": ["drafted", "approved", "ready_to_submit", "applied"],
    }[status]
    for step in path:
        db.update_status(app_id, step, "seed")
    return app_id


@pytest.fixture
def plane(db):
    p = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication()
    )
    p.build_application()
    return p


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- authorisation
@pytest.mark.parametrize("cmd", ["cmd_status", "cmd_revisar", "cmd_postular", "cmd_entrevistas"])
def test_unauthorised_chat_gets_nothing(plane, db, cmd):
    seed(db, "drafted")
    upd = cmd_update(999)
    run(getattr(plane, cmd)(upd, types.SimpleNamespace(bot=plane.application.bot)))
    assert upd.message.replies == []
    assert plane.application.bot.sent == []


def test_unauthorised_callback_changes_nothing(plane, db):
    app_id = seed(db, "drafted")
    upd = cb_update(999, f"approve:{app_id}")
    run(plane.handle_callback(upd, None))
    assert db.get_by_id(app_id)["status"] == "drafted"
    assert upd.callback_query.answers == [("No autorizado.", True)]
    assert upd.callback_query.edits == []


def test_empty_allowed_chat_denies_everyone(db):
    p = telegram_bot.TelegramControlPlane(db, None, {}, None, TOKEN, "")
    assert not p._is_authorized(1)


# ---------------------------------------------------------------- callbacks
@pytest.mark.parametrize(
    "start,action,expected",
    [
        ("drafted", "approve", "approved"),
        ("drafted", "discard", "discarded"),
        ("ready_to_submit", "submit_ok", "applied"),
        ("ready_to_submit", "hold", "needs_human"),
    ],
)
def test_button_callbacks_update_db(plane, db, start, action, expected):
    app_id = seed(db, start)
    upd = cb_update(int(CHAT), f"{action}:{app_id}")
    run(plane.handle_callback(upd, None))
    row = db.get_by_id(app_id)
    assert row["status"] == expected
    assert row["notes"] != "seed"
    assert upd.callback_query.edits and expected in upd.callback_query.edits[0][1]
    assert [h["to_status"] for h in db.get_transition_history(app_id)][-1] == expected


def test_callback_on_photo_card_edits_caption(plane, db):
    app_id = seed(db, "ready_to_submit")
    upd = cb_update(int(CHAT), f"submit_ok:{app_id}", caption="photo caption")
    run(plane.handle_callback(upd, None))
    assert upd.callback_query.edits[0][0] == "caption"


def test_blocked_transition_is_reported_not_raised(plane, db, caplog):
    app_id = seed(db, "applied")  # applied -> approved is not in TRANSITION_GRAPH
    upd = cb_update(int(CHAT), f"approve:{app_id}")
    with caplog.at_level(logging.WARNING):
        run(plane.handle_callback(upd, None))
    assert db.get_by_id(app_id)["status"] == "applied"
    assert upd.callback_query.message.replies
    assert "no está permitida" in upd.callback_query.message.replies[0]
    assert any("Blocked transition" in r.getMessage() for r in caplog.records)


def test_unknown_app_and_malformed_data(plane, db):
    upd = cb_update(int(CHAT), "approve:9999")
    run(plane.handle_callback(upd, None))
    assert "9999" in upd.callback_query.message.replies[0]
    bad = cb_update(int(CHAT), "garbage")
    run(plane.handle_callback(bad, None))
    assert bad.callback_query.edits == []


# ---------------------------------------------------------------- commands
def ctx(plane):
    return types.SimpleNamespace(bot=plane.application.bot)


def test_status_command(plane, db):
    seed(db, "drafted")
    upd = cmd_update(int(CHAT))
    run(plane.cmd_status(upd, ctx(plane)))
    assert "REPORTE DIARIO" in upd.message.replies[0]


def test_revisar_empty_and_with_drafts(plane, db):
    upd = cmd_update(int(CHAT))
    run(plane.cmd_revisar(upd, ctx(plane)))
    assert "No hay borradores" in upd.message.replies[0]
    app_id = seed(db, "drafted")
    run(plane.cmd_revisar(upd, ctx(plane)))
    kind, kw = plane.application.bot.sent[0]
    assert kind == "message" and f"BORRADOR #{app_id}" in kw["text"]
    data = [b.callback_data for row in kw["reply_markup"].inline_keyboard for b in row]
    assert data == [f"approve:{app_id}", f"discard:{app_id}"]


def test_postular_empty_text_and_photo_card(plane, db, tmp_path, monkeypatch):
    from jobnews import config
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    upd = cmd_update(int(CHAT))
    run(plane.cmd_postular(upd, ctx(plane)))
    assert "No hay formularios" in upd.message.replies[0]
    a = seed(db, "approved", "NoShot")
    db.save_ready_to_submit(a, "", "n")
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"png")
    b = seed(db, "approved", "WithShot")
    db.save_ready_to_submit(b, str(shot), "n")
    run(plane.cmd_postular(upd, ctx(plane)))
    kinds = {kw["caption" if k == "photo" else "text"].split("#")[1][0]: k
             for k, kw in plane.application.bot.sent}
    assert kinds[str(a)] == "message" and kinds[str(b)] == "photo"
    kw = plane.application.bot.sent[0][1]
    data = [x.callback_data for row in kw["reply_markup"].inline_keyboard for x in row]
    assert data[0].startswith("submit_ok:") and data[1].startswith("hold:")


def test_entrevistas_command(plane, db):
    upd = cmd_update(int(CHAT))
    run(plane.cmd_entrevistas(upd, ctx(plane)))
    assert "No hay dossiers" in upd.message.replies[0]
    app_id = seed(db, "applied")
    for s in ("replied", "interview"):
        db.update_status(app_id, s, "")
    db.save_prep_dossier(app_id, "/x/dossier.md")
    run(plane.cmd_entrevistas(upd, ctx(plane)))
    assert "dossier.md" in upd.message.replies[-1]


def test_build_application_registers_handlers(plane):
    names = [getattr(h, "commands", None) for h in plane.application.handlers]
    flat = {c for n in names if n for c in n}
    assert flat == {"status", "revisar", "postular", "entrevistas"}
    assert len(plane.application.handlers) == 5


# ---------------------------------------------------------------- notifier
def test_telegram_notifier_sends_and_agents_default_to_noop(plane, db):
    app_id = seed(db, "drafted")
    n = telegram_bot.TelegramNotifier(plane)
    run(n.draft_ready(db.get_by_id(app_id)))
    run(n.apply_blocked({"id": 1, "company": "C", "notes": "boom"}))
    run(n.status_report("rep"))
    texts = [kw["text"] for _, kw in plane.application.bot.sent]
    assert any("BORRADOR" in t for t in texts) and any("CIRCUIT" in t for t in texts) and "rep" in texts
    assert all(kw["chat_id"] == int(CHAT) for _, kw in plane.application.bot.sent)
    assert isinstance(TailorAgent(db, None, {}, None).notifier, NullNotifier)


def test_unbound_notifier_drops_silently():
    run(telegram_bot.TelegramNotifier().status_report("x"))


def test_agent_notify_swallows_notifier_errors(db):
    class Boom(NullNotifier):
        async def draft_ready(self, item):
            raise RuntimeError("down")

    agent = TailorAgent(db, None, {}, None, Boom())
    app_id = seed(db, "drafted")
    run(agent._notify_ids("draft_ready", [app_id]))  # must not raise


# ---------------------------------------------------------------- daemon wiring
def fake_app(dry_run=False):
    return types.SimpleNamespace(db=None, brain=None, cv_master={}, config=None, dry_run=dry_run)


@pytest.fixture
def factory_calls(monkeypatch):
    calls = []

    def factory(token):
        a = FakeApplication()
        calls.append(a)
        return a

    monkeypatch.setattr(telegram_bot, "default_application_factory", factory)
    return calls


def test_setup_telegram_with_env(factory_calls):
    n = telegram_bot.TelegramNotifier()
    plane = cli.setup_telegram(
        fake_app(), n, environ={"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}
    )
    assert plane is not None and n.plane is plane


@pytest.mark.parametrize(
    "env",
    [{}, {"TELEGRAM_BOT_TOKEN": TOKEN}, {"TELEGRAM_CHAT_ID": CHAT},
     {"TELEGRAM_BOT_TOKEN": " ", "TELEGRAM_CHAT_ID": CHAT}],
)
def test_setup_telegram_skipped_without_env(factory_calls, caplog, env):
    with caplog.at_level(logging.WARNING):
        assert cli.setup_telegram(fake_app(), None, environ=env) is None
    assert "without Telegram" in caplog.text
    assert factory_calls == []


def test_setup_telegram_dry_run_creates_nothing(factory_calls):
    env = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}
    assert cli.setup_telegram(fake_app(dry_run=True), None, environ=env) is None
    assert factory_calls == []


def test_dispatch_dry_run_daemon_uses_no_notifier(monkeypatch):
    seen = {}

    def fake_build_app(*a, **kw):
        seen.update(kw)
        return types.SimpleNamespace(dry_run=True, telegram="unset", close=lambda: None)

    async def fake_run_mode(app, args, output_dir=None):
        return 0

    monkeypatch.setattr(cli, "build_app", fake_build_app)
    monkeypatch.setattr(cli, "_run_mode", fake_run_mode)
    args = cli.build_parser().parse_args(["--mode", "daemon", "--dry-run"])
    assert run(cli._dispatch(args)) == 0
    assert seen["notifier"] is None


def test_run_daemon_starts_runs_until_cancelled_and_stops_bot(monkeypatch, db, caplog):
    class Sched:
        stopped = False

        def start(self):
            pass

        def shutdown(self, wait=False):
            Sched.stopped = True

    monkeypatch.setattr(cli, "build_scheduler", lambda app: Sched())
    monkeypatch.setattr(cli, "log_schedule", lambda *a, **k: None)
    plane = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda t: FakeApplication()
    )
    app = types.SimpleNamespace(config=None, telegram=plane)

    async def go():
        task = asyncio.create_task(cli.run_daemon(app))
        await asyncio.sleep(0.05)
        assert not task.done()
        assert plane.application.calls == ["initialize", "start", "polling"]
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    with caplog.at_level(logging.DEBUG):
        run(go())
    assert plane.application.calls[-3:] == ["updater.stop", "stop", "shutdown"]
    assert Sched.stopped
    assert TOKEN not in caplog.text and TOKEN not in repr(plane)


def test_run_daemon_without_bot(monkeypatch):
    class Sched:
        def start(self):
            pass

        def shutdown(self, wait=False):
            pass

    monkeypatch.setattr(cli, "build_scheduler", lambda app: Sched())
    monkeypatch.setattr(cli, "log_schedule", lambda *a, **k: None)
    app = types.SimpleNamespace(config=None, telegram=None)

    async def go():
        task = asyncio.create_task(cli.run_daemon(app))
        await asyncio.sleep(0.02)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(go())


def test_bot_start_failure_does_not_leak_token_or_stop_daemon(monkeypatch, db, caplog):
    class Broken(FakeApplication):
        async def initialize(self):
            raise RuntimeError(f"https://api.telegram.org/bot{TOKEN}/getMe failed")

    class Sched:
        def start(self):
            pass

        def shutdown(self, wait=False):
            pass

    monkeypatch.setattr(cli, "build_scheduler", lambda app: Sched())
    monkeypatch.setattr(cli, "log_schedule", lambda *a, **k: None)
    plane = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda t: Broken()
    )
    app = types.SimpleNamespace(config=None, telegram=plane)

    async def go():
        task = asyncio.create_task(cli.run_daemon(app))
        await asyncio.sleep(0.02)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    with caplog.at_level(logging.DEBUG):
        run(go())
    assert TOKEN not in caplog.text


# ---------------------------------------------------------------- logging
def test_configure_logging_silences_httpx_token(capsys):
    names = ("httpx", "httpcore", "telegram")
    saved = {n: logging.getLogger(n).level for n in names}
    try:
        configure_logging("demo", file_logging=False)
        for n in names:
            logging.getLogger(n).info("POST https://api.telegram.org/bot%s/getUpdates", TOKEN)
        logging.getLogger("httpx").warning("still visible")
        err = capsys.readouterr().err
        assert TOKEN not in err
        assert "still visible" in err
    finally:
        for n, lvl in saved.items():
            logging.getLogger(n).setLevel(lvl)
