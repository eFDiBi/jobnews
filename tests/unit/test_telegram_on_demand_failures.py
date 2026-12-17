"""Property tests for the on-demand Documents path of the Telegram Control_Plane.

Helpers live at module level so later tasks can append more properties.
"""
import asyncio
import json
import logging
import tempfile
import types
from pathlib import Path

import pytest

pytest.importorskip("telegram")

from hypothesis import HealthCheck, given, settings, strategies as st  # noqa: E402

import jobnews.agents.tailor as tailor_mod  # noqa: E402
import jobnews.config as config_mod  # noqa: E402
import jobnews.renderer as renderer_mod  # noqa: E402
from jobnews import telegram_bot  # noqa: E402
from jobnews.agents.tailor import TailorAgent  # noqa: E402
from jobnews.config import AppConfig, ModelsConfig  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.llm_client import StubGeminiBrain  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
TOKEN = "123456:FAKE-SECRET-TOKEN"
CHAT = "4242"


class RecordingBot:
    """Records every send with its kwargs; document bytes are read at send time."""

    def __init__(self):
        self.sent = []

    async def send_message(self, **kw):
        self.sent.append(("message", kw))

    async def send_document(self, **kw):
        doc = kw.get("document")
        if hasattr(doc, "read"):
            kw["content"] = doc.read()
        kw["document"] = "<file>"
        self.sent.append(("document", kw))


class FixedLetterBrain(StubGeminiBrain):
    """Stub brain whose cover letter is a caller-chosen text."""

    def __init__(self, config, letter: str):
        super().__init__(config)
        self.letter = letter

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        out = super().tailor_cv(cv_master, job_row, max_pages=max_pages)
        return out.model_copy(update={"cover_letter": self.letter})


class RecordingApplication:
    def __init__(self):
        self.bot = RecordingBot()

    def add_handler(self, handler):
        pass


def seed_application(db: TrackerDB, start_status: str) -> int:
    app_id = db.insert_scouted_job(
        company="Acme",
        role_title="Engineering Manager",
        url="https://example.com/job/1",
        source="test",
        raw_description="Lead engineering teams.",
        evaluation=ScoutEvaluation(
            score=85, detected_language="en", location_modality_details="Remote",
            job_key_extract="EM role", match_reasons=["a", "b", "c"], red_flags=[],
            decision="found",
        ),
    )
    if start_status == "needs_human":
        db.update_status(app_id, "needs_human", "prior failure")
    return app_id


def build_plane(db, brain, cv_master, config, run_one):
    plane = telegram_bot.TelegramControlPlane(
        db, brain, cv_master, config, TOKEN, CHAT,
        application_factory=lambda token: RecordingApplication(),
        run_one_tailor=run_one,
    )
    plane.build_application()
    return plane


# Feature: telegram-on-demand-documents, Property 4
# **Validates: Requirements 2.5, 2.7, 9.1, 9.2**
@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    start_status=st.sampled_from(["found", "needs_human"]),
    letter=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=20, max_size=120
    ).filter(lambda s: len(s.strip()) >= 10),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_successful_generation_yields_drafted_and_sends_documents(
    start_status, letter, message_id
):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(config_mod, "OUTPUT_DIR", out_dir)
        # Force the plain-text cover letter path so the sent bytes are the letter itself.
        mp.setattr(telegram_bot, "ensure_cover_letter_pdf", lambda *a, **k: None)

        db = TrackerDB(tmp_path / "tracker.db")
        app_id = seed_application(db, start_status)
        brain = FixedLetterBrain(config, letter)
        agent = TailorAgent(db, brain, cv_master, config)
        results = []

        async def run_one(aid):
            res = await agent.run_one(aid)
            results.append(res)
            return res

        plane = build_plane(db, brain, cv_master, config, run_one)
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)

        async def scenario():
            await plane.request_documents(
                types.SimpleNamespace(bot=bot), int(CHAT), app_id, request_message, source="viewdocs"
            )
            await plane._generations[app_id].task

        asyncio.run(scenario())

        assert len(results) == 1 and results[0].success is True

        row = db.get_by_id(app_id)
        assert row["status"] == "drafted"
        stored_letter = json.loads(row["tailor_json"])["cover_letter"]
        assert stored_letter == letter
        assert row["pdf_path"]
        assert (out_dir / Path(row["pdf_path"]).name).is_file()

        documents = [kw for kind, kw in bot.sent if kind == "document"]
        assert len(documents) == 2
        cv_doc, letter_doc = documents
        assert cv_doc["filename"] == Path(row["pdf_path"]).name
        assert letter_doc["content"].decode("utf-8") == letter
        # Every message of the request (notice + both documents) replies to the request.
        assert all(kw.get("reply_to_message_id") == message_id for _, kw in bot.sent)


class FailingBrain(StubGeminiBrain):
    """Stub brain that simulates a cascade exhaustion or an injected exception."""

    def __init__(self, config, mode: str, detail: str):
        super().__init__(config)
        self.mode = mode
        self.detail = detail

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        if self.mode == "cascade":
            return None
        raise RuntimeError(self.detail)


# Feature: telegram-on-demand-documents, Property 14
# **Validates: Requirements 8.1, 8.4, 8.5, 8.6**
@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    cause=st.sampled_from(["cascade", "veto", "exception"]),
    veto_picks=st.lists(st.integers(min_value=0, max_value=6), min_size=1, max_size=3, unique=True),
    detail=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=5, max_size=30),
    with_prior=st.booleans(),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_any_generation_failure_is_reported_and_demoted_keeping_prior_documents(
    cause, veto_picks, detail, with_prior, message_id
):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
    phrases = [cv_master["veto_phrases"][i] for i in veto_picks]

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(config_mod, "OUTPUT_DIR", out_dir)

        db = TrackerDB(tmp_path / "tracker.db")
        app_id = seed_application(db, "needs_human")
        prior_letter = "prior cover letter that must survive"
        if with_prior:
            with db._connect() as conn:
                conn.execute(
                    "UPDATE applications SET pdf_path = ?, html_path = ?, tailor_json = ? WHERE id = ?",
                    ("prior_cv.pdf", "prior_cv.html", json.dumps({"cover_letter": prior_letter}), app_id),
                )
                conn.commit()
        before = db.get_by_id(app_id)

        if cause == "veto":
            brain = FixedLetterBrain(config, "Texto de carta: " + "; ".join(phrases) + ".")
        else:
            brain = FailingBrain(config, cause, detail)
        agent = TailorAgent(db, brain, cv_master, config)
        results = []

        async def run_one(aid):
            res = await agent.run_one(aid)
            results.append(res)
            return res

        plane = build_plane(db, brain, cv_master, config, run_one)
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)

        # Drive the background generation directly: with prior Documents the public
        # entry point would just resend them instead of generating.
        asyncio.run(plane._generate_in_background(bot, int(CHAT), app_id, request_message))

        assert len(results) == 1 and results[0].success is False

        # Req 8.1 / 8.4: a reply says the Documents were not generated, with a reason.
        messages = [kw for kind, kw in bot.sent if kind == "message"]
        assert not [1 for kind, _ in bot.sent if kind == "document"]
        reply = messages[-1]["text"]
        assert "No se generaron" in reply and f"#{app_id}" in reply
        if cause == "veto":
            assert all(p in reply for p in phrases)
        elif cause == "cascade":
            assert "Motivo:" in reply
        else:
            assert "error interno" in reply
        assert all(kw.get("reply_to_message_id") == message_id for _, kw in bot.sent)

        # Req 8.5: demoted to needs_human with a note describing the reason.
        after = db.get_by_id(app_id)
        assert after["status"] == "needs_human"
        with db._connect() as conn:
            note = conn.execute(
                "SELECT note FROM status_history WHERE app_id = ? ORDER BY id DESC LIMIT 1",
                (app_id,),
            ).fetchone()["note"]
        assert note
        if cause == "veto":
            assert all(p in note for p in phrases)
        elif cause == "exception":
            assert detail in note

        # Req 8.6: prior artifacts are untouched.
        for column in ("pdf_path", "html_path", "tailor_json"):
            assert after[column] == before[column]
# Feature: telegram-on-demand-documents, Property 15
# **Validates: Requirements 8.3**
@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(data=st.data(), message_id=st.integers(min_value=1, max_value=10**9))
def test_veto_violation_reply_lists_every_detected_phrase(data, message_id):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
    phrases = data.draw(
        st.lists(st.sampled_from(cv_master["veto_phrases"]), min_size=1, max_size=6, unique=True)
    )
    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(config_mod, "OUTPUT_DIR", out_dir)
        db = TrackerDB(tmp_path / "tracker.db")
        app_id = seed_application(db, "found")
        brain = FixedLetterBrain(config, "Carta: " + "; ".join(phrases) + ".")
        agent = TailorAgent(db, brain, cv_master, config)
        results = []

        async def run_one(aid):
            res = await agent.run_one(aid)
            results.append(res)
            return res

        plane = build_plane(db, brain, cv_master, config, run_one)
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)
        asyncio.run(plane._generate_in_background(bot, int(CHAT), app_id, request_message))

        assert len(results) == 1 and results[0].failure_kind == "veto"
        reply = [kw for kind, kw in bot.sent if kind == "message"][-1]["text"]
        assert all(p in reply for p in phrases)


# Feature: telegram-on-demand-documents, Property 16
# **Validates: Requirements 8.7**
LEGACY_WORDING = "puede que aún no se haya subido"


@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    scenario=st.sampled_from(
        ["failure", "in_progress", "cooldown", "unavailable", "status_not_allowed"]
    ),
    start_status=st.sampled_from(["found", "needs_human"]),
    kind=st.sampled_from(
        ["quota", "veto", "cascade_exhausted", "state_transition_rejected", "exception", "other"]
    ),
    reason=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=0, max_size=40),
    other_status=st.sampled_from(["applied", "discarded", "interview"]),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_legacy_not_uploaded_wording_never_used_for_never_generated_documents(
    scenario, start_status, kind, reason, other_status, message_id
):
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "tracker.db")
        app_id = seed_application(db, start_status)
        if scenario == "status_not_allowed":
            with db._connect() as conn:
                conn.execute(
                    "UPDATE applications SET status = ? WHERE id = ?", (other_status, app_id)
                )
                conn.commit()
        assert not telegram_bot.TelegramControlPlane._has_documents(db.get_by_id(app_id))

        release = None

        async def run_one(aid):
            if scenario == "in_progress":
                await release.wait()
            return types.SimpleNamespace(
                success=False, failure_kind=kind, failure_reason=reason,
                violations=("frase vetada",) if kind == "veto" else (),
            )

        plane = build_plane(
            db, StubGeminiBrain(config), cv_master, config,
            None if scenario == "unavailable" else run_one,
        )
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)
        ctx = types.SimpleNamespace(bot=bot)

        async def scenario_run():
            nonlocal release
            release = asyncio.Event()
            await plane.request_documents(ctx, int(CHAT), app_id, request_message)
            if scenario == "in_progress":
                await asyncio.sleep(0)
                await plane.request_documents(ctx, int(CHAT), app_id, request_message)
                release.set()
            if app_id in plane._generations:
                await plane._generations[app_id].task
            if scenario == "cooldown":
                await plane.request_documents(ctx, int(CHAT), app_id, request_message)

        asyncio.run(scenario_run())

        messages = [kw["text"] for k, kw in bot.sent if k == "message"]
        assert messages
        assert not [1 for k, _ in bot.sent if k == "document"]
        for text in messages:
            assert LEGACY_WORDING not in text


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


# Feature: telegram-on-demand-documents, Property 17
# **Validates: Requirements 9.3, 9.4**
@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    start_status=st.sampled_from(["found", "needs_human"]),
    raced_status=st.sampled_from(["applied", "discarded", "interview", "drafted", "rejected"]),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_rejected_validated_save_is_reported_as_internal_error_and_logged(
    start_status, raced_status, message_id
):
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(config_mod, "OUTPUT_DIR", out_dir)

        db = TrackerDB(tmp_path / "tracker.db")
        app_id = seed_application(db, start_status)
        real_save = db.save_tailor_draft_validated

        def racing_save(*args, **kwargs):
            # Another actor changes the status between the pre-check and the save.
            with db._connect() as conn:
                conn.execute(
                    "UPDATE applications SET status = ? WHERE id = ?", (raced_status, app_id)
                )
                conn.commit()
            return real_save(*args, **kwargs)

        mp.setattr(db, "save_tailor_draft_validated", racing_save)

        brain = StubGeminiBrain(config)
        agent = TailorAgent(db, brain, cv_master, config)
        results = []

        async def run_one(aid):
            res = await agent.run_one(aid)
            results.append(res)
            return res

        plane = build_plane(db, brain, cv_master, config, run_one)
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)

        handler = _ListHandler()
        bot_logger = logging.getLogger(telegram_bot.__name__)
        bot_logger.addHandler(handler)
        old_level = bot_logger.level
        bot_logger.setLevel(logging.DEBUG)
        try:
            asyncio.run(plane._generate_in_background(bot, int(CHAT), app_id, request_message))
        finally:
            bot_logger.removeHandler(handler)
            bot_logger.setLevel(old_level)

        assert len(results) == 1
        assert results[0].success is False
        assert results[0].failure_kind == "state_transition_rejected"

        # Req 9.3: same internal-error reply used for unexpected exceptions.
        messages = [kw["text"] for kind, kw in bot.sent if kind == "message"]
        assert messages[-1] == telegram_bot._INTERNAL_ERROR_TEXT.format(app_id=app_id)
        assert not [1 for kind, _ in bot.sent if kind == "document"]

        # Req 9.4: the rejection is logged at ERROR.
        errors = [
            r for r in handler.records
            if r.levelno == logging.ERROR and "transición de estado rechazada" in r.getMessage()
        ]
        assert errors

        # The application is not left in drafted by the rejected save.
        assert db.get_by_id(app_id)["status"] == raced_status
        assert db.get_by_id(app_id)["status"] != "drafted" or raced_status == "drafted"


# Feature: telegram-on-demand-documents, Property 20
# **Validates: Requirements 11.6**
_SECRET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"
_secret_values = st.text(alphabet=_SECRET_ALPHABET, min_size=16, max_size=32)


@settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
@given(
    gemini=_secret_values,
    sync=_secret_values,
    bot_id=st.integers(min_value=10**7, max_value=10**10),
    bot_tail=st.text(alphabet=_SECRET_ALPHABET + "_-", min_size=35, max_size=35),
    mode=st.sampled_from(["exception", "failure_reason"]),
    kind=st.sampled_from(["cascade_exhausted", "exception", "other", "state_transition_rejected"]),
    message_id=st.integers(min_value=1, max_value=10**9),
)
def test_secrets_never_reach_a_log_record(
    gemini, sync, bot_id, bot_tail, mode, kind, message_id
):
    telegram_token = f"{bot_id}:{bot_tail}"
    secrets = [gemini, sync, telegram_token]
    detail = f"boom key={gemini} sync={sync} url=https://api.telegram.org/bot{telegram_token}/send"

    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        tmp_path = Path(tmp)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        mp.setattr(tailor_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(renderer_mod, "OUTPUT_DIR", out_dir)
        mp.setattr(config_mod, "OUTPUT_DIR", out_dir)
        mp.setenv("GEMINI_API_KEY", gemini)
        mp.setenv("TELEGRAM_BOT_TOKEN", telegram_token)
        mp.setenv("SYNC_TOKEN", sync)

        db = TrackerDB(tmp_path / "tracker.db")
        app_id = seed_application(db, "needs_human")
        brain = FailingBrain(config, "exception", detail)
        agent = TailorAgent(db, brain, cv_master, config)

        async def run_one(aid):
            if mode == "exception":
                return await agent.run_one(aid)
            return types.SimpleNamespace(
                success=False, failure_kind=kind, failure_reason=detail, violations=(),
            )

        plane = build_plane(db, brain, cv_master, config, run_one)
        bot = plane.application.bot
        request_message = types.SimpleNamespace(message_id=message_id)
        ctx = types.SimpleNamespace(bot=bot)

        handler = _ListHandler()
        root = logging.getLogger()
        root.addHandler(handler)
        old_level = root.level
        root.setLevel(logging.DEBUG)
        try:
            async def scenario():
                await plane.request_documents(ctx, int(CHAT), app_id, request_message)
                if app_id in plane._generations:
                    await plane._generations[app_id].task

            asyncio.run(scenario())
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)

        assert handler.records
        formatter = logging.Formatter()
        for record in handler.records:
            rendered = formatter.format(record)
            pieces = [rendered, record.getMessage(), str(record.msg), repr(record.args)]
            for secret in secrets:
                assert all(secret not in piece for piece in pieces), record.name
