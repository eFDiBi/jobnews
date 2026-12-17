"""Concurrency properties of the on-demand Documents path. No network."""
import asyncio
import tempfile
import types
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

pytest.importorskip("telegram")

from jobnews import telegram_bot  # noqa: E402
from jobnews.agents.tailor import GenerationResult  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402

TOKEN = "123456:FAKE-SECRET-TOKEN"
CHAT = "4242"
TIMEOUT = 5.0  # generous bound: a blocked loop would never return at all


# ---------------------------------------------------------------- module-level helpers
class _Bot:
    def __init__(self):
        self.sent = []

    async def send_message(self, **kw):
        self.sent.append(("message", kw))

    async def send_document(self, **kw):
        self.sent.append(("document", kw))


class _App:
    def __init__(self):
        self.bot = _Bot()

    def add_handler(self, h):
        pass


class _Message:
    def __init__(self, chat_id, message_id=1):
        self.chat_id = chat_id
        self.message_id = message_id
        self.text = "card"
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(text)


def _seed_found(db, name):
    ev = ScoutEvaluation(
        score=88, detected_language="es", location_modality_details="Remoto",
        job_key_extract="x", match_reasons=["r1", "r2", "r3"], red_flags=[], decision="found",
    )
    return db.insert_scouted_job(name, "EM", f"https://x/{name}", "t", "desc", ev)


def _make_plane(db, run_one):
    plane = telegram_bot.TelegramControlPlane(
        db, None, {}, None, TOKEN, CHAT, application_factory=lambda token: _App(),
        run_one_tailor=run_one,
    )
    plane.build_application()
    return plane


def _cmd_update(chat_id):
    return types.SimpleNamespace(
        effective_chat=types.SimpleNamespace(id=chat_id), message=_Message(chat_id)
    )


async def _within(coro):
    return await asyncio.wait_for(coro, TIMEOUT)


async def _scenario(mode, n_unrelated, n_extra_requests, unrelated_kind):
    """Hold a generation (or the Tailor_Lock wait) open and exercise the plane meanwhile."""
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "t.db")
        app_id = _seed_found(db, "Acme")
        gate = asyncio.Event()         # keeps the generation pending until released
        entered = asyncio.Event()
        lock = asyncio.Lock()
        calls = []

        async def run_one(aid):
            calls.append(aid)
            entered.set()
            if mode == "lock_wait":
                async with lock:       # blocked: the "scheduler" holds the lock
                    pass
            else:
                await gate.wait()
            return GenerationResult(app_id=aid, success=False, failure_kind="cascade_exhausted",
                                    failure_reason="x")

        plane = _make_plane(db, run_one)
        plane.set_tailor_lock(lock)
        ctx = types.SimpleNamespace(bot=plane.application.bot)
        request = _Message(int(CHAT), message_id=10)

        if mode == "lock_wait":
            await lock.acquire()

        # Returns although the generation is still pending.
        await _within(plane.request_documents(ctx, int(CHAT), app_id, request))
        await _within(entered.wait())
        assert plane._generations[app_id].task.done() is False

        # Unrelated updates are handled while the generation (or lock wait) is pending.
        for i in range(n_unrelated):
            if unrelated_kind == "status":
                upd = _cmd_update(int(CHAT))
                await _within(plane.cmd_status(upd, ctx))
                assert upd.message.replies
            elif unrelated_kind == "revisar":
                upd = _cmd_update(int(CHAT))
                await _within(plane.cmd_revisar(upd, ctx))
                assert upd.message.replies
            else:
                await _within(plane.request_documents(ctx, int(CHAT), 10_000 + i, _Message(int(CHAT), 20 + i)))
        for i in range(n_extra_requests):
            await _within(plane.request_documents(ctx, int(CHAT), app_id, _Message(int(CHAT), 100 + i)))

        # Nothing finished early, and no second generation started.
        assert not plane._generations[app_id].task.done()
        assert calls == [app_id]

        if mode == "lock_wait":
            lock.release()
        else:
            gate.set()
        await _within(asyncio.gather(*[g.task for g in list(plane._generations.values())]))
        assert app_id not in plane._generations


# ---------------------------------------------------------------- Property 3
# Feature: telegram-on-demand-documents, Property 3
# **Validates: Requirements 2.4, 5.3**
@settings(max_examples=100, deadline=None)
@given(
    mode=st.sampled_from(["generating", "lock_wait"]),
    n_unrelated=st.integers(min_value=1, max_value=5),
    n_extra_requests=st.integers(min_value=0, max_value=3),
    unrelated_kind=st.sampled_from(["status", "revisar", "other_request"]),
)
def test_property_request_handling_never_blocks_event_loop(
    mode, n_unrelated, n_extra_requests, unrelated_kind
):
    asyncio.run(_scenario(mode, n_unrelated, n_extra_requests, unrelated_kind))


# ---------------------------------------------------------------- Property 9
async def _mutual_exclusion_scenario(n_on_demand, n_scheduled, yields, scheduled_first):
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "t.db")
        app_ids = [_seed_found(db, f"Co{i}") for i in range(n_on_demand)]
        lock = asyncio.Lock()
        holders = []          # labels currently inside the critical section
        max_holders = 0
        overlaps = []
        done = []

        async def critical(label, n_yields):
            nonlocal max_holders
            async with lock:  # same pattern as the cli.py wrappers
                holders.append(label)
                max_holders = max(max_holders, len(holders))
                kinds = {h.split(":")[0] for h in holders}
                if len(holders) > 1 or len(kinds) > 1:
                    overlaps.append(list(holders))
                for _ in range(n_yields):
                    await asyncio.sleep(0)
                holders.remove(label)
                done.append(label)

        async def run_one(aid):
            await critical(f"ondemand:{aid}", yields[aid % len(yields)])
            return GenerationResult(app_id=aid, success=False, failure_kind="cascade_exhausted",
                                    failure_reason="x")

        plane = _make_plane(db, run_one)
        plane.set_tailor_lock(lock)
        ctx = types.SimpleNamespace(bot=plane.application.bot)

        scheduled = [
            asyncio.ensure_future(critical(f"scheduled:{i}", yields[i % len(yields)]))
            for i in range(n_scheduled)
        ] if scheduled_first else []
        for i, aid in enumerate(app_ids):
            await _within(plane.request_documents(ctx, int(CHAT), aid, _Message(int(CHAT), 10 + i)))
        if not scheduled_first:
            scheduled = [
                asyncio.ensure_future(critical(f"scheduled:{i}", yields[i % len(yields)]))
                for i in range(n_scheduled)
            ]
        await _within(asyncio.gather(
            *scheduled, *[g.task for g in list(plane._generations.values())]
        ))

        assert overlaps == []
        assert max_holders == 1
        assert not lock.locked()
        assert len(done) == n_on_demand + n_scheduled


# Feature: telegram-on-demand-documents, Property 9
# **Validates: Requirements 5.1, 5.2**
@settings(max_examples=100, deadline=None)
@given(
    n_on_demand=st.integers(min_value=1, max_value=3),
    n_scheduled=st.integers(min_value=1, max_value=3),
    yields=st.lists(st.integers(min_value=0, max_value=4), min_size=1, max_size=3),
    scheduled_first=st.booleans(),
)
def test_property_tailor_lock_has_at_most_one_holder(
    n_on_demand, n_scheduled, yields, scheduled_first
):
    asyncio.run(_mutual_exclusion_scenario(n_on_demand, n_scheduled, yields, scheduled_first))


# ---------------------------------------------------------------- Property 10
async def _duplicate_scenario(mode, n_requests, yields_between):
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "t.db")
        app_id = _seed_found(db, "Acme")
        gate = asyncio.Event()
        lock = asyncio.Lock()
        calls = []

        async def run_one(aid):
            calls.append(aid)
            if mode == "lock_wait":
                async with lock:
                    pass
            else:
                await gate.wait()
            return GenerationResult(app_id=aid, success=False, failure_kind="cascade_exhausted",
                                    failure_reason="x")

        plane = _make_plane(db, run_one)
        plane.set_tailor_lock(lock)
        ctx = types.SimpleNamespace(bot=plane.application.bot)
        if mode == "lock_wait":
            await lock.acquire()

        first_task = None
        for i in range(n_requests):
            await _within(plane.request_documents(ctx, int(CHAT), app_id, _Message(int(CHAT), 10 + i)))
            if i == 0:
                first_task = plane._generations[app_id].task
            for _ in range(yields_between):
                await asyncio.sleep(0)
            # Exactly one active generation, always the original task.
            assert len(plane._generations) == 1
            assert plane._generations[app_id].task is first_task

        in_progress = [
            kw for kind, kw in plane.application.bot.sent
            if kind == "message" and "Ya hay una generación en curso" in str(kw.get("text", ""))
        ]
        assert len(in_progress) == n_requests - 1
        assert len(calls) <= 1

        if mode == "lock_wait":
            lock.release()
        else:
            gate.set()
        await _within(first_task)
        assert calls == [app_id]


# Feature: telegram-on-demand-documents, Property 10
# **Validates: Requirements 6.1, 6.2**
@settings(max_examples=100, deadline=None)
@given(
    mode=st.sampled_from(["generating", "lock_wait"]),
    n_requests=st.integers(min_value=2, max_value=10),
    yields_between=st.integers(min_value=0, max_value=3),
)
def test_property_duplicate_requests_never_start_second_generation(
    mode, n_requests, yields_between
):
    asyncio.run(_duplicate_scenario(mode, n_requests, yields_between))


# ---------------------------------------------------------------- Property 11
def _texts(plane):
    return [str(kw.get("text", "")) for kind, kw in plane.application.bot.sent if kind == "message"]


async def _cooldown_scenario(cooldown, elapsed_offset, allowed, success_resets):
    """Fail once, rewind the failure timestamp by ``d`` seconds, then request again."""
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "t.db")
        app_id = _seed_found(db, "Acme")
        calls = []
        outcomes = []  # True = success

        async def run_one(aid):
            calls.append(aid)
            ok = outcomes[len(calls) - 1]
            if ok:
                return GenerationResult(app_id=aid, success=True)
            return GenerationResult(app_id=aid, success=False, failure_kind="cascade_exhausted",
                                    failure_reason="x")

        # Second generation (if started) succeeds when success_resets, to reset the cooldown.
        outcomes.extend([False, success_resets])
        plane = _make_plane(db, run_one)
        plane._cooldown_seconds = cooldown
        ctx = types.SimpleNamespace(bot=plane.application.bot)

        await _within(plane.request_documents(ctx, int(CHAT), app_id, _Message(int(CHAT), 1)))
        await _within(plane._generations[app_id].task)
        assert calls == [app_id]
        assert app_id in plane._last_failure_at

        # d = elapsed since the failure: >= cooldown when allowed, otherwise strictly less.
        d = cooldown + elapsed_offset if allowed else cooldown - elapsed_offset
        plane._last_failure_at[app_id] -= d
        before = len(_texts(plane))
        await _within(plane.request_documents(ctx, int(CHAT), app_id, _Message(int(CHAT), 2)))

        if not allowed:
            # Rejected with the remaining time in minutes; no new generation.
            assert app_id not in plane._generations
            assert calls == [app_id]
            expected_minutes = -(-(cooldown - d) // 60)
            rejection = _texts(plane)[before:]
            assert len(rejection) == 1
            assert f"en {expected_minutes} min" in rejection[0]
            return

        # Allowed: a new generation starts.
        await _within(plane._generations[app_id].task)
        assert calls == [app_id, app_id]
        if success_resets:
            # A successful generation makes the cooldown inapplicable.
            assert app_id not in plane._last_failure_at
            assert plane._remaining_cooldown_seconds(app_id) == 0
            await _within(plane.request_documents(ctx, int(CHAT), app_id, _Message(int(CHAT), 3)))
            assert not any("Volvé a intentarlo" in t for t in _texts(plane)[before:])
            await _within(asyncio.gather(*[g.task for g in list(plane._generations.values())]))
        else:
            assert app_id in plane._last_failure_at  # the new failure restarts the cooldown


# Feature: telegram-on-demand-documents, Property 11
# **Validates: Requirements 6.3, 6.4, 6.6**
@settings(max_examples=100, deadline=None)
@given(
    cooldown=st.integers(min_value=1, max_value=7200),
    elapsed_offset=st.integers(min_value=0, max_value=7200),
    allowed=st.booleans(),
    success_resets=st.booleans(),
)
def test_property_cooldown_gate_depends_on_outcome_and_elapsed_time(
    cooldown, elapsed_offset, allowed, success_resets
):
    if not allowed:
        elapsed_offset = max(1, min(elapsed_offset, cooldown))  # d in [0, cooldown - 1]
    asyncio.run(_cooldown_scenario(cooldown, elapsed_offset, allowed, success_resets))
