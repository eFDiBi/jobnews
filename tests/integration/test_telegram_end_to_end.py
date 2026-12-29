"""On-demand documents through the real python-telegram-bot stack (fake Bot API, no network).

Unlike the unit tests, the bot here is a real ``ExtBot``, so mistakes that only show with the
real library (wrong object, wrong keyword, unserialisable payload) fail these tests.
"""
import asyncio

import pytest

pytest.importorskip("telegram")

from tests.support.fake_telegram import TelegramHarness, failing_tailor  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


def test_regenerar_sends_notice_then_both_documents_as_replies(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path) as h:
            app_id = h.add_application("drafted")
            request_id = await h.command(f"/regenerar {app_id}")
            return h, app_id, request_id

    h, app_id, request_id = _run(go())
    assert [c.method for c in h.sent] == ["sendMessage", "sendDocument", "sendDocument"]
    assert h.sent[0].text.startswith(f"Generando el CV y la carta de la postulación #{app_id}")
    assert h.sent[1].text.startswith(f"CV #{app_id}")
    assert h.sent[2].text.startswith(f"Carta de presentación #{app_id}")
    assert all(c.reply_to == request_id for c in h.sent)


def test_reintentar_generates_missing_documents(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path) as h:
            app_id = h.add_application("needs_human", with_documents=False)
            await h.command(f"/reintentar {app_id}")
            return h, app_id

    h, app_id = _run(go())
    assert [c.method for c in h.sent] == ["sendMessage", "sendDocument", "sendDocument"]
    assert h.sent[0].text.startswith("Generando")
    assert h.status_of(app_id) == "drafted"


def test_viewdocs_button_sends_existing_documents_without_generating(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path, tailor=failing_tailor()) as h:
            app_id = h.add_application("drafted")
            card_id = await h.press(f"viewdocs:{app_id}")
            return h, card_id

    h, card_id = _run(go())
    assert [c.method for c in h.sent] == ["sendDocument", "sendDocument"]
    assert all(c.reply_to == card_id for c in h.sent)


def test_tailor_failure_is_reported_to_the_user(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path, tailor=failing_tailor("quota", "429")) as h:
            app_id = h.add_application("drafted")
            await h.command(f"/regenerar {app_id}")
            return h

    h = _run(go())
    assert len(h.sent) == 2
    assert "cuota gratuita" in h.sent[1].text


def test_upload_failure_is_reported_to_the_user(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path) as h:
            h.api.fail("sendDocument", times=2)
            app_id = h.add_application("drafted")
            await h.command(f"/regenerar {app_id}")
            return h, app_id

    h, app_id = _run(go())
    texts = h.texts()
    assert f"No pude enviar el CV #{app_id}." in texts
    assert f"No pude enviar la carta #{app_id}." in texts


def test_other_chats_get_no_answer(tmp_path):
    async def go():
        async with TelegramHarness(tmp_path) as h:
            app_id = h.add_application("drafted")
            await h.command(f"/regenerar {app_id}", chat_id=999)
            return h

    assert _run(go()).sent == []
