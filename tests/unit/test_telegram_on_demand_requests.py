"""On-demand documents: request handling in the Telegram Control_Plane. No network.

Helpers are module-level so later property tests (Properties 2, 6, 7, 8, 12) can reuse them.
"""
import asyncio
import json
import tempfile
import types
from pathlib import Path
from unittest import mock

import pytest

pytest.importorskip("telegram")

from hypothesis import given, settings, strategies as st  # noqa: E402

from jobnews import config, telegram_bot  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402

TOKEN = "123456:FAKE-SECRET-TOKEN"
CHAT = "4242"

ALL_STATUSES = [
    "found", "needs_human", "drafted", "approved", "ready_to_submit", "applied",
    "discarded", "ignored", "closed_rejected",
]


# ---------------------------------------------------------------- reusable fakes
class RecordingBot:
    """Records every send; documents are recorded with ``document`` replaced by a marker."""

    def __init__(self):
        self.sent = []

    async def send_message(self, **kw):
        self.sent.append(("message", kw))

    async def send_document(self, **kw):
        kw["document"] = "<file>"
        self.sent.append(("document", kw))

    def kinds(self):
        return [k for k, _ in self.sent]


class FakeApplication:
    def __init__(self):
        self.handlers = []
        self.bot = RecordingBot()

    def add_handler(self, h):
        self.handlers.append(h)


class RequestMessage:
    def __init__(self, message_id, chat_id=int(CHAT)):
        self.message_id = message_id
        self.chat_id = chat_id


class RunOneSpy:
    """Stand-in for the run_one_tailor trigger; counts calls."""

    def __init__(self):
        self.calls = []

    async def __call__(self, app_id):
        self.calls.append(app_id)
        return types.SimpleNamespace(success=True, failure_kind="", failure_reason="", violations=())


def make_plane(db, run_one=None):
    plane = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda token: FakeApplication(),
        run_one_tailor=run_one,
    )
    plane.build_application()
    return plane


def insert_app(db, status, name="Acme", pdf_path=None, tailor_json=None):
    """Insert a job, then force ``status`` (and optional Documents) directly in SQL."""
    ev = ScoutEvaluation(
        score=88, detected_language="es", location_modality_details="Remoto",
        job_key_extract="x", match_reasons=["r1", "r2", "r3"], red_flags=[], decision="found",
    )
    app_id = db.insert_scouted_job(name, "EM", f"https://x/{name}", "t", "desc", ev)
    with db._connect() as conn:
        conn.execute(
            "UPDATE applications SET status = ?, pdf_path = ?, tailor_json = ? WHERE id = ?",
            (status, pdf_path, tailor_json, app_id),
        )
    return app_id


# ---------------------------------------------------------------- Property 1
# Feature: telegram-on-demand-documents, Property 1
@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(ALL_STATUSES),
    source=st.sampled_from(["viewdocs", "reintentar"]),
    message_id=st.integers(min_value=1, max_value=10**9),
    letter=st.text(alphabet="abc XYZ.,\n", min_size=1, max_size=60).filter(lambda s: s.strip()),
    with_run_one=st.booleans(),
)
def test_property_existing_documents_always_sent(status, source, message_id, letter, with_run_one):
    """Feature: telegram-on-demand-documents, Property 1: Existing documents are always sent,
    regardless of status.

    **Validates: Requirements 1.1, 1.2, 7.3**
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "cv.pdf").write_bytes(b"%PDF-fake")
        db = TrackerDB(tmp_path / "t.db")
        app_id = insert_app(
            db, status, pdf_path="/other/machine/cv.pdf",
            tailor_json=json.dumps({"cover_letter": letter}),
        )
        spy = RunOneSpy() if with_run_one else None
        plane = make_plane(db, spy)
        bot = RecordingBot()
        plane.application.bot = bot
        request = RequestMessage(message_id)

        async def go():
            await plane.request_documents(
                types.SimpleNamespace(bot=bot), int(CHAT), app_id, request, source
            )
            await asyncio.sleep(0)

        with mock.patch.object(config, "OUTPUT_DIR", tmp_path), \
                mock.patch.object(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None):
            asyncio.run(go())

        # Both the CV and the cover letter were sent, as replies to the request message.
        assert bot.kinds() == ["document", "document"]
        assert [kw["filename"] for _, kw in bot.sent] == ["cv.pdf", f"Carta_{app_id}.txt"]
        assert all(kw["reply_to_message_id"] == message_id for _, kw in bot.sent)
        # No generation was started and the status is untouched.
        assert spy is None or spy.calls == []
        assert plane._generations == {}
        assert db.get_by_id(app_id)["status"] == status


# ---------------------------------------------------------------- Property 2
class GatedRunOne:
    """run_one_tailor stand-in that blocks on an event, recording what was sent when it started."""

    def __init__(self, bot):
        self.bot = bot
        self.gate = asyncio.Event()
        self.calls = []
        self.sent_when_called = None

    async def __call__(self, app_id):
        self.calls.append(app_id)
        self.sent_when_called = list(self.bot.sent)
        await self.gate.wait()
        return types.SimpleNamespace(success=True, failure_kind="", failure_reason="", violations=())


# Feature: telegram-on-demand-documents, Property 2
@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(ALL_STATUSES),
    source=st.sampled_from(["viewdocs", "reintentar"]),
    message_id=st.integers(min_value=1, max_value=10**9),
    empty_tailor=st.sampled_from([None, "", json.dumps({}), json.dumps({"cover_letter": "  "})]),
)
def test_property_generation_starts_only_for_draft_stage_without_documents(
    status, source, message_id, empty_tailor
):
    """Feature: telegram-on-demand-documents, Property 2: Generation starts exactly for
    Draft_Stage_Status applications without Documents.

    **Validates: Requirements 2.1, 2.2**
    """
    draft_stage = status in ("found", "needs_human")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db = TrackerDB(tmp_path / "t.db")
        app_id = insert_app(db, status, pdf_path=None, tailor_json=empty_tailor)
        bot = RecordingBot()
        run_one = GatedRunOne(bot)
        plane = make_plane(db, run_one)
        plane.application.bot = bot
        request = RequestMessage(message_id)

        async def go():
            await plane.request_documents(
                types.SimpleNamespace(bot=bot), int(CHAT), app_id, request, source
            )
            for _ in range(20):
                await asyncio.sleep(0)
            started = list(run_one.calls)
            in_flight = app_id in plane._generations
            notice_before_completion = list(bot.sent)
            run_one.gate.set()
            for _ in range(20):
                await asyncio.sleep(0)
            return started, in_flight, notice_before_completion

        with mock.patch.object(config, "OUTPUT_DIR", tmp_path), \
                mock.patch.object(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None):
            started, in_flight, before = asyncio.run(go())

        if draft_stage:
            # Exactly one generation started, and the notice was sent before it ran.
            assert started == [app_id]
            assert in_flight
            assert before and before[0][0] == "message"
            assert before[0][1]["reply_to_message_id"] == message_id
            assert run_one.sent_when_called == before[:1]
        else:
            assert started == []
            assert not in_flight
            assert run_one.calls == []


# ---------------------------------------------------------------- Property 6
class _CommandMessage(RequestMessage):
    def __init__(self, message_id, text):
        super().__init__(message_id)
        self.text = text


class _FakeQuery:
    def __init__(self, data, message):
        self.data = data
        self.message = message

    async def answer(self, *args, **kwargs):
        return None


def _drive_entry_point(entry, state, message_id):
    """Run one real entry point ("reintentar" or "viewdocs") against a fresh app in ``state``.

    Returns the observable decision: everything sent plus the generations started.
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "cv.pdf").write_bytes(b"%PDF-fake")
        db = TrackerDB(tmp_path / "t.db")
        if state["has_docs"]:
            app_id = insert_app(
                db, state["status"], pdf_path="/other/machine/cv.pdf",
                tailor_json=json.dumps({"cover_letter": "Estimada empresa"}),
            )
        else:
            app_id = insert_app(db, state["status"])
        target_id = app_id if state["exists"] else app_id + 1000
        spy = RunOneSpy() if state["with_run_one"] else None
        plane = make_plane(db, spy)
        bot = RecordingBot()
        plane.application.bot = bot
        if state["cooldown"]:
            plane._last_failure_at[app_id] = telegram_bot.time.monotonic()
        blocker = None

        async def go():
            nonlocal blocker
            if state["in_flight"]:
                blocker = asyncio.ensure_future(asyncio.sleep(3600))
                plane._generations[app_id] = telegram_bot._Generation(
                    task=blocker, started_at=telegram_bot.time.monotonic()
                )
            context = types.SimpleNamespace(bot=bot)
            if entry == "reintentar":
                update = types.SimpleNamespace(
                    effective_chat=types.SimpleNamespace(id=int(CHAT)),
                    message=_CommandMessage(message_id, f"/reintentar {target_id}"),
                )
                await plane.cmd_reintentar(update, context)
            else:
                message = RequestMessage(message_id)
                update = types.SimpleNamespace(
                    callback_query=_FakeQuery(telegram_bot.encode_viewdocs(target_id), message)
                )
                await plane.handle_callback(update, context)
            for _ in range(20):
                await asyncio.sleep(0)
            if blocker is not None:
                blocker.cancel()

        with mock.patch.object(config, "OUTPUT_DIR", tmp_path), \
                mock.patch.object(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None):
            asyncio.run(go())

        sent = [
            (kind, kw.get("text"), kw.get("filename"), kw.get("reply_to_message_id"))
            for kind, kw in bot.sent
        ]
        # Ids differ only through the fresh DB row, which is identical in both runs.
        return sent, (spy.calls if spy else [])


# Feature: telegram-on-demand-documents, Property 6
@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(ALL_STATUSES),
    has_docs=st.booleans(),
    exists=st.booleans(),
    with_run_one=st.booleans(),
    in_flight=st.booleans(),
    cooldown=st.booleans(),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_property_reintentar_and_viewdocs_are_equivalent(
    status, has_docs, exists, with_run_one, in_flight, cooldown, message_id
):
    """Feature: telegram-on-demand-documents, Property 6: /reintentar and the viewdocs
    button are equivalent for the same application state.

    **Validates: Requirements 3.1**
    """
    state = dict(
        status=status, has_docs=has_docs, exists=exists,
        with_run_one=with_run_one, in_flight=in_flight, cooldown=cooldown,
    )
    assert _drive_entry_point("reintentar", state, message_id) == _drive_entry_point(
        "viewdocs", state, message_id
    )


# ---------------------------------------------------------------- Property 7
_NO_WS_TOKEN = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Z", "Cc")), min_size=1, max_size=12
).filter(lambda t: t.strip() == t and not t.isspace() and len(t.split()) == 1)


def _is_bare_int(token):
    return all(c in "0123456789" for c in token)


_INVALID_ARGS = st.one_of(
    st.just([]),
    st.lists(_NO_WS_TOKEN, min_size=1, max_size=1).filter(lambda a: not _is_bare_int(a[0])),
    st.sampled_from([["-5"], ["1.5"], ["12abc"], ["abc"], ["+3"], ["1e3"], ["\u0663"]]),
    st.lists(st.integers(min_value=0, max_value=999).map(str), min_size=2, max_size=3),
)


# Feature: telegram-on-demand-documents, Property 7
@settings(max_examples=100, deadline=None)
@given(
    args=_INVALID_ARGS,
    message_id=st.integers(min_value=1, max_value=10**9),
    with_run_one=st.booleans(),
)
def test_property_invalid_reintentar_arguments_yield_usage_and_no_generation(
    args, message_id, with_run_one
):
    """Feature: telegram-on-demand-documents, Property 7: Invalid /reintentar arguments always
    yield a usage reply and never start generation.

    **Validates: Requirements 3.2**
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db = TrackerDB(tmp_path / "t.db")
        insert_app(db, "found")
        spy = RunOneSpy() if with_run_one else None
        plane = make_plane(db, spy)
        bot = RecordingBot()
        plane.application.bot = bot
        text = " ".join(["/reintentar", *args])
        update = types.SimpleNamespace(
            effective_chat=types.SimpleNamespace(id=int(CHAT)),
            message=_CommandMessage(message_id, text),
        )

        async def go():
            await plane.cmd_reintentar(update, types.SimpleNamespace(bot=bot))
            for _ in range(20):
                await asyncio.sleep(0)

        asyncio.run(go())

        assert bot.kinds() == ["message"]
        assert bot.sent[0][1]["text"] == telegram_bot.REINTENTAR_USAGE
        assert bot.sent[0][1]["reply_to_message_id"] == message_id
        assert spy is None or spy.calls == []
        assert plane._generations == {}


# ---------------------------------------------------------------- Property 8
class _OutcomeRunOne:
    """run_one_tailor stand-in with a scripted outcome: success, a failure kind, or an exception."""

    def __init__(self, outcome):
        self.outcome = outcome

    async def __call__(self, app_id):
        if self.outcome == "raise":
            raise RuntimeError("boom")
        if self.outcome == "success":
            return types.SimpleNamespace(success=True, failure_kind="", failure_reason="", violations=())
        violations = ("frase vetada",) if self.outcome == "veto" else ()
        return types.SimpleNamespace(
            success=False, failure_kind=self.outcome, failure_reason="motivo", violations=violations
        )


# Feature: telegram-on-demand-documents, Property 8
@settings(max_examples=100, deadline=None)
@given(
    entry=st.sampled_from(["reintentar", "viewdocs"]),
    status=st.sampled_from(ALL_STATUSES),
    has_docs=st.booleans(),
    cv_file_present=st.booleans(),
    exists=st.booleans(),
    with_run_one=st.booleans(),
    in_flight=st.booleans(),
    cooldown=st.booleans(),
    outcome=st.sampled_from(
        ["success", "quota", "veto", "cascade_exhausted", "exception", "state_transition_rejected", "raise"]
    ),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_property_every_reply_is_linked_to_the_request_message(
    entry, status, has_docs, cv_file_present, exists, with_run_one, in_flight, cooldown, outcome,
    message_id,
):
    """Feature: telegram-on-demand-documents, Property 8: Every reply of a Documents_Request is
    linked to its Request_Message.

    **Validates: Requirements 4.1, 4.2, 4.3**
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        if cv_file_present:
            (tmp_path / "cv.pdf").write_bytes(b"%PDF-fake")
        db = TrackerDB(tmp_path / "t.db")
        if has_docs:
            app_id = insert_app(
                db, status, pdf_path="/other/machine/cv.pdf",
                tailor_json=json.dumps({"cover_letter": "Estimada empresa"}),
            )
        else:
            app_id = insert_app(db, status)
        target_id = app_id if exists else app_id + 1000
        plane = make_plane(db, _OutcomeRunOne(outcome) if with_run_one else None)
        bot = RecordingBot()
        plane.application.bot = bot
        if cooldown:
            plane._last_failure_at[app_id] = telegram_bot.time.monotonic()

        async def go():
            blocker = None
            if in_flight:
                blocker = asyncio.ensure_future(asyncio.sleep(3600))
                plane._generations[app_id] = telegram_bot._Generation(
                    task=blocker, started_at=telegram_bot.time.monotonic()
                )
            context = types.SimpleNamespace(bot=bot)
            if entry == "reintentar":
                update = types.SimpleNamespace(
                    effective_chat=types.SimpleNamespace(id=int(CHAT)),
                    message=_CommandMessage(message_id, f"/reintentar {target_id}"),
                )
                await plane.cmd_reintentar(update, context)
            else:
                update = types.SimpleNamespace(
                    callback_query=_FakeQuery(
                        telegram_bot.encode_viewdocs(target_id), RequestMessage(message_id)
                    )
                )
                await plane.handle_callback(update, context)
            for _ in range(30):
                await asyncio.sleep(0)
            if blocker is not None:
                blocker.cancel()

        with mock.patch.object(config, "OUTPUT_DIR", tmp_path), \
                mock.patch.object(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None):
            asyncio.run(go())

        # Every request produces at least one reply, and each one targets the request message.
        assert bot.sent
        assert all(kw.get("reply_to_message_id") == message_id for _, kw in bot.sent)


# ---------------------------------------------------------------- Property 12
PAST_DRAFT_STATUSES = [s for s in ALL_STATUSES if s not in ("found", "needs_human", "drafted")]


# Feature: telegram-on-demand-documents, Property 12
@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(PAST_DRAFT_STATUSES),
    source=st.sampled_from(["viewdocs", "reintentar"]),
    message_id=st.integers(min_value=1, max_value=10**9),
    empty_tailor=st.sampled_from([None, "", json.dumps({}), json.dumps({"cover_letter": "  "})]),
)
def test_property_past_draft_status_never_generates_and_names_status(
    status, source, message_id, empty_tailor
):
    """Feature: telegram-on-demand-documents, Property 12: Past_Draft_Status applications
    without Documents never generate, and the reply names the real status.

    **Validates: Requirements 7.1, 7.2**
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db = TrackerDB(tmp_path / "t.db")
        app_id = insert_app(db, status, pdf_path=None, tailor_json=empty_tailor)
        spy = RunOneSpy()
        plane = make_plane(db, spy)
        bot = RecordingBot()
        plane.application.bot = bot

        async def go():
            await plane.request_documents(
                types.SimpleNamespace(bot=bot), int(CHAT), app_id, RequestMessage(message_id), source
            )
            for _ in range(20):
                await asyncio.sleep(0)

        with mock.patch.object(config, "OUTPUT_DIR", tmp_path), \
                mock.patch.object(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None):
            asyncio.run(go())

        assert spy.calls == []
        assert plane._generations == {}
        assert app_id not in plane._last_failure_at
        assert db.get_by_id(app_id)["status"] == status
        assert bot.kinds() == ["message"]
        kw = bot.sent[0][1]
        assert status in kw["text"]
        assert kw["reply_to_message_id"] == message_id
