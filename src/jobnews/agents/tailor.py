"""TailorAgent: pipeline stage 2. Tailors the CV for `found` applications."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Any, List, Optional

from jobnews.agents.base import BaseAgent
from jobnews.config import DEFAULT_BRAND_COLOR, OUTPUT_DIR
from jobnews.health import is_quota_error
from jobnews.models import StateTransitionError, TailorOutput
from jobnews.renderer import render_executive_cv_pdf
from jobnews.security import _normalize_hex_color, redact_secrets, validate_no_veto_phrases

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
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(content, encoding="utf-8")
    return report_path


@dataclass(frozen=True)
class GenerationResult:
    """Outcome of generating documents for one application."""

    app_id: int
    success: bool
    failure_reason: str = ""  # "" when success is True
    # "quota" | "veto" | "cascade_exhausted" | "exception" | "state_transition_rejected" | ""
    failure_kind: str = ""
    violations: tuple[str, ...] = ()  # populated when failure_kind == "veto"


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

    def _demote_to_needs_human(self, app_id: int, note: str, keep_status: bool = False) -> None:
        """Best-effort move to needs_human; a failure here is logged, never raised.

        With ``keep_status`` (regenerating an existing draft) the status is left alone so
        the previous documents stay valid; only the failure is logged.
        """
        if keep_status:
            logger.warning("[Tailor] Regeneración fallida #%s; se conserva el borrador previo: %s", app_id, note)
            return
        try:
            self.db.update_status(app_id, "needs_human", note)
        except Exception as status_exc:
            logger.error("[Tailor] No se pudo marcar #%s needs_human: %s", app_id, redact_secrets(str(status_exc)))

    def _process_one(
        self, job_row: dict, veto_phrases: List[str], max_pages: int, keep_status: bool = False
    ) -> GenerationResult:
        """Generate, render and persist the documents for one row; never raises.

        On failure the application is demoted to `needs_human` (except when the save
        was rejected by the state machine, which means another actor changed the row).
        With ``keep_status`` (regenerating a `drafted` row) failures never change the status.
        """
        app_id = job_row["id"]
        quota_before = getattr(self.brain, "quota_errors", 0)
        try:
            tailored, violations = self._tailor_with_retry(job_row, veto_phrases, max_pages)

            if tailored is None:
                logger.error("[Tailor] tailor_cv devolvió None para #%s.", app_id)
                reason = "Tailor: generación de CV agotó reintentos"
                self._demote_to_needs_human(app_id, reason, keep_status)
                quota_hit = getattr(self.brain, "quota_errors", 0) > quota_before
                return GenerationResult(
                    app_id, False, reason, "quota" if quota_hit else "cascade_exhausted"
                )

            if violations:
                reason = f"Frases veto detectadas: {violations}"
                self._demote_to_needs_human(app_id, reason, keep_status)
                return GenerationResult(app_id, False, reason, "veto", tuple(violations))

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
            allowed_from = ("found", "needs_human", "drafted") if keep_status else ("found", "needs_human")
            self.db.save_tailor_draft_validated(
                app_id, tailored, str(primary), str(report_path), resolved_color,
                allowed_from=allowed_from,
            )
            self.db.update_html_path(app_id, str(html_path))
            logger.info("[Tailor] Borrador listo #%s -> 'drafted' (%s).", app_id, primary.name)
            return GenerationResult(app_id, True)
        except StateTransitionError as exc:
            # The row changed under us; overwriting it with needs_human would be wrong.
            logger.error("[Tailor] Transición rechazada para #%s: %s", app_id, redact_secrets(str(exc)))
            return GenerationResult(app_id, False, str(exc), "state_transition_rejected")
        except Exception as exc:
            logger.error("[Tailor] Error procesando #%s: %s", app_id, redact_secrets(str(exc)))
            self._demote_to_needs_human(app_id, f"Error en Tailor: {exc}", keep_status)
            kind = "quota" if is_quota_error(exc) else "exception"
            return GenerationResult(app_id, False, f"Error en Tailor: {exc}", kind)

    async def run_one(
        self, app_id: int, regenerate: bool = False, feedback: str = ""
    ) -> GenerationResult:
        """Generate documents for a single application, ignoring `max_daily_drafts`.

        With ``regenerate=True`` an application already in `drafted` is accepted and its
        documents are replaced in place (status stays `drafted`; a failed attempt keeps
        the previous documents). ``feedback`` (regeneration only) is passed to the brain as
        ``job_row["regeneration_feedback"]``.

        Loads only the requested row. Returns `not_found` / `status_not_allowed`
        failures without calling the Gemini client or writing to the database.
        Never raises.
        """
        try:
            job_row = self.db.get_by_id(app_id)
        except Exception as exc:
            logger.error("[Tailor] No se pudo cargar #%s: %s", app_id, redact_secrets(str(exc)))
            return GenerationResult(app_id, False, f"Error en Tailor: {exc}", "exception")

        if job_row is None:
            return GenerationResult(
                app_id, False, f"Postulación #{app_id} no encontrada", "not_found"
            )

        status = job_row.get("status")
        allowed = ("found", "needs_human", "drafted") if regenerate else ("found", "needs_human")
        if status not in allowed:
            return GenerationResult(
                app_id,
                False,
                f"El estado '{status}' no permite generar documentos",
                "status_not_allowed",
            )

        if regenerate and feedback.strip():
            job_row = {**job_row, "regeneration_feedback": feedback.strip()}
        max_pages = int(self._extra("max_pages", 2))
        veto_phrases = self.cv_master.get("veto_phrases", [])
        return self._process_one(
            job_row, veto_phrases, max_pages, keep_status=regenerate and status == "drafted"
        )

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
            result = self._process_one(job_row, veto_phrases, max_pages)
            if result.success:
                drafted_ids.append(app_id)

        await self._notify_ids("draft_ready", drafted_ids)
        return drafted_ids
