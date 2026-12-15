"""Notifier interface used by agents to push alerts to a human.

Agents default to ``NullNotifier`` so they stay silent unless a real notifier
(e.g. ``jobnews.telegram_bot.TelegramNotifier``) is injected.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

Item = Dict[str, Any]


class Notifier:
    """Async alert interface. Every method is a no-op by default."""

    async def draft_ready(self, item: Item) -> None:
        """A tailored CV draft awaits approval (Orange Box 1)."""

    async def ready_to_submit(self, item: Item) -> None:
        """A filled form awaits the final OK (Orange Box 2)."""

    async def apply_blocked(self, item: Item) -> None:
        """Apply hit a circuit breaker and moved the job to needs_human."""

    async def interview_prepped(self, item: Item) -> None:
        """An interview was detected and its prep dossier is ready."""

    async def inbox_alert(self, item: Item) -> None:
        """Inbox processing needs human attention."""

    async def status_report(self, text: str) -> None:
        """Periodic funnel report."""


def make_loop_alert(notifier: Notifier) -> Optional[Callable[[str], None]]:
    """Sync ``alert(text)`` that posts ``notifier.status_report`` on the current event loop.

    Safe to call from worker threads. Returns None when no loop is running.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    def alert(text: str) -> None:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            loop.create_task(notifier.status_report(text))
        else:
            asyncio.run_coroutine_threadsafe(notifier.status_report(text), loop)

    return alert


class NullNotifier(Notifier):
    """Sends nothing."""


class ConsoleNotifier(Notifier):
    """Logs alerts instead of sending them (used when Telegram is unavailable)."""

    @staticmethod
    def _line(item: Item) -> str:
        return "#%s %s @ %s" % (item.get("id"), item.get("role_title"), item.get("company"))

    async def draft_ready(self, item: Item) -> None:
        logger.info("[notify] draft ready %s", self._line(item))

    async def ready_to_submit(self, item: Item) -> None:
        logger.info("[notify] ready to submit %s", self._line(item))

    async def apply_blocked(self, item: Item) -> None:
        logger.info("[notify] apply blocked %s: %s", self._line(item), item.get("notes"))

    async def interview_prepped(self, item: Item) -> None:
        logger.info("[notify] interview dossier ready %s", self._line(item))

    async def inbox_alert(self, item: Item) -> None:
        logger.info("[notify] inbox alert %s: %s", self._line(item), item.get("notes"))

    async def status_report(self, text: str) -> None:
        logger.info("[notify] status report\n%s", text)
