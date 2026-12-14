"""StatusAgent: builds the periodic funnel report and flags stale applications."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from jobnews.agents.base import BaseAgent

logger = logging.getLogger(__name__)


def build_status_report(db: Any, stale_days: int = 14) -> str:
    """Return the markdown funnel report with pending human actions."""
    counts: Dict[str, int] = db.get_funnel_counts()
    drafted = db.get_by_status("drafted", limit=20)
    ready_submit = db.get_by_status("ready_to_submit", limit=20)
    prep_ready = db.get_by_status("prep_ready", limit=20)
    needs_human = db.get_by_status("needs_human", limit=20)
    stale = db.get_stale_applied(days_threshold=stale_days)

    lines: List[str] = [
        "*REPORTE DIARIO DEL SISTEMA MULTI-AGENTE*",
        "",
        "*Embudo Actual:*",
        f"- Detectadas (`found`): {counts.get('found', 0)}",
        f"- Borradores listos (`drafted`): {counts.get('drafted', 0)}",
        f"- Aprobadas por vos (`approved`): {counts.get('approved', 0)}",
        f"- Listas para envío final (`ready_to_submit`): {counts.get('ready_to_submit', 0)}",
        f"- Postuladas (`applied`): {counts.get('applied', 0)}",
        f"- Respondidas (`replied`): {counts.get('replied', 0)}",
        f"- Entrevistas / Dossier listo (`interview` / `prep_ready`): "
        f"{counts.get('interview', 0) + counts.get('prep_ready', 0)}",
        f"- Ofertas (`offer`): {counts.get('offer', 0)}",
        f"- Alertas (`needs_human`): {counts.get('needs_human', 0)}",
        "",
        "*Acción Humana Requerida:*",
    ]

    if drafted:
        lines.append(f"- Tenés *{len(drafted)} borrador(es)* esperando tu aprobación inicial (`/revisar`).")
    if ready_submit:
        lines.append(f"- Tenés *{len(ready_submit)} formulario(s)* llenos esperando tu OK final (`/postular`).")
    if not drafted and not ready_submit:
        lines.append("- No hay borradores ni formularios pendientes de aprobación.")
    if prep_ready:
        lines.append(
            f"- Tenés *{len(prep_ready)} dossier(s) de entrevista* listos en `output_applications/` (`/entrevistas`)."
        )
    if needs_human:
        lines.append(f"- Hay *{len(needs_human)} caso(s)* detenidos en `needs_human`.")
    if stale:
        lines.append(f"- *{len(stale)} postulación(es)* en `applied` llevan >{stale_days} días sin respuesta.")

    return "\n".join(lines)


class StatusAgent(BaseAgent):
    """Produces the periodic status report. Read-only: never changes application state."""

    DEFAULT_STALE_DAYS = 14

    def _stale_days(self) -> int:
        cfg = self.config.agents.get("status")
        if cfg is None:
            return self.DEFAULT_STALE_DAYS
        extras = getattr(cfg, "model_extra", {}) or {}
        return int(extras.get("stale_days", self.DEFAULT_STALE_DAYS))

    async def run(self) -> str:
        """Build, log and return the status report; log follow-up candidates."""
        stale_days = self._stale_days()
        try:
            report = build_status_report(self.db, stale_days=stale_days)
            for row in self.db.get_stale_applied(days_threshold=stale_days):
                logger.info(
                    "[Status] Seguimiento sugerido #%s %s @ %s (sin respuesta >%d días).",
                    row["id"], row.get("role_title"), row.get("company"), stale_days,
                )
        except Exception as exc:
            logger.error("[Status] Error generando reporte: %s", exc)
            return ""
        logger.info("[Status] Reporte generado.")
        await self._notify("status_report", report)
        return report
