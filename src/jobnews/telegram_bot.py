"""Telegram control plane (human approval boxes + alerts).

Ported from ``TelegramControlPlane`` in the legacy ``job_agents_phase2.py``.
``python-telegram-bot`` is imported lazily so the package imports without it.
Every status change goes through ``TrackerDB.update_status`` (TRANSITION_GRAPH).
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import math
import time
import traceback
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional

from jobnews import health
from jobnews.backoff import backoff_delay
from jobnews.agents.status import build_status_report
from jobnews.config import artifact_path
from jobnews.cover_letter import ensure_cover_letter_pdf
from jobnews.manual_entry import ManualEntryError, ManualJobInput, add_manual_job
from jobnews.models import StateTransitionError
from jobnews.notifier import Notifier
from jobnews.security import redact_secrets

logger = logging.getLogger(__name__)

MARKDOWN = "Markdown"


def _md_v2(legacy: str) -> str:
    """Convert a small legacy-Markdown string (*bold*, `code`) to escaped MarkdownV2."""
    from telegram.helpers import escape_markdown

    out = []
    for part in re.split(r"(\*[^*]+\*|`[^`]+`)", legacy):
        if len(part) > 2 and part[0] in "*`" and part[-1] == part[0]:
            kind = "code" if part[0] == "`" else None
            out.append(part[0] + escape_markdown(part[1:-1], version=2, entity_type=kind) + part[0])
        else:
            out.append(escape_markdown(part, version=2))
    return "".join(out)


def _md(value: Any) -> str:
    """Escape user/LLM-provided text for Telegram legacy Markdown."""
    return re.sub(r"([_*`\[])", r"\\\1", str(value))



TELEGRAM_MAX_UPLOAD_BYTES = 50 * 1024 * 1024

# Statuses where generating missing Documents on demand is allowed.
DRAFT_STAGE_STATUSES = ("found", "needs_human")

DEFAULT_GENERATION_COOLDOWN_SECONDS = 600

_NOT_AVAILABLE_TEXT = "La generación de documentos no está disponible en este proceso."
_PROGRESS_TEXT = (
    "Generando el CV y la carta de la postulación #{app_id}. "
    "Puede tardar varios minutos; te aviso acá cuando estén listos."
)
_QUEUED_TEXT = (
    "Hay otra generación en curso, así que tu pedido para la postulación #{app_id} quedó en cola. "
    "Puede tardar varios minutos; te aviso acá cuando estén listos."
)
_INTERNAL_ERROR_TEXT = (
    "No se generaron el CV y la carta de la postulación #{app_id}: "
    "ocurrió un error interno. Revisá los logs del daemon."
)
# Rejections before any generation ran: they never start the cooldown.
_NON_FAILURE_KINDS = ("not_found", "status_not_allowed")


@dataclass
class _Generation:
    """A running or queued on-demand generation for one application."""

    task: Any
    started_at: float  # time.monotonic()


_CALLBACK_RE = re.compile(r"([A-Za-z_]+):([0-9]+)", re.ASCII)


def encode_viewdocs(app_id: int) -> str:
    """Callback data for the "Ver CV y Carta" button."""
    return f"viewdocs:{app_id}"


def parse_callback(data: str) -> tuple[str, int]:
    """Split ``<action>:<integer>`` callback data; raise ValueError otherwise."""
    match = _CALLBACK_RE.fullmatch(data) if isinstance(data, str) else None
    if match is None:
        raise ValueError("malformed callback data")
    return match.group(1), int(match.group(2))


REINTENTAR_USAGE = (
    "Uso: /reintentar <id>\n"
    "Ejemplo: /reintentar 12\n"
    "Envía el CV y la carta de la postulación; si faltan, los genera."
)

MAX_FEEDBACK_CHARS = 1000

REGENERAR_USAGE = (
    "Uso: /regenerar <id> [comentarios]\n"
    "Ejemplo: /regenerar 12\n"
    "Ejemplo: /regenerar 12 Destacá más liderazgo y acortá la carta\n"
    "\n"
    "Vuelve a generar el CV y la carta de una postulación en borrador y los envía. "
    f"Los comentarios (hasta {MAX_FEEDBACK_CHARS} caracteres) guían la nueva versión. "
    "Si la generación falla, se conservan los documentos anteriores."
)

# (command, description): single source for the /start help and the command menu.
BOT_COMMANDS = (
    ("status", "Reporte de estado"),
    ("revisar", "Borradores para aprobar"),
    ("postular", "Formularios listos para enviar"),
    ("manual", "Postulaciones para hacer a mano"),
    ("entrevistas", "Dossiers de entrevista listos"),
    ("agregar", "Agregar una oferta a mano"),
    ("postulaciones", "Dónde postulé: empresa, rol y fecha"),
    ("reintentar", "Reenviar o generar el CV y la carta de una postulación (/reintentar <id>)"),
    ("regenerar", "Volver a generar el CV y la carta de un borrador (/regenerar <id> [comentarios])"),
)


APPLIED_LIMIT = 30


def format_applied_lines(rows: list) -> list:
    """One plain-text line per application: date, company, role."""
    return [
        f"{str(r['applied_at'])[:10]} | {r['company']} | {r['role_title']}" for r in rows
    ]


def build_start_help() -> str:
    lines = ["Comandos disponibles:"]
    lines.extend(f"/{name} - {description}" for name, description in BOT_COMMANDS)
    return "\n".join(lines)


AGREGAR_HELP = (
    "Formato de /agregar (* = obligatorio):\n"
    "\n"
    "/agregar\n"
    "Empresa: Acme *\n"
    "Rol: Engineering Manager *\n"
    "URL: https://acme.com/jobs/1\n"
    "Color: #112233\n"
    "Descripcion: texto de la oferta, puede tener varias lineas *\n"
    "\n"
    "Descripcion va al final: todo lo que sigue hasta el fin del mensaje "
    "es la descripcion. URL y Color son opcionales."
)

# key (accent-stripped, lowercase) -> (ManualJobInput field, display name)
_AGREGAR_KEYS = {
    "empresa": "company",
    "rol": "role_title",
    "url": "url",
    "color": "brand_color",
    "descripcion": "description",
}
_AGREGAR_LINE_RE = re.compile(r"^\s*([^\W\d_]+)\s*:(.*)$", re.UNICODE)
_AGREGAR_REQUIRED = (
    ("company", "Empresa"),
    ("role_title", "Rol"),
    ("description", "Descripcion"),
)


def _fold_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def parse_agregar_text(text: str) -> ManualJobInput:
    """Parse the ``/agregar`` message body into a ``ManualJobInput``.

    Keys are matched ignoring case and accents. ``Descripcion`` takes the rest
    of the line after the colon plus every following line. Lines before it that
    are not a known ``key: value`` pair are ignored. Raises ManualEntryError
    naming the first missing required field.
    """
    values: Dict[str, str] = {}
    lines = (text or "").splitlines()
    for index, line in enumerate(lines):
        match = _AGREGAR_LINE_RE.match(line)
        if not match:
            continue
        field = _AGREGAR_KEYS.get(_fold_key(match.group(1)))
        if field is None or field in values:
            continue
        if field == "description":
            rest = [match.group(2)] + lines[index + 1:]
            values[field] = "\n".join(rest).strip()
            break
        values[field] = match.group(2).strip()

    for field, label in _AGREGAR_REQUIRED:
        if not values.get(field, "").strip():
            raise ManualEntryError(field, f"falta el campo {label}")
    return ManualJobInput(
        company=values["company"],
        role_title=values["role_title"],
        description=values["description"],
        url=values.get("url", ""),
        brand_color=values.get("brand_color", ""),
    )


def format_agregar_message(job: ManualJobInput) -> str:
    """Inverse of ``parse_agregar_text``; ``Descripcion`` is always last."""
    lines = [f"Empresa: {job.company}", f"Rol: {job.role_title}"]
    if job.url:
        lines.append(f"URL: {job.url}")
    if job.brand_color:
        lines.append(f"Color: {job.brand_color}")
    lines.append(f"Descripcion: {job.description}")
    return "\n".join(lines)


def telegram_available() -> bool:
    try:
        import telegram  # noqa: F401
        import telegram.ext  # noqa: F401
    except ImportError:
        return False
    return True


def default_application_factory(token: str) -> Any:
    """Build a real python-telegram-bot Application (lazy import)."""
    from telegram.ext import Application

    return Application.builder().token(token).build()


class _RedactingBot:
    """Delegates to a bot, redacting secrets from outgoing message text and captions."""

    def __init__(self, bot: Any) -> None:
        self._bot = bot

    def __getattr__(self, name: str) -> Any:
        return getattr(self._bot, name)

    async def send_message(self, *args: Any, **kwargs: Any) -> Any:
        if isinstance(kwargs.get("text"), str):
            kwargs["text"] = redact_secrets(kwargs["text"])
        return await self._bot.send_message(*args, **kwargs)

    async def send_photo(self, *args: Any, **kwargs: Any) -> Any:
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = redact_secrets(kwargs["caption"])
        return await self._bot.send_photo(*args, **kwargs)

    async def send_document(self, *args: Any, **kwargs: Any) -> Any:
        if isinstance(kwargs.get("caption"), str):
            kwargs["caption"] = redact_secrets(kwargs["caption"])
        return await self._bot.send_document(*args, **kwargs)


def _redacting(bot: Any) -> Any:
    return bot if bot is None or isinstance(bot, _RedactingBot) else _RedactingBot(bot)
def _bot_from(context_or_bot: Any) -> Any:
    """Redacting bot from a CallbackContext or a bot.
    A bot is never unwrapped: ``telegram.Bot.bot`` is the bot's own ``User``, whose
    ``send_message`` shortcut rejects ``chat_id`` (TypeError on every send).
    """
    if hasattr(context_or_bot, "send_message"):
        return _redacting(context_or_bot)
    return _redacting(getattr(context_or_bot, "bot", context_or_bot))


class TelegramControlPlane:
    """Commands, inline-button callbacks and card senders, restricted to one chat."""

    def __init__(
        self,
        db: Any,
        brain: Any,
        cv_master: Dict[str, Any],
        config: Any,
        token: str,
        allowed_chat_id: str,
        application_factory: Optional[Callable[[str], Any]] = None,
        run_tailor: Optional[Callable[[], Awaitable[Any]]] = None,
        run_one_tailor: Optional[Callable[[int], Awaitable[Any]]] = None,
    ) -> None:
        self.db = db
        self.brain = brain
        self.cv_master = cv_master
        self.config = config
        self._token = (token or "").strip()
        self.allowed_chat_id = str(allowed_chat_id or "").strip()
        self._application_factory = application_factory or default_application_factory
        self.application: Any = None
        self._run_tailor = run_tailor
        self._background_tasks: set = set()
        self._run_one_tailor = run_one_tailor
        self._generations: Dict[int, _Generation] = {}
        self._tailor_lock: Optional[asyncio.Lock] = None
        self._last_failure_at: Dict[int, float] = {}
        cooldown = getattr(config, "generation_cooldown_seconds", DEFAULT_GENERATION_COOLDOWN_SECONDS)
        self._cooldown_seconds: int = (
            cooldown if isinstance(cooldown, int) and not isinstance(cooldown, bool) and cooldown >= 0
            else DEFAULT_GENERATION_COOLDOWN_SECONDS
        )

    def set_run_one_tailor(self, run_one_tailor: Optional[Callable[[int], Awaitable[Any]]]) -> None:
        """Late-bind the single-application Tailor trigger."""
        self._run_one_tailor = run_one_tailor

    def set_tailor_lock(self, lock: Optional[asyncio.Lock]) -> None:
        """Share the Tailor_Lock so the Progress_Notice can say the request is queued.

        Only read (``locked()``); acquiring it stays in the ``run_one_tailor`` wrapper.
        """
        self._tailor_lock = lock

    def set_run_tailor(self, run_tailor: Optional[Callable[[], Awaitable[Any]]]) -> None:
        """Late-bind the Tailor trigger (the scheduler exists after the plane)."""
        self._run_tailor = run_tailor

    def __repr__(self) -> str:  # never expose the token
        return "TelegramControlPlane(allowed_chat_id=%r)" % self.allowed_chat_id

    # -- authorisation -----------------------------------------------------
    def _is_authorized(self, chat_id: Any) -> bool:
        """Only the configured chat is served. An empty configuration denies everyone."""
        if not self.allowed_chat_id or chat_id is None:
            return False
        return str(chat_id) == self.allowed_chat_id

    @staticmethod
    def _chat_id_of(update: Any) -> Any:
        chat = getattr(update, "effective_chat", None)
        return getattr(chat, "id", None)

    # -- commands ----------------------------------------------------------
    async def cmd_status(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        report = build_status_report(self.db) + health.worker_status_text(self.db)
        await update.message.reply_text(report, parse_mode=MARKDOWN)

    async def cmd_revisar(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        drafts = self.db.get_by_status("drafted", limit=5)
        if not drafts:
            await update.message.reply_text("No hay borradores en estado `drafted` para revisar.")
            return
        for item in drafts:
            await self.send_draft_card(context, self._chat_id_of(update), item)

    async def cmd_entrevistas(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        prepped = self.db.get_by_status("prep_ready", limit=5)
        if not prepped:
            await update.message.reply_text("No hay dossiers de entrevista listos todavía.")
            return
        for item in prepped:
            dossier_name = Path(item["prep_report_path"]).name if item.get("prep_report_path") else "N/A"
            msg = (
                f"*ENTREVISTA & DOSSIER LISTO #{item['id']}*\n"
                f"*Puesto:* {item['role_title']}\n"
                f"*Empresa:* {item['company']}\n"
                f"*Borrador Gmail:* `{item.get('gmail_draft_id') or 'Revisar Drafts'}`\n"
                f"*Dossier Prep:* `{dossier_name}`\n"
                f"*Notas:* {item.get('notes') or 'Sin notas'}"
            )
            await update.message.reply_text(msg, parse_mode=MARKDOWN)

    async def cmd_postulaciones(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        rows = self.db.get_applied_applications()
        if not rows:
            await update.message.reply_text("Todavía no registraste postulaciones enviadas.")
            return
        shown = rows[:APPLIED_LIMIT]
        text = f"Postulaciones enviadas ({len(rows)}):\nFecha | Empresa | Rol\n" + "\n".join(
            format_applied_lines(shown)
        )
        if len(rows) > len(shown):
            text += f"\n... y {len(rows) - len(shown)} más (usá la CLI: --mode applied)"
        await update.message.reply_text(text)

    async def cmd_postular(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        ready_items = self.db.get_by_status("ready_to_submit", limit=5)
        if not ready_items:
            await update.message.reply_text(
                "No hay formularios en estado `ready_to_submit` esperando confirmación."
            )
            return
        for item in ready_items:
            await self.send_ready_to_submit_card(context, self._chat_id_of(update), item)

    async def cmd_manual(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        items = self.db.get_by_status("needs_human", limit=10)
        if not items:
            await update.message.reply_text("No hay postulaciones en `needs_human` para hacer a mano.")
            return
        for item in items:
            await self.send_manual_apply_card(context, self._chat_id_of(update), item)

    async def cmd_start(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        await update.message.reply_text(build_start_help())

    async def cmd_regenerar(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        message = getattr(update, "message", None)
        text = (getattr(message, "text", "") or "").strip()
        if text.startswith("/"):
            pieces = text.split(None, 1)
            text = pieces[1] if len(pieces) > 1 else ""
        match = re.fullmatch(r"([0-9]+)(?:\s+(.+))?", text.strip(), flags=re.DOTALL)
        chat_id = self._chat_id_of(update)
        if match is None:
            await self._reply(context.bot, chat_id, REGENERAR_USAGE, message)
            return
        feedback = (match.group(2) or "").strip()
        if len(feedback) > MAX_FEEDBACK_CHARS:
            await self._reply(
                context.bot, chat_id,
                f"Los comentarios tienen {len(feedback)} caracteres; el máximo es {MAX_FEEDBACK_CHARS}. "
                "Acortalos y volvé a enviar el comando.",
                message,
            )
            return
        await self.request_documents(
            context, chat_id, int(match.group(1)), message,
            source="regenerar", regenerate=True, feedback=feedback,
        )

    async def cmd_reintentar(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        message = update.message
        raw_text = getattr(message, "text", None) or ""
        parts = raw_text.split()
        args = parts[1:] if parts and parts[0].startswith("/") else parts
        if len(args) != 1 or not re.fullmatch(r"[0-9]+", args[0]):
            await self._reply(context.bot, self._chat_id_of(update), REINTENTAR_USAGE, message)
            return
        await self.request_documents(
            context, self._chat_id_of(update), int(args[0]), message, source="reintentar"
        )

    async def cmd_agregar(self, update: Any, context: Any) -> None:
        if not self._is_authorized(self._chat_id_of(update)):
            return
        message = update.message
        raw_text = getattr(message, "text", None) or ""
        # Drop the command token ("/agregar" or "/agregar@botname"), keep the rest.
        parts = raw_text.split(None, 1)
        body = parts[1] if parts and parts[0].startswith("/") and len(parts) > 1 else (
            "" if parts and parts[0].startswith("/") else raw_text
        )
        if not body.strip():
            await message.reply_text(AGREGAR_HELP)
            return
        try:
            job = parse_agregar_text(body)
            result = await asyncio.to_thread(add_manual_job, self.db, job)
        except ManualEntryError as exc:
            await message.reply_text(f"{exc.reason} ({exc.field})\n\n{AGREGAR_HELP}")
            return
        if not result.created:
            await message.reply_text(
                f"Duplicada: ya existe la postulación #{result.app_id} "
                f"(estado {result.existing_status}). No se creó nada."
            )
            return
        await message.reply_text(f"Postulación #{result.app_id} creada (estado found).")
        if self._run_tailor is not None:
            task = asyncio.ensure_future(self._run_tailor_safely())
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

    async def _run_tailor_safely(self) -> None:
        try:
            await self._run_tailor()
        except Exception as exc:
            logger.warning("Tailor run after /agregar failed: %s", type(exc).__name__)

    # -- cards -------------------------------------------------------------
    async def send_ready_to_submit_card(self, context_or_bot: Any, chat_id: Any, item: Dict[str, Any]) -> None:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        bot = _bot_from(context_or_bot)
        stored_shot = item.get("screenshot_path") or ""
        shot_path = artifact_path(stored_shot) if stored_shot else Path("")
        caption = (
            f"*CAJA NARANJA 2 — REVISIÓN PRE-ENVÍO #{item['id']}*\n"
            f"*Puesto:* {_md(item['role_title'])}\n"
            f"*Empresa:* {_md(item['company'])}\n"
            f"*URL:* {_md(item.get('url') or 'N/A')}\n"
            f"*Detalle:* {_md(item.get('notes') or 'Formulario completado y pausado.')}\n\n"
            f"*Pasos para postular (el sistema NO envía por vos):*\n"
            f"1. Tocá \"Ver CV y Carta\" para recibir los archivos.\n"
            f"2. Abrí la URL de arriba.\n"
            f"3. Adjuntá el CV y pegá o adjuntá la carta de presentación.\n"
            f"4. Revisá la captura y enviá el formulario vos.\n"
            f"5. Volvé acá y tocá \"OK Final\" para registrar `applied`."
        )
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Ver CV y Carta", callback_data=encode_viewdocs(item["id"]))],
                [
                    InlineKeyboardButton("OK Final — Ya la envié (applied)", callback_data=f"submit_ok:{item['id']}"),
                    InlineKeyboardButton("Revisar Manual (needs_human)", callback_data=f"hold:{item['id']}"),
                ],
            ]
        )
        if item.get("screenshot_path") and shot_path.is_file() and shot_path.suffix.lower() == ".png":
            with open(shot_path, "rb") as img:
                await bot.send_photo(
                    chat_id=chat_id, photo=img, caption=caption,
                    parse_mode=MARKDOWN, reply_markup=keyboard,
                )
        else:
            await bot.send_message(
                chat_id=chat_id, text=caption, parse_mode=MARKDOWN, reply_markup=keyboard
            )

    async def send_manual_apply_card(self, context_or_bot: Any, chat_id: Any, item: Dict[str, Any]) -> None:
        """Fallback when Apply could not run (LLM error, CAPTCHA, login...): apply by hand."""
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        bot = _bot_from(context_or_bot)
        text = (
            f"*POSTULACIÓN MANUAL #{item['id']}*\n"
            f"*Puesto:* {_md(item.get('role_title'))}\n"
            f"*Empresa:* {_md(item.get('company'))}\n"
            f"*URL:* {_md(item.get('url') or 'N/A')}\n"
            f"*Motivo:* {_md(item.get('notes') or 'Apply no pudo continuar.')}\n\n"
            f"*Pasos:*\n"
            f"1. Tocá \"Ver CV y Carta\" para recibir los archivos.\n"
            f"2. Abrí la URL y completá el formulario.\n"
            f"3. Adjuntá el CV y la carta de presentación.\n"
            f"4. Enviá la postulación vos.\n"
            f"5. Volvé acá y tocá \"Ya la envié\"."
        )
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Ver CV y Carta", callback_data=encode_viewdocs(item["id"]))],
                [
                    InlineKeyboardButton("Ya la envié (applied)", callback_data=f"manual_ok:{item['id']}"),
                    InlineKeyboardButton("Descartar", callback_data=f"discard:{item['id']}"),
                ],
            ]
        )
        await bot.send_message(chat_id=chat_id, text=text, parse_mode=MARKDOWN, reply_markup=keyboard)

    async def send_draft_card(self, context_or_bot: Any, chat_id: Any, item: Dict[str, Any]) -> None:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        reasons = json.loads(item.get("scout_reasons_json") or "[]") or []
        tailor_data = json.loads(item.get("tailor_json") or "{}")
        if item.get("scout_score") is None:
            origin_txt = "(Origen: manual)"
        else:
            origin_txt = f"(Score: {item.get('scout_score')}/100)"
        gaps = tailor_data.get("fit_analysis", {}).get("gaps", [])
        reasons_txt = "\n".join(f"  - {r}" for r in reasons[:3])
        gaps_txt = "\n".join(f"  - {g.get('requirement')}" for g in gaps) or "  Ninguno"
        pdf_name = artifact_path(item["pdf_path"]).name if item.get("pdf_path") else "N/A"
        text = (
            f"*BORRADOR #{item['id']}* {origin_txt}\n"
            f"*Puesto:* {_md(item['role_title'])}\n"
            f"*Empresa:* {_md(item['company'])}\n"
            f"*URL:* {_md(item.get('url') or 'N/A')}\n\n"
            f"*Por qué encaja:*\n{reasons_txt}\n\n"
            f"*Gaps honestos detectados:*\n{gaps_txt}\n\n"
            f"Archivo generado: `{pdf_name}`"
        )
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Aprobar CV (-> approved)", callback_data=f"approve:{item['id']}"),
                    InlineKeyboardButton("Descartar", callback_data=f"discard:{item['id']}"),
                ],
                [
                    InlineKeyboardButton("Ver CV y Carta", callback_data=encode_viewdocs(item["id"])),
                ],
            ]
        )
        bot = _bot_from(context_or_bot)
        await bot.send_message(chat_id=chat_id, text=text, parse_mode=MARKDOWN, reply_markup=keyboard)

    async def send_text(self, text: str) -> None:
        """Send a Markdown message to the allowed chat."""
        bot = self._bot()
        if bot is None or not self.allowed_chat_id:
            logger.warning("Telegram message dropped: bot not available")
            return
        await bot.send_message(chat_id=int(self.allowed_chat_id), text=text, parse_mode=MARKDOWN)

    def _bot(self) -> Any:
        return _redacting(getattr(self.application, "bot", None))

    # -- documents on demand ----------------------------------------------
    @staticmethod
    def _is_reply_target_missing(exc: BaseException) -> bool:
        """True when Telegram rejected a send because the replied-to message is gone."""
        if type(exc).__name__ != "BadRequest":
            return False
        text = str(exc).lower()
        return "repl" in text and "not found" in text

    async def _send_replying(
        self, send: Callable[..., Awaitable[Any]], request_message: Any, **kwargs: Any
    ) -> Any:
        """Call a bot send method as a reply to ``request_message``.

        Falls back to the same call without ``reply_to_message_id`` (and logs a
        warning) when Telegram reports the replied-to message as missing.
        """
        message_id = getattr(request_message, "message_id", None)
        if message_id is None:
            return await send(**kwargs)
        try:
            return await send(reply_to_message_id=message_id, **kwargs)
        except Exception as exc:
            if not self._is_reply_target_missing(exc):
                raise
            logger.warning("El mensaje original ya no existe; se envía sin responder a él")
            document = kwargs.get("document")
            if hasattr(document, "seek"):
                document.seek(0)
            return await send(**kwargs)

    async def _reply_to(self, bot: Any, chat_id: Any, request_message: Any, text: str) -> None:
        """Plain-text reply linked to the Request_Message (Requirement 4)."""
        await self._send_replying(bot.send_message, request_message, chat_id=chat_id, text=text)

    async def _reply(self, bot: Any, chat_id: Any, text: str, request_message: Any = None) -> None:
        """Plain-text message through the (redacting) bot; never raises."""
        try:
            await self._reply_to(bot, chat_id, request_message, text)
        except Exception as exc:
            logger.warning("No se pudo enviar el aviso: %s", type(exc).__name__)

    def _generation_state(self, app_id: int) -> str:
        """``"running"`` (in flight or queued), ``"cooldown"`` or ``"none"``."""
        if app_id in self._generations:
            return "running"
        if self._remaining_cooldown_seconds(app_id) > 0:
            return "cooldown"
        return "none"

    def _remaining_cooldown_seconds(self, app_id: int) -> int:
        """Seconds left of the cooldown after the last failure (0 when none applies)."""
        failed_at = self._last_failure_at.get(app_id)
        if failed_at is None:
            return 0
        remaining = self._cooldown_seconds - (time.monotonic() - failed_at)
        return max(0, math.ceil(remaining))

    @staticmethod
    def _has_documents(item: Dict[str, Any]) -> bool:
        """Documents exist in the database: a stored CV path or a cover letter."""
        if item.get("pdf_path"):
            return True
        try:
            data = json.loads(item.get("tailor_json") or "{}")
        except (ValueError, TypeError):
            return False
        letter = data.get("cover_letter") if isinstance(data, dict) else None
        return isinstance(letter, str) and bool(letter.strip())

    async def request_documents(
        self, context_or_bot: Any, chat_id: Any, app_id: int, request_message: Any,
        source: str = "viewdocs", regenerate: bool = False, feedback: str = "",
    ) -> None:
        """Shared entry point for the ``viewdocs`` button, ``/reintentar`` and ``/regenerar``.

        With ``regenerate`` existing documents are not resent: they are replaced by a new generation.
        """
        bot = _bot_from(context_or_bot)
        item = self.db.get_by_id(app_id)
        logger.info(
            "Solicitud de documentos #%s (origen: %s, chat: %s, estado: %s)",
            app_id, source, chat_id, item.get("status") if item else "no_encontrada",
        )
        if not item:
            logger.info("Documentos #%s: decisión no_encontrada", app_id)
            await self._reply(bot, chat_id, f"No encontré la postulación #{app_id}.", request_message)
            return
        if self._has_documents(item) and not regenerate:
            logger.info("Documentos #%s: decisión enviar_existentes", app_id)
            await self.send_documents(context_or_bot, chat_id, app_id, request_message)
            return
        if self._run_one_tailor is None:
            logger.info("Documentos #%s: decisión generación_no_disponible", app_id)
            await self._reply(bot, chat_id, _NOT_AVAILABLE_TEXT, request_message)
            return
        status = item.get("status")
        allowed_statuses = DRAFT_STAGE_STATUSES + ("drafted",) if regenerate else DRAFT_STAGE_STATUSES
        if status not in allowed_statuses:
            logger.info("Documentos #%s: decisión estado_no_permitido (%s)", app_id, status)
            await self._reply(
                bot, chat_id,
                f"El estado actual de la postulación #{app_id} ({status}) no permite "
                f"generar el CV y la carta.",
                request_message,
            )
            return
        if app_id in self._generations:
            logger.info("Documentos #%s: decisión en_progreso", app_id)
            await self._reply(
                bot, chat_id,
                f"Ya hay una generación en curso para la postulación #{app_id}. Esperá a que termine.",
                request_message,
            )
            return
        remaining = self._remaining_cooldown_seconds(app_id)
        if remaining > 0:
            minutes = math.ceil(remaining / 60)
            logger.info("Documentos #%s: decisión cooldown (%ss restantes)", app_id, remaining)
            await self._reply(
                bot, chat_id,
                f"La última generación de la postulación #{app_id} falló. "
                f"Volvé a intentarlo en {minutes} min.",
                request_message,
            )
            return
        # No await between the in-progress check above and the registration below.
        task = asyncio.ensure_future(
            self._generate_in_background(bot, chat_id, app_id, request_message, regenerate, feedback)
        )
        self._generations[app_id] = _Generation(task=task, started_at=time.monotonic())
        task.add_done_callback(lambda t, a=app_id: self._release_generation(a, t))
        logger.info("Documentos #%s: decisión iniciar_generación", app_id)

    def _release_generation(self, app_id: int, task: Any) -> None:
        current = self._generations.get(app_id)
        if current is not None and current.task is task:
            del self._generations[app_id]

    async def _generate_in_background(
        self, bot: Any, chat_id: Any, app_id: int, request_message: Any,
        regenerate: bool = False, feedback: str = "",
    ) -> None:
        """Background generation: notice, run, then send the Documents or report the failure.

        Never raises: every exception is logged at ERROR (stack trace redacted) and
        reported as an internal error. The in-progress mark is released in ``finally``.
        Neither CV text, cover letter text nor secrets are logged.
        """
        started = time.monotonic()
        try:
            try:
                lock = self._tailor_lock
                queued = lock is not None and lock.locked()
                await self._reply(
                    bot, chat_id,
                    _QUEUED_TEXT.format(app_id=app_id) if queued else _PROGRESS_TEXT.format(app_id=app_id),
                    request_message,
                )
                if regenerate and feedback:
                    result = await self._run_one_tailor(app_id, regenerate=True, feedback=feedback)
                elif regenerate:
                    result = await self._run_one_tailor(app_id, regenerate=True)
                else:
                    result = await self._run_one_tailor(app_id)
                elapsed = time.monotonic() - started
                if getattr(result, "success", False):
                    self._last_failure_at.pop(app_id, None)
                    logger.info(
                        "Documentos #%s: generación exitosa (%.1f s)", app_id, elapsed
                    )
                    await self.send_documents(bot, chat_id, app_id, request_message)
                    return
                kind = getattr(result, "failure_kind", "") or "exception"
                reason = getattr(result, "failure_reason", "") or ""
                if kind not in _NON_FAILURE_KINDS:
                    self._last_failure_at[app_id] = time.monotonic()
                if kind == "state_transition_rejected":
                    logger.error(
                        "Documentos #%s: transición de estado rechazada: %s",
                        app_id, redact_secrets(reason),
                    )
                logger.info(
                    "Documentos #%s: generación fallida (%s): %s (%.1f s)",
                    app_id, kind, redact_secrets(reason), elapsed,
                )
                violations = tuple(getattr(result, "violations", ()) or ())
                await self._reply(
                    bot, chat_id, self._failure_text(app_id, kind, reason, violations), request_message
                )
            except Exception:
                elapsed = time.monotonic() - started
                self._last_failure_at[app_id] = time.monotonic()
                logger.error(
                    "Documentos #%s: error inesperado en la generación (%.1f s)\n%s",
                    app_id, elapsed, redact_secrets(traceback.format_exc()),
                )
                logger.info(
                    "Documentos #%s: generación fallida (exception) (%.1f s)", app_id, elapsed
                )
                await self._reply(bot, chat_id, _INTERNAL_ERROR_TEXT.format(app_id=app_id), request_message)
        except Exception:
            # The reply itself failed; _reply never raises, so this is a last resort.
            logger.error(
                "Documentos #%s: fallo al reportar el resultado\n%s",
                app_id, redact_secrets(traceback.format_exc()),
            )
        finally:
            current = self._generations.get(app_id)
            if current is not None and current.task is asyncio.current_task():
                del self._generations[app_id]

    @staticmethod
    def _failure_text(app_id: int, kind: str, reason: str, violations: tuple) -> str:
        """User-facing reply for a failed generation (Requirement 8)."""
        if kind == "quota":
            return (
                f"No se generaron el CV y la carta de la postulación #{app_id}: "
                f"la cuota gratuita de Gemini está agotada. Probá de nuevo más tarde."
            )
        if kind == "veto":
            phrases = "\n".join(f"- {p}" for p in violations) or "- (sin detalle)"
            return (
                f"No se generaron el CV y la carta de la postulación #{app_id}: "
                f"el texto generado fue rechazado por contener frases vetadas:\n{phrases}"
            )
        if kind == "not_found":
            return f"No encontré la postulación #{app_id}."
        if kind == "status_not_allowed":
            return (
                f"El estado actual de la postulación #{app_id} no permite generar el CV y la carta."
            )
        if kind == "cascade_exhausted":
            detail = redact_secrets(reason) if reason else "ningún modelo devolvió un resultado"
            return (
                f"No se generaron el CV y la carta de la postulación #{app_id}. "
                f"Motivo: {detail}"
            )
        return _INTERNAL_ERROR_TEXT.format(app_id=app_id)

    async def send_documents(
        self, context_or_bot: Any, chat_id: Any, app_id: int, request_message: Any = None
    ) -> None:
        """Send the tailored CV, then the cover letter, for one application."""
        bot = _bot_from(context_or_bot)
        item = self.db.get_by_id(app_id)
        if not item:
            await self._reply(bot, chat_id, f"No encontré la postulación #{app_id}.", request_message)
            return
        for step in (self._send_cv, self._send_cover_letter):
            try:
                await step(bot, chat_id, item, request_message)
            except Exception as exc:
                logger.warning("Fallo enviando documentos #%s: %s", app_id, type(exc).__name__)
                await self._reply(bot, chat_id, "No pude enviar uno de los archivos.", request_message)

    @staticmethod
    def _caption(kind: str, item: Dict[str, Any], note: str = "") -> str:
        text = f"{kind} #{item.get('id')} - {item.get('role_title')} - {item.get('company')}"
        return f"{text}\n{note}" if note else text

    async def _send_cv(
        self, bot: Any, chat_id: Any, item: Dict[str, Any], request_message: Any = None
    ) -> None:
        app_id = item.get("id")
        stored = item.get("pdf_path")
        path = artifact_path(stored) if stored else None
        if path is None:
            await self._reply(
                bot, chat_id, f"El CV #{app_id} todavía no fue generado.", request_message
            )
            return
        if not path.is_file():
            # Documents recorded in the database but the file is missing from storage.
            await self._reply(
                bot, chat_id,
                f"El archivo del CV #{app_id} no está disponible (puede que aún no se haya subido).",
                request_message,
            )
            return
        if path.stat().st_size > TELEGRAM_MAX_UPLOAD_BYTES:
            await self._reply(
                bot, chat_id, f"El CV #{app_id} es demasiado grande para enviarlo.", request_message
            )
            return
        note = "" if path.suffix.lower() == ".pdf" else "PDF no disponible: se envía la versión HTML."
        try:
            with open(path, "rb") as fh:
                await self._send_replying(
                    bot.send_document, request_message,
                    chat_id=chat_id, document=fh, filename=path.name,
                    caption=self._caption("CV", item, note),
                )
            logger.info("Documentos #%s: documento enviado (cv)", app_id)
        except Exception as exc:
            logger.warning("Fallo al subir el CV #%s: %s", app_id, type(exc).__name__)
            await self._reply(bot, chat_id, f"No pude enviar el CV #{app_id}.", request_message)

    async def _send_cover_letter(
        self, bot: Any, chat_id: Any, item: Dict[str, Any], request_message: Any = None
    ) -> None:
        app_id = item.get("id")
        try:
            data = json.loads(item.get("tailor_json") or "{}")
            text = data.get("cover_letter") if isinstance(data, dict) else None
            lang = data.get("document_language") if isinstance(data, dict) else None
        except (ValueError, TypeError):
            text = None
            lang = None
        if not isinstance(text, str) or not text.strip():
            await self._reply(
                bot, chat_id, f"No hay carta de presentación disponible para #{app_id}.", request_message
            )
            return
        caption = self._caption("Carta de presentación", item)
        path = ensure_cover_letter_pdf(
            app_id, item.get("company") or "", item.get("role_title") or "", text,
            lang=lang or "es",
        )
        try:
            if path is not None:
                if path.stat().st_size > TELEGRAM_MAX_UPLOAD_BYTES:
                    await self._reply(
                        bot, chat_id, f"La carta #{app_id} es demasiado grande para enviarla.",
                        request_message,
                    )
                    return
                with open(path, "rb") as fh:
                    await self._send_replying(
                        bot.send_document, request_message,
                        chat_id=chat_id, document=fh, filename=path.name, caption=caption,
                    )
            else:
                buf = io.BytesIO(text.encode("utf-8"))
                buf.name = f"Carta_{app_id}.txt"
                await self._send_replying(
                    bot.send_document, request_message,
                    chat_id=chat_id, document=buf, filename=buf.name, caption=caption,
                )
            logger.info("Documentos #%s: documento enviado (carta)", app_id)
        except Exception as exc:
            logger.warning("Fallo al subir la carta #%s: %s", app_id, type(exc).__name__)
            await self._reply(bot, chat_id, f"No pude enviar la carta #{app_id}.", request_message)

    # -- callbacks ---------------------------------------------------------
    # action -> (new status, DB note, text appended to the card)
    _ACTIONS: Dict[str, tuple] = {
        "approve": (
            "approved", "Aprobado por humano vía Telegram (Caja Naranja 1).",
            "*DECISIÓN HUMANA:* APROBADO (`approved`). Listo para Apply.",
        ),
        "discard": (
            "discarded", "Descartado por humano vía Telegram.",
            "*DECISIÓN HUMANA:* DESCARTADO (`discarded`).",
        ),
        "submit_ok": (
            "applied", "Envío final autorizado por humano vía Telegram (Caja Naranja 2).",
            "*CAJA NARANJA 2:* ENVÍO CONFIRMADO (`applied`).",
        ),
        "manual_ok": (
            "applied", "Postulación manual confirmada por humano vía Telegram.",
            "*POSTULACIÓN MANUAL CONFIRMADA* (`applied`).",
        ),
        "hold": (
            "needs_human", "Pausado por humano para revisión manual en navegador.",
            "*PAUSADO:* Marcado como `needs_human`.",
        ),
    }

    async def handle_callback(self, update: Any, context: Any) -> None:
        query = update.callback_query
        message = getattr(query, "message", None)
        chat_id = getattr(message, "chat_id", None)
        if not self._is_authorized(chat_id):
            await query.answer("No autorizado.", show_alert=True)
            return
        await query.answer()
        try:
            action, app_id = parse_callback(query.data)
            if action != "viewdocs":
                new_status, note, suffix = self._ACTIONS[action]
        except (ValueError, KeyError):
            logger.warning("Ignoring malformed callback data")
            return
        if action == "viewdocs":
            await self.request_documents(context, chat_id, app_id, message, source="viewdocs")
            return

        try:
            changed = self.db.update_status(app_id, new_status, note)
        except StateTransitionError as exc:
            logger.warning("Blocked transition from Telegram button %s #%s: %s", action, app_id, exc)
            await message.reply_text(
                f"No se pudo aplicar la acción sobre #{app_id}: la transición a `{new_status}` "
                f"no está permitida desde el estado actual."
            )
            return
        if not changed:
            await message.reply_text(f"No encontré la postulación #{app_id}.")
            return

        # The message's plain text lost its formatting markers, so re-sending it as
        # legacy Markdown breaks on "_", "*", etc. Rebuild it as escaped MarkdownV2.
        if getattr(message, "caption", None):
            base_txt = getattr(message, "caption_markdown_v2", None) or _md_v2(message.caption)
        else:
            base_txt = getattr(message, "text_markdown_v2", None) or _md_v2(getattr(message, "text", None) or "")
        text = f"{base_txt}\n\n{_md_v2(suffix)}"
        if getattr(message, "caption", None):
            await query.edit_message_caption(caption=text, parse_mode="MarkdownV2")
        else:
            await query.edit_message_text(text=text, parse_mode="MarkdownV2")

    # -- application lifecycle --------------------------------------------
    def build_application(self) -> Any:
        """Create the Application and register handlers (None without token/library)."""
        if not self._token:
            return None
        try:
            from telegram.ext import CallbackQueryHandler, CommandHandler
        except ImportError:
            logger.warning("python-telegram-bot is not installed; Telegram control plane disabled")
            return None
        app = self._application_factory(self._token)
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("revisar", self.cmd_revisar))
        app.add_handler(CommandHandler("postular", self.cmd_postular))
        app.add_handler(CommandHandler("manual", self.cmd_manual))
        app.add_handler(CommandHandler("entrevistas", self.cmd_entrevistas))
        app.add_handler(CommandHandler("agregar", self.cmd_agregar))
        app.add_handler(CommandHandler("postulaciones", self.cmd_postulaciones))
        app.add_handler(CommandHandler("reintentar", self.cmd_reintentar))
        app.add_handler(CommandHandler("regenerar", self.cmd_regenerar))
        app.add_handler(CallbackQueryHandler(self.handle_callback))
        self.application = app
        return app

    async def start(self) -> bool:
        """Initialise the application and start polling. Returns False if unavailable."""
        app = self.application or self.build_application()
        if app is None:
            return False
        await app.initialize()
        await app.start()
        await self._publish_command_menu(app)
        await self._start_polling_with_backoff(app)
        logger.info("Telegram bot polling started")
        return True

    async def _publish_command_menu(self, app: Any) -> None:
        """Register the command menu with Telegram; a failure only logs a warning."""
        set_commands = getattr(getattr(app, "bot", None), "set_my_commands", None)
        if set_commands is None:
            return
        try:
            await set_commands([(name, description) for name, description in BOT_COMMANDS])
        except Exception as exc:
            logger.warning("No se pudo publicar el menú de comandos: %s", type(exc).__name__)

    @staticmethod
    def _is_conflict(exc: BaseException) -> bool:
        try:
            from telegram.error import Conflict
        except ImportError:
            return False
        return isinstance(exc, Conflict)

    async def _start_polling_with_backoff(self, app: Any, sleep: Optional[Callable[[float], Any]] = None) -> None:
        """Start polling; on a Conflict (another instance polling) log and retry with backoff."""
        sleep = sleep or asyncio.sleep
        attempt = 0
        while True:
            try:
                await app.updater.start_polling(error_callback=self._on_polling_error)
                return
            except Exception as exc:
                if not self._is_conflict(exc):
                    raise
                delay = backoff_delay(attempt, base=2, cap=300)
                logger.warning(
                    "Telegram polling conflict (another instance is polling); retrying in %.0fs (attempt %d)",
                    delay, attempt + 1,
                )
                attempt += 1
                await sleep(delay)

    def _on_polling_error(self, exc: BaseException) -> None:
        """Updater error callback: log conflicts without crashing; PTB keeps retrying."""
        if self._is_conflict(exc):
            logger.warning("Telegram polling conflict: another instance is polling this bot token")
        else:
            logger.warning("Telegram polling error: %s", type(exc).__name__)

    async def stop(self) -> None:
        """Stop polling and shut down; each step is attempted even if one fails."""
        app = self.application
        if app is None:
            return
        for label, step in (
            ("updater.stop", lambda: app.updater.stop()),
            ("application.stop", lambda: app.stop()),
            ("application.shutdown", lambda: app.shutdown()),
        ):
            try:
                await step()
            except Exception as exc:
                logger.warning("Telegram shutdown step %s failed: %s", label, type(exc).__name__)
        logger.info("Telegram bot stopped")


class TelegramNotifier(Notifier):
    """Sends agent alerts to the allowed chat through a (late-bound) control plane."""

    def __init__(self, plane: Optional[TelegramControlPlane] = None) -> None:
        self.plane = plane

    def bind(self, plane: TelegramControlPlane) -> None:
        self.plane = plane

    def _target(self) -> Optional[tuple]:
        plane = self.plane
        if plane is None or plane._bot() is None or not plane.allowed_chat_id:
            logger.warning("Telegram notification dropped: bot not running")
            return None
        return plane, plane._bot(), int(plane.allowed_chat_id)

    async def draft_ready(self, item: Dict[str, Any]) -> None:
        t = self._target()
        if t:
            await t[0].send_draft_card(t[1], t[2], item)

    async def ready_to_submit(self, item: Dict[str, Any]) -> None:
        t = self._target()
        if t:
            await t[0].send_ready_to_submit_card(t[1], t[2], item)

    async def apply_blocked(self, item: Dict[str, Any]) -> None:
        t = self._target()
        if t:
            await t[0].send_manual_apply_card(t[1], t[2], item)

    async def interview_prepped(self, item: Dict[str, Any]) -> None:
        t = self._target()
        if t:
            dossier = Path(item["prep_report_path"]).name if item.get("prep_report_path") else "N/A"
            await t[1].send_message(
                chat_id=t[2],
                text=(
                    f"*ENTREVISTA DETECTADA & DOSSIER LISTO #{item['id']}*\n"
                    f"Empresa: *{item['company']}* ({item['role_title']})\n"
                    f"Ya creé un borrador en tu Gmail Drafts con 3 horarios libres de tu Calendar.\n"
                    f"Dossier guardado: `{dossier}`"
                ),
                parse_mode=MARKDOWN,
            )

    async def inbox_alert(self, item: Dict[str, Any]) -> None:
        t = self._target()
        if t:
            await t[1].send_message(
                chat_id=t[2],
                text=f"*ALERTA INBOX #{item['id']} ({item['company']}):* {item.get('notes')}",
                parse_mode=MARKDOWN,
            )

    async def status_report(self, text: str) -> None:
        t = self._target()
        if t:
            await t[1].send_message(chat_id=t[2], text=text, parse_mode=MARKDOWN)
