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
    assert data == [f"approve:{app_id}", f"discard:{app_id}", f"viewdocs:{app_id}"]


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
    assert data[0].startswith("viewdocs:") and data[1].startswith("submit_ok:") and data[2].startswith("hold:")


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
    assert flat == {
        "start", "status", "revisar", "postular", "manual", "entrevistas", "agregar", "postulaciones", "reintentar", "regenerar",
    }
    assert len(plane.application.handlers) == 11


# ---------------------------------------------------------------- notifier
def test_telegram_notifier_sends_and_agents_default_to_noop(plane, db):
    app_id = seed(db, "drafted")
    n = telegram_bot.TelegramNotifier(plane)
    run(n.draft_ready(db.get_by_id(app_id)))
    run(n.apply_blocked({"id": 1, "company": "C", "role_title": "R", "notes": "boom"}))
    run(n.status_report("rep"))
    texts = [kw["text"] for _, kw in plane.application.bot.sent]
    assert any("BORRADOR" in t for t in texts) and any("POSTULACIÓN MANUAL" in t for t in texts) and "rep" in texts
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


# ---------------------------------------------------------------- Property 2: callback round trip
import re as _re_p2  # noqa: E402

from hypothesis import given, settings, strategies as _st_p2  # noqa: E402

_P2_VALID = _re_p2.compile(r"[A-Za-z_]+:[0-9]+", _re_p2.ASCII)


# Feature: telegram-pdf-on-demand, Property 2: callback data round trip
# **Validates: Requirements 1.3, 4.6**
@settings(max_examples=200)
@given(app_id=_st_p2.integers(min_value=0, max_value=10**12))
def test_property_viewdocs_callback_round_trip(app_id):
    data = telegram_bot.encode_viewdocs(app_id)
    assert telegram_bot.parse_callback(data) == ("viewdocs", app_id)
    assert len(data.encode("utf-8")) <= 64  # Telegram callback_data limit


# Feature: telegram-pdf-on-demand, Property 2: callback data round trip
# **Validates: Requirements 1.3, 4.6**
@settings(max_examples=200)
@given(data=_st_p2.one_of(
    _st_p2.text(max_size=40),
    _st_p2.from_regex(r"[a-z_]{0,8}:?[0-9a-z\-\. ]{0,8}\n?", fullmatch=True),
).filter(lambda s: _P2_VALID.fullmatch(s) is None))
def test_property_malformed_callback_raises_value_error(data):
    with pytest.raises(ValueError):
        telegram_bot.parse_callback(data)


# ---------------------------------------------------------------- Property 1: draft card keyboard
from hypothesis import given, settings, strategies as _st_p1  # noqa: E402


@settings(max_examples=100, deadline=None)
@given(
    app_id=_st_p1.integers(min_value=0, max_value=10**9),
    role=_st_p1.text(min_size=1, max_size=40),
    company=_st_p1.text(min_size=1, max_size=40),
    score=_st_p1.one_of(_st_p1.none(), _st_p1.integers(0, 100)),
)
def test_property_draft_card_keyboard(app_id, role, company, score):
    """Feature: telegram-pdf-on-demand, Property 1: Draft card keyboard.

    **Validates: Requirements 1.1, 1.2, 1.3**
    """
    plane = telegram_bot.TelegramControlPlane(
        None, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication()
    )
    bot = FakeBot()
    item = {
        "id": app_id, "role_title": role, "company": company, "scout_score": score,
        "url": None, "pdf_path": None, "scout_reasons_json": "[]", "tailor_json": "{}",
    }
    run(plane.send_draft_card(bot, int(CHAT), item))
    kind, kw = bot.sent[0]
    buttons = [b for row in kw["reply_markup"].inline_keyboard for b in row]
    data = [b.callback_data for b in buttons]
    assert f"approve:{app_id}" in data  # 1.2
    assert f"discard:{app_id}" in data  # 1.2
    assert f"viewdocs:{app_id}" in data  # 1.1, 1.3
    assert len(data) == 3
    view = next(b for b in buttons if b.callback_data == f"viewdocs:{app_id}")
    assert view.text == "Ver CV y Carta"

# ---------------------------------------------------------------- Property 6: authorization
from hypothesis import given, settings, strategies as _st_p6  # noqa: E402


class _SpyDB:
    """Records any access; the unauthorized path must never touch the database."""
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        self.calls.append(name)
        raise AssertionError(f"unexpected DB access: {name}")


@settings(max_examples=100, deadline=None)
@given(
    chat_id=_st_p6.integers(min_value=-10**13, max_value=10**13).filter(lambda c: str(c) != CHAT),
    app_id=_st_p6.integers(min_value=0, max_value=10**9),
)
def test_property_viewdocs_unauthorized_chat(chat_id, app_id):
    """Feature: telegram-pdf-on-demand, Property 6: Authorization.
    **Validates: Requirements 6.1**
    """
    spy = _SpyDB()
    plane = telegram_bot.TelegramControlPlane(
        spy, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication()
    )
    bot = FakeBot()
    upd = cb_update(chat_id, telegram_bot.encode_viewdocs(app_id))
    run(plane.handle_callback(upd, types.SimpleNamespace(bot=bot)))
    assert upd.callback_query.answers == [("No autorizado.", True)]
    assert bot.sent == []
    assert upd.callback_query.edits == []
    assert spy.calls == []


# ---------------------------------------------------------------- Property 7 (task 3.5)
import tempfile as _tempfile_p7  # noqa: E402
from pathlib import Path as _Path_p7  # noqa: E402
from unittest import mock as _mock_p7  # noqa: E402

from hypothesis import given, settings, strategies as _st_p7  # noqa: E402

from jobnews import config as _config_p7  # noqa: E402

_P7_SEG = _st_p7.text(alphabet="abcXYZ019_-.", min_size=1, max_size=8)


@_st_p7.composite
def _p7_stored_paths(draw):
    kind = draw(_st_p7.sampled_from(["abs_outside", "traversal", "abs_random", "bare", "nested"]))
    name = draw(_P7_SEG) + ".pdf"
    segs = draw(_st_p7.lists(_P7_SEG, max_size=4))
    if kind == "abs_outside":
        return "{ROOT}/" + name
    if kind == "traversal":
        ups = "../" * draw(_st_p7.integers(1, 5))
        return ups + "/".join(segs + [name])
    if kind == "abs_random":
        return "/" + "/".join(segs + [name])
    if kind == "nested":
        return "/".join(segs + ["..", ".."] + [name])
    return name


@settings(max_examples=100, deadline=None)
@given(stored=_p7_stored_paths(), plant=_st_p7.booleans())
def test_property_artifact_path_confinement(stored, plant):
    """Feature: telegram-pdf-on-demand, Property 7: Artifact path confinement.
    **Validates: Requirements 6.2**
    """
    with _tempfile_p7.TemporaryDirectory() as tmp:
        root = _Path_p7(tmp).resolve()
        out = root / "output_applications"
        out.mkdir()
        (root / "secret.pdf").write_bytes(b"SECRET")
        stored = stored.replace("{ROOT}", str(root))
        if plant:
            (out / _Path_p7(stored).name).write_bytes(b"ok")

        opened = []

        class _Bot:
            async def send_message(self, **kw):
                pass

            async def send_document(self, **kw):
                opened.append(_Path_p7(kw["document"].name).resolve())

        class _Db:
            def get_by_id(self, app_id):
                return {"id": app_id, "role_title": "R", "company": "C",
                        "pdf_path": stored, "tailor_json": "{}"}

        plane = telegram_bot.TelegramControlPlane(
            _Db(), None, {}, None, TOKEN, CHAT, application_factory=lambda t: FakeApplication()
        )
        with _mock_p7.patch.object(_config_p7, "OUTPUT_DIR", out):
            run(plane.send_documents(_Bot(), int(CHAT), 1))
        for p in opened:
            assert p.is_relative_to(out.resolve()), (stored, p)


# ---------------------------------------------------------------- Task 3.6: viewdocs example tests
class _DocBot(FakeBot):
    async def send_document(self, **kw):
        doc = kw.get("document")
        if hasattr(doc, "read"):
            kw["content"] = doc.read()
        kw["document"] = "<file>"
        self.sent.append(("document", kw))


def _vd_setup(plane, db, tmp_path, monkeypatch, pdf_name="cv.pdf", letter="Hola mundo", write_cv=True):
    from jobnews import config
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    app_id = seed(db, "drafted")
    if write_cv:
        (tmp_path / pdf_name).write_bytes(b"%PDF-fake" if pdf_name.endswith(".pdf") else b"<html></html>")
    import json as _json
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET pdf_path = ?, tailor_json = ? WHERE id = ?",
            (f"/other/machine/{pdf_name}", _json.dumps({"cover_letter": letter}), app_id),
        )
    plane.application.bot = _DocBot()
    return app_id


def _press_viewdocs(plane, data):
    upd = cb_update(int(CHAT), data)
    run(plane.handle_callback(upd, types.SimpleNamespace(bot=plane.application.bot)))
    return upd.callback_query


def _viewdocs_lang(plane, db, tmp_path, monkeypatch, tailor):
    import json as _json
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch)
    with db._connect() as conn:
        conn.execute("UPDATE applications SET tailor_json = ? WHERE id = ?", (_json.dumps(tailor), app_id))
    calls = []
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: calls.append((a, k)))
    _press_viewdocs(plane, f"viewdocs:{app_id}")
    assert len(calls) == 1
    a, k = calls[0]
    return k.get("lang", a[4] if len(a) > 4 else None)


def test_viewdocs_passes_stored_document_language(plane, db, tmp_path, monkeypatch):
    lang = _viewdocs_lang(plane, db, tmp_path, monkeypatch,
                          {"cover_letter": "Dear team", "document_language": "en"})
    assert lang == "en"


def test_viewdocs_legacy_tailor_json_defaults_to_es(plane, db, tmp_path, monkeypatch):
    lang = _viewdocs_lang(plane, db, tmp_path, monkeypatch, {"cover_letter": "Hola"})
    assert lang == "es"


def test_viewdocs_application_not_found(plane):
    plane.application.bot = _DocBot()
    q = _press_viewdocs(plane, "viewdocs:9999")
    sent = plane.application.bot.sent
    assert [k for k, _ in sent] == ["message"]
    assert "9999" in sent[0][1]["text"]
    assert q.answers  # callback acknowledged


def test_viewdocs_html_cv_caption(plane, db, tmp_path, monkeypatch):
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch, pdf_name="cv.html")
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    _press_viewdocs(plane, f"viewdocs:{app_id}")
    docs = [kw for k, kw in plane.application.bot.sent if k == "document"]
    assert docs[0]["filename"] == "cv.html"
    assert "PDF no disponible" in docs[0]["caption"]


def test_viewdocs_txt_fallback_content(plane, db, tmp_path, monkeypatch):
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch, letter="Estimado equipo: <hola> & chau")
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    _press_viewdocs(plane, f"viewdocs:{app_id}")
    docs = [kw for k, kw in plane.application.bot.sent if k == "document"]
    assert [d["filename"] for d in docs] == ["cv.pdf", f"Carta_{app_id}.txt"]
    assert docs[1]["content"].decode("utf-8") == "Estimado equipo: <hola> & chau"


def test_viewdocs_does_not_edit_draft_card_or_change_status(plane, db, tmp_path, monkeypatch):
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch)
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    q = _press_viewdocs(plane, f"viewdocs:{app_id}")
    assert q.edits == []
    assert db.get_by_id(app_id)["status"] == "drafted"


@pytest.mark.parametrize("role", ["cloud", "standalone"])
def test_viewdocs_reads_cv_from_output_dir(plane, db, tmp_path, monkeypatch, role):
    """Cloud (worker-uploaded) and standalone both resolve the CV under OUTPUT_DIR."""
    monkeypatch.setenv("JOBNEWS_ROLE", role)
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch)
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    _press_viewdocs(plane, f"viewdocs:{app_id}")
    docs = [kw for k, kw in plane.application.bot.sent if k == "document"]
    assert docs[0]["filename"] == "cv.pdf"
    assert docs[0]["content"] == b"%PDF-fake"


def test_viewdocs_cloud_cv_not_uploaded_yet_still_sends_letter(plane, db, tmp_path, monkeypatch):
    app_id = _vd_setup(plane, db, tmp_path, monkeypatch, write_cv=False)
    monkeypatch.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)
    _press_viewdocs(plane, f"viewdocs:{app_id}")
    sent = plane.application.bot.sent
    assert sent[0][0] == "message" and "no está disponible" in sent[0][1]["text"]
    assert [kw["filename"] for k, kw in sent if k == "document"] == [f"Carta_{app_id}.txt"]


# ---------------------------------------------------------------- Property 3: delivery matrix
import json as _json_p3  # noqa: E402
import tempfile as _tempfile_p3  # noqa: E402
from pathlib import Path as _Path_p3  # noqa: E402

from hypothesis import given, settings, strategies as _st_p3  # noqa: E402

_P3_LIMIT = 100  # patched upload limit in bytes, so no huge files are needed
_P3_TEXT = _st_p3.text(
    alphabet=_st_p3.sampled_from("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789"),
    min_size=1, max_size=25,
).filter(lambda s: s.strip())


class _P3Bot:
    """Records every upload attempt; rejects the ones flagged to fail."""

    def __init__(self, fail_kinds):
        self.fail_kinds = fail_kinds
        self.attempts = []  # (kind, filename, caption)
        self.sent = []      # successful uploads, in order
        self.messages = []

    async def send_message(self, **kw):
        self.messages.append(kw)

    async def send_document(self, **kw):
        kind = "cv" if kw["caption"].startswith("CV") else "letter"
        self.attempts.append(kind)
        if kind in self.fail_kinds:
            raise RuntimeError("telegram rejected the upload")
        self.sent.append((kind, kw["filename"], kw["caption"]))


class _P3DB:
    def __init__(self, row):
        self.row = row
        self.reads = 0

    def get_by_id(self, app_id):
        self.reads += 1
        return self.row

    def update_status(self, *a, **k):  # must never be called by viewdocs
        raise AssertionError("viewdocs must not change the status")


def _p3_press(plane, app_id):
    bot = _P3Bot.current
    upd = cb_update(int(CHAT), f"viewdocs:{app_id}")
    run(plane.handle_callback(upd, types.SimpleNamespace(bot=bot)))
    return upd.callback_query


# Feature: telegram-pdf-on-demand, Property 3: delivery matrix
# **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.9, 4.2, 4.3, 4.4, 4.5**
@settings(max_examples=150, deadline=None)
@given(
    app_id=_st_p3.integers(min_value=1, max_value=10**6),
    role=_P3_TEXT,
    company=_P3_TEXT,
    cv_state=_st_p3.sampled_from(["pdf", "html", "no_path", "no_file", "oversize"]),
    letter_state=_st_p3.sampled_from(["pdf", "txt_fallback", "empty", "oversize"]),
    fail_cv=_st_p3.booleans(),
    fail_letter=_st_p3.booleans(),
    presses=_st_p3.integers(min_value=1, max_value=3),
)
def test_property_delivery_matrix(
    app_id, role, company, cv_state, letter_state, fail_cv, fail_letter, presses
):
    from jobnews import config

    with _tempfile_p3.TemporaryDirectory() as tmp:
        out = _Path_p3(tmp)
        saved_dir = config.OUTPUT_DIR
        saved_limit = telegram_bot.TELEGRAM_MAX_UPLOAD_BYTES
        saved_ensure = telegram_bot.ensure_cover_letter_pdf
        config.OUTPUT_DIR = out
        telegram_bot.TELEGRAM_MAX_UPLOAD_BYTES = _P3_LIMIT
        try:
            # --- CV artifact
            cv_name = f"CV_{app_id}.pdf" if cv_state != "html" else f"CV_{app_id}.html"
            pdf_path = None
            if cv_state != "no_path":
                pdf_path = f"/some/other/machine/{cv_name}"
            if cv_state in ("pdf", "html"):
                (out / cv_name).write_bytes(b"x" * 10)
            elif cv_state == "oversize":
                (out / cv_name).write_bytes(b"x" * (_P3_LIMIT + 1))

            # --- letter artifact
            letter_name = f"Carta_x_{app_id}_abcd1234.pdf"

            def fake_ensure(aid, comp, rol, text, lang="es"):
                if letter_state == "pdf":
                    (out / letter_name).write_bytes(b"y" * 10)
                    return out / letter_name
                if letter_state == "oversize":
                    (out / letter_name).write_bytes(b"y" * (_P3_LIMIT + 1))
                    return out / letter_name
                return None

            telegram_bot.ensure_cover_letter_pdf = fake_ensure
            text = "" if letter_state == "empty" else "Hola equipo"
            row = {
                "id": app_id, "role_title": role, "company": company, "status": "drafted",
                "pdf_path": pdf_path, "tailor_json": _json_p3.dumps({"cover_letter": text}),
            }
            db = _P3DB(row)
            plane = telegram_bot.TelegramControlPlane(
                db, None, {}, None, TOKEN, CHAT, application_factory=lambda t: FakeApplication()
            )
            fail = {k for k, f in (("cv", fail_cv), ("letter", fail_letter)) if f}
            bot = _P3Bot(fail)
            _P3Bot.current = bot

            cv_available = cv_state in ("pdf", "html")
            letter_available = letter_state in ("pdf", "txt_fallback")
            expected_sent = []
            if cv_available and not fail_cv:
                expected_sent.append("cv")
            if letter_available and not fail_letter:
                expected_sent.append("letter")
            skipped = (
                int(not cv_available) + int(letter_state in ("empty", "oversize"))
                + int(cv_available and fail_cv) + int(letter_available and fail_letter)
            )
            if cv_state == "no_path" and letter_state == "empty":
                # No Documents stored and no generation configured: one notice (Req 5.5).
                skipped = 1

            for n in range(1, presses + 1):
                bot.sent.clear()
                bot.messages.clear()
                bot.attempts.clear()
                query = _p3_press(plane, app_id)

                # which documents were delivered, CV before letter (2.1, 2.2, 2.3, 4.2-4.5)
                assert [k for k, _, _ in bot.sent] == expected_sent
                if cv_available and letter_available:
                    assert bot.attempts == ["cv", "letter"]
                # file name and caption (2.4, 2.5)
                for kind, filename, caption in bot.sent:
                    if kind == "cv":
                        assert filename == cv_name
                        assert caption.startswith("CV")
                    else:
                        assert filename == (letter_name if letter_state == "pdf" else f"Carta_{app_id}.txt")
                        assert caption.startswith("Carta de presentación")
                    assert f"#{app_id}" in caption and role in caption and company in caption
                if cv_state == "html" and not fail_cv:
                    assert "HTML" in bot.sent[0][2]
                # one explanatory reply per skipped document (4.2-4.5)
                assert len(bot.messages) == skipped
                assert all(m["chat_id"] == int(CHAT) and m["text"] for m in bot.messages)
                # acknowledged once, card untouched, status unchanged (2.6, 2.7)
                assert query.answers == [(None, False)]
                assert query.edits == []
                assert query.message.replies == []
                assert row["status"] == "drafted"
        finally:
            config.OUTPUT_DIR = saved_dir
            telegram_bot.TELEGRAM_MAX_UPLOAD_BYTES = saved_limit
            telegram_bot.ensure_cover_letter_pdf = saved_ensure


def test_manual_apply_card_and_manual_ok(plane, db):
    app_id = seed(db, "approved", "Manual")
    db.update_status(app_id, "needs_human", "Apply: planificación de formulario agotó reintentos")
    upd = cmd_update(int(CHAT))
    run(plane.cmd_manual(upd, ctx(plane)))
    kind, kw = plane.application.bot.sent[-1]
    assert kind == "message" and f"POSTULACIÓN MANUAL #{app_id}" in kw["text"]
    data = [b.callback_data for row in kw["reply_markup"].inline_keyboard for b in row]
    assert data == [f"viewdocs:{app_id}", f"manual_ok:{app_id}", f"discard:{app_id}"]
    assert db.update_status(app_id, "applied", "manual")
    assert db.get_by_id(app_id)["status"] == "applied"


def test_manual_apply_card_escapes_markdown_in_dynamic_fields(plane):
    item = {
        "id": 5, "role_title": "Dev_Ops *Sr*", "company": "Acme_Corp [x]",
        "url": "https://x.com/job_id_1?a=*", "notes": "falló `form` en step_2",
    }
    run(plane.send_manual_apply_card(plane.application.bot, int(CHAT), item))
    text = plane.application.bot.sent[-1][1]["text"]
    assert "Dev\\_Ops \\*Sr\\*" in text
    assert "Acme\\_Corp \\[x]" in text
    assert "job\\_id\\_1" in text
    assert "step\\_2" in text and "\\`form\\`" in text


def test_callback_on_card_with_special_chars_uses_escaped_markdown_v2(plane, db):
    app_id = seed(db, "ready_to_submit")
    upd = cb_update(int(CHAT), f"manual_ok:{app_id}")
    # Telegram's own re-escaped rendering of a card whose URL contains underscores.
    upd.callback_query.message.text_markdown_v2 = "*URL:* https://x.com/job\\_id\\_1"
    modes = []

    async def edit(text, parse_mode=None):
        upd.callback_query.edits.append(("text", text))
        modes.append(parse_mode)

    upd.callback_query.edit_message_text = edit
    run(plane.handle_callback(upd, None))
    text = upd.callback_query.edits[0][1]
    assert modes == ["MarkdownV2"]
    assert text.startswith("*URL:* https://x.com/job\\_id\\_1")
    assert text.endswith("*POSTULACIÓN MANUAL CONFIRMADA* \\(`applied`\\)\\.")


def test_callback_fallback_escapes_plain_text(plane, db):
    app_id = seed(db, "ready_to_submit")
    upd = cb_update(int(CHAT), f"submit_ok:{app_id}")
    upd.callback_query.message.text = "url job_id_1 (x)"
    run(plane.handle_callback(upd, None))
    assert upd.callback_query.edits[0][1].startswith("url job\\_id\\_1 \\(x\\)")


# ---------------------------------------------------------------- manual-job-entry 6.4: draft card origin
def _draft_card_text(**overrides):
    plane = telegram_bot.TelegramControlPlane(
        None, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication()
    )
    bot = FakeBot()
    item = {
        "id": 7, "role_title": "Dev", "company": "Acme", "scout_score": None,
        "url": None, "pdf_path": None, "scout_reasons_json": None, "tailor_json": "{}",
    }
    item.update(overrides)
    run(plane.send_draft_card(bot, int(CHAT), item))
    return bot.sent[0][1]["text"]


def test_draft_card_manual_job_shows_origin_not_score():
    """Requirements 4.4, 4.5: null score and null reasons render without error."""
    text = _draft_card_text()
    assert "Origen: manual" in text
    assert "None" not in text
    assert "Score" not in text


def test_draft_card_scouted_job_keeps_score():
    text = _draft_card_text(scout_score=85, scout_reasons_json='["buen fit"]')
    assert "(Score: 85/100)" in text
    assert "Origen" not in text
    assert "buen fit" in text


# ---------------------------------------------------------------- manual-job-entry 6.6: /agregar replies
AGREGAR_BODY = "/agregar\nEmpresa: Acme\nRol: EM\nDescripcion: Lidera equipos de plataforma"


def _agregar_plane(db, calls):
    async def fake_tailor():
        calls.append("tailor")

    return telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, run_tailor=fake_tailor,
        application_factory=lambda token: FakeApplication(),
    )


def _agregar(plane, text):
    upd = cmd_update(int(CHAT))
    upd.message.text = text

    async def go():
        await plane.cmd_agregar(upd, types.SimpleNamespace())
        # let the background Tailor task run before the loop closes
        for _ in range(5):
            await asyncio.sleep(0)

    run(go())
    return upd.message.replies


def _app_count(db):
    return len(db.get_by_status("found", limit=100))


@pytest.mark.parametrize("text", ["/agregar", "/agregar   \n  ", "/agregar@jobbot"])
def test_agregar_empty_input_replies_help_and_creates_nothing(db, text):
    calls = []
    replies = _agregar(_agregar_plane(db, calls), text)
    assert replies == [telegram_bot.AGREGAR_HELP]
    assert _app_count(db) == 0
    assert calls == []


def test_agregar_missing_field_names_field_and_includes_help(db):
    calls = []
    replies = _agregar(_agregar_plane(db, calls), "/agregar\nEmpresa: Acme\nRol: EM")
    assert len(replies) == 1
    assert "description" in replies[0]
    assert replies[0].endswith(telegram_bot.AGREGAR_HELP)
    assert _app_count(db) == 0
    assert calls == []


def test_agregar_success_replies_id_and_found_and_runs_tailor_once(db):
    calls = []
    replies = _agregar(_agregar_plane(db, calls), AGREGAR_BODY)
    found = db.get_by_status("found", limit=10)
    assert len(found) == 1
    assert replies == [f"Postulación #{found[0]['id']} creada (estado found)."]
    assert calls == ["tailor"]


def test_agregar_duplicate_replies_existing_id_and_skips_tailor(db):
    calls = []
    plane = _agregar_plane(db, calls)
    _agregar(plane, AGREGAR_BODY)
    calls.clear()
    replies = _agregar(plane, AGREGAR_BODY)
    existing = db.get_by_status("found", limit=10)
    assert len(existing) == 1
    assert "Duplicada" in replies[0] and f"#{existing[0]['id']}" in replies[0]
    assert calls == []
