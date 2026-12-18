"""ScoutAgent — pipeline stage 1: ingest job alerts and score against cv_master."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

from jobnews.agents.base import BaseAgent
from jobnews.browser import apply_headed_identity
from jobnews.config import AppConfig, BROWSER_PROFILE_DIR
from jobnews.notifier import Notifier
from jobnews.db import TrackerDB
from jobnews.google_workspace import GoogleWorkspaceBridge
from jobnews.llm_client import GeminiBrain
from jobnews import roles
from jobnews.models import ScoutEvaluation

logger = logging.getLogger(__name__)

try:
    import feedparser  # type: ignore[import-untyped]

    FEEDPARSER_AVAILABLE = True
except ImportError:
    FEEDPARSER_AVAILABLE = False
    logger.warning("'feedparser' no instalado. La ingesta RSS no estará disponible.")

try:
    from playwright.async_api import async_playwright  # type: ignore[import-untyped]

    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    logger.warning("'playwright' no instalado. El enriquecimiento web no estará disponible.")


# ---------------------------------------------------------------------------
# Module-level helpers (pure functions; no I/O at import time)
# ---------------------------------------------------------------------------


def fetch_jobs_from_rss(
    feed_urls: List[str], max_per_feed: int = 8
) -> List[Dict[str, str]]:
    """Parse RSS/Atom feeds and return a flat list of raw job dicts."""
    if not FEEDPARSER_AVAILABLE:
        return []

    collected: List[Dict[str, str]] = []
    for url in feed_urls:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:max_per_feed]:
                title = entry.get("title", "Sin título")
                company = entry.get("author", "Empresa Remota")
                if ":" in title:
                    parts = title.split(":", 1)
                    company, title = parts[0].strip(), parts[1].strip()
                collected.append(
                    {
                        "company": company,
                        "role_title": title,
                        "url": entry.get("link", ""),
                        "source": f"rss:{url}",
                        "raw_description": entry.get("summary", title),
                    }
                )
        except Exception as exc:
            logger.error(f"Error leyendo feed RSS {url}: {exc}")
    return collected


def fetch_jobs_from_gmail_alerts(
    workspace: GoogleWorkspaceBridge,
    brain: GeminiBrain,
    gmail_query: str,
    max_emails: int = 10,
    db: Optional[TrackerDB] = None,
) -> List[Dict[str, str]]:
    """Read job-alert emails from Gmail and return raw job dicts.

    Already-processed message IDs are skipped when *db* is provided.
    """
    raw_emails = workspace.fetch_gmail_messages_by_query(
        gmail_query, max_results=max_emails
    )
    if not raw_emails:
        return []

    if db is not None:
        unseen = [
            m for m in raw_emails if not db.is_email_processed(m.get("message_id", ""))
        ]
        skipped = len(raw_emails) - len(unseen)
        if skipped:
            logger.info(
                f"[Scout-Gmail] {skipped} correo(s) omitido(s) porque ya fueron procesados."
            )
        raw_emails = unseen

    if not raw_emails:
        return []

    logger.info(
        f"[Scout-Gmail] Procesando {len(raw_emails)} correo(s) nuevo(s) de alertas laborales..."
    )
    extracted: List[Dict[str, str]] = []
    for mail in raw_emails:
        try:
            postings = brain.parse_job_alert_email(mail)
            for p in postings:
                extracted.append(
                    {
                        "company": p.company,
                        "role_title": p.role_title,
                        "url": p.url,
                        "source": f"gmail_alert:{mail.get('sender', 'unknown')}",
                        "raw_description": (
                            f"[{mail.get('date', '')}] {p.summary_description}"
                        ),
                    }
                )
            if db is not None and mail.get("message_id"):
                db.mark_email_processed(mail["message_id"])
        except Exception as exc:
            logger.warning(
                f"[Scout-Gmail] Correo omitido por error al parsear "
                f"'{mail.get('subject', '')[:60]}': {str(exc)[:140]}"
            )

    logger.info(
        f"[Scout-Gmail] Se extrajeron {len(extracted)} vacantes individuales desde Gmail."
    )
    return extracted


def _extract_clean_job_description(
    full_body_text: str, container_text: str
) -> tuple[str, bool]:
    """Strip portal navigation chrome and detect closed listings.

    Returns (cleaned_description, is_closed).
    """
    closed_markers = [
        "no longer accepting applications",
        "ya no se aceptan solicitudes",
        "esta oferta ya no acepta solicitudes",
    ]
    is_closed = any(m in full_body_text.lower() for m in closed_markers)

    if container_text and len(container_text.strip()) > 200:
        clean = re.sub(r"\s+", " ", container_text).strip()
        for prefix in ["About the job ", "Acerca del empleo ", "Sobre a vaga "]:
            if clean.startswith(prefix):
                clean = clean[len(prefix):].strip()
        return clean, is_closed

    for marker in [
        "About the job",
        "Acerca del empleo",
        "Sobre a vaga",
        "Job description",
        "Descripción del empleo",
    ]:
        idx = full_body_text.find(marker)
        if idx != -1:
            sliced = full_body_text[idx + len(marker):].strip()
            if len(sliced) > 200:
                return sliced, is_closed

    return full_body_text, is_closed


async def enrich_jobs_with_playwright(
    jobs: List[Dict[str, str]],
    max_to_visit: int = 10,
) -> List[Dict[str, str]]:
    """Navigate job URLs via Playwright to fetch full descriptions and brand colours.

    Returns the same list with enriched fields added in-place; falls back to the
    original list if Playwright is unavailable.
    """
    if not roles.browser_allowed():
        logger.info("[Enricher-Web] Rol cloud: enriquecimiento web diferido al Local_Worker.")
        return jobs
    if not PLAYWRIGHT_AVAILABLE or not jobs:
        return jobs

    logger.info(
        f"[Enricher-Web] Navegando hasta {min(len(jobs), max_to_visit)} vacante(s) "
        "para extraer detalle completo..."
    )
    visited = 0
    try:
        async with async_playwright() as p:
            # Launch the full Chromium in headed config and hide it with --headless=new.
            # Playwright's headless=True uses chrome-headless-shell, which cannot decrypt the
            # cookies the headed --mode login browser stored in the profile and deletes them,
            # wiping the LinkedIn session on every run.
            context = await p.chromium.launch_persistent_context(
                user_data_dir=str(BROWSER_PROFILE_DIR),
                headless=False,
                args=["--headless=new"],
                viewport={"width": 1280, "height": 900},
            )
            page = context.pages[0] if context.pages else await context.new_page()
            # A visibly headless identity gets the LinkedIn session revoked; never visit without the mask.
            if not await apply_headed_identity(context, page, BROWSER_PROFILE_DIR):
                logger.error(
                    "[Enricher-Web] No se pudo igualar la identidad del navegador headless; "
                    "se omite esta corrida para no invalidar la sesión de LinkedIn."
                )
                await context.close()
                return jobs

            for job in jobs:
                if visited >= max_to_visit:
                    break
                url = (job.get("url") or "").strip()
                if (
                    not url
                    or not url.startswith("http")
                    or "ejemplo-jobs.latam" in url
                ):
                    continue

                try:
                    await page.goto(
                        url, wait_until="domcontentloaded", timeout=22000
                    )
                    await page.wait_for_timeout(2000)

                    for btn_text in [
                        "Show more",
                        "Ver más",
                        "Mostrar más",
                        "See more",
                    ]:
                        btn = page.locator(
                            f"button:has-text('{btn_text}')"
                        ).first
                        if await btn.count() > 0:
                            try:
                                await btn.click(timeout=1500)
                                await page.wait_for_timeout(600)
                            except Exception:
                                pass

                    body_text = re.sub(
                        r"\s+", " ", await page.inner_text("body")
                    ).strip()

                    # Collect location/modality header metadata
                    header_meta = ""
                    for h_sel in [
                        ".job-details-jobs-unified-top-card__primary-description-container",
                        ".job-details-jobs-unified-top-card__tertiary-description-container",
                        ".jobs-unified-top-card__primary-description",
                        ".topcard__flavor-row",
                    ]:
                        h_loc = page.locator(h_sel).first
                        if await h_loc.count() > 0:
                            try:
                                h_txt = re.sub(
                                    r"\s+",
                                    " ",
                                    await h_loc.inner_text(timeout=1200),
                                ).strip()
                                if h_txt and h_txt not in header_meta:
                                    header_meta = (
                                        f"{header_meta} | {h_txt}".strip(" |")
                                    )
                            except Exception:
                                pass

                    # Extract hiring team LinkedIn profiles
                    hiring_team_data = await page.evaluate(
                        """() => {
                            const results = [];
                            const seen = new Set();
                            const selectors = [
                                '.hirer-card__hirer-information a[href*="/in/"]',
                                '.jobs-poster__name a[href*="/in/"]',
                                'a[href*="/in/"]'
                            ];
                            for (const sel of selectors) {
                                document.querySelectorAll(sel).forEach(a => {
                                    const containerText = (a.closest('section, div')?.innerText || '').toLowerCase();
                                    const isHirerBlock = sel !== 'a[href*="/in/"]' ||
                                        containerText.includes('hiring team') ||
                                        containerText.includes('equipo de contratación') ||
                                        containerText.includes('meet the hiring') ||
                                        containerText.includes('job poster') ||
                                        containerText.includes('anunciante del empleo');
                                    if (!isHirerBlock) return;
                                    const href = (a.href || '').split('?')[0].trim();
                                    const rawName = (a.innerText || '').split('\\n')[0].trim();
                                    if (href && rawName && rawName.length > 2 && !seen.has(href)) {
                                        seen.add(href);
                                        results.push({ name: rawName, url: href });
                                    }
                                });
                                if (results.length > 0) break;
                            }
                            return results.slice(0, 3);
                        }"""
                    )
                    if hiring_team_data:
                        job["hiring_team_json"] = json.dumps(
                            hiring_team_data, ensure_ascii=False
                        )

                    # Extract dominant brand colour from company logo
                    logo_hex: str = await page.evaluate(
                        """async () => {
                            const logoImg = document.querySelector(
                                '.job-details-jobs-unified-top-card__container--two-pane img, ' +
                                '.jobs-unified-top-card__company-logo, ' +
                                '.topcard__org-name-link img, ' +
                                'a[data-tracking-control-name*="company-logo"] img'
                            );
                            if (!logoImg || !logoImg.src) return '';
                            try {
                                const img = new Image();
                                img.crossOrigin = 'Anonymous';
                                img.src = logoImg.src;
                                await new Promise((res, rej) => { img.onload = res; img.onerror = rej; setTimeout(rej, 1500); });
                                const canvas = document.createElement('canvas');
                                canvas.width = 32;
                                canvas.height = 32;
                                const ctx = canvas.getContext('2d');
                                ctx.drawImage(img, 0, 0, 32, 32);
                                const data = ctx.getImageData(0, 0, 32, 32).data;
                                const counts = {};
                                let bestHex = '';
                                let bestCount = 0;
                                for (let i = 0; i < data.length; i += 4) {
                                    const r = data[i], g = data[i+1], b = data[i+2], a = data[i+3];
                                    if (a < 180) continue;
                                    const maxC = Math.max(r, g, b), minC = Math.min(r, g, b);
                                    if (maxC - minC < 35) continue;
                                    if (maxC > 245 && minC > 220) continue;
                                    const hex = '#' + [r, g, b].map(v => v.toString(16).padStart(2, '0')).join('').toUpperCase();
                                    counts[hex] = (counts[hex] || 0) + 1;
                                    if (counts[hex] > bestCount) { bestCount = counts[hex]; bestHex = hex; }
                                }
                                return bestHex;
                            } catch (e) {
                                return '';
                            }
                        }"""
                    )
                    if logo_hex:
                        job["brand_color"] = logo_hex

                    # Extract full job description from known containers
                    container_text = ""
                    for sel in [
                        "#job-details",
                        ".jobs-description__content",
                        ".jobs-box__html-content",
                        ".show-more-less-html__markup",
                        "[data-testid='job-description']",
                    ]:
                        loc = page.locator(sel).first
                        if await loc.count() > 0:
                            try:
                                candidate = await loc.inner_text(timeout=1500)
                                if len(candidate.strip()) > len(container_text):
                                    container_text = candidate.strip()
                            except Exception:
                                pass

                    if any(
                        k in body_text[:400].lower()
                        for k in [
                            "sign in",
                            "iniciar sesión",
                            "join linkedin",
                            "únete a linkedin",
                        ]
                    ):
                        job["web_status_note"] = (
                            "No se pudo leer el detalle completo "
                            "(requiere iniciar sesión en el portal)."
                        )
                        logger.warning(
                            f"[Enricher-Web] Muro de login en {url[:60]}. "
                            "Ejecuta '--mode login' para guardar sesión."
                        )
                    elif len(body_text) > 300:
                        job_desc_clean, is_closed = _extract_clean_job_description(
                            body_text, container_text
                        )
                        status_prefix = (
                            "[AVISO CERRADO: No longer accepting applications] "
                            if is_closed
                            else ""
                        )
                        header_prefix = (
                            f"[HEADER UBICACIÓN/MODALIDAD]: {header_meta}\n"
                            if header_meta
                            else ""
                        )
                        job["is_closed"] = "true" if is_closed else "false"
                        job["raw_description"] = (
                            f"{status_prefix}{header_prefix}"
                            f"[EMAIL SNIPPET]: {job['raw_description']}\n\n"
                            f"[FULL WEB POSTING]: {job_desc_clean[:9000]}"
                        )
                        job["enriched"] = "true"
                        job["web_status_note"] = status_prefix.strip()
                        hirer_tag = (
                            f" | Hirer: {hiring_team_data[0]['name']}"
                            if hiring_team_data
                            else ""
                        )
                        color_tag = f" | LogoColor: {logo_hex}" if logo_hex else ""
                        closed_tag = " | CERRADA" if is_closed else ""
                        logger.info(
                            f"[Enricher-Web] Descripción limpia extraída "
                            f"({len(job_desc_clean)} chars{closed_tag}"
                            f"{hirer_tag}{color_tag}) "
                            f"-> {job['role_title']} @ {job['company']}"
                        )

                    visited += 1
                    await page.wait_for_timeout(1500)

                except Exception as nav_exc:
                    job["web_status_note"] = (
                        f"Error al navegar la publicación: {str(nav_exc)[:100]}"
                    )
                    logger.warning(
                        f"[Enricher-Web] No se pudo leer {url[:60]}: {nav_exc}"
                    )

            await context.close()
    except Exception as exc:
        logger.error(f"[Enricher-Web] Error iniciando Playwright: {exc}")

    return jobs


# ---------------------------------------------------------------------------
# ScoutAgent
# ---------------------------------------------------------------------------


class ScoutAgent(BaseAgent):
    """Pipeline stage 1 — collect job alerts and score them against cv_master.

    Responsibilities:
    1. Fetch job alerts from Gmail (incrementally, since last run) and RSS feeds.
    2. Deduplicate against TrackerDB.
    3. Pre-filter with a lower score threshold (min_score − 12) in batches of 15.
    4. Enrich short-listed postings via Playwright (full description + brand colour).
    5. Score enriched candidates at the final threshold.
    6. Persist all evaluated jobs (both "found" and "ignored") to TrackerDB.

    Constructor parameters
    ----------------------
    db : TrackerDB
        Injected persistence layer.
    brain : GeminiBrain
        Injected LLM client.
    cv_master : dict
        Loaded cv_master.json content.
    config : AppConfig
        Validated application configuration.
    workspace : GoogleWorkspaceBridge
        Injected Gmail / Calendar connector.
    injected_jobs : list[dict], optional
        When provided, skip Gmail/RSS ingestion and use this list directly
        (useful in tests and backtest mode).
    """

    def __init__(
        self,
        db: TrackerDB,
        brain: GeminiBrain,
        cv_master: Dict[str, Any],
        config: AppConfig,
        workspace: GoogleWorkspaceBridge,
        injected_jobs: Optional[List[Dict[str, str]]] = None,
        notifier: Optional[Notifier] = None,
        enrich: bool = True,
    ) -> None:
        super().__init__(db=db, brain=brain, cv_master=cv_master, config=config, notifier=notifier)
        self.workspace = workspace
        self.injected_jobs = injected_jobs
        # enrich=False (cloud role): never open the browser; accepted jobs are stored
        # with enrichment_state='pending' for the Local_Worker.
        self.enrich = enrich

    async def run(self) -> List[int]:
        """Execute the full scout pipeline and return IDs of "found" applications."""
        scout_cfg = self.config.agents.get("scout")
        # min_score lives at the top-level AppConfig field; scout-specific
        # overrides can be supplied via extra YAML fields on the AgentSchedule.
        min_score: int = int(
            getattr(scout_cfg, "min_score", None) or self.config.min_score
        )
        pre_filter_score: int = max(55, min_score - 12)

        candidates = await self._collect_candidates(scout_cfg)
        new_candidates = self._deduplicate(candidates)

        if not new_candidates:
            logger.info("[Scout] Sin vacantes nuevas sin evaluar.")
            return []

        return await self._evaluate_and_persist(
            new_candidates, min_score, pre_filter_score
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _collect_candidates(
        self, scout_cfg: Any
    ) -> List[Dict[str, str]]:
        """Return raw candidate jobs from injected list, Gmail, or RSS."""
        if self.injected_jobs is not None:
            return list(self.injected_jobs)

        run_started_epoch = int(time.time())

        # AgentSchedule uses extra="allow", so extra YAML keys land in
        # model_extra (Pydantic v2) or as plain attributes via __getattr__.
        def _extra(key: str, default: Any = None) -> Any:
            if scout_cfg is None:
                return default
            extras = getattr(scout_cfg, "model_extra", {}) or {}
            if key in extras:
                return extras[key]
            return getattr(scout_cfg, key, default)

        base_query: str = _extra("gmail_alerts_query", "")
        last_epoch_str = self.db.get_state("last_scout_gmail_epoch")

        if base_query and last_epoch_str:
            clean_q = re.sub(r"\bnewer_than:\S+", "", base_query).strip()
            gmail_query = f"{clean_q} after:{last_epoch_str}"
            logger.info(
                f"[Scout-Gmail] Buscando solo correos posteriores a la última "
                f"revisión (after:{last_epoch_str})..."
            )
        else:
            gmail_query = base_query

        from_gmail = (
            fetch_jobs_from_gmail_alerts(
                self.workspace,
                self.brain,
                gmail_query,
                max_emails=25,
                db=self.db,
            )
            if gmail_query
            else []
        )
        if base_query:
            self.db.set_state("last_scout_gmail_epoch", str(run_started_epoch))

        rss_feeds: List[str] = _extra("rss_feeds", [])
        from_rss = fetch_jobs_from_rss(rss_feeds)

        return from_gmail + from_rss

    def _deduplicate(
        self, candidates: List[Dict[str, str]]
    ) -> List[Dict[str, str]]:
        """Remove jobs already in TrackerDB and within-batch duplicates."""
        new: List[Dict[str, str]] = []
        seen: set[str] = set()
        for job in candidates:
            h = self.db.compute_hash(
                job["company"], job["role_title"], job.get("url", "")
            )
            if h not in seen and not self.db.exists(h):
                seen.add(h)
                new.append(job)
        return new

    async def _evaluate_and_persist(
        self,
        new_candidates: List[Dict[str, str]],
        min_score: int,
        pre_filter_score: int,
    ) -> List[int]:
        """Batch-evaluate candidates, optionally enrich via web, and persist."""
        logger.info(
            f"[Scout] Pre-evaluando {len(new_candidates)} oportunidades nuevas en lotes..."
        )
        batch_size = 15
        total_batches = (len(new_candidates) + batch_size - 1) // batch_size
        preselected_for_web: List[Dict[str, str]] = []
        preselected_evals: List[ScoutEvaluation] = []
        discarded_fast: List[tuple[Dict[str, str], ScoutEvaluation]] = []

        for i in range(0, len(new_candidates), batch_size):
            batch_num = i // batch_size + 1
            chunk = new_candidates[i : i + batch_size]
            try:
                evaluations = self.brain.evaluate_jobs_batch(
                    self.cv_master, chunk, pre_filter_score
                )
                for job, evaluation in zip(chunk, evaluations):
                    url = job.get("url", "")
                    if (
                        evaluation.score >= pre_filter_score
                        and url.startswith("http")
                        and "ejemplo-jobs.latam" not in url
                    ):
                        preselected_for_web.append(job)
                        preselected_evals.append(evaluation)
                    else:
                        discarded_fast.append((job, evaluation))
                logger.info(
                    f"[Scout] Lote {batch_num}/{total_batches} evaluado "
                    f"({len(chunk)} vacantes)."
                )
            except Exception as exc:
                logger.warning(
                    f"[Scout] Lote {batch_num}/{total_batches} no pudo evaluarse "
                    f"({len(chunk)} vacantes). Motivo: {str(exc)[:180]}"
                )

        found_ids: List[int] = []
        defer = not self.enrich

        # Persist fast-discarded jobs (below pre-filter or no URL)
        for job, evaluation in discarded_fast:
            evaluation.decision = "found" if evaluation.score >= min_score else "ignored"
            row_id = self.db.insert_scouted_job(
                company=job["company"],
                role_title=job["role_title"],
                url=job.get("url", ""),
                source=job.get("source", "manual"),
                raw_description=job["raw_description"],
                evaluation=evaluation,
                brand_color=job.get("brand_color", ""),
                enrichment_state="pending" if defer and evaluation.decision == "found" else None,
            )
            if row_id and evaluation.decision == "found":
                found_ids.append(row_id)

        if defer and preselected_for_web:
            # Cloud role: keep the pre-filter score, no browser; the Local_Worker
            # enriches and rescores later (and discards below min_score).
            logger.info(
                "[Scout] Enriquecimiento web diferido al Local_Worker para %d vacante(s); "
                "se guardan con enrichment_state='pending'.",
                len(preselected_for_web),
            )
            for job, evaluation in zip(preselected_for_web, preselected_evals):
                evaluation.decision = "found"
                row_id = self.db.insert_scouted_job(
                    company=job["company"],
                    role_title=job["role_title"],
                    url=job.get("url", ""),
                    source=job.get("source", "manual"),
                    raw_description=job["raw_description"],
                    evaluation=evaluation,
                    brand_color=job.get("brand_color", ""),
                    enrichment_state="pending",
                )
                if row_id:
                    found_ids.append(row_id)
            return found_ids

        # Enrich with Playwright, then do a final full-score evaluation
        if preselected_for_web:
            enriched_jobs = await enrich_jobs_with_playwright(
                preselected_for_web, max_to_visit=10
            )
            for i in range(0, len(enriched_jobs), batch_size):
                chunk = enriched_jobs[i : i + batch_size]
                try:
                    final_evals = self.brain.evaluate_jobs_batch(
                        self.cv_master, chunk, min_score
                    )
                    for job, evaluation in zip(chunk, final_evals):
                        if job.get("is_closed") == "true":
                            evaluation.decision = "ignored"
                            evaluation.red_flags.append(
                                "Vacante cerrada en el portal "
                                "(No longer accepting applications)."
                            )
                        row_id = self.db.insert_scouted_job(
                            company=job["company"],
                            role_title=job["role_title"],
                            url=job.get("url", ""),
                            source=job.get("source", "manual"),
                            raw_description=job["raw_description"],
                            evaluation=evaluation,
                            brand_color=job.get("brand_color", ""),
                        )
                        if row_id and evaluation.decision == "found":
                            found_ids.append(row_id)
                            logger.info(
                                f"[Scout] MATCH CONFIRMADO #{row_id}: "
                                f"{job['role_title']} @ {job['company']} "
                                f"(Score: {evaluation.score})"
                            )
                except Exception as exc:
                    logger.warning(
                        f"[Scout] Re-evaluación final fallida: {str(exc)[:180]}"
                    )

        return found_ids
