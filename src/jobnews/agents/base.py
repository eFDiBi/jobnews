"""Base class for all job-search pipeline agents."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

from jobnews.config import AppConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import GeminiBrain
from jobnews.notifier import Notifier, NullNotifier

logger = logging.getLogger(__name__)


class BaseAgent:
    """Abstract base for all agents; holds injected dependencies."""

    def __init__(
        self,
        db: TrackerDB,
        brain: GeminiBrain,
        cv_master: Dict[str, Any],
        config: AppConfig,
        notifier: Optional[Notifier] = None,
    ) -> None:
        self.notifier: Notifier = notifier or NullNotifier()
        self.db = db
        self.brain = brain
        self.cv_master = cv_master
        self.config = config

    async def _notify(self, method: str, *args: Any) -> None:
        """Call a Notifier method; a failing notifier never breaks the agent."""
        try:
            await getattr(self.notifier, method)(*args)
        except Exception as exc:
            logger.warning("[%s] Notification %s failed: %s", type(self).__name__, method, exc)

    async def _notify_ids(self, method: str, app_ids: Iterable[int]) -> None:
        """Notify once per application id, passing the current DB row."""
        for app_id in app_ids:
            try:
                item = self.db.get_by_id(app_id)
            except Exception as exc:
                logger.warning("[%s] Could not load #%s for notification: %s", type(self).__name__, app_id, exc)
                continue
            if item:
                await self._notify(method, item)

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError(
            f"{type(self).__name__} must implement run()"
        )

    async def run_safe(self, *args: Any, **kwargs: Any) -> Any:
        """Scheduler-safe wrapper around run().

        Logs any exception (agent name + UTC ISO timestamp in `extra`) and
        returns None instead of re-raising, so the scheduler keeps running.
        """
        agent_name = type(self).__name__
        start = time.monotonic()
        try:
            return await self.run(*args, **kwargs)
        except Exception:
            logger.exception(
                "[%s] Scheduled job failed",
                agent_name,
                extra={
                    "agent": agent_name,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            return None
        finally:
            self._warn_if_slow(agent_name, time.monotonic() - start)

    def _warn_if_slow(self, agent_name: str, elapsed: float) -> None:
        """Log a WARNING (never cancels) when a run exceeds the timeout."""
        limit = getattr(self.config, "agent_timeout_seconds", 120)
        if elapsed > limit:
            logger.warning(
                "[%s] run took %.1fs, exceeding agent_timeout_seconds=%s",
                agent_name,
                elapsed,
                limit,
                extra={
                    "agent": agent_name,
                    "elapsed_seconds": elapsed,
                    "timeout_seconds": limit,
                },
            )
