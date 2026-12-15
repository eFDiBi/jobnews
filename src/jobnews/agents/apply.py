"""ApplyAgent: fills application forms for `approved` jobs, pausing before submit.

Playwright is imported lazily so this module imports without it installed.
"""
from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from jobnews import roles
from jobnews.agents.base import BaseAgent
from jobnews.config import BROWSER_PROFILE_DIR, OUTPUT_DIR
from jobnews.models import ApplyFormPlan, StateTransitionError
from jobnews.notifier import Notifier

logger = logging.getLogger(__name__)

_SENSITIVE_PATTERN = re.compile(
    r"\b(dni|passport|pasaporte|cbu|cuil|cuit|ssn|social security|iban|bank|banco|"
    r"salary expectation|pretensi[oó]n salarial)\b",
    re.IGNORECASE,
)
_BLOCKING_PAGE_MARKERS = (
    "captcha", "verify you are human", "iniciar sesión", "sign in to apply",
)
_SIMULATED_INPUTS: List[Dict[str, str]] = [
    {"selector": "#full_name", "label": "Full Name"},
    {"selector": "#email", "label": "Email"},
    {"selector": "#linkedin", "label": "LinkedIn URL"},
    {"selector": "#cover_letter", "label": "Cover Letter"},
]

_DETECT_INPUTS_JS = """() => {
    const items = [];
    document.querySelectorAll('input:not([type="hidden"]):not([type="file"]), textarea').forEach((el, idx) => {
        if (!el.id) el.id = 'agent_field_' + idx;
        const lbl = document.querySelector(`label[for="${el.id}"]`);
        const labelText = (lbl ? lbl.innerText : (el.placeholder || el.name || el.id)).trim();
        items.push({ selector: '#' + el.id, label: labelText, required: el.required });
    });
    return items;
}"""


def _is_sync_unavailable(exc: BaseException) -> bool:
    """True for SyncUnavailableError (imported lazily: httpx is only needed in cloud/worker)."""
    try:
        from jobnews.remote_db import SyncUnavailableError
    except ImportError:
        return False
    return isinstance(exc, SyncUnavailableError)


def _load_async_playwright() -> Optional[Any]:
    """Return `async_playwright` or None when Playwright is not installed."""
    try:
        from playwright.async_api import async_playwright  # type: ignore[import-untyped]
    except ImportError:
        return None
    return async_playwright


def find_sensitive_fields(detected_inputs: List[Dict[str, Any]]) -> List[str]:
    """Return labels of detected form fields that request sensitive data."""
    hits: List[str] = []
    for item in detected_inputs:
        text = " ".join(str(item.get(k, "")) for k in ("label", "selector"))
        if _SENSITIVE_PATTERN.search(text):
            hits.append(str(item.get("label") or item.get("selector")))
    return hits


class ApplyAgent(BaseAgent):
    """Plans and fills forms for `approved` jobs; never presses the submit button."""

    DEFAULT_BATCH_LIMIT = 5

    def __init__(
        self,
        db: Any,
        brain: Any,
        cv_master: Dict[str, Any],
        config: Any,
        notifier: Optional[Notifier] = None,
        file_sync: Optional[Any] = None,
    ) -> None:
        """``file_sync`` (FileSync or None) is set only on the Local_Worker; None in standalone."""
        super().__init__(db, brain, cv_master, config, notifier)
        self.file_sync = file_sync

    @property
    def _read_only(self) -> bool:
        return bool(getattr(self.db, "read_only", False))

    def _batch_limit(self) -> int:
        cfg = self.config.agents.get("apply")
        if cfg is None:
            return self.DEFAULT_BATCH_LIMIT
        extras = getattr(cfg, "model_extra", {}) or {}
        return int(extras.get("max_per_run", self.DEFAULT_BATCH_LIMIT))

    def _block(self, app_id: int, note: str, results: Dict[str, List[int]]) -> None:
        """Move to needs_human (logging blocked transitions) and record as blocked."""
        results["blocked"].append(app_id)
        if self._read_only:
            logger.info("[Apply] DRY-RUN: #%s pasaría a needs_human (%s)", app_id, note)
            return
        try:
            self.db.update_status(app_id, "needs_human", note)
        except StateTransitionError as exc:
            logger.warning("[Apply] Transición bloqueada para #%s: %s", app_id, exc)
        except Exception as exc:
            if _is_sync_unavailable(exc):
                raise
            logger.error("[Apply] No se pudo marcar #%s needs_human: %s", app_id, exc)

    def _plan(
        self, job_row: Dict[str, Any], detected_inputs: List[Dict[str, Any]]
    ) -> tuple[Optional[ApplyFormPlan], str]:
        """Return (plan, blocker). plan is None when the form must go to a human."""
        sensitive = find_sensitive_fields(detected_inputs)
        if sensitive:
            return None, f"Campos sensibles detectados: {sensitive}"
        plan = self.brain.plan_application_form(self.cv_master, job_row, detected_inputs)
        if plan is None:
            return None, "Apply: planificación de formulario agotó reintentos"
        if plan.needs_human:
            return None, plan.blocker_reason or "El plan requiere intervención humana"
        return plan, ""

    async def _ready(
        self, app_id: int, screenshot: Path, note: str, results: Dict[str, List[int]]
    ) -> None:
        if self._read_only:
            results["ready"].append(app_id)
            logger.info("[Apply] DRY-RUN: #%s pasaría a 'ready_to_submit' (sin subir captura).", app_id)
            return
        if self.file_sync is not None and screenshot.exists():
            # Upload first: a failure here (SyncUnavailableError) leaves the status untouched.
            await asyncio.to_thread(self.file_sync.upload, screenshot)
        try:
            self.db.save_ready_to_submit(app_id, str(screenshot), note)
            results["ready"].append(app_id)
            logger.info("[Apply] #%s listo para revisión final ('ready_to_submit').", app_id)
        except StateTransitionError as exc:
            logger.warning("[Apply] Transición bloqueada para #%s: %s", app_id, exc)

    async def _simulate(
        self, job_row: Dict[str, Any], url: str, pdf_path: str, screenshot: Path,
        results: Dict[str, List[int]],
    ) -> None:
        app_id = job_row["id"]
        plan, blocker = self._plan(job_row, _SIMULATED_INPUTS)
        if plan is None:
            self._block(app_id, blocker, results)
            return
        txt_path = screenshot.with_suffix(".txt")
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        txt_path.write_text(
            f"CAPTURA DE REVISIÓN PRE-ENVÍO — #{app_id} {job_row['role_title']} @ {job_row['company']}\n"
            f"URL: {url}\nCV Adjunto: {pdf_path}\nCampos cargados:\n"
            + "\n".join(f" - {f.label}: {f.value[:80]}" for f in plan.fields_to_fill),
            encoding="utf-8",
        )
        note = (
            f"[Simulación Apply] Formulario completado ({len(plan.fields_to_fill)} campos + adjunto "
            f"{Path(pdf_path).name}). Pausado antes de '{plan.submit_button_text}'."
        )
        await self._ready(app_id, txt_path, note, results)

    async def _drive_browser(
        self, async_playwright: Any, job_row: Dict[str, Any], url: str, pdf_path: str,
        screenshot: Path, results: Dict[str, List[int]],
    ) -> None:
        app_id = job_row["id"]
        roles.ensure_browser_allowed("Apply")
        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir=str(BROWSER_PROFILE_DIR),
                headless=False,
                viewport={"width": 1280, "height": 900},
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(2000)

                page_text = (await page.inner_text("body")).lower()
                if any(k in page_text for k in _BLOCKING_PAGE_MARKERS):
                    await page.screenshot(path=str(screenshot), full_page=True)
                    self._block(app_id, "Circuit breaker: CAPTCHA o pantalla de login requerida.", results)
                    return

                detected_inputs = await page.evaluate(_DETECT_INPUTS_JS)
                plan, blocker = self._plan(job_row, detected_inputs)
                if plan is None:
                    await page.screenshot(path=str(screenshot), full_page=True)
                    self._block(app_id, blocker, results)
                    return

                for action in plan.fields_to_fill:
                    try:
                        await page.fill(action.selector, action.value)
                    except Exception as exc:
                        logger.warning("[Apply] No se pudo llenar %s en #%s: %s", action.selector, app_id, exc)

                file_input = page.locator('input[type="file"]').first
                if await file_input.count() > 0 and pdf_path and Path(pdf_path).exists():
                    await file_input.set_input_files(pdf_path)

                await page.wait_for_timeout(1500)
                await page.screenshot(path=str(screenshot), full_page=True)
                note = (
                    f"Formulario completado en navegador ({len(plan.fields_to_fill)} campos + CV adjunto). "
                    f"Pausado antes de '{plan.submit_button_text}'."
                )
                await self._ready(app_id, screenshot, note, results)
            finally:
                await context.close()

    async def _fetch_cv(self, pdf_path: str) -> str:
        """Download the CV into the worker cache; a missing artifact falls back to the stored path."""
        try:
            local = await asyncio.to_thread(self.file_sync.download, pdf_path)
        except FileNotFoundError:
            logger.warning("[Apply] CV %s no está en el Artifact_Store.", Path(pdf_path).name)
            return pdf_path
        return str(local)

    async def run(self) -> Dict[str, List[int]]:
        """Process `approved` applications; return {"ready": [...], "blocked": [...]}."""
        if not roles.browser_allowed():
            logger.warning("[Apply] Rol cloud: Apply corre solo en el Local_Worker; se omite.")
            return {"ready": [], "blocked": []}
        approved = self.db.get_by_status("approved", limit=self._batch_limit())
        results: Dict[str, List[int]] = {"ready": [], "blocked": []}
        async_playwright = _load_async_playwright()
        logger.info("[Apply] Procesando %d postulación(es) en estado 'approved'...", len(approved))

        for job_row in approved:
            app_id = job_row["id"]
            url = (job_row.get("url") or "").strip()
            pdf_path = job_row.get("pdf_path") or ""
            safe_company = re.sub(r"[^a-zA-Z0-9_-]", "_", job_row["company"])[:25]
            screenshot = OUTPUT_DIR / f"Preview_Formulario_{safe_company}_{app_id}.png"

            if not url:
                self._block(app_id, "La vacante no tiene URL directa para automatizar carga.", results)
                continue

            try:
                if self.file_sync is not None and pdf_path:
                    pdf_path = await self._fetch_cv(pdf_path)
                if async_playwright is None or "ejemplo-jobs.latam" in url:
                    await self._simulate(job_row, url, pdf_path, screenshot, results)
                else:
                    await self._drive_browser(
                        async_playwright, job_row, url, pdf_path, screenshot, results
                    )
            except Exception as exc:
                if _is_sync_unavailable(exc):
                    # Abort the whole run; no status was changed for this application.
                    logger.error("[Apply] Sync API no disponible; se aborta la corrida (#%s sin cambios).", app_id)
                    raise
                logger.error("[Apply] Error procesando #%s: %s", app_id, exc)
                if app_id not in results["blocked"] and app_id not in results["ready"]:
                    self._block(app_id, f"Error en Apply/Playwright: {exc}", results)

        await self._notify_ids("ready_to_submit", results["ready"])
        await self._notify_ids("apply_blocked", results["blocked"])
        return results
