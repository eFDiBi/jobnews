"""GoogleWorkspaceBridge; Gmail read/draft, Calendar free/busy."""

import base64
import logging
import os
import re
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.exceptions import RefreshError
    from googleapiclient.discovery import build

    GOOGLE_WORKSPACE_AVAILABLE = True
except ImportError:
    GOOGLE_WORKSPACE_AVAILABLE = False

    class RefreshError(Exception):  # type: ignore[no-redef]
        """Placeholder so ``except RefreshError`` works without google-auth."""

    logger.warning(
        "Librerías de Google API no instaladas. Inbox/Calendar operarán en modo simulación."
    )

from jobnews.config import (
    GOOGLE_CREDS_PATH,
    GOOGLE_SCOPES,
    GOOGLE_TOKEN_PATH,
    OUTPUT_DIR,
)


class GoogleWorkspaceBridge:
    """
    Conector seguro con Gmail y Google Calendar.
    - Scopes estrictos: gmail.readonly, gmail.compose (SIN gmail.send), calendar.readonly.
    - Lee alertas de empleo históricas o recientes para alimentar a Scout.
    """

    AUTH_INVALID_KEY = "google_auth_invalid"
    AUTH_INVALID_MESSAGE = (
        "Autorización de Google vencida o revocada: Gmail y Calendar quedan pausados. "
        "Re-autorizá en la Mac y copiá el nuevo token.json al servidor."
    )

    def __init__(
        self,
        timezone_name: str = "America/Argentina/Buenos_Aires",
        state: Any = None,
        alert: Optional[Callable[[str], None]] = None,
        interactive: bool = True,
    ):
        """``state`` needs get_state/set_state (TrackerDB); ``alert`` sends one text message.

        With ``interactive=False`` (cloud) a missing or unusable token never starts the
        browser OAuth flow; it is treated like a revoked token.
        """
        self.tz = ZoneInfo(timezone_name)
        self.gmail_service = None
        self.calendar_service = None
        self._creds: Any = None
        self._state = state
        self._alert = alert
        self._interactive = interactive
        self._mem_flag: Optional[str] = None  # used when no state store is attached
        self._alert_pending = False

        if GOOGLE_WORKSPACE_AVAILABLE and GOOGLE_CREDS_PATH.exists():
            self._connect()
        else:
            logger.info(
                "Google credentials.json no encontrado: Gmail/Calendar usarán modo simulación."
            )

    def set_alert(self, alert: Optional[Callable[[str], None]]) -> None:
        self._alert = alert
        if alert is not None and self._alert_pending:
            self._alert_pending = False
            self._send_alert()

    def _send_alert(self) -> None:
        if self._alert is None:
            self._alert_pending = True  # no channel yet (failure during startup)
            return
        try:
            self._alert(self.AUTH_INVALID_MESSAGE)
        except Exception as exc:  # alerting must never break the agents
            logger.error("Could not send Google re-authorization alert: %s", exc)

    # -- auth failure bookkeeping -------------------------------------------
    @staticmethod
    def _token_stamp() -> str:
        try:
            return str(GOOGLE_TOKEN_PATH.stat().st_mtime_ns)
        except OSError:
            return "missing"

    def _get_flag(self) -> Optional[str]:
        if self._state is not None:
            return self._state.get_state(self.AUTH_INVALID_KEY) or None
        return self._mem_flag

    def _set_flag(self, stamp: str) -> None:
        if self._state is not None:
            self._state.set_state(self.AUTH_INVALID_KEY, stamp)
        else:
            self._mem_flag = stamp

    def _auth_is_blocked(self) -> bool:
        """True while the recorded invalid-token stamp still matches token.json."""
        flag = self._get_flag()
        return flag is not None and flag == self._token_stamp()

    def _mark_auth_invalid(self, reason: Any) -> None:
        """Record google_auth_invalid=<token mtime>; notify once per token version."""
        stamp = self._token_stamp()
        if self._get_flag() == stamp:
            return
        self._set_flag(stamp)
        logger.error("Google auth invalid (%s). Gmail/Calendar paused until token.json changes.", reason)
        self._send_alert()

    # -- connection ---------------------------------------------------------
    def _connect(self) -> None:
        if self._auth_is_blocked():
            logger.warning(
                "Google auth is marked invalid; Gmail/Calendar skipped until token.json changes."
            )
            return
        try:
            creds = self._authenticate()
            self._creds = creds
            self.gmail_service = build(
                "gmail", "v1", credentials=creds, cache_discovery=False
            )
            self.calendar_service = build(
                "calendar", "v3", credentials=creds, cache_discovery=False
            )
            logger.info("Google Workspace (Gmail Read/Draft + Calendar Read) conectado.")
        except Exception as exc:
            self.gmail_service = None
            self.calendar_service = None
            logger.error(f"Error autenticando Google Workspace: {exc}")

    def _ensure_ready(self) -> bool:
        """True when Gmail/Calendar may be used now.

        Refreshes an expired access token and persists it. On RefreshError records
        google_auth_invalid and pauses until token.json changes.
        """
        if self.gmail_service is None and self.calendar_service is None:
            flag = self._get_flag()
            if (
                GOOGLE_WORKSPACE_AVAILABLE
                and GOOGLE_CREDS_PATH.exists()
                and flag is not None
                and flag != self._token_stamp()
            ):
                self._connect()  # token.json was replaced after a failure
            return self.gmail_service is not None
        creds = self._creds
        if creds is not None and not creds.valid and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                self._persist_token(creds)
            except RefreshError as exc:
                self._mark_auth_invalid(exc)
                self.gmail_service = None
                self.calendar_service = None
                return False
        return True

    def _persist_token(self, creds: Any) -> None:
        """Write token.json atomically with mode 0600."""
        tmp = GOOGLE_TOKEN_PATH.with_name(GOOGLE_TOKEN_PATH.name + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(creds.to_json())
        os.chmod(tmp, 0o600)
        os.replace(tmp, GOOGLE_TOKEN_PATH)

    def _authenticate(self) -> Any:
        creds = None
        if GOOGLE_TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(
                str(GOOGLE_TOKEN_PATH), GOOGLE_SCOPES
            )
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except RefreshError as exc:
                    self._mark_auth_invalid(exc)
                    raise
            elif not self._interactive:
                self._mark_auth_invalid("no valid token.json")
                raise RuntimeError("No valid Google token and interactive authorization is disabled")
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(GOOGLE_CREDS_PATH), GOOGLE_SCOPES
                )
                creds = flow.run_local_server(port=0)
            self._persist_token(creds)
        return creds

    def fetch_gmail_messages_by_query(
        self, gmail_query: str, max_results: int = 20
    ) -> List[Dict[str, str]]:
        """Busca correos en Gmail usando una query estándar (ej. alertas de empleo)."""
        if not self._ensure_ready():
            return []
        messages_out: List[Dict[str, str]] = []
        try:
            resp = (
                self.gmail_service.users()
                .messages()
                .list(userId="me", q=gmail_query, maxResults=max_results)
                .execute()
            )
            for item in resp.get("messages", []):
                msg = (
                    self.gmail_service.users()
                    .messages()
                    .get(userId="me", id=item["id"], format="full")
                    .execute()
                )
                headers = {
                    h["name"].lower(): h["value"]
                    for h in msg.get("payload", {}).get("headers", [])
                }
                body = self._extract_readable_body(msg.get("payload", {}))
                messages_out.append(
                    {
                        "message_id": item["id"],
                        "thread_id": msg.get("threadId", ""),
                        "sender": headers.get("from", ""),
                        "subject": headers.get("subject", ""),
                        "date": headers.get("date", ""),
                        "body": body,
                    }
                )
        except Exception as exc:
            logger.error(
                f"Error leyendo correos desde Gmail API (query='{gmail_query}'): {exc}"
            )
        return messages_out

    def fetch_recent_recruiter_emails(
        self, max_results: int = 15
    ) -> List[Dict[str, str]]:
        return self.fetch_gmail_messages_by_query("newer_than:3d", max_results=max_results)

    @classmethod
    def _extract_readable_body(cls, payload: Dict[str, Any]) -> str:
        """Extrae texto plano o limpia HTML básico si la alerta viene solo en HTML."""
        plain = cls._find_mime_part(payload, "text/plain")
        if plain:
            return plain
        html_raw = cls._find_mime_part(payload, "text/html")
        if html_raw:
            with_links = re.sub(
                r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                r"\2 (\1)",
                html_raw,
                flags=re.I | re.S,
            )
            no_tags = re.sub(r"<[^>]+>", " ", with_links)
            return re.sub(r"\s+", " ", no_tags).strip()
        return ""

    @classmethod
    def _find_mime_part(cls, payload: Dict[str, Any], target_mime: str) -> str:
        if payload.get("mimeType") == target_mime and "data" in payload.get("body", {}):
            return base64.urlsafe_b64decode(payload["body"]["data"]).decode(
                "utf-8", errors="ignore"
            )
        for part in payload.get("parts", []):
            found = cls._find_mime_part(part, target_mime)
            if found:
                return found
        return ""

    def get_free_interview_slots(
        self, work_start: int = 9, work_end: int = 18
    ) -> List[str]:
        now_local = datetime.now(self.tz)
        candidate_days: List[datetime] = []
        cursor = now_local + timedelta(days=1)
        while len(candidate_days) < 5:
            if cursor.weekday() < 5:
                candidate_days.append(cursor)
            cursor += timedelta(days=1)

        busy_intervals: List[tuple] = []
        self._ensure_ready()
        if self.calendar_service:
            try:
                time_min = candidate_days[0].replace(
                    hour=0, minute=0, second=0, microsecond=0
                ).isoformat()
                time_max = candidate_days[-1].replace(
                    hour=23, minute=59, second=59, microsecond=0
                ).isoformat()
                fb = (
                    self.calendar_service.freebusy()
                    .query(
                        body={
                            "timeMin": time_min,
                            "timeMax": time_max,
                            "items": [{"id": "primary"}],
                        }
                    )
                    .execute()
                )
                for b in (
                    fb.get("calendars", {}).get("primary", {}).get("busy", [])
                ):
                    busy_intervals.append(
                        (
                            datetime.fromisoformat(b["start"]).astimezone(self.tz),
                            datetime.fromisoformat(b["end"]).astimezone(self.tz),
                        )
                    )
            except Exception as exc:
                logger.error(
                    f"Error consultando Google Calendar FreeBusy: {exc}"
                )

        dias_es = [
            "Lunes",
            "Martes",
            "Miércoles",
            "Jueves",
            "Viernes",
            "Sábado",
            "Domingo",
        ]
        free_slots: List[str] = []
        preferred_hours = [10, 14, 16]

        for day in candidate_days:
            for hr in preferred_hours:
                if hr < work_start or (hr + 1) > work_end:
                    continue
                slot_start = day.replace(hour=hr, minute=0, second=0, microsecond=0)
                slot_end = slot_start + timedelta(hours=1)
                overlaps = any(
                    not (slot_end <= b_start or slot_start >= b_end)
                    for b_start, b_end in busy_intervals
                )
                if not overlaps:
                    label = (
                        f"{dias_es[slot_start.weekday()]} "
                        f"{slot_start.strftime('%d/%m')} de "
                        f"{slot_start.strftime('%H:%M')} a "
                        f"{slot_end.strftime('%H:%M')} hs"
                    )
                    free_slots.append(label)
                    if len(free_slots) >= 3:
                        return free_slots
        return free_slots

    def create_gmail_draft(
        self,
        to_email: str,
        subject: str,
        body_text: str,
        thread_id: str = "",
    ) -> str:
        if not self._ensure_ready():
            draft_file = OUTPUT_DIR / f"Borrador_Gmail_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            draft_file.write_text(
                f"Para: {to_email}\nAsunto: {subject}\n\n{body_text}",
                encoding="utf-8",
            )
            logger.info(
                f"[Simulación Gmail] Borrador guardado localmente en {draft_file.name}"
            )
            return f"local_draft:{draft_file.name}"

        msg = EmailMessage()
        msg["To"] = to_email
        msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        msg.set_content(body_text)

        raw_msg = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        draft_body: Dict[str, Any] = {"message": {"raw": raw_msg}}
        if thread_id:
            draft_body["message"]["threadId"] = thread_id

        created = (
            self.gmail_service.users()
            .drafts()
            .create(userId="me", body=draft_body)
            .execute()
        )
        draft_id = created.get("id", "unknown")
        logger.info(
            f"Borrador creado en Gmail Drafts (ID: {draft_id}). Listo para envío manual."
        )
        return draft_id
