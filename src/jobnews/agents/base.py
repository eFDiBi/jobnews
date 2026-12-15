"""Base class for all job-search pipeline agents."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

from jobnews import health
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
        quota_before = getattr(self.brain, "quota_errors", 0)
        ok_before = getattr(self.brain, "ok_calls", 0)
        quota_exc = False
        try:
            result = await self.run(*args, **kwargs)
            health.record_agent_ok(self.db, agent_name)
            return result
        except Exception as exc:
            quota_exc = health.is_quota_error(exc)
            logger.exception(
                "[%s] Scheduled job failed: %s",
                agent_name,
                exc,
                extra={
                    "agent": agent_name,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            return None
        finally:
            self._warn_if_slow(agent_name, time.monotonic() - start)
            await self._track_quota(agent_name, quota_before, ok_before, quota_exc)

    async def _track_quota(self, agent_name: str, quota_before: int, ok_before: int, quota_exc: bool) -> None:
        """Update the consecutive quota-failure streak for runs that called Gemini.

        The brain returns empty results on quota errors, so the affected work is already
        skipped and retried on the next run; here we only count and alert at the third.
        """
        try:
            quota_failed = quota_exc or getattr(self.brain, "quota_errors", 0) > quota_before
            used_gemini = quota_failed or getattr(self.brain, "ok_calls", 0) > ok_before
            if not used_gemini:
                return
            if quota_failed:
                logger.warning("[%s] Run skipped work because of a Gemini quota error; retrying next run", agent_name)
            if health.update_quota_streak(self.db, quota_failed):
                await self._notify(
                    "status_report",
                    "*CUOTA DE GEMINI AGOTADA:* 3 corridas programadas seguidas fallaron por cuota. "
                    "Revisá el plan gratuito o esperá a que se renueve.",
                )
        except Exception as exc:
            logger.warning("[%s] Quota tracking failed: %s", agent_name, exc)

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
