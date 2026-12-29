"""argparse entry point; wires dependencies; daemon/scheduler setup."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from jobnews import backtest as backtest_module
from jobnews import backup as backup_module
from jobnews import browser as browser_module
from jobnews import config as config_module
from jobnews import health as health_module
from jobnews.agents.apply import ApplyAgent
from jobnews.agents.base import BaseAgent
from jobnews.agents.inbox import InboxAgent
from jobnews.agents.prep import PrepAgent
from jobnews.agents.scout import ScoutAgent, enrich_jobs_with_playwright, fetch_jobs_from_gmail_alerts
from jobnews.agents.status import StatusAgent
from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, load_config
from jobnews.db import DatabaseError, TrackerDB
from jobnews.google_workspace import GoogleWorkspaceBridge
from jobnews.llm_client import make_gemini_brain
from jobnews.logging_setup import configure_logging
from jobnews.models import ConfigurationError
from jobnews.notifier import Notifier, make_loop_alert
from jobnews.security import check_cloud_secret_perms
from jobnews import telegram_bot
from jobnews.roles import Role, agents_for_role, resolve_role, set_active_role

logger = logging.getLogger(__name__)

MODES = ("once", "daemon", "demo", "backtest", "login", "worker", "backup", "restore", "add", "regenerate", "applied")
# Modes added by the cloud-hybrid deployment.
CLOUD_MODES = ("worker", "backup", "restore")

# Order in which agents run in `once` / `demo` modes (same as the legacy script;
# the status report is printed last).
AGENT_ORDER = ("scout", "tailor", "apply", "inbox", "prep", "status")

DEMO_JOBS: List[Dict[str, str]] = [
    {
        "company": "FinTech Regional LATAM",
        "role_title": "Engineering Manager — Payments & Investments",
        "url": "https://ejemplo-jobs.latam/em-fintech-001",
        "source": "demo_seed",
        "raw_description": (
            "Buscamos un Engineering Manager con experiencia liderando múltiples squads "
            "en entornos Fintech o E-commerce de alto volumen."
        ),
    },
    {
        "company": "Startup Frontend Only",
        "role_title": "Senior React & iOS Mobile Developer",
        "url": "https://ejemplo-jobs.latam/fe-mobile-002",
        "source": "demo_seed",
        "raw_description": "Buscamos desarrollador hands-on experto en React, TypeScript y Swift iOS nativo.",
    },
]


@dataclass
class App:
    """Container for all wired dependencies."""

    config: AppConfig
    db: TrackerDB
    brain: Any
    workspace: GoogleWorkspaceBridge
    cv_master: Dict[str, Any]
    agents: Dict[str, BaseAgent]
    dry_run: bool = False
    telegram: Optional[Any] = None
    role: Role = Role.STANDALONE
    _cleanup: contextlib.ExitStack = field(default_factory=contextlib.ExitStack, repr=False)

    def close(self) -> None:
        """Release dry-run resources (temp dirs, module patches). Idempotent."""
        self._cleanup.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jobnews", description="Automated job-search pipeline"
    )
    parser.add_argument("--mode", choices=MODES, default="demo", help="Execution mode.")
    parser.add_argument(
        "--role", choices=[r.value for r in Role], default=None,
        help="Deployment role (overrides JOBNEWS_ROLE and config.yaml; default: standalone).",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Run agent logic without writing to DB, Gmail or filesystem.",
    )
    parser.add_argument(
        "--reset-db", action="store_true",
        help="Drop and recreate the tracker schema (asks for confirmation).",
    )
    parser.add_argument(
        "--config", type=Path, default=config_module.CONFIG_PATH,
        help="Path to config.yaml.",
    )
    parser.add_argument(
        "--simulate", action="store_true",
        help="Use the stub LLM brain instead of calling Gemini.",
    )
    parser.add_argument(
        "--file", type=Path, default=None,
        help="Backup file (.db.gz) to restore in --mode restore.",
    )
    parser.add_argument(
        "--max-emails", type=int, default=25,
        help="Max historical alert emails to read in --mode backtest (default: 25).",
    )
    parser.add_argument(
        "--enrich-top", type=int, default=0,
        help="In --mode backtest, read the full web description of the top N jobs with "
        "Playwright and rescore them (default: 0 = off).",
    )
    regen = parser.add_argument_group("--mode regenerate", "Regenerate the CV and cover letter of a drafted application.")
    regen.add_argument("--id", type=int, default=None, help="Application id (required).")
    regen.add_argument(
        "--feedback", default="",
        help="Optional comments that guide the new version (max 1000 characters).",
    )
    add = parser.add_argument_group("--mode add", "Manually add a job in the 'found' status.")
    add.add_argument("--company", default=None, help="Company name (required).")
    add.add_argument("--title", default=None, help="Role title (required).")
    add.add_argument("--url", default="", help="Job URL (optional, http/https).")
    desc = add.add_mutually_exclusive_group()
    desc.add_argument("--description", default=None, help="Job description text.")
    desc.add_argument(
        "--description-file", default=None,
        help="File with the job description; '-' reads standard input.",
    )
    add.add_argument("--brand-color", default="", help="Brand color as hex, e.g. #112233.")
    add.add_argument(
        "--tailor-now", action="store_true",
        help="Run the Tailor agent right after the job is created.",
    )
    return parser


def load_cv_master(path: Path = config_module.CV_MASTER_PATH) -> Dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


class DryRunTrackerDB(TrackerDB):
    """TrackerDB operating on a throwaway copy of the real DB.

    Reads see real data, mutations are applied to the copy only, so the pipeline
    behaves realistically while the real file is never opened for writing.
    """

    def __init__(self, real_path: Path, tmp_dir: Path) -> None:
        self.real_path = Path(real_path)
        tmp_path = Path(tmp_dir) / "tracker_dryrun.db"
        if self.real_path.exists():
            shutil.copyfile(self.real_path, tmp_path)
        else:
            logger.info("DRY-RUN: %s does not exist; using an empty temporary DB", self.real_path)
        super().__init__(tmp_path)


class DryRunWorkspace(GoogleWorkspaceBridge):
    """Gmail/Calendar bridge that reads normally but never writes drafts or token.json."""

    def _authenticate(self) -> Any:
        creds = None
        if config_module.GOOGLE_TOKEN_PATH.exists():
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from jobnews.google_workspace import GOOGLE_SCOPES

            creds = Credentials.from_authorized_user_file(
                str(config_module.GOOGLE_TOKEN_PATH), GOOGLE_SCOPES
            )
            if not creds.valid and creds.expired and creds.refresh_token:
                creds.refresh(Request())  # in memory only; token.json is not rewritten
        if not creds or not creds.valid:
            raise RuntimeError("DRY-RUN: no valid Google token; interactive auth skipped")
        return creds

    def _persist_token(self, creds: Any) -> None:
        """Dry-run never rewrites token.json."""

    def create_gmail_draft(
        self, to_email: str, subject: str, body_text: str, thread_id: str = ""
    ) -> str:
        logger.info("DRY-RUN would create Gmail draft to=%s subject=%r", to_email, subject)
        return "dry-run-draft"


_PATCHED_MODULES = (
    "jobnews.config",
    "jobnews.renderer",
    "jobnews.google_workspace",
    "jobnews.agents.prep",
    "jobnews.agents.tailor",
    "jobnews.agents.apply",
)


def _redirect_paths(stack: contextlib.ExitStack, out_dir: Path, profile_dir: Path) -> None:
    """Point OUTPUT_DIR / BROWSER_PROFILE_DIR (imported by value) at temp dirs."""
    import importlib

    replacements = {"OUTPUT_DIR": out_dir, "BROWSER_PROFILE_DIR": profile_dir}
    for mod_name in _PATCHED_MODULES:
        mod = importlib.import_module(mod_name)
        for attr, value in replacements.items():
            if hasattr(mod, attr):
                old = getattr(mod, attr)
                setattr(mod, attr, value)
                stack.callback(setattr, mod, attr, old)


def build_app(
    config_path: Path = config_module.CONFIG_PATH,
    *,
    simulate: bool = False,
    injected_jobs: Optional[List[Dict[str, str]]] = None,
    dry_run: bool = False,
    notifier: Optional[Notifier] = None,
    role: Role = Role.STANDALONE,
) -> App:
    """Construct every dependency and agent via constructor injection.

    With ``dry_run`` the DB, Gmail and output directories are replaced by
    non-persistent stand-ins; call ``App.close()`` to clean up.
    """
    config = load_config(Path(config_path))
    # Browser launch sites consult the active role (the cloud role never opens the profile).
    set_active_role(role)
    stack = contextlib.ExitStack()
    try:
        if dry_run:
            tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="jobnews_dryrun_")))
            (tmp / "output").mkdir()
            (tmp / "profile").mkdir()
            _redirect_paths(stack, tmp / "output", tmp / "profile")
            db: TrackerDB = DryRunTrackerDB(config_module.DB_PATH, tmp)
            workspace: GoogleWorkspaceBridge = DryRunWorkspace(config.timezone)
        else:
            db = TrackerDB(config_module.DB_PATH)
            workspace = GoogleWorkspaceBridge(
                config.timezone, state=db, interactive=role is not Role.CLOUD
            )
        brain = make_gemini_brain(config, simulate=simulate)
        cv_master = load_cv_master()
    except BaseException:
        stack.close()
        raise
    if dry_run or role is Role.WORKER:
        notifier = None  # dry-run never sends; the worker has no Telegram bot
    agents: Dict[str, BaseAgent] = {
        "scout": ScoutAgent(db, brain, cv_master, config, workspace,
                            injected_jobs=injected_jobs, notifier=notifier,
                            enrich=role is not Role.CLOUD),
        "tailor": TailorAgent(db, brain, cv_master, config, notifier),
        "inbox": InboxAgent(db, brain, cv_master, config, workspace, notifier),
        "prep": PrepAgent(db, brain, cv_master, config, notifier),
        "apply": ApplyAgent(db, brain, cv_master, config, notifier),
        "status": StatusAgent(db, brain, cv_master, config, notifier),
    }
    if role is Role.CLOUD:
        # Apply drives the LinkedIn browser profile and runs only on the Local_Worker.
        agents.pop("apply")
        logger.info("Cloud role: Scout runs without web enrichment (deferred to the Local_Worker)")
    app = App(config, db, brain, workspace, cv_master, agents, dry_run=dry_run, role=role)
    app._cleanup = stack
    return app


def enabled_agents(app: App) -> List[str]:
    """Names of agents enabled in config, in pipeline order."""
    result = []
    for name in AGENT_ORDER:
        sched = app.config.agents.get(name)
        if sched is not None and sched.enabled:
            result.append(name)
    return result


async def run_once(app: App, names: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Run agents sequentially via run_safe.

    Like the legacy script, the default runs every agent in AGENT_ORDER
    (scout, tailor, apply, inbox, prep, status) regardless of ``enabled`` flags,
    which only govern the daemon schedule.
    """
    results: Dict[str, Any] = {}
    for name in names if names is not None else agents_for_role(getattr(app, "role", Role.STANDALONE), AGENT_ORDER):
        if name not in app.agents:
            logger.info("Agent %s is not available in role %s; skipped", name, getattr(app, "role", Role.STANDALONE).value)
            continue
        logger.info("Running agent %s", name)
        results[name] = await app.agents[name].run_safe()
    return results


async def run_demo(app: App) -> Dict[str, Any]:
    """Run the full pipeline once on seeded demo jobs, regardless of schedule."""
    return await run_once(app, agents_for_role(getattr(app, "role", Role.STANDALONE), AGENT_ORDER))


DEFAULT_APPLY_INTERVAL_MINUTES = 15

# Daemon parity with the legacy script (job_scout_and_tailor / job_inbox_and_prep):
# these agents have no cron of their own; they run right after their parent.
# An `enabled: false` entry for the chained agent opts out of the chain.
CHAINED_AFTER = {"tailor": "scout", "prep": "inbox"}


def _agent_enabled(config: AppConfig, name: str, *, default: bool = False) -> bool:
    sched = config.agents.get(name)
    return default if sched is None else bool(sched.enabled)


def chain_active(config: AppConfig, child: str) -> bool:
    """True if ``child`` (tailor/prep) runs after its parent agent in the daemon."""
    parent = CHAINED_AFTER[child]
    return _agent_enabled(config, parent) and _agent_enabled(config, child, default=True)


def apply_scheduled(config: AppConfig) -> bool:
    """Apply runs on an interval unless an `apply` entry sets enabled: false."""
    return _agent_enabled(config, "apply", default=True)


def apply_interval_minutes(config: AppConfig) -> int:
    """Interval for Apply: apply entry extra field, else top-level field, else 15."""
    sched = config.agents.get("apply")
    extra = (sched.model_extra or {}) if sched is not None else {}
    for raw in (extra.get("apply_interval_minutes"),
                getattr(config, "apply_interval_minutes", None)):
        if raw is None:
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 0
        if value >= 1:
            return value
        logger.warning("Invalid apply_interval_minutes=%r; using next fallback", raw)
    return DEFAULT_APPLY_INTERVAL_MINUTES


def build_scheduler(app: App):
    """Create an AsyncIOScheduler mirroring the legacy daemon schedule.

    * scout, inbox, status: one cron job per configured time. Scout is followed
      by Tailor and Inbox by Prep inside the same job (legacy
      ``job_scout_and_tailor`` / ``job_inbox_and_prep``); Tailor/Prep are
      skipped if their parent failed, as the legacy exception would have done,
      but Tailor runs even when Scout found nothing new.
    * tailor / prep own cron times are ignored (chained-only is the legacy
      behaviour, and avoids running them twice); this is logged at INFO.
    * apply: fixed interval (default 15 min, ``apply_interval_minutes``).
    Every job goes through ``run_safe``, uses max_instances=1 + coalesce, and an
    asyncio.Lock per agent shared by all paths prevents overlapping runs.
    """
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger

    config = app.config
    scheduler = AsyncIOScheduler(timezone=config.timezone)
    locks: Dict[str, asyncio.Lock] = {name: asyncio.Lock() for name in AGENT_ORDER}
    scheduler.agent_locks = locks  # exposed for tests / introspection
    chained = {parent: child for child, parent in CHAINED_AFTER.items()}

    async def run_locked(name: str) -> Any:
        async with locks[name]:
            return await app.agents[name].run_safe()

    def make_job(name: str):
        child = chained.get(name)

        async def job() -> None:
            result = await run_locked(name)
            if child is not None and result is not None and chain_active(config, child):
                await run_locked(child)

        job.__name__ = f"job_{name}" + (f"_and_{child}" if child else "")
        return job

    job_opts = dict(max_instances=1, coalesce=True, misfire_grace_time=None)
    for name in ("scout", "inbox", "status"):
        sched = config.agents.get(name)
        if sched is None or not sched.enabled:
            continue
        job = make_job(name)
        for t in sched.times:
            hour, minute = (int(p) for p in t.split(":"))
            scheduler.add_job(
                job,
                CronTrigger(
                    day_of_week=",".join(sched.days),
                    hour=hour,
                    minute=minute,
                    timezone=config.timezone,
                ),
                id=f"{name}@{t}",
                name=name,
                **job_opts,
            )
    for child, parent in CHAINED_AFTER.items():
        own = config.agents.get(child)
        if own is not None and own.enabled and own.times:
            logger.info(
                "Agent %s own times (%s) are ignored: it runs right after %s",
                child, ",".join(own.times), parent,
            )
    if apply_scheduled(config) and "apply" in app.agents:
        scheduler.add_job(
            make_job("apply"),
            "interval",
            minutes=apply_interval_minutes(config),
            id="apply@interval",
            name="apply",
            **job_opts,
        )
    return scheduler


def log_schedule(
    config: AppConfig,
    log: Optional[logging.Logger] = None,
    scheduler: Any = None,
) -> None:
    """Log one INFO record per scheduled agent, including chained ones.

    Cron agents list days/times/timezone, Apply lists its interval, and chained
    agents read e.g. ``tailor: after scout``. Disabled agents are not listed.
    If a started ``scheduler`` is given, next_run is included.
    """
    log = log or logger
    next_runs: Dict[str, List[str]] = {}
    if scheduler is not None:
        for job in scheduler.get_jobs():
            nrt = getattr(job, "next_run_time", None)
            if nrt is not None:
                next_runs.setdefault(job.name, []).append(nrt.isoformat())
    for name in AGENT_ORDER:
        sched = config.agents.get(name)
        source = name
        if name in CHAINED_AFTER:
            if not chain_active(config, name):
                continue
            source = CHAINED_AFTER[name]
            msg = "Agent %s scheduled: after %s" % (name, source)
        elif name == "apply":
            if not apply_scheduled(config):
                continue
            if scheduler is not None and not any(j.name == "apply" for j in scheduler.get_jobs()):
                continue  # cloud role: Apply is not registered
            msg = "Agent apply scheduled: every %d minutes" % apply_interval_minutes(config)
        else:
            if sched is None or not sched.enabled:
                continue
            msg = "Agent %s scheduled: days=%s times=%s timezone=%s" % (
                name, ",".join(sched.days), ",".join(sched.times), config.timezone,
            )
        if source in next_runs:
            msg += " next_run=%s" % min(next_runs[source])
        log.info(msg)


def setup_telegram(
    app: App,
    notifier: Optional[telegram_bot.TelegramNotifier],
    *,
    environ: Optional[Dict[str, str]] = None,
    run_tailor: Optional[Callable[[], Awaitable[Any]]] = None,
) -> Optional[telegram_bot.TelegramControlPlane]:
    """Create the control plane from TELEGRAM_* env vars, or log why it is off.

    Env values are never logged. Dry-run never gets a bot.
    """
    if app.dry_run:
        logger.info("DRY-RUN: Telegram bot disabled; no messages will be sent")
        return None
    if getattr(app, "role", Role.STANDALONE) is Role.WORKER:
        logger.info("Worker role: Telegram bot disabled")
        return None
    env = os.environ if environ is None else environ
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = env.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.warning(
            "Running daemon without Telegram: TELEGRAM_BOT_TOKEN and/or TELEGRAM_CHAT_ID not set"
        )
        return None
    if not telegram_bot.telegram_available():
        logger.warning("Running daemon without Telegram: python-telegram-bot is not installed")
        return None
    plane = telegram_bot.TelegramControlPlane(
        app.db, app.brain, app.cv_master, app.config, token, chat_id,
        run_tailor=run_tailor,
    )
    if notifier is not None:
        notifier.bind(plane)
        workspace = getattr(app, "workspace", None)
        if hasattr(workspace, "set_alert"):
            workspace.set_alert(make_loop_alert(notifier))
    return plane


async def run_daemon(app: App) -> None:
    scheduler = build_scheduler(app)
    if getattr(app, "role", Role.STANDALONE) is Role.CLOUD and not app.dry_run:
        backup_module.register_backup_job(scheduler, app)
        health_module.register_health_job(scheduler, app)
    scheduler.start()
    log_schedule(app.config, logger, scheduler)
    plane = getattr(app, "telegram", None)
    tailor_lock = getattr(scheduler, "agent_locks", {}).get("tailor")
    agents = getattr(app, "agents", None) or {}
    if plane is not None and tailor_lock is not None and "tailor" in agents:

        async def run_tailor() -> Any:
            # Same lock as the scheduler: a manual trigger never overlaps a scheduled run.
            async with tailor_lock:
                return await agents["tailor"].run_safe()

        plane.set_run_tailor(run_tailor)

        async def run_one_tailor(app_id: int, regenerate: bool = False, feedback: str = "") -> Any:
            # Same Tailor_Lock as run_tailor and the scheduler: one generation at a time.
            async with tailor_lock:
                if regenerate:
                    return await agents["tailor"].run_one(app_id, regenerate=True, feedback=feedback)
                return await agents["tailor"].run_one(app_id)

        plane.set_run_one_tailor(run_one_tailor)
        plane.set_tailor_lock(tailor_lock)
    sync_api = None
    if getattr(app, "role", None) is Role.CLOUD and not app.dry_run:
        try:
            from jobnews import sync_api as sync_api_module
            sync_api = sync_api_module.start_sync_api(
                app.db, getattr(app.agents.get("status"), "notifier", None)
            )
        except ImportError:
            logger.error("Sync API disabled: install the 'cloud' extra (fastapi, uvicorn)")
    try:
        if plane is not None:
            try:
                if not await plane.start():
                    logger.warning("Telegram bot could not be started; continuing without it")
                elif getattr(app, "role", None) is Role.CLOUD:
                    await plane.send_text(f"Cloud daemon started (role={app.role.value})")
            except Exception as exc:  # message may embed request URLs; log type only
                logger.warning("Telegram bot failed to start (%s); continuing without it", type(exc).__name__)
        await asyncio.Event().wait()
    finally:
        if sync_api is not None:
            await sync_api.stop()
        if plane is not None:
            await plane.stop()
        scheduler.shutdown(wait=False)


BACKTEST_BATCH_SIZE = 15  # same batch size ScoutAgent uses for evaluate_jobs_batch
BACKTEST_HEADERS = ("company", "role", "score", "decision")


def format_backtest_table(rows: Sequence[Dict[str, Any]]) -> str:
    """Render rows (keys: company, role_title, score, decision) as an aligned text table."""
    body = [
        (
            str(r.get("company", "")),
            str(r.get("role_title", "")),
            str(r.get("score", "")),
            str(r.get("decision", "")),
        )
        for r in rows
    ]
    widths = [
        max([len(h)] + [len(row[i]) for row in body])
        for i, h in enumerate(BACKTEST_HEADERS)
    ]

    def fmt(cells: Sequence[str]) -> str:
        out = [
            cells[0].ljust(widths[0]),
            cells[1].ljust(widths[1]),
            cells[2].rjust(widths[2]),
            cells[3].ljust(widths[3]),
        ]
        return "  ".join(out).rstrip()

    lines = [fmt(BACKTEST_HEADERS), "  ".join("-" * w for w in widths)]
    lines.extend(fmt(row) for row in body)
    return "\n".join(lines)


def evaluate_backtest_jobs(app: App, jobs: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Score jobs with the brain in batches; never touches the DB."""
    min_score = int(app.config.min_score)
    rows: List[Dict[str, Any]] = []
    for i in range(0, len(jobs), BACKTEST_BATCH_SIZE):
        chunk = jobs[i : i + BACKTEST_BATCH_SIZE]
        try:
            evaluations = app.brain.evaluate_jobs_batch(app.cv_master, chunk, min_score)
        except Exception as exc:
            logger.warning("Backtest batch of %d jobs failed: %s", len(chunk), str(exc)[:180])
            evaluations = []
        for idx, job in enumerate(chunk):
            if idx < len(evaluations):
                score = evaluations[idx].score
                decision = "found" if score >= min_score else "ignored"
            else:
                score, decision = "-", "error"
            rows.append(
                {
                    "company": job.get("company", ""),
                    "role_title": job.get("role_title", ""),
                    "score": score,
                    "decision": decision,
                    "url": job.get("url", ""),
                    "raw_description": job.get("raw_description", ""),
                    "location_modality": (
                        evaluations[idx].location_modality_details if idx < len(evaluations) else ""
                    ),
                    "details": evaluations[idx].job_key_extract if idx < len(evaluations) else "",
                    "reasons": list(evaluations[idx].match_reasons) if idx < len(evaluations) else [],
                    "red_flags": list(evaluations[idx].red_flags) if idx < len(evaluations) else [],
                    "hiring_team": [],
                    "web_enriched": False,
                    "is_closed": False,
                }
            )
    return rows


def _dedupe_jobs(jobs: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    unique: List[Dict[str, str]] = []
    for job in jobs:
        h = TrackerDB.compute_hash(job.get("company", ""), job.get("role_title", ""), job.get("url", ""))
        if h not in seen:
            seen.add(h)
            unique.append(job)
    return unique


async def run_backtest(
    app: App,
    jobs: Optional[List[Dict[str, str]]] = None,
    *,
    max_emails: int = 25,
    enrich_top: int = 0,
    output_dir: Optional[Path] = None,
    write_report: bool = False,
    enrich_fn: Optional[backtest_module.EnrichFn] = None,
) -> List[Dict[str, Any]]:
    """Fetch historical alerts (or use ``jobs``), score them and print a summary table.

    Nothing is persisted to the DB or Gmail. With ``write_report`` a Markdown
    ranking is written under ``output_dir`` (default: config OUTPUT_DIR) and its
    path printed.
    """
    query = ""
    scout_cfg = app.config.agents.get("scout")
    extra = (scout_cfg.model_extra or {}) if scout_cfg else {}
    query = extra.get("backtest_gmail_query") or ""
    if jobs is None:
        if not query:
            logger.warning("No backtest_gmail_query configured under agents.scout")
            return []
        jobs = await asyncio.to_thread(
            fetch_jobs_from_gmail_alerts, app.workspace, app.brain, query, max_emails
        )
    jobs = _dedupe_jobs(jobs)
    logger.info("Backtest evaluating %d unique jobs", len(jobs))
    min_score = int(app.config.min_score)
    rows = backtest_module.sort_rows(await asyncio.to_thread(evaluate_backtest_jobs, app, jobs))
    if enrich_top > 0:
        rows = await backtest_module.enrich_and_rescore(
            app.brain, app.cv_master, rows, enrich_top, min_score,
            enrich_fn or enrich_jobs_with_playwright,
        )
    print(format_backtest_table(rows))
    if write_report:
        path = backtest_module.write_report(
            rows, query, min_score, output_dir or config_module.OUTPUT_DIR
        )
        print(f"\nCalibration finished. Full ranking report:\n{path}\n")
    return rows


def _resolve_role_from_args(args: argparse.Namespace) -> Role:
    """Role from --role, JOBNEWS_ROLE, config.yaml `role`, else standalone."""
    flag = getattr(args, "role", None)
    cfg_role: Optional[str] = None
    if not flag and not os.environ.get("JOBNEWS_ROLE", "").strip():
        try:
            cfg_role = load_config(Path(args.config)).role
        except ConfigurationError:
            cfg_role = None  # build_app reports the invalid config
    return resolve_role(flag, os.environ, cfg_role)


def build_worker(
    config_path: Path,
    *,
    simulate: bool = False,
    dry_run: bool = False,
    environ: Optional[Dict[str, str]] = None,
) -> Any:
    """Wire the Local_Worker: remote DB, file sync, ApplyAgent and EnrichmentAgent.

    ``--dry-run`` uses the read-only remote clients, so no mutating request is ever sent.
    """
    from jobnews.enrichment import EnrichmentAgent
    from jobnews.remote_db import (
        FileSync, ReadOnlyFileSync, ReadOnlyRemoteTrackerDB, RemoteNotifier, RemoteTrackerDB,
    )
    from jobnews.worker import Worker

    env = os.environ if environ is None else environ
    config = load_config(Path(config_path))
    token = env.get("SYNC_TOKEN", "").strip()
    if not config.sync_url:
        raise ConfigurationError(["worker mode requires sync_url in config.yaml"])
    if not token:
        raise ConfigurationError(["worker mode requires the SYNC_TOKEN environment variable"])
    # The worker role allows the persistent browser (roles.browser_allowed).
    set_active_role(Role.WORKER)
    db_cls, sync_cls = (
        (ReadOnlyRemoteTrackerDB, ReadOnlyFileSync) if dry_run else (RemoteTrackerDB, FileSync)
    )
    db = db_cls(config.sync_url, token)
    file_sync = sync_cls(config.sync_url, token)
    notifier = None if dry_run else RemoteNotifier(config.sync_url, token)
    brain = make_gemini_brain(config, simulate=simulate)
    cv_master = load_cv_master()
    apply_agent = ApplyAgent(db, brain, cv_master, config, notifier, file_sync=file_sync)
    enrichment_agent = EnrichmentAgent(db, brain, cv_master, config, notifier)
    return Worker(
        db, apply_agent, enrichment_agent,
        enrichment_interval_minutes=config.enrichment_interval_minutes,
        heartbeat=not dry_run,
    )


async def run_worker_mode(args: argparse.Namespace) -> int:
    from jobnews import worker as worker_module

    worker = build_worker(args.config, simulate=args.simulate, dry_run=args.dry_run)
    try:
        # A dry run does a single pass instead of looping forever.
        await worker_module.run_loop(worker, max_ticks=1 if args.dry_run else None)
    except worker_module.WorkerAlreadyRunningError as exc:
        logger.error("%s", exc)
        return 1
    return 0


def _read_add_description(args: argparse.Namespace) -> str:
    if args.description is not None:
        return args.description
    if args.description_file == "-":
        return sys.stdin.read()
    return Path(args.description_file).read_text(encoding="utf-8")


def _add_error(msg: str) -> int:
    print(msg, file=sys.stderr)
    return 1


async def run_add_mode(args: argparse.Namespace) -> int:
    """`--mode add`: create a `found` application from user-supplied data.

    Only builds the full app (brain included) with --tailor-now. Exit 0 on
    creation, 1 on rejection, duplicate or unreachable DB.
    """
    from jobnews.manual_entry import ManualEntryError, ManualJobInput, add_manual_job, normalise_input
    from jobnews.remote_db import SyncUnavailableError

    if not (args.company or "").strip():
        return _add_error("Error: --company is required for --mode add")
    if not (args.title or "").strip():
        return _add_error("Error: --title is required for --mode add")
    if args.description is None and args.description_file is None:
        return _add_error("Error: one of --description or --description-file is required for --mode add")
    try:
        description = _read_add_description(args)
    except (OSError, UnicodeDecodeError) as exc:
        return _add_error(f"Error: cannot read description: {exc}")
    raw = ManualJobInput(
        company=args.company, role_title=args.title, description=description,
        url=args.url or "", brand_color=args.brand_color or "",
    )

    role = _resolve_role_from_args(args)
    worker = role is Role.WORKER
    app: Optional[App] = None
    try:
        with contextlib.ExitStack() as stack:
            if worker:
                if args.dry_run:
                    normalise_input(raw)  # validation only; the remote DB is never touched
                    print("DRY-RUN: input is valid. Nothing was written.")
                    return 0
                from jobnews.remote_db import RemoteTrackerDB

                config = load_config(Path(args.config))
                token = os.environ.get("SYNC_TOKEN", "").strip()
                if not config.sync_url or not token:
                    return _add_error(
                        "Error: worker role requires sync_url in config.yaml and SYNC_TOKEN"
                    )
                db: Any = RemoteTrackerDB(config.sync_url, token)
            elif args.tailor_now:
                app = build_app(
                    args.config, simulate=args.simulate, dry_run=args.dry_run, role=role
                )
                stack.callback(app.close)
                db = app.db
            elif args.dry_run:
                tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="jobnews_dryrun_")))
                db = DryRunTrackerDB(config_module.DB_PATH, tmp)
            else:
                db = TrackerDB(config_module.DB_PATH)

            result = await asyncio.to_thread(add_manual_job, db, raw)
            if not result.created:
                return _add_error(
                    f"Duplicate: application {result.app_id} already exists "
                    f"(status {result.existing_status})"
                )
            print(result.app_id)
            if args.dry_run:
                print("DRY-RUN: nothing was written to the real database.", file=sys.stderr)
            if args.tailor_now:
                if worker:
                    print("Tailor runs in the cloud; the job will be tailored there.")
                else:
                    await app.agents["tailor"].run_safe()
            return 0
    except ManualEntryError as exc:
        return _add_error(f"Rejected: {exc.reason} ({exc.field})" if exc.field else f"Rejected: {exc.reason}")
    except (DatabaseError, SyncUnavailableError, sqlite3.Error) as exc:
        return _add_error(f"Error: tracker database unavailable: {exc}")


def run_applied_mode(args: argparse.Namespace) -> int:
    """`--mode applied`: list where I applied (date, company, role). Read-only."""
    try:
        rows = TrackerDB(config_module.DB_PATH).get_applied_applications()
    except (DatabaseError, sqlite3.Error) as exc:
        return _add_error(f"Error: tracker database unavailable: {exc}")
    if not rows:
        print("No applications sent yet.")
        return 0
    print("DATE\tCOMPANY\tROLE")
    for line in telegram_bot.format_applied_lines(rows):
        print(line.replace(" | ", "\t"))
    return 0


async def _dispatch(args: argparse.Namespace) -> int:
    if args.mode == "login":
        # Browser only: no brain, DB or Gmail are built.
        set_active_role(_resolve_role_from_args(args))
        return 0 if await browser_module.run_login_session() else 1
    if args.mode == "backup":
        try:
            path = backup_module.run_backup(
                config_module.DB_PATH, load_config(Path(args.config)).backup_keep
            )
        except (backup_module.BackupError, ConfigurationError) as exc:
            logger.error("Backup failed: %s", exc)
            return 1
        print(f"Backup written: {path}")
        return 0
    if args.mode == "restore":
        return backup_module.run_restore_cli(args.file, config_module.DB_PATH)
    if args.mode == "worker":
        return await run_worker_mode(args)
    if args.mode == "add":
        return await run_add_mode(args)
    if args.mode == "applied":
        return run_applied_mode(args)
    role = _resolve_role_from_args(args)
    if role is Role.CLOUD:
        check_cloud_secret_perms()
    injected = DEMO_JOBS if args.mode == "demo" else None
    # Dry-run builds redirect OUTPUT_DIR to a temp dir; keep the real one for the report.
    real_output_dir = config_module.OUTPUT_DIR
    # Backtest is read-only: dry-run wiring gives a throwaway DB copy and a
    # draft-less Gmail bridge, so tracker.db is never written.
    is_dry = args.dry_run or args.mode == "backtest"
    # The worker role never builds the Telegram bot or its notifier.
    tg_notifier = (
        telegram_bot.TelegramNotifier()
        if args.mode == "daemon" and not is_dry and role is not Role.WORKER
        else None
    )
    app = build_app(
        args.config,
        simulate=args.simulate,
        injected_jobs=injected,
        dry_run=is_dry,
        notifier=tg_notifier,
        role=role,
    )
    try:
        if args.mode == "daemon":
            app.telegram = setup_telegram(app, tg_notifier)
        return await _run_mode(app, args, output_dir=real_output_dir)
    finally:
        app.close()


async def _run_mode(
    app: App, args: argparse.Namespace, output_dir: Optional[Path] = None
) -> int:
    if args.mode == "once":
        results = await run_once(app)
        report = results.get("status")
        if report:
            print("\n" + report + "\n")
    elif args.mode == "demo":
        await run_demo(app)
    elif args.mode == "daemon":
        await run_daemon(app)
    elif args.mode == "regenerate":
        return await run_regenerate_mode(app, args)
    elif args.mode == "backtest":
        await run_backtest(
            app,
            max_emails=args.max_emails,
            enrich_top=args.enrich_top,
            output_dir=output_dir,
            write_report=not args.dry_run,
        )
    return 0


async def run_regenerate_mode(app: App, args: argparse.Namespace) -> int:
    """`--mode regenerate`: replace the documents of one application. Exit 0 on success, 1 otherwise."""
    from jobnews.telegram_bot import MAX_FEEDBACK_CHARS

    if args.id is None:
        return _add_error("Error: --id is required for --mode regenerate")
    feedback = (args.feedback or "").strip()
    if len(feedback) > MAX_FEEDBACK_CHARS:
        return _add_error(f"Error: --feedback has {len(feedback)} characters; the maximum is {MAX_FEEDBACK_CHARS}")
    tailor = (getattr(app, "agents", None) or {}).get("tailor")
    if tailor is None:
        return _add_error("Error: the Tailor agent is not available in this role")
    result = await tailor.run_one(args.id, regenerate=True, feedback=feedback)
    if not result.success:
        return _add_error(f"Regeneration failed ({result.failure_kind}): {result.failure_reason}")
    print(f"Application {args.id} regenerated.")
    return 0


def _ask_yes_no(prompt: str) -> bool:
    return input(prompt)


def reset_db(
    db_path: Path,
    *,
    dry_run: bool = False,
    confirm: Callable[[str], str] = _ask_yes_no,
) -> bool:
    """Drop and recreate the tracker schema after an explicit y/yes confirmation.

    Returns True if the schema was reset. Anything but y/yes (EOF included)
    aborts without touching the DB. With ``dry_run`` the DB is never modified.
    """
    prompt = (
        f"This will DELETE ALL DATA (applications, status_history, ...) in {db_path}. "
        "Continue? [y/N]: "
    )
    try:
        answer = confirm(prompt)
    except (EOFError, KeyboardInterrupt):
        print("\nReset aborted: no confirmation received. Nothing was changed.", file=sys.stderr)
        return False
    if str(answer).strip().lower() not in ("y", "yes"):
        print("Reset aborted. Nothing was changed.")
        return False
    if dry_run:
        print(f"DRY-RUN: would drop and recreate the schema at {db_path}. Nothing was changed.")
        return False
    TrackerDB(db_path).reset_schema()
    print(f"Database schema reset at {db_path}.")
    return True


def main(
    argv: Optional[Sequence[str]] = None,
    confirm: Callable[[str], str] = _ask_yes_no,
) -> int:
    args = build_parser().parse_args(argv)
    if (
        args.mode in ("once", "daemon", "worker")
        and not args.simulate
        and not os.environ.get("GEMINI_API_KEY", "").strip()
    ):
        print(
            f"Error: GEMINI_API_KEY environment variable is not set (required for "
            f"--mode {args.mode}). Export it, or use --simulate to run with the stub brain.",
            file=sys.stderr,
        )
        return 1
    if args.dry_run:
        configure_logging(args.mode, file_logging=False)
    else:
        configure_logging(args.mode)
    if args.reset_db:
        try:
            done = reset_db(config_module.DB_PATH, dry_run=args.dry_run, confirm=confirm)
        except DatabaseError as exc:
            logger.error("%s", exc)
            return 1
        if not done:
            # Aborted (or dry-run): exit 1 on abort, 0 on dry-run, never run the pipeline.
            return 0 if args.dry_run else 1
    try:
        return asyncio.run(_dispatch(args))
    except ConfigurationError as exc:
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
