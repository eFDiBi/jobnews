"""Real python-telegram-bot stack over a fake Bot API, for checking bot behaviour end to end.

The real ``Application``, ``ExtBot``, handlers, ``CallbackContext`` and request serialisation
all run; only the HTTP transport is replaced by ``FakeTelegramAPI``, which records every
Bot API call and answers like Telegram would. Nothing touches the network, the real
tracker.db, the output directory or an LLM.

In a test::

    async def test_x(tmp_path):
        async with TelegramHarness(tmp_path) as h:
            app_id = h.add_application("drafted")
            await h.command(f"/regenerar {app_id}")
            print(h.transcript())

From the shell (fake Tailor; see ``--help``)::

    .venv/bin/python -m tests.support.fake_telegram "/regenerar {id}"
    .venv/bin/python -m tests.support.fake_telegram --tailor fail --press "viewdocs:{id}"
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import time
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from unittest import mock

from telegram import Update
from telegram.ext import Application
from telegram.request import BaseRequest, RequestData

from jobnews import config as config_module
from jobnews import telegram_bot
from jobnews.db import TrackerDB
from jobnews.models import ScoutEvaluation

TOKEN = "123456:FAKE-HARNESS-TOKEN-AAAAAAAAAAAAAAAAAAAA"
CHAT_ID = 4242
BOT_USER = {"id": 123456, "is_bot": True, "first_name": "JobNews", "username": "jobnews_test_bot"}
HUMAN_USER = {"id": CHAT_ID, "is_bot": False, "first_name": "Tester"}
# Bot API methods that carry no user-visible content.
_SILENT_METHODS = {"getMe", "answerCallbackQuery", "setMyCommands", "deleteWebhook", "getUpdates"}


@dataclass
class ApiCall:
    """One Bot API request as Telegram would receive it."""

    method: str
    params: Dict[str, Any]
    files: Tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return str(self.params.get("text") or self.params.get("caption") or "")

    @property
    def reply_to(self) -> Optional[int]:
        """Message id this call replies to (``reply_parameters`` or legacy field)."""
        raw = self.params.get("reply_parameters")
        if isinstance(raw, str):
            raw = json.loads(raw)
        if isinstance(raw, dict) and "message_id" in raw:
            return int(raw["message_id"])
        legacy = self.params.get("reply_to_message_id")
        return int(legacy) if legacy is not None else None


@dataclass
class _Failure:
    description: str
    remaining: int
    status: int = 400


class FakeTelegramAPI(BaseRequest):
    """Records Bot API calls and returns Telegram-shaped responses."""

    def __init__(self) -> None:
        self.calls: List[ApiCall] = []
        self._failures: Dict[str, _Failure] = {}
        self._message_ids = itertools.count(1000)

    def fail(self, method: str, description: str = "Bad Request: injected failure",
             times: int = 1, status: int = 400) -> None:
        """Make the next ``times`` calls to ``method`` fail the way Telegram reports errors."""
        self._failures[method] = _Failure(description, times, status)

    # -- BaseRequest -------------------------------------------------------
    async def initialize(self) -> None:
        pass

    async def shutdown(self) -> None:
        pass

    @property
    def read_timeout(self) -> Optional[float]:
        return 5.0

    async def do_request(self, url: str, method: str, request_data: Optional[RequestData] = None,
                         **_: Any) -> Tuple[int, bytes]:
        api_method = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        files = tuple(request_data.multipart_data or ()) if request_data else ()
        self.calls.append(ApiCall(api_method, params, files))
        failure = self._failures.get(api_method)
        if failure is not None and failure.remaining > 0:
            failure.remaining -= 1
            body = {"ok": False, "error_code": failure.status, "description": failure.description}
            return failure.status, json.dumps(body).encode()
        return 200, json.dumps({"ok": True, "result": self._result(api_method, params)}).encode()

    def _result(self, api_method: str, params: Dict[str, Any]) -> Any:
        if api_method == "getMe":
            return BOT_USER
        if api_method.startswith(("send", "edit")):
            message = {
                "message_id": next(self._message_ids), "date": int(time.time()),
                "chat": {"id": int(params.get("chat_id", CHAT_ID)), "type": "private"},
                "from": BOT_USER,
            }
            if "text" in params:
                message["text"] = params["text"]
            if api_method == "sendDocument":
                message["document"] = {"file_id": "f", "file_unique_id": "u", "file_name": "doc"}
            return message
        return True


def succeeding_tailor(db: TrackerDB, output_dir: Path) -> Callable[..., Awaitable[Any]]:
    """Fake ``run_one_tailor``: writes a CV and a cover letter, moves the application to ``drafted``."""
    async def run_one(app_id: int, regenerate: bool = False, feedback: str = "") -> Any:
        cv = output_dir / f"CV_{app_id}.pdf"
        cv.write_bytes(b"%PDF-1.4\n% fake regenerated CV\n")
        letter = json.dumps({"cover_letter": f"Carta generada. {feedback}".strip(), "document_language": "es"})
        with db._connect() as conn:
            conn.execute(
                "UPDATE applications SET status = 'drafted', pdf_path = ?, tailor_json = ? WHERE id = ?",
                (str(cv), letter, app_id),
            )
        return types.SimpleNamespace(success=True, failure_kind="", failure_reason="", violations=())
    return run_one


def failing_tailor(kind: str = "cascade_exhausted", reason: str = "fake failure",
                   violations: Tuple[str, ...] = ()) -> Callable[..., Awaitable[Any]]:
    """Fake ``run_one_tailor`` that reports a failure of the given ``failure_kind``."""
    async def run_one(app_id: int, regenerate: bool = False, feedback: str = "") -> Any:
        return types.SimpleNamespace(
            success=False, failure_kind=kind, failure_reason=reason, violations=violations
        )
    return run_one


@dataclass
class TelegramHarness:
    """A ``TelegramControlPlane`` on a real PTB Application, a temp DB and a temp output dir.

    ``run_one_tailor`` defaults to ``succeeding_tailor``; pass ``None`` explicitly via
    ``tailor=None`` to simulate a process without on-demand generation.
    """

    tmp_path: Path
    tailor: Any = "default"
    chat_id: int = CHAT_ID
    api: FakeTelegramAPI = field(default_factory=FakeTelegramAPI)

    def __post_init__(self) -> None:
        self.tmp_path = Path(self.tmp_path)
        self.output_dir = self.tmp_path / "output_applications"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db = TrackerDB(self.tmp_path / "tracker.db")
        run_one = succeeding_tailor(self.db, self.output_dir) if self.tailor == "default" else self.tailor
        self.plane = telegram_bot.TelegramControlPlane(
            self.db, None, {}, None, TOKEN, str(self.chat_id),
            application_factory=self._build_application, run_one_tailor=run_one,
        )
        self._update_ids = itertools.count(1)
        self._user_message_ids = itertools.count(1)
        self._patch = mock.patch.object(config_module, "OUTPUT_DIR", self.output_dir)

    def _build_application(self, token: str) -> Application:
        return (
            Application.builder().token(token)
            .request(self.api).get_updates_request(FakeTelegramAPI())
            .build()
        )

    async def __aenter__(self) -> "TelegramHarness":
        self._patch.start()
        self.application = self.plane.build_application()
        await self.application.initialize()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self.settle()
            await self.application.shutdown()
        finally:
            self._patch.stop()

    # -- fixtures ----------------------------------------------------------
    def add_application(self, status: str = "drafted", company: str = "Acme", role: str = "EM",
                        with_documents: bool = True, cover_letter: str = "Hola, soy un candidato.") -> int:
        """Insert an application in ``status``; with documents, a CV file exists on disk."""
        ev = ScoutEvaluation(
            score=88, detected_language="es", location_modality_details="Remoto",
            job_key_extract="x", match_reasons=["r1", "r2", "r3"], red_flags=[], decision="found",
        )
        app_id = self.db.insert_scouted_job(company, role, f"https://x/{company}/{role}", "t", "desc", ev)
        pdf_path = tailor_json = None
        if with_documents:
            cv = self.output_dir / f"CV_{app_id}.pdf"
            cv.write_bytes(b"%PDF-1.4\n% fake CV\n")
            pdf_path = str(cv)
            tailor_json = json.dumps({"cover_letter": cover_letter, "document_language": "es"})
        with self.db._connect() as conn:
            conn.execute(
                "UPDATE applications SET status = ?, pdf_path = ?, tailor_json = ? WHERE id = ?",
                (status, pdf_path, tailor_json, app_id),
            )
        return app_id

    # -- driving the bot ---------------------------------------------------
    async def command(self, text: str, chat_id: Optional[int] = None, settle: bool = True) -> int:
        """Send a user message (e.g. ``/regenerar 3``); returns its message id."""
        message_id = next(self._user_message_ids)
        message: Dict[str, Any] = {
            "message_id": message_id, "date": int(time.time()), "text": text,
            "chat": {"id": chat_id or self.chat_id, "type": "private"}, "from": HUMAN_USER,
        }
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        await self._process({"update_id": next(self._update_ids), "message": message}, settle)
        return message_id

    async def press(self, data: str, chat_id: Optional[int] = None, settle: bool = True) -> int:
        """Press an inline button with ``callback_data`` on a bot card; returns the card id."""
        card_id = next(self._user_message_ids)
        card = {
            "message_id": card_id, "date": int(time.time()), "text": "card",
            "chat": {"id": chat_id or self.chat_id, "type": "private"}, "from": BOT_USER,
        }
        query = {"id": str(card_id), "from": HUMAN_USER, "chat_instance": "c", "data": data, "message": card}
        await self._process({"update_id": next(self._update_ids), "callback_query": query}, settle)
        return card_id

    async def _process(self, payload: Dict[str, Any], settle: bool) -> None:
        await self.application.process_update(Update.de_json(payload, self.application.bot))
        if settle:
            await self.settle()

    async def settle(self, timeout: float = 10.0) -> None:
        """Wait for background generations and any tasks they scheduled."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pending = [g.task for g in self.plane._generations.values() if not g.task.done()]
            pending += [t for t in self.plane._background_tasks if not t.done()]
            if not pending:
                break
            await asyncio.wait(pending, timeout=max(0.0, deadline - time.monotonic()))
        for _ in range(5):
            await asyncio.sleep(0)

    # -- inspecting the result ---------------------------------------------
    @property
    def sent(self) -> List[ApiCall]:
        """User-visible calls the bot made (messages, documents, photos, edits)."""
        return [c for c in self.api.calls if c.method not in _SILENT_METHODS]

    def texts(self) -> List[str]:
        return [c.text for c in self.sent]

    def status_of(self, app_id: int) -> Optional[str]:
        item = self.db.get_by_id(app_id)
        return item.get("status") if item else None

    def transcript(self) -> str:
        lines = []
        for call in self.sent:
            reply = f" (reply to #{call.reply_to})" if call.reply_to is not None else ""
            files = f" [files: {', '.join(call.files)}]" if call.files else ""
            lines.append(f"{call.method}{reply}{files}: {call.text}")
        return "\n".join(lines) or "(the bot sent nothing)"


# ------------------------------------------------------------------- CLI
_TAILORS = ("ok", "fail", "quota", "veto", "none")


def _tailor_for(name: str, db: TrackerDB, output_dir: Path) -> Any:
    return {
        "ok": lambda: succeeding_tailor(db, output_dir),
        "fail": lambda: failing_tailor(),
        "quota": lambda: failing_tailor("quota", "429"),
        "veto": lambda: failing_tailor("veto", "veto", ("frase vetada",)),
        "none": lambda: None,
    }[name]()


async def _main(args: argparse.Namespace) -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        harness = TelegramHarness(Path(tmp))
        harness.plane.set_run_one_tailor(_tailor_for(args.tailor, harness.db, harness.output_dir))
        for method in args.fail or ():
            harness.api.fail(method, times=1_000)
        async with harness as h:
            app_id = h.add_application(args.status, with_documents=not args.no_documents)
            steps = [("command", c) for c in args.commands] + [("press", p) for p in args.press or ()]
            if not steps:
                print("Nothing to do: pass a command or --press.")
                return 2
            for kind, raw in steps:
                value = raw.replace("{id}", str(app_id))
                print(f">>> {kind}: {value}")
                await (h.command(value) if kind == "command" else h.press(value))
            print(h.transcript())
            print(f"--- application #{app_id} status: {h.status_of(app_id)}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tests.support.fake_telegram",
        description="Drive the Telegram bot against a fake Bot API. '{id}' is the seeded application.",
    )
    parser.add_argument("commands", nargs="*", help='messages to send, e.g. "/regenerar {id}"')
    parser.add_argument("--press", action="append", help='button callback_data, e.g. "viewdocs:{id}"')
    parser.add_argument("--status", default="drafted", help="status of the seeded application")
    parser.add_argument("--no-documents", action="store_true", help="seed without CV/cover letter")
    parser.add_argument("--tailor", choices=_TAILORS, default="ok", help="fake Tailor outcome")
    parser.add_argument("--fail", action="append", metavar="METHOD",
                        help="make a Bot API method always fail, e.g. sendDocument")
    return asyncio.run(_main(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
