"""InboxAgent: classifies recruiter emails and updates application state."""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from typing import Any, Dict, List, Optional

from jobnews.agents.base import BaseAgent
from jobnews.config import AppConfig
from jobnews.notifier import Notifier
from jobnews.db import TRANSITION_GRAPH, TrackerDB
from jobnews.google_workspace import GoogleWorkspaceBridge
from jobnews.llm_client import GeminiBrain
from jobnews.models import StateTransitionError

logger = logging.getLogger(__name__)


def _transition_path(current: str, target: str) -> Optional[List[str]]:
    """Shortest path of states from `current` to `target` following TRANSITION_GRAPH.

    Excludes `needs_human` as an intermediate step. Returns the states to
    visit after `current` (ending in `target`), or None if unreachable.
    """
    if current == target:
        return []
    queue: deque = deque([(current, [])])
    seen = {current}
    while queue:
        state, path = queue.popleft()
        for nxt in sorted(TRANSITION_GRAPH.get(state, set())):
            if nxt in seen:
                continue
            if nxt == target:
                return path + [nxt]
            if nxt == "needs_human":
                continue
            seen.add(nxt)
            queue.append((nxt, path + [nxt]))
    return None


class InboxAgent(BaseAgent):
    """Reads recruiter emails, classifies them and updates application status."""

    def __init__(
        self,
        db: TrackerDB,
        brain: GeminiBrain,
        cv_master: Dict[str, Any],
        config: AppConfig,
        workspace: GoogleWorkspaceBridge,
        notifier: Optional[Notifier] = None,
    ) -> None:
        super().__init__(db, brain, cv_master, config, notifier)
        self.workspace = workspace

    def _extra(self, key: str, default: Any = None) -> Any:
        cfg = self.config.agents.get("inbox")
        if cfg is None:
            return default
        extras = getattr(cfg, "model_extra", {}) or {}
        if key in extras:
            return extras[key]
        return getattr(cfg, key, default)

    def _safe_update(self, app_id: int, new_status: str, note: str) -> bool:
        """Apply a transition, walking intermediate states if the graph requires.

        Returns True if the target status was reached. StateTransitionError is
        logged and swallowed.
        """
        row = self.db.get_by_id(app_id)
        current = row["status"] if row else None
        if current is None:
            logger.warning("[Inbox] Postulación #%s no encontrada.", app_id)
            return False
        path = _transition_path(current, new_status)
        if path is None:
            logger.warning(
                "[Inbox] Transición no permitida #%s: %r -> %r (ignorada).",
                app_id, current, new_status,
            )
            return False
        try:
            for step in path:
                self.db.update_status(app_id, step, note if step == new_status else "")
            return True
        except StateTransitionError as exc:
            logger.warning("[Inbox] %s", exc)
            return False

    async def run(
        self, injected_emails: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, List[int]]:
        """Process recent emails; return ids grouped as interviews/alerts/updates."""
        events: Dict[str, List[int]] = {"interviews": [], "alerts": [], "updates": []}
        active_apps = self.db.get_active_applications_for_inbox()
        if injected_emails is not None:
            emails = injected_emails
        else:
            emails = await asyncio.to_thread(self.workspace.fetch_recent_recruiter_emails)
        if not active_apps or not emails:
            return events

        free_slots = await asyncio.to_thread(
            self.workspace.get_free_interview_slots,
            work_start=int(self._extra("work_hours_start", 9)),
            work_end=int(self._extra("work_hours_end", 18)),
        )

        logger.info(
            "[Inbox] Analizando %d correo(s) contra %d postulación(es) activa(s)...",
            len(emails), len(active_apps),
        )
        for mail in emails:
            haystack = (
                f"{mail.get('sender', '')} {mail.get('subject', '')} {mail.get('body', '')}"
            ).lower()
            matched = next(
                (a for a in active_apps if a["company"].lower() in haystack), None
            )
            if not matched:
                continue
            app_id = matched["id"]
            try:
                await self._handle_mail(matched, mail, free_slots, events)
            except Exception as exc:
                logger.error("[Inbox] Error procesando correo para #%s: %s", app_id, exc)
                if self._safe_update(app_id, "needs_human", f"Error en Inbox: {exc}"):
                    events["alerts"].append(app_id)
        await self._notify_ids("inbox_alert", events["alerts"])
        return events

    async def _handle_mail(
        self,
        app: Dict[str, Any],
        mail: Dict[str, str],
        free_slots: List[str],
        events: Dict[str, List[int]],
    ) -> None:
        app_id = app["id"]
        classification = self.brain.classify_incoming_email(app, mail, free_slots)
        if classification is None:
            logger.error("[Inbox] classify_incoming_email devolvió None para #%s.", app_id)
            if self._safe_update(
                app_id, "needs_human", "Inbox: clasificación agotó reintentos"
            ):
                events["alerts"].append(app_id)
            return

        category = classification.category
        if classification.needs_human or category == "sensitive_request":
            if self._safe_update(
                app_id, "needs_human", f"[Inbox Alerta] {classification.security_reason}"
            ):
                events["alerts"].append(app_id)
            logger.warning(
                "[Inbox] Freno de seguridad en #%s: %s", app_id, classification.security_reason
            )
            return

        if category == "interview":
            if not self._safe_update(app_id, "interview", classification.summary):
                return
            if classification.suggested_reply_body:
                draft_id = await asyncio.to_thread(
                    self.workspace.create_gmail_draft,
                    to_email=mail.get("sender", ""),
                    subject=mail.get("subject", f"Entrevista - {app['role_title']}"),
                    body_text=classification.suggested_reply_body,
                    thread_id=mail.get("thread_id", ""),
                )
                self.db.save_inbox_draft_info(
                    app_id, draft_id, f"Borrador creado en Gmail ({draft_id})."
                )
            events["interviews"].append(app_id)
            logger.info("[Inbox] Entrevista detectada #%s (%s).", app_id, app["company"])
        elif category == "rejection":
            if self._safe_update(app_id, "closed_rejected", classification.summary):
                events["updates"].append(app_id)
        elif category == "offer":
            if self._safe_update(app_id, "offer", classification.summary):
                events["updates"].append(app_id)
        elif category == "acknowledgment" and app["status"] == "applied":
            if self._safe_update(app_id, "replied", classification.summary):
                events["updates"].append(app_id)
