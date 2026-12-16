"""Property test for /agregar authorisation.

Property 7: Unauthorised chats are ignored.

**Validates: Requirements 6.9**
"""
import asyncio
import sqlite3
import tempfile
import types
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

pytest.importorskip("telegram")

from jobnews import telegram_bot  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402

ALLOWED_CHAT = "4242"

other_chat_id = st.one_of(
    st.integers(min_value=-(10**13), max_value=10**13),
    st.text(max_size=12),
    st.none(),
).filter(lambda c: c is None or str(c) != ALLOWED_CHAT)

_text = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60)
message_text = st.one_of(
    _text,
    st.just("/agregar"),
    st.builds(
        lambda body: "/agregar\n" + body,
        _text,
    ),
    # A well-formed entry that would create an application if authorised.
    st.builds(
        lambda c, r, d: f"/agregar\nEmpresa: {c}x\nRol: {r}x\nDescripcion: {d}x",
        _text.filter(lambda s: "\n" not in s and "\r" not in s),
        _text.filter(lambda s: "\n" not in s and "\r" not in s),
        _text,
    ),
)


class _Message:
    def __init__(self, text):
        self.text = text
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(text)


def _count(db_path) -> int:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    finally:
        conn.close()


@settings(max_examples=100, deadline=None)
@given(chat_id=other_chat_id, text=message_text)
def test_property_7_unauthorised_chat_is_ignored(chat_id, text):
    """**Validates: Requirements 6.9**"""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tracker.db"
        db = TrackerDB(db_path)
        plane = telegram_bot.TelegramControlPlane(
            db, None, {}, None, "123456:FAKE", ALLOWED_CHAT
        )
        message = _Message(text)
        update = types.SimpleNamespace(
            effective_chat=types.SimpleNamespace(id=chat_id), message=message
        )
        before = _count(db_path)

        asyncio.run(plane.cmd_agregar(update, types.SimpleNamespace()))

        assert message.replies == []
        assert _count(db_path) == before
