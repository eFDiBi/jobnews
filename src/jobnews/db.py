"""TrackerDB; state machine with transition graph enforcement."""

import hashlib
import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from jobnews.models import ConfigurationError, ScoutEvaluation, StateTransitionError, TailorOutput  # noqa: F401

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    pass


# Version 1: fields joined with an unescaped "|" (ambiguous). Version 2: JSON-encoded list.
DEDUP_HASH_VERSION = 2


def _normalise_hash_fields(company: str, role_title: str, url: str = "") -> tuple:
    clean_url = url.split("?")[0].rstrip("/").strip().lower()
    li_match = re.search(r"/jobs/view/(\d+)", clean_url)
    if li_match:
        clean_url = f"linkedin_job_{li_match.group(1)}"
    return company.strip().lower(), role_title.strip().lower(), clean_url


def _legacy_compute_hash(company: str, role_title: str, url: str = "") -> str:
    """Version 1 dedup hash (pipe-joined). Kept for migrating stored rows."""
    company_norm, role_norm, url_norm = _normalise_hash_fields(company, role_title, url)
    normalized = f"{company_norm}|{role_norm}|{url_norm}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]

TRANSITION_GRAPH: Dict[str, Set[str]] = {
    "found":           {"drafted", "discarded", "needs_human"},
    "ignored":         set(),
    "drafted":         {"approved", "discarded", "needs_human"},
    "discarded":       set(),
    "approved":        {"ready_to_submit", "needs_human"},
    "ready_to_submit": {"applied", "needs_human"},
    "needs_human":     {"approved", "discarded"},
    "applied":         {"replied", "closed_rejected", "needs_human"},
    "replied":         {"interview", "closed_rejected"},
    "interview":       {"prep_ready", "offer", "closed_rejected"},
    "prep_ready":      {"offer", "closed_rejected"},
    "offer":           {"closed_rejected"},
    "closed_rejected": set(),
}


class TrackerDB:
    """
    Memoria transaccional del sistema multi-agente (SQLite).
    Gestiona estados, deduplicación por hash/correo y trazabilidad de artefactos.
    """

    VALID_STATES = {
        "found",
        "ignored",
        "drafted",
        "discarded",
        "approved",
        "ready_to_submit",
        "needs_human",
        "applied",
        "replied",
        "interview",
        "prep_ready",
        "offer",
        "closed_rejected",
    }

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS applications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        dedup_hash TEXT UNIQUE NOT NULL,
                        company TEXT NOT NULL,
                        role_title TEXT NOT NULL,
                        url TEXT,
                        source TEXT,
                        raw_description TEXT NOT NULL,
                        status TEXT NOT NULL,
                        scout_score INTEGER,
                        scout_reasons_json TEXT,
                        red_flags_json TEXT,
                        tailor_json TEXT,
                        pdf_path TEXT,
                        gaps_report_path TEXT,
                        prep_report_path TEXT,
                        gmail_draft_id TEXT,
                        screenshot_path TEXT,
                        brand_color TEXT,
                        notes TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS processed_emails (
                        message_id TEXT PRIMARY KEY,
                        processed_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_state (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS status_history (
                        id          INTEGER PRIMARY KEY AUTOINCREMENT,
                        app_id      INTEGER NOT NULL REFERENCES applications(id),
                        from_status TEXT NOT NULL,
                        to_status   TEXT NOT NULL,
                        note        TEXT,
                        changed_at  TEXT NOT NULL
                    )
                    """
                )
                existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(applications)").fetchall()}
                if "prep_report_path" not in existing_cols:
                    conn.execute("ALTER TABLE applications ADD COLUMN prep_report_path TEXT")
                if "gmail_draft_id" not in existing_cols:
                    conn.execute("ALTER TABLE applications ADD COLUMN gmail_draft_id TEXT")
                if "screenshot_path" not in existing_cols:
                    conn.execute("ALTER TABLE applications ADD COLUMN screenshot_path TEXT")
                if "brand_color" not in existing_cols:
                    conn.execute("ALTER TABLE applications ADD COLUMN brand_color TEXT")
                if "html_path" not in existing_cols:
                    conn.execute("ALTER TABLE applications ADD COLUMN html_path TEXT")
                conn.commit()
            self._migrate_dedup_hashes()
        except sqlite3.DatabaseError as exc:
            logger.error("DB schema init failed for path=%s: %s", self.db_path, exc)
            raise DatabaseError(f"Failed to initialise schema at {self.db_path}: {exc}") from exc

    def _migrate_dedup_hashes(self) -> None:
        """Rewrite legacy (v1) dedup hashes to the current algorithm, once.

        Guarded by ``PRAGMA user_version`` (< DEDUP_HASH_VERSION). Everything is
        relative to ``self.db_path``, so under --dry-run (temp copy) neither the
        backup nor the rewrite ever touches the real DB.

        Collisions: ``dedup_hash`` is UNIQUE, and the new algorithm can map several
        old rows to the same hash. The row with the lowest id keeps the plain hash.
        Every other row is KEPT (never deleted, status untouched) with the hash
        ``<new_hash>-dup<id>``; a WARNING lists them so the user can review. Those
        rows will not match future dedup lookups, which is the intended behaviour.
        """
        conn = self._connect()
        try:
            old_version = conn.execute("PRAGMA user_version").fetchone()[0]
            if old_version >= DEDUP_HASH_VERSION:
                return
            row_count = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
            if row_count == 0:
                conn.execute(f"PRAGMA user_version = {int(DEDUP_HASH_VERSION)}")
                conn.commit()
                return

            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup_path = self.db_path.with_name(f"{self.db_path.name}.bak-v{old_version}-{stamp}")
            try:
                dest = sqlite3.connect(backup_path)
                try:
                    conn.backup(dest)
                finally:
                    dest.close()
            except (sqlite3.Error, OSError) as exc:
                logger.error("Backup before dedup-hash migration failed path=%s: %s", backup_path, exc)
                try:
                    backup_path.unlink()
                except OSError:
                    pass
                raise DatabaseError(
                    f"Cannot back up DB to {backup_path}; dedup-hash migration aborted: {exc}"
                ) from exc
            logger.info("DB backed up to %s before dedup-hash migration", backup_path)

            conn.isolation_level = None  # explicit transaction control
            conn.execute("BEGIN IMMEDIATE")
            try:
                if conn.execute("PRAGMA user_version").fetchone()[0] >= DEDUP_HASH_VERSION:
                    conn.execute("ROLLBACK")
                    return
                rows = conn.execute(
                    "SELECT id, company, role_title, url FROM applications ORDER BY id ASC"
                ).fetchall()
                winners: Dict[str, int] = {}
                final: Dict[int, str] = {}
                for r in rows:
                    new_hash = self.compute_hash(r["company"] or "", r["role_title"] or "", r["url"] or "")
                    if new_hash in winners:
                        logger.warning(
                            "Dedup-hash collision: id=%s (%s / %s) duplicates id=%s; keeping row with hash suffix -dup%s",
                            r["id"], r["company"], r["role_title"], winners[new_hash], r["id"],
                        )
                        final[r["id"]] = f"{new_hash}-dup{r['id']}"
                    else:
                        winners[new_hash] = r["id"]
                        final[r["id"]] = new_hash
                # Two phases so a new hash equal to another row's old hash cannot trip UNIQUE.
                conn.execute("UPDATE applications SET dedup_hash = 'migrating-' || id")
                for app_id, new_hash in final.items():
                    conn.execute("UPDATE applications SET dedup_hash = ? WHERE id = ?", (new_hash, app_id))
                conn.execute(f"PRAGMA user_version = {int(DEDUP_HASH_VERSION)}")
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def reset_schema(self) -> None:
        """Drop every user table (incl. status_history) and recreate the schema."""
        logger.warning("Resetting DB schema at path=%s", self.db_path)
        try:
            with self._connect() as conn:
                tables = [
                    r["name"]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                ]
                # Children first so FK references never block the drop.
                tables.sort(key=lambda t: t == "applications")
                for table in tables:
                    conn.execute(f'DROP TABLE IF EXISTS "{table}"')
                conn.commit()
        except sqlite3.DatabaseError as exc:
            logger.error("DB schema reset failed for path=%s: %s", self.db_path, exc)
            raise DatabaseError(f"Failed to reset schema at {self.db_path}: {exc}") from exc
        self._init_schema()

    @staticmethod
    def compute_hash(company: str, role_title: str, url: str = "") -> str:
        company_norm, role_norm, url_norm = _normalise_hash_fields(company, role_title, url)
        encoded = json.dumps(
            [company_norm, role_norm, url_norm], ensure_ascii=True, separators=(",", ":")
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]

    def is_email_processed(self, message_id: str) -> bool:
        if not message_id:
            return False
        with self._connect() as conn:
            cur = conn.execute("SELECT 1 FROM processed_emails WHERE message_id = ?", (message_id,))
            return cur.fetchone() is not None

    def mark_email_processed(self, message_id: str) -> None:
        if not message_id:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO processed_emails (message_id, processed_at) VALUES (?, ?)",
                (message_id, now),
            )
            conn.commit()

    def get_state(self, key: str) -> Optional[str]:
        with self._connect() as conn:
            cur = conn.execute("SELECT value FROM agent_state WHERE key = ?", (key,))
            row = cur.fetchone()
            return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_state (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
            conn.commit()

    def exists(self, dedup_hash: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("SELECT 1 FROM applications WHERE dedup_hash = ?", (dedup_hash,))
            return cur.fetchone() is not None

    def insert_scouted_job(
        self,
        company: str,
        role_title: str,
        url: str,
        source: str,
        raw_description: str,
        evaluation: ScoutEvaluation,
        brand_color: str = "",
    ) -> Optional[int]:
        dedup_hash = self.compute_hash(company, role_title, url)
        if self.exists(dedup_hash):
            return None

        now = datetime.now(timezone.utc).isoformat()
        status = evaluation.decision if evaluation.decision in {"found", "ignored"} else "ignored"

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO applications (
                    dedup_hash, company, role_title, url, source, raw_description,
                    status, scout_score, scout_reasons_json, red_flags_json, brand_color, notes,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dedup_hash,
                    company,
                    role_title,
                    url,
                    source,
                    raw_description,
                    status,
                    evaluation.score,
                    json.dumps(evaluation.match_reasons, ensure_ascii=False),
                    json.dumps(evaluation.red_flags, ensure_ascii=False),
                    brand_color or None,
                    evaluation.job_key_extract,
                    now,
                    now,
                ),
            )
            conn.commit()
            return cur.lastrowid

    def get_by_status(self, status: str, limit: int = 10) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM applications WHERE status = ? ORDER BY scout_score DESC, id ASC LIMIT ?",
                (status, limit),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_by_id(self, app_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            cur = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def save_tailor_draft(
        self,
        app_id: int,
        tailor_data: TailorOutput,
        pdf_path: str,
        gaps_report_path: str,
        resolved_brand_color: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE applications
                SET status = 'drafted',
                    tailor_json = ?,
                    pdf_path = ?,
                    gaps_report_path = ?,
                    brand_color = COALESCE(NULLIF(brand_color, ''), ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    tailor_data.model_dump_json(),
                    pdf_path,
                    gaps_report_path,
                    resolved_brand_color,
                    now,
                    app_id,
                ),
            )
            conn.commit()

    def update_html_path(self, app_id: int, html_path: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE applications SET html_path = ?, updated_at = ? WHERE id = ?",
                (html_path, now, app_id),
            )
            conn.commit()

    def update_status(self, app_id: int, new_status: str, note: str = "") -> bool:
        if new_status not in self.VALID_STATES:
            raise ValueError(f"Estado inválido: {new_status}")

        row = self.get_by_id(app_id)
        if row is not None:
            current_status = row["status"]
            allowed = TRANSITION_GRAPH.get(current_status, set())
            if new_status not in allowed:
                logger.warning(
                    "Blocked state transition app_id=%s: %r → %r",
                    app_id,
                    current_status,
                    new_status,
                )
                raise StateTransitionError(app_id, current_status, new_status)

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE applications
                SET status = ?,
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_status, note, note, now, app_id),
            )
            if cur.rowcount > 0 and row is not None:
                conn.execute(
                    """
                    INSERT INTO status_history (app_id, from_status, to_status, note, changed_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (app_id, row["status"], new_status, note or None, now),
                )
            conn.commit()
            return cur.rowcount > 0

    def get_transition_history(self, app_id: int) -> List[Dict[str, str]]:
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT from_status, to_status, note, changed_at FROM status_history WHERE app_id = ? ORDER BY id ASC",
                (app_id,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_active_applications_for_inbox(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM applications WHERE status IN ('applied', 'replied', 'interview', 'prep_ready') ORDER BY updated_at DESC"
            )
            return [dict(row) for row in cur.fetchall()]

    def save_inbox_draft_info(self, app_id: int, draft_id: str, note: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE applications
                SET gmail_draft_id = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (draft_id, note, now, app_id),
            )
            conn.commit()

    def save_prep_dossier(self, app_id: int, prep_report_path: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE applications
                SET status = 'prep_ready',
                    prep_report_path = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (prep_report_path, now, app_id),
            )
            conn.commit()

    def save_ready_to_submit(self, app_id: int, screenshot_path: str, note: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE applications
                SET status = 'ready_to_submit',
                    screenshot_path = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (screenshot_path, note, now, app_id),
            )
            conn.commit()

    def get_stale_applied(self, days_threshold: int = 14) -> List[Dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days_threshold)).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM applications WHERE status = 'applied' AND updated_at <= ? ORDER BY updated_at ASC",
                (cutoff,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_funnel_counts(self) -> Dict[str, int]:
        with self._connect() as conn:
            cur = conn.execute("SELECT status, COUNT(*) as total FROM applications GROUP BY status")
            return {row["status"]: row["total"] for row in cur.fetchall()}
