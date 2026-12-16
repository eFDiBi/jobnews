"""Sync API: authenticated HTTP access to the Tracker_DB and Artifact_Store for the Local_Worker.

Runs as an asyncio task inside the Cloud_Daemon (``start_sync_api``). Requires the
``cloud`` extra (fastapi, uvicorn); this module is only imported in the cloud role.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Mapping, Optional, Tuple

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from jobnews import config as config_module
from jobnews.db import StaleStatusError, TrackerDB
from jobnews.manual_entry import ManualEntryError, ManualJobInput, normalise_input
from jobnews.models import StateTransitionError
from jobnews.notifier import Notifier

logger = logging.getLogger(__name__)

FILE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}$")
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
DEFAULT_PORT = 8765
# State keys the worker may read and write through /state/{key}.
ALLOWED_STATE_KEYS = frozenset({"worker_last_sync", "worker_last_apply", "worker_last_enrichment"})


class TransitionRequest(BaseModel):
    from_status: str
    to_status: str
    note: str = ""


class EnrichmentResult(BaseModel):
    description: str
    hiring_team: List[Dict[str, Any]] = []
    brand_color: Optional[str] = None
    new_score: int = Field(ge=0, le=100)


class ReadyRequest(BaseModel):
    screenshot_path: str = Field(max_length=500)
    note: str = ""


class NotifyRequest(BaseModel):
    kind: Literal["ready_to_submit", "text", "login_needed"]
    ids: List[int] = []
    text: Optional[str] = Field(default=None, max_length=4000)


class ManualJobRequest(BaseModel):
    # Defaults are empty so missing fields surface as "field: reason" from normalise_input.
    company: str = Field(default="", max_length=500)
    role_title: str = Field(default="", max_length=500)
    description: str = Field(default="", max_length=100_000)
    url: str = Field(default="", max_length=2000)
    brand_color: str = Field(default="", max_length=50)


class StateValue(BaseModel):
    value: str = Field(max_length=2000)


def valid_file_name(name: str) -> bool:
    """True for names matching the allowed pattern, excluding '.' and '..'."""
    return bool(FILE_NAME_RE.fullmatch(name)) and name.strip(".") != ""


def _resolve_in(output_dir: Path, name: str) -> Path:
    """Resolve ``name`` inside ``output_dir`` or raise 422 / 404."""
    if not valid_file_name(name):
        raise HTTPException(status_code=422, detail="invalid file name")
    base = output_dir.resolve()
    path = (base / name).resolve()
    if path.parent != base:
        raise HTTPException(status_code=422, detail="invalid file name")
    return path


def create_app(
    db: TrackerDB,
    token: str,
    *,
    output_dir: Optional[Path] = None,
    notifier: Optional[Notifier] = None,
) -> FastAPI:
    """Build the FastAPI app. ``token`` is the shared bearer secret (must be non-empty)."""
    if not token:
        raise ValueError("SYNC_TOKEN must not be empty")
    expected = token.encode("utf-8")
    out_dir = Path(output_dir) if output_dir is not None else config_module.OUTPUT_DIR

    def require_token(authorization: Optional[str] = Header(default=None)) -> None:
        scheme, _, supplied = (authorization or "").partition(" ")
        ok = scheme.lower() == "bearer" and hmac.compare_digest(supplied.strip().encode("utf-8"), expected)
        if not ok:
            raise HTTPException(
                status_code=401, detail="unauthorized", headers={"WWW-Authenticate": "Bearer"}
            )

    app = FastAPI(
        title="jobnews sync api",
        dependencies=[Depends(require_token)],
        docs_url=None, redoc_url=None, openapi_url=None,
    )

    def _get_or_404(app_id: int) -> Dict[str, Any]:
        row = db.get_by_id(app_id)
        if row is None:
            raise HTTPException(status_code=404, detail="application not found")
        return row

    # ----- applications -------------------------------------------------
    @app.get("/applications")
    def list_applications(status: str, limit: int = Query(10, ge=1, le=200)) -> List[Dict[str, Any]]:
        if status not in TrackerDB.VALID_STATES:
            raise HTTPException(status_code=422, detail="invalid status")
        return db.get_by_status(status, limit=limit)

    @app.get("/applications/{app_id}")
    def get_application(app_id: int) -> Dict[str, Any]:
        return _get_or_404(app_id)

    @app.get("/enrichment/pending")
    def pending_enrichment(limit: int = Query(10, ge=1, le=200)) -> List[Dict[str, Any]]:
        return db.get_pending_enrichment(limit)

    @app.post("/applications/manual", status_code=201)
    def add_manual(body: ManualJobRequest) -> Dict[str, Any]:
        # Registered before /applications/{app_id}/... routes; re-validate, never trust the client.
        try:
            data = normalise_input(
                ManualJobInput(
                    company=body.company,
                    role_title=body.role_title,
                    description=body.description,
                    url=body.url,
                    brand_color=body.brand_color,
                )
            )
        except ManualEntryError as exc:
            raise HTTPException(status_code=422, detail=f"{exc.field}: {exc.reason}")
        dedup_hash = db.compute_hash(data.company, data.role_title, data.url)
        app_id = None
        existing = db.find_by_hash(dedup_hash)
        if existing is None:
            app_id = db.insert_manual_job(
                data.company, data.role_title, data.url, data.description, data.brand_color
            )
            if app_id is None:  # lost a race with an identical insert
                existing = db.find_by_hash(dedup_hash)
        if app_id is None:
            if existing is None:
                raise HTTPException(status_code=500, detail="manual insert failed")
            raise HTTPException(
                status_code=409, detail={"id": existing["id"], "status": existing["status"]}
            )
        return {"id": app_id, "status": "found"}

    @app.post("/applications/{app_id}/transition")
    def transition(app_id: int, body: TransitionRequest) -> Dict[str, Any]:
        try:
            db.update_status(app_id, body.to_status, body.note, expected_status=body.from_status)
        except StaleStatusError as exc:
            if exc.actual is None:
                raise HTTPException(status_code=404, detail="application not found")
            raise HTTPException(
                status_code=409, detail={"message": "stale status", "actual": exc.actual}
            )
        except (StateTransitionError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"id": app_id, "status": body.to_status}

    @app.post("/applications/{app_id}/enrichment")
    def save_enrichment(app_id: int, body: EnrichmentResult) -> Dict[str, Any]:
        row = _get_or_404(app_id)
        if row.get("enrichment_state") != "pending":
            raise HTTPException(
                status_code=409,
                detail={"message": "enrichment not pending", "actual": row.get("enrichment_state")},
            )
        data = body.model_dump(exclude={"new_score"})
        db.save_enrichment(app_id, data, body.new_score)
        return {"id": app_id, "enrichment_state": "done"}

    @app.post("/applications/{app_id}/ready")
    def ready(app_id: int, body: ReadyRequest) -> Dict[str, Any]:
        _get_or_404(app_id)
        # Compare-and-set approved -> ready_to_submit (records history), then store the screenshot.
        try:
            db.update_status(app_id, "ready_to_submit", body.note, expected_status="approved")
        except StaleStatusError as exc:
            raise HTTPException(
                status_code=409, detail={"message": "stale status", "actual": exc.actual}
            )
        except (StateTransitionError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        db.save_ready_to_submit(app_id, body.screenshot_path, body.note)
        return {"id": app_id, "status": "ready_to_submit"}

    # ----- files --------------------------------------------------------
    @app.get("/files/{name:path}")
    def download_file(name: str) -> FileResponse:
        path = _resolve_in(out_dir, name)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="file not found")
        return FileResponse(path, media_type="application/octet-stream")

    @app.put("/files/{name:path}")
    async def upload_file(name: str, request: Request) -> Dict[str, Any]:
        path = _resolve_in(out_dir, name)
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="file too large")
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / f".upload-{secrets.token_hex(8)}.tmp"
        size = 0
        try:
            with tmp.open("wb") as fh:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="file too large")
                    fh.write(chunk)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        return {"name": name, "size": size}

    # ----- heartbeat, notify, state -------------------------------------
    @app.post("/heartbeat")
    def heartbeat() -> Dict[str, str]:
        now = datetime.now(timezone.utc).isoformat()
        db.set_state("worker_last_sync", now)
        return {"worker_last_sync": now}

    @app.post("/notify")
    async def notify(body: NotifyRequest) -> Dict[str, int]:
        if body.kind == "text" and not (body.text or "").strip():
            raise HTTPException(status_code=422, detail="text required")
        if body.kind == "ready_to_submit" and not body.ids:
            raise HTTPException(status_code=422, detail="ids required")
        if notifier is None:
            return {"sent": 0}
        sent = 0
        try:
            if body.kind == "ready_to_submit":
                for app_id in body.ids:
                    row = await asyncio.to_thread(db.get_by_id, app_id)
                    if row is not None:
                        await notifier.ready_to_submit(row)
                        sent += 1
            elif body.kind == "login_needed":
                await notifier.status_report(
                    "LinkedIn session expired or sign-in required: run `python -m jobnews --mode login` on the Mac."
                )
                sent = 1
            else:
                await notifier.status_report(body.text or "")
                sent = 1
        except Exception as exc:
            logger.error("Sync API notify failed: %s", type(exc).__name__)
            raise HTTPException(status_code=502, detail="notification failed")
        return {"sent": sent}

    def _check_key(key: str) -> None:
        if key not in ALLOWED_STATE_KEYS:
            raise HTTPException(status_code=403, detail="state key not allowed")

    @app.get("/state/{key}")
    def get_state(key: str) -> Dict[str, Optional[str]]:
        _check_key(key)
        return {"key": key, "value": db.get_state(key)}

    @app.put("/state/{key}")
    def put_state(key: str, body: StateValue) -> Dict[str, str]:
        _check_key(key)
        db.set_state(key, body.value)
        return {"key": key, "value": body.value}

    return app


# ---------------------------------------------------------------------------
# Running inside the Cloud_Daemon
# ---------------------------------------------------------------------------
def parse_bind(value: str) -> Tuple[str, int]:
    """Parse ``SYNC_BIND`` as ``host``, ``host:port`` or ``[v6]:port``."""
    value = value.strip()
    if value.startswith("["):
        host, _, rest = value[1:].partition("]")
        port = rest.lstrip(":")
    elif value.count(":") == 1:
        host, _, port = value.partition(":")
    else:
        host, port = value, ""
    return host, int(port) if port else DEFAULT_PORT


class SyncApiHandle:
    """Running uvicorn server and its asyncio task."""

    def __init__(self, server: Any, task: "asyncio.Task[None]") -> None:
        self.server = server
        self.task = task

    async def stop(self) -> None:
        self.server.should_exit = True
        try:
            await asyncio.wait_for(self.task, timeout=10)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            self.task.cancel()
        except Exception as exc:
            logger.warning("Sync API stopped with error: %s", type(exc).__name__)


def start_sync_api(
    db: TrackerDB,
    notifier: Optional[Notifier] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[SyncApiHandle]:
    """Start uvicorn as a task on the running loop. Returns None (and logs why) if not configured."""
    import uvicorn

    env = os.environ if environ is None else environ
    bind = env.get("SYNC_BIND", "").strip()
    token = env.get("SYNC_TOKEN", "").strip()
    if not bind:
        logger.warning("Sync API disabled: SYNC_BIND not set")
        return None
    if not token:
        logger.error("Sync API disabled: SYNC_TOKEN not set")
        return None
    host, port = parse_bind(bind)
    if host in ("0.0.0.0", "::", ""):
        logger.warning("Sync API binds to all interfaces; bind it to the Tailscale address instead")
    api = create_app(db, token, notifier=notifier)
    server = uvicorn.Server(uvicorn.Config(api, host=host, port=port, log_level="warning"))
    server.install_signal_handlers = lambda: None  # signals belong to the daemon
    task = asyncio.get_running_loop().create_task(server.serve(), name="sync-api")
    logger.info("Sync API listening on %s:%s", host, port)
    return SyncApiHandle(server, task)
