"""GoogleWorkspaceBridge; Gmail read/draft, Calendar free/busy."""

import base64
import logging
import os
import re
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    GOOGLE_WORKSPACE_AVAILABLE = True
except ImportError:
    GOOGLE_WORKSPACE_AVAILABLE = False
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

    def __init__(self, timezone_name: str = "America/Argentina/Buenos_Aires"):
        self.tz = ZoneInfo(timezone_name)
        self.gmail_service = None
        self.calendar_service = None

        if GOOGLE_WORKSPACE_AVAILABLE and GOOGLE_CREDS_PATH.exists():
            try:
                creds = self._authenticate()
                self.gmail_service = build(
                    "gmail", "v1", credentials=creds, cache_discovery=False
                )
                self.calendar_service = build(
                    "calendar", "v3", credentials=creds, cache_discovery=False
                )
                logger.info(
                    "Google Workspace (Gmail Read/Draft + Calendar Read) conectado."
                )
            except Exception as exc:
                logger.error(f"Error autenticando Google Workspace: {exc}")
        else:
            logger.info(
                "Google credentials.json no encontrado: Gmail/Calendar usarán modo simulación."
            )

    def _authenticate(self) -> Any:
        creds = None
        if GOOGLE_TOKEN_PATH.exists():
            creds = Credentials.from_authorized_user_file(
                str(GOOGLE_TOKEN_PATH), GOOGLE_SCOPES
            )
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(GOOGLE_CREDS_PATH), GOOGLE_SCOPES
                )
                creds = flow.run_local_server(port=0)
            GOOGLE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
            os.chmod(GOOGLE_TOKEN_PATH, 0o600)
        return creds

    def fetch_gmail_messages_by_query(
        self, gmail_query: str, max_results: int = 20
    ) -> List[Dict[str, str]]:
        """Busca correos en Gmail usando una query estándar (ej. alertas de empleo)."""
        if not self.gmail_service:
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
        if not self.gmail_service:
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
