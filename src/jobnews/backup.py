"""Consistent, gzip-compressed Tracker_DB backups with off-box upload (rclone).

* ``make_backup``: sqlite3 online backup API, then gzip.
* ``restore_backup``: gunzip, ``PRAGMA integrity_check``, atomic replace.
* ``select_backups_to_delete``: retention based on the UTC timestamp in the name.
* ``run_backup``: backup + ``rclone copyto`` + prune (local and remote).
* ``register_backup_job``: daily 03:30 job for the cloud daemon.
"""
from __future__ import annotations

import asyncio
import gzip
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, List, Optional, Sequence

logger = logging.getLogger(__name__)

BACKUP_PREFIX = "tracker-"
BACKUP_SUFFIX = ".db.gz"
TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_NAME_RE = re.compile(r"^tracker-(\d{8}T\d{6}Z)\.db\.gz$")

REMOTE_ENV_VAR = "JOBNEWS_BACKUP_REMOTE"  # rclone remote name, e.g. "gdrive-crypt"
REMOTE_DIR = "jobnews-backups"
SERVICE_NAME = "jobnews-daemon"
BACKUP_HOUR, BACKUP_MINUTE = 3, 30

Runner = Callable[..., "subprocess.CompletedProcess[str]"]
Notify = Callable[[str], Awaitable[None]]


class BackupError(Exception):
    """Backup, upload, or restore failed."""


def backup_name(now: datetime) -> str:
    """File name embedding the UTC timestamp of ``now`` (naive means UTC)."""
    if now.tzinfo is not None:
        now = now.astimezone(timezone.utc)
    return f"{BACKUP_PREFIX}{now.strftime(TIMESTAMP_FORMAT)}{BACKUP_SUFFIX}"


def _timestamp_of(name: str) -> Optional[str]:
    m = _NAME_RE.match(name)
    return m.group(1) if m else None


def _integrity_ok(path: Path) -> bool:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()
    return rows == [("ok",)]


def make_backup(db_path: Path, dest_dir: Path, now: datetime) -> Path:
    """Write a consistent gzip copy of ``db_path`` into ``dest_dir`` and return its path."""
    db_path, dest_dir = Path(db_path), Path(dest_dir)
    if not db_path.exists():
        raise BackupError(f"Database not found: {db_path}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / backup_name(now)
    tmp_db = dest_dir / (final.name + ".tmp.db")
    tmp_gz = dest_dir / (final.name + ".tmp")
    try:
        src = sqlite3.connect(db_path)
        try:
            dst = sqlite3.connect(tmp_db)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        with open(tmp_db, "rb") as fin, gzip.open(tmp_gz, "wb") as fout:
            shutil.copyfileobj(fin, fout)
        os.replace(tmp_gz, final)
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(f"Backup of {db_path} failed: {exc}") from exc
    finally:
        for p in (tmp_db, tmp_gz):
            p.unlink(missing_ok=True)
    return final


def restore_backup(backup: Path, db_path: Path) -> None:
    """Replace ``db_path`` with the content of ``backup`` after an integrity check.

    The candidate is unpacked next to the target and checked first, so a bad
    backup never touches the live DB. The swap is a single ``os.replace``.
    """
    backup, db_path = Path(backup), Path(db_path)
    if not backup.exists():
        raise BackupError(f"Backup file not found: {backup}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=db_path.name + ".restore-", dir=db_path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        try:
            with gzip.open(backup, "rb") as fin, open(tmp, "wb") as fout:
                shutil.copyfileobj(fin, fout)
            ok = _integrity_ok(tmp)
        except (OSError, EOFError, sqlite3.Error) as exc:
            raise BackupError(f"Cannot read backup {backup}: {exc}") from exc
        if not ok:
            raise BackupError(f"Integrity check failed for backup {backup}; DB left untouched")
        # Stale WAL/SHM belong to the old DB and would corrupt the restored one.
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        os.replace(tmp, db_path)
    finally:
        tmp.unlink(missing_ok=True)


def select_backups_to_delete(names: Sequence[str], keep: int) -> List[str]:
    """Names outside the ``keep`` newest backups. Names without a timestamp are never selected."""
    dated = sorted(((_timestamp_of(n), n) for n in names if _timestamp_of(n)), reverse=True)
    return [n for _, n in dated[max(keep, 1):]]


# -- off-box upload ---------------------------------------------------------

def _rclone(runner: Runner, *args: str) -> "subprocess.CompletedProcess[str]":
    try:
        proc = runner(["rclone", *args], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BackupError(f"rclone {args[0]} failed: {type(exc).__name__}") from exc
    if proc.returncode != 0:
        raise BackupError(f"rclone {args[0]} failed (exit {proc.returncode}): {(proc.stderr or '').strip()[:300]}")
    return proc


def upload_and_prune_remote(
    file: Path, remote: str, keep: int, runner: Runner = subprocess.run
) -> List[str]:
    """``rclone copyto`` the backup, then delete remote backups beyond ``keep``. Returns deleted names."""
    target = f"{remote}:{REMOTE_DIR}/"
    _rclone(runner, "copyto", str(file), f"{target}{file.name}")
    listing = _rclone(runner, "lsf", target).stdout or ""
    doomed = select_backups_to_delete([ln.strip() for ln in listing.splitlines()], keep)
    for name in doomed:
        _rclone(runner, "deletefile", f"{target}{name}")
    return doomed


def prune_local(dest_dir: Path, keep: int) -> List[str]:
    names = [p.name for p in Path(dest_dir).iterdir() if p.is_file()] if Path(dest_dir).exists() else []
    doomed = select_backups_to_delete(names, keep)
    for name in doomed:
        (Path(dest_dir) / name).unlink(missing_ok=True)
    return doomed


def default_backup_dir() -> Path:
    from jobnews import config as config_module

    return config_module.DATA_DIR / "backups"


def run_backup(
    db_path: Path,
    keep: int,
    *,
    dest_dir: Optional[Path] = None,
    remote: Optional[str] = None,
    now: Optional[datetime] = None,
    runner: Runner = subprocess.run,
) -> Path:
    """Backup, upload off-box and prune. Raises ``BackupError`` on any failure.

    Without a configured remote the local backup is kept but the run fails,
    because a backup on the primary disk alone does not satisfy Requirement 6.2.
    """
    now = now or datetime.now(timezone.utc)
    dest_dir = Path(dest_dir) if dest_dir else default_backup_dir()
    remote = remote if remote is not None else os.environ.get(REMOTE_ENV_VAR, "").strip()
    path = make_backup(db_path, dest_dir, now)
    prune_local(dest_dir, keep)
    if not remote:
        raise BackupError(f"Local backup created at {path} but {REMOTE_ENV_VAR} is not set; nothing uploaded off-box")
    upload_and_prune_remote(path, remote, keep, runner)
    logger.info("Backup done: %s (uploaded to %s:%s/)", path.name, remote, REMOTE_DIR)
    return path


async def run_backup_job(
    db_path: Path,
    keep: int,
    notify: Optional[Callable[[], Optional[Notify]]] = None,
    **kwargs: Any,
) -> Optional[Path]:
    """Scheduler entry point: run the backup off the event loop; on failure log and notify."""
    try:
        return await asyncio.to_thread(run_backup, db_path, keep, **kwargs)
    except Exception as exc:  # any failure must surface to the user, never crash the daemon
        logger.error("Backup failed: %s", exc)
        send = notify() if notify else None
        if send is not None:
            try:
                await send(f"*BACKUP FALLIDO:* {type(exc).__name__}: {exc}"[:500])
            except Exception as nexc:
                logger.error("Could not send backup failure message (%s)", type(nexc).__name__)
        return None


def register_backup_job(scheduler: Any, app: Any) -> None:
    """Add the daily 03:30 backup job (cloud role) to an APScheduler instance."""
    from apscheduler.triggers.cron import CronTrigger

    tz = app.config.timezone

    def _sender() -> Optional[Notify]:
        plane = getattr(app, "telegram", None)
        return plane.send_text if plane is not None else None

    async def job() -> None:
        await run_backup_job(app.db.db_path, app.config.backup_keep, _sender)

    scheduler.add_job(
        job,
        CronTrigger(hour=BACKUP_HOUR, minute=BACKUP_MINUTE, timezone=tz),
        id="backup@03:30",
        name="backup",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=None,
    )


# -- restore guard ----------------------------------------------------------

def daemon_is_active(runner: Runner = subprocess.run) -> bool:
    """True if the systemd service or a ``--mode daemon`` process is running."""
    for cmd in (["systemctl", "is-active", "--quiet", SERVICE_NAME],
                ["pgrep", "-f", r"jobnews.*--mode[ =]daemon"]):
        try:
            if runner(cmd, capture_output=True, timeout=10).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue  # tool missing (e.g. no systemd on macOS)
    return False


def run_restore_cli(
    file: Optional[Path], db_path: Path, runner: Runner = subprocess.run
) -> int:
    """``--mode restore --file``: refuse while the daemon is active. Returns an exit code."""
    if file is None:
        logger.error("--mode restore requires --file <backup .db.gz>")
        return 2
    if daemon_is_active(runner):
        logger.error("Daemon is active; stop it first (systemctl stop %s) and retry", SERVICE_NAME)
        return 1
    try:
        restore_backup(file, db_path)
    except BackupError as exc:
        logger.error("Restore failed: %s", exc)
        return 1
    logger.info("Restored %s into %s", file, db_path)
    return 0
