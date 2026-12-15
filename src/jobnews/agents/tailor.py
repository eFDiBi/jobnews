"""TailorAgent: pipeline stage 2. Tailors the CV for `found` applications."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from jobnews.agents.base import BaseAgent
from jobnews.config import DEFAULT_BRAND_COLOR, OUTPUT_DIR
from jobnews.models import TailorOutput
from jobnews.renderer import render_executive_cv_pdf
from jobnews.security import _normalize_hex_color, validate_no_veto_phrases

logger = logging.getLogger(__name__)


def save_gaps_and_cover_report(
    app_id: int,
    company: str,
    role_title: str,
    tailored: TailorOutput,
) -> Path:
    """Write the gaps analysis and cover letter markdown report."""
    safe_company = re.sub(r"[^a-zA-Z0-9_-]", "_", company)[:30]
    report_path = OUTPUT_DIR / f"Analisis_Gaps_Carta_{safe_company}_{app_id}.md"

    gaps_md = "\n".join(
        f"- **Requisito:** {g.requirement}\n  - **Encuadre honesto:** {g.honest_framing}"
        for g in tailored.fit_analysis.gaps
    ) or "- Sin brechas críticas detectadas."
    strengths_md = "\n".join(f"- {s}" for s in tailored.fit_analysis.strengths)

    content = (
        f"# Paquete de Postulación #{app_id} — {role_title} en {company}\n\n"
        f"- **Color de marca aplicado:** `{_normalize_hex_color(tailored.brand_color_hex)}`\n\n"
        f"## 1. Fortalezas Alineadas\n{strengths_md}\n\n"
        f"## 2. Análisis de Gaps (Honestidad Radical)\n{gaps_md}\n\n"
        f"## 3. Carta de Presentación Sugerida\n\n{tailored.cover_letter}\n"
    )
    report_path.write_text(content, encoding="utf-8")
    return report_path


class TailorAgent(BaseAgent):
    """Tailors CVs for `found` applications and moves them to `drafted`."""

    MAX_ATTEMPTS = 2  # initial call + one retry on veto violations

    def _extra(self, key: str, default: Any = None) -> Any:
        cfg = self.config.agents.get("tailor")
        if cfg is None:
            return default
        extras = getattr(cfg, "model_extra", {}) or {}
        if key in extras:
            return extras[key]
        return getattr(cfg, key, default)

    def _tailor_with_retry(
        self, job_row: dict, veto_phrases: List[str], max_pages: int
    ) -> tuple[Optional[TailorOutput], List[str]]:
        """Return (tailored, violations). tailored is None if the brain gave up."""
        tailored: Optional[TailorOutput] = None
        violations: List[str] = []
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            tailored = self.brain.tailor_cv(self.cv_master, job_row, max_pages=max_pages)
            if tailored is None:
                return None, []
            violations = validate_no_veto_phrases(tailored, veto_phrases)
            if not violations:
                return tailored, []
            logger.warning(
                "[Tailor] Veto phrases in #%s (attempt %d/%d): %s",
                job_row["id"], attempt, self.MAX_ATTEMPTS, violations,
            )
        return tailored, violations

    async def run(self) -> List[int]:
        """Process `found` applications; return IDs moved to `drafted`."""
        max_drafts = int(self._extra("max_daily_drafts", 5))
        max_pages = int(self._extra("max_pages", 2))
        veto_phrases = self.cv_master.get("veto_phrases", [])

        # Applications still awaiting enrichment (younger than the timeout) are held back.
        pending = self.db.get_tailor_candidates(
            limit=max_drafts,
            timeout_hours=self.config.enrichment_timeout_hours,
            now=datetime.now(timezone.utc),
        )
        drafted_ids: List[int] = []
        logger.info("[Tailor] Procesando %d vacantes en estado 'found'...", len(pending))

        for job_row in pending:
            app_id = job_row["id"]
            if job_row.get("enrichment_state") == "pending":
                # Eligible while pending means the timeout elapsed: proceed without enrichment.
                self.db.mark_enrichment_skipped(app_id)
                logger.info("[Tailor] #%s sin enriquecer tras el timeout; enrichment_state='skipped'.", app_id)
            try:
                tailored, violations = self._tailor_with_retry(job_row, veto_phrases, max_pages)

                if tailored is None:
                    logger.error("[Tailor] tailor_cv devolvió None para #%s.", app_id)
                    self.db.update_status(
                        app_id, "needs_human", "Tailor: generación de CV agotó reintentos"
                    )
                    continue

                if violations:
                    self.db.update_status(
                        app_id, "needs_human", f"Frases veto detectadas: {violations}"
                    )
                    continue

                explicit = _normalize_hex_color(job_row.get("brand_color") or "", fallback="")
                resolved_color = explicit or _normalize_hex_color(
                    tailored.brand_color_hex, fallback=DEFAULT_BRAND_COLOR
                )
                tailored.brand_color_hex = resolved_color

                html_path, pdf_path = render_executive_cv_pdf(
                    app_id,
                    job_row["company"],
                    self.cv_master,
                    tailored,
                    explicit_brand_color=resolved_color,
                    max_pages=max_pages,
                )
                report_path = save_gaps_and_cover_report(
                    app_id, job_row["company"], job_row["role_title"], tailored
                )

                # pdf_path is None when WeasyPrint is unavailable/failed; fall back to HTML
                primary = pdf_path or html_path
                self.db.save_tailor_draft(
                    app_id, tailored, str(primary), str(report_path), resolved_color
                )
                self.db.update_html_path(app_id, str(html_path))
                drafted_ids.append(app_id)
                logger.info("[Tailor] Borrador listo #%s -> 'drafted' (%s).", app_id, primary.name)
            except Exception as exc:
                logger.error("[Tailor] Error procesando #%s: %s", app_id, exc)
                try:
                    self.db.update_status(app_id, "needs_human", f"Error en Tailor: {exc}")
                except Exception as status_exc:
                    logger.error("[Tailor] No se pudo marcar #%s needs_human: %s", app_id, status_exc)

        await self._notify_ids("draft_ready", drafted_ids)
        return drafted_ids
