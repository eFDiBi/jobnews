"""EnrichmentAgent: Local_Worker task that enriches cloud-scouted jobs with the LinkedIn session.

Flow (design section 5): fetch pending items (no browser when there are none), visit up to
``enrichment_max_per_run`` of them with ``enrich_jobs_with_playwright``, rescore with the brain,
store the result, and discard ``found`` items scoring below ``min_score``. Items that hit a
sign-in wall stay ``pending`` and trigger a single ``login_needed`` notification per run.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

from jobnews.agents.base import BaseAgent
from jobnews.agents.scout import enrich_jobs_with_playwright
from jobnews.db import StaleStatusError

logger = logging.getLogger(__name__)

_LOGIN_WALL_MARKERS = ("iniciar sesión", "sign in", "join linkedin", "únete a linkedin")


def _is_login_wall(job: Dict[str, Any]) -> bool:
    note = (job.get("web_status_note") or "").lower()
    return any(marker in note for marker in _LOGIN_WALL_MARKERS)


def _hiring_team(job: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = job.get("hiring_team_json")
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


class EnrichmentAgent(BaseAgent):
    """Enriches ``enrichment_state='pending'`` applications and rescores them."""

    async def run(self) -> Dict[str, int]:
        stats = {"enriched": 0, "discarded": 0, "login_wall": 0, "failed": 0}
        limit = int(self.config.enrichment_max_per_run)
        pending = self.db.get_pending_enrichment(limit)
        if not pending:
            logger.info("[Enrichment] No pending items; browser not opened.")
            return stats
        pending = pending[:limit]

        jobs = [
            {
                "company": row.get("company") or "",
                "role_title": row.get("role_title") or "",
                "url": row.get("url") or "",
                "source": row.get("source") or "",
                "raw_description": row.get("raw_description") or "",
                "brand_color": row.get("brand_color") or "",
                "_app_id": row["id"],
            }
            for row in pending
        ]
        enriched_jobs = await enrich_jobs_with_playwright(jobs, max_to_visit=limit)

        login_wall = False
        min_score = int(self.config.min_score)
        for job in enriched_jobs:
            app_id = job["_app_id"]
            if _is_login_wall(job):
                login_wall = True
                stats["login_wall"] += 1
                continue
            if job.get("enriched") != "true":
                stats["failed"] += 1  # not visited or navigation error: stays pending
                continue
            try:
                await self._process(app_id, job, min_score, stats)
            except StaleStatusError as exc:
                logger.info("[Enrichment] #%s changed concurrently, skipping: %s", app_id, exc)
            except Exception as exc:
                stats["failed"] += 1
                logger.warning("[Enrichment] #%s failed, stays pending: %s", app_id, str(exc)[:180])

        if login_wall:
            await self._notify("login_needed")
        return stats

    async def _process(self, app_id: int, job: Dict[str, Any], min_score: int, stats: Dict[str, int]) -> None:
        evaluations = await asyncio.to_thread(
            self.brain.evaluate_jobs_batch, self.cv_master, [job], min_score
        )
        if not evaluations:
            raise RuntimeError("brain returned no evaluation")
        score = int(evaluations[0].score)
        data = {
            "description": job.get("raw_description", ""),
            "hiring_team": _hiring_team(job),
            "brand_color": job.get("brand_color") or None,
        }
        self.db.save_enrichment(app_id, data, score)
        stats["enriched"] += 1
        if score < min_score:
            try:
                self.db.update_status(
                    app_id, "discarded",
                    note=f"Enrichment rescore {score} < min_score {min_score}",
                    expected_status="found",
                )
                stats["discarded"] += 1
            except StaleStatusError as exc:
                logger.info("[Enrichment] #%s no longer 'found', not discarded: %s", app_id, exc)
