"""PrepAgent: generates interview prep dossiers for `interview` applications."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List

from jobnews.agents.base import BaseAgent
from jobnews.config import OUTPUT_DIR
from jobnews.models import PrepDossierOutput, StateTransitionError

logger = logging.getLogger(__name__)


def save_prep_dossier_markdown(
    app_id: int,
    company: str,
    role_title: str,
    dossier: PrepDossierOutput,
) -> Path:
    """Write the interview dossier as markdown and return its path."""
    safe_company = re.sub(r"[^a-zA-Z0-9_-]", "_", company)[:30]
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    dossier_path = OUTPUT_DIR / f"Dossier_Entrevista_{safe_company}_{app_id}.md"

    metrics_md = "\n".join(f"- {m}" for m in dossier.metrics_alignment)
    gaps_md = "\n".join(
        f"- **Brecha:** {g.requirement}\n  - **Guion de defensa:** {g.honest_framing}"
        for g in dossier.gap_defense_scripts
    ) or "- Sin brechas relevantes."
    questions_md = "\n\n".join(
        f"### {idx}. {q.question}\n" + "\n".join(f"- {pt}" for pt in q.key_talking_points)
        for idx, q in enumerate(dossier.difficult_questions, start=1)
    )
    ask_md = "\n".join(
        f"{idx}. {q}" for idx, q in enumerate(dossier.strategic_questions_to_ask, start=1)
    )

    content = (
        f"# Dossier de Entrevista #{app_id} — {role_title} en {company}\n\n"
        f"## 1. Contexto de la Empresa y Problema a Resolver\n{dossier.company_and_role_context}\n\n"
        f"## 2. Mapeo de tus 4 Métricas Clave vs. Dolores del Puesto\n{metrics_md}\n\n"
        f"## 3. Defensa Honesta de Gaps\n{gaps_md}\n\n"
        f"## 4. 5 Preguntas Difíciles Esperables & Puntos de Respuesta\n{questions_md}\n\n"
        f"## 5. 4 Preguntas Estratégicas para Hacer al Entrevistador\n{ask_md}\n"
    )
    dossier_path.write_text(content, encoding="utf-8")
    return dossier_path


class PrepAgent(BaseAgent):
    """Generates dossiers for `interview` applications and moves them to `prep_ready`."""

    DEFAULT_BATCH_LIMIT = 10

    def _batch_limit(self) -> int:
        cfg = self.config.agents.get("prep")
        if cfg is None:
            return self.DEFAULT_BATCH_LIMIT
        extras = getattr(cfg, "model_extra", {}) or {}
        return int(extras.get("max_per_run", self.DEFAULT_BATCH_LIMIT))

    def _mark_needs_human(self, app_id: int, note: str) -> None:
        try:
            self.db.update_status(app_id, "needs_human", note)
        except StateTransitionError as exc:
            logger.warning("[Prep] Transición bloqueada para #%s: %s", app_id, exc)
        except Exception as exc:
            logger.error("[Prep] No se pudo marcar #%s needs_human: %s", app_id, exc)

    async def run(self) -> List[int]:
        """Process `interview` applications; return IDs moved to `prep_ready`."""
        interviews = self.db.get_by_status("interview", limit=self._batch_limit())
        prepped_ids: List[int] = []
        logger.info("[Prep] Generando dossiers para %d entrevista(s)...", len(interviews))

        for job_row in interviews:
            app_id = job_row["id"]
            try:
                dossier = self.brain.generate_prep_dossier(self.cv_master, job_row)
                if dossier is None:
                    # Brain exhausted retries; leave in `interview` so the next run retries.
                    logger.error("[Prep] generate_prep_dossier devolvió None para #%s.", app_id)
                    continue
                dossier_path = save_prep_dossier_markdown(
                    app_id, job_row["company"], job_row["role_title"], dossier
                )
                self.db.save_prep_dossier(app_id, str(dossier_path))
                prepped_ids.append(app_id)
                logger.info("[Prep] Dossier listo #%s -> 'prep_ready' (%s).", app_id, dossier_path.name)
            except StateTransitionError as exc:
                logger.warning("[Prep] Transición bloqueada para #%s: %s", app_id, exc)
            except Exception as exc:
                logger.error("[Prep] Error generando dossier #%s: %s", app_id, exc)
                self._mark_needs_human(app_id, f"Error en Prep: {exc}")

        await self._notify_ids("interview_prepped", prepped_ids)
        return prepped_ids
