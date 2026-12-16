"""Remote client for the Sync API, used by the Local_Worker.

``RemoteTrackerDB`` mirrors the subset of ``TrackerDB`` the worker uses, so agents keep
calling ``self.db.<method>``. ``RemoteNotifier`` forwards alerts through ``POST /notify``
and ``FileSync`` moves artifacts to and from the worker's local output directory.

Retry policy: only connection errors (the request never reached the server) are retried,
with exponential backoff. Once any response or partial exchange happened, nothing is
retried, so a non-idempotent POST is never sent twice. When retries are exhausted, or the
server answers with an unexpected error, ``SyncUnavailableError`` is raised.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

import httpx

from jobnews import config as config_module
from jobnews.backoff import backoff_delay
from jobnews.db import StaleStatusError
from jobnews.manual_entry import DuplicateJobError, ManualEntryError
from jobnews.models import StateTransitionError
from jobnews.notifier import Item, Notifier

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10.0
MAX_RETRIES = 3
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_NOTIFY_TEXT = 4000
# Errors raised before any byte of the request could have been processed by the server.
_RETRYABLE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)

# A ready client instance (e.g. a Starlette TestClient) or a factory such as ``httpx.Client``.
HttpArg = Union[httpx.Client, Callable[..., httpx.Client], None]


class SyncUnavailableError(RuntimeError):
    """The Sync API cannot be reached or answered with an unexpected error."""


class _Transport:
    """Authenticated HTTP access with connection-error retries."""

    def __init__(
        self,
        base_url: str,
        token: str,
        http: HttpArg = None,
        *,
        retries: int = MAX_RETRIES,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not token:
            raise ValueError("sync token must not be empty")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._retries = max(0, retries)
        self._sleep = sleep
        if http is not None and hasattr(http, "request") and not isinstance(http, type):
            self._client = http
        else:
            factory = http if http is not None else httpx.Client
            self._client = factory(base_url=base_url.rstrip("/"), timeout=TIMEOUT_SECONDS)

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Send a request. Returns the response (any status); raises SyncUnavailableError on transport failure."""
        attempt = 0
        while True:
            try:
                return self._client.request(method, path, headers=self._headers, **kwargs)
            except _RETRYABLE as exc:
                if attempt >= self._retries:
                    logger.error("Sync API unreachable (%s %s): %s", method, path, type(exc).__name__)
                    raise SyncUnavailableError(f"sync API unreachable: {type(exc).__name__}") from exc
                delay = backoff_delay(attempt, base=2, cap=8)
                attempt += 1
                logger.warning("Sync API connection failed (%s), retry %d in %.0fs", type(exc).__name__, attempt, delay)
                self._sleep(delay)
            except httpx.HTTPError as exc:
                # The request may have reached the server: never retry.
                logger.error("Sync API request failed (%s %s): %s", method, path, type(exc).__name__)
                raise SyncUnavailableError(f"sync API request failed: {type(exc).__name__}") from exc

    @staticmethod
    def detail(resp: httpx.Response) -> Any:
        try:
            return resp.json().get("detail")
        except Exception:
            return None

    def unexpected(self, resp: httpx.Response, what: str) -> SyncUnavailableError:
        logger.error("Sync API %s failed: HTTP %s", what, resp.status_code)
        return SyncUnavailableError(f"sync API {what} failed: HTTP {resp.status_code}")

    def json(self, method: str, path: str, what: str, **kwargs: Any) -> Any:
        """Request that must answer 200 with JSON."""
        resp = self.request(method, path, **kwargs)
        if resp.status_code != 200:
            raise self.unexpected(resp, what)
        try:
            return resp.json()
        except ValueError as exc:
            raise self.unexpected(resp, what) from exc

    def close(self) -> None:
        self._client.close()


class RemoteTrackerDB:
    """HTTP-backed subset of ``TrackerDB``."""

    def __init__(self, base_url: str, token: str, http: HttpArg = None, **kwargs: Any) -> None:
        self._t = _Transport(base_url, token, http, **kwargs)

    def close(self) -> None:
        self._t.close()

    # ----- reads --------------------------------------------------------
    def get_by_status(self, status: str, limit: int = 10) -> List[Dict[str, Any]]:
        resp = self._t.request("GET", "/applications", params={"status": status, "limit": limit})
        if resp.status_code == 422:
            raise ValueError(f"Estado inválido: {status}")
        if resp.status_code != 200:
            raise self._t.unexpected(resp, "get_by_status")
        return resp.json()

    def get_by_id(self, app_id: int) -> Optional[Dict[str, Any]]:
        resp = self._t.request("GET", f"/applications/{int(app_id)}")
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise self._t.unexpected(resp, "get_by_id")
        return resp.json()

    def get_pending_enrichment(self, limit: int) -> List[Dict[str, Any]]:
        return self._t.json("GET", "/enrichment/pending", "get_pending_enrichment", params={"limit": limit})

    # ----- writes -------------------------------------------------------
    def update_status(
        self,
        app_id: int,
        new_status: str,
        note: str = "",
        expected_status: Optional[str] = None,
    ) -> bool:
        """Compare-and-set transition. Raises StaleStatusError (409) or StateTransitionError (422).

        Without ``expected_status`` the current status is read first and used as the
        expected one, so a concurrent change surfaces as StaleStatusError.
        """
        if expected_status is None:
            row = self.get_by_id(app_id)
            if row is None:
                return False
            expected_status = row["status"]
        resp = self._t.request(
            "POST",
            f"/applications/{int(app_id)}/transition",
            json={"from_status": expected_status, "to_status": new_status, "note": note},
        )
        if resp.status_code == 200:
            return True
        self._raise_for_write(resp, app_id, expected_status, new_status, "update_status")
        return False  # unreachable

    def save_ready_to_submit(self, app_id: int, screenshot_path: str, note: str) -> None:
        """Move approved -> ready_to_submit and store the screenshot path in one server-side call."""
        resp = self._t.request(
            "POST",
            f"/applications/{int(app_id)}/ready",
            json={"screenshot_path": screenshot_path, "note": note},
        )
        if resp.status_code == 200:
            return
        self._raise_for_write(resp, app_id, "approved", "ready_to_submit", "save_ready_to_submit")

    def save_enrichment(self, app_id: int, data: Dict[str, Any], new_score: int, state: str = "done") -> None:
        if state != "done":
            raise ValueError("the Sync API only supports enrichment state 'done'")
        body = {
            "description": data.get("description") or "",
            "hiring_team": data.get("hiring_team") or [],
            "brand_color": data.get("brand_color"),
            "new_score": int(new_score),
        }
        resp = self._t.request("POST", f"/applications/{int(app_id)}/enrichment", json=body)
        if resp.status_code == 200:
            return
        if resp.status_code == 409:
            detail = self._t.detail(resp)
            actual = detail.get("actual") if isinstance(detail, dict) else None
            raise StaleStatusError(app_id, "pending", actual)
        raise self._t.unexpected(resp, "save_enrichment")

    def insert_manual_job(
        self,
        company: str,
        role_title: str,
        url: str,
        raw_description: str,
        brand_color: str = "",
    ) -> Optional[int]:
        """Create a manual ``found`` application through the Sync API and return its id.

        Raises DuplicateJobError (409, with id and status), ManualEntryError (422) or
        SyncUnavailableError. The POST is never resent once the request may have reached the server.
        """
        resp = self._t.request(
            "POST",
            "/applications/manual",
            json={
                "company": company,
                "role_title": role_title,
                "description": raw_description,
                "url": url,
                "brand_color": brand_color,
            },
        )
        if resp.status_code == 201:
            try:
                return int(resp.json()["id"])
            except (ValueError, KeyError, TypeError) as exc:
                raise self._t.unexpected(resp, "insert_manual_job") from exc
        detail = self._t.detail(resp)
        if resp.status_code == 409:
            if isinstance(detail, dict) and detail.get("id") is not None and detail.get("status"):
                raise DuplicateJobError(int(detail["id"]), str(detail["status"]))
            raise self._t.unexpected(resp, "insert_manual_job")
        if resp.status_code == 422:
            text = detail if isinstance(detail, str) else ""
            field, sep, reason = text.partition(": ")
            if not sep:
                field, reason = "", text or "invalid request"
            raise ManualEntryError(field, reason)
        raise self._t.unexpected(resp, "insert_manual_job")

    # ----- agent state --------------------------------------------------
    def get_state(self, key: str) -> Optional[str]:
        return self._t.json("GET", f"/state/{key}", "get_state").get("value")

    def set_state(self, key: str, value: str) -> None:
        self._t.json("PUT", f"/state/{key}", "set_state", json={"value": value})

    def heartbeat(self) -> None:
        """Tell the cloud the worker is alive (sets ``worker_last_sync``)."""
        self._t.json("POST", "/heartbeat", "heartbeat")

    # ----- helpers ------------------------------------------------------
    def _raise_for_write(
        self, resp: httpx.Response, app_id: int, expected: Optional[str], new_status: str, what: str
    ) -> None:
        detail = self._t.detail(resp)
        if resp.status_code == 404:
            raise StaleStatusError(app_id, expected, None)
        if resp.status_code == 409:
            actual = detail.get("actual") if isinstance(detail, dict) else None
            raise StaleStatusError(app_id, expected, actual)
        if resp.status_code == 422:
            if isinstance(detail, str) and "not permitted" in detail:
                raise StateTransitionError(app_id, expected or "?", new_status)
            raise ValueError(detail if isinstance(detail, str) else f"invalid request: {what}")
        raise self._t.unexpected(resp, what)


class RemoteNotifier(Notifier):
    """Forwards alerts to the cloud, which sends the Telegram message."""

    def __init__(self, base_url: str, token: str, http: HttpArg = None, **kwargs: Any) -> None:
        self._t = _Transport(base_url, token, http, **kwargs)

    def _post(self, body: Dict[str, Any]) -> None:
        resp = self._t.request("POST", "/notify", json=body)
        if resp.status_code != 200:
            raise self._t.unexpected(resp, "notify")

    async def _send(self, body: Dict[str, Any]) -> None:
        # A lost notification must not undo or fail work that already succeeded.
        try:
            await asyncio.to_thread(self._post, body)
        except SyncUnavailableError as exc:
            logger.warning("Notification not delivered: %s", exc)

    async def _text(self, text: str) -> None:
        await self._send({"kind": "text", "text": text[:MAX_NOTIFY_TEXT]})

    @staticmethod
    def _line(item: Item) -> str:
        return "#%s %s @ %s" % (item.get("id"), item.get("role_title"), item.get("company"))

    async def ready_to_submit(self, item: Item) -> None:
        if item.get("id") is None:
            return
        await self._send({"kind": "ready_to_submit", "ids": [int(item["id"])]})

    async def login_needed(self) -> None:
        await self._send({"kind": "login_needed"})

    async def apply_blocked(self, item: Item) -> None:
        await self._text("Apply blocked %s: %s" % (self._line(item), item.get("notes") or ""))

    async def status_report(self, text: str) -> None:
        await self._text(text)


class FileSync:
    """Artifact transfer between the worker's local cache and the cloud Artifact_Store."""

    def __init__(
        self,
        base_url: str,
        token: str,
        cache_dir: Optional[Path] = None,
        http: HttpArg = None,
        **kwargs: Any,
    ) -> None:
        self._t = _Transport(base_url, token, http, **kwargs)
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir if self._cache_dir is not None else config_module.OUTPUT_DIR

    @staticmethod
    def _name(stored: str) -> str:
        """File name of a stored path (which may be absolute from another machine)."""
        name = Path(stored).name
        if not name or name.strip(".") == "":
            raise ValueError(f"invalid file name: {stored!r}")
        return name

    def download(self, name: str) -> Path:
        """Fetch the artifact into the local cache and return its path. Raises FileNotFoundError on 404."""
        name = self._name(name)
        resp = self._t.request("GET", f"/files/{name}")
        if resp.status_code == 404:
            raise FileNotFoundError(name)
        if resp.status_code != 200:
            raise self._t.unexpected(resp, "download")
        dest_dir = self.cache_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        tmp = dest_dir / f".download-{secrets.token_hex(8)}.tmp"
        try:
            tmp.write_bytes(resp.content)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
        return dest

    def upload(self, path: Union[str, Path]) -> str:
        """Upload a local file under its own name. Returns the remote name."""
        path = Path(path)
        name = self._name(path.name)
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise ValueError(f"file too large: {size} bytes")
        resp = self._t.request("PUT", f"/files/{name}", content=path.read_bytes())
        if resp.status_code != 200:
            if resp.status_code in (413, 422):
                raise ValueError(f"upload rejected for {name}: HTTP {resp.status_code}")
            raise self._t.unexpected(resp, "upload")
        return name

    def close(self) -> None:
        self._t.close()


class DryRunWriteError(RuntimeError):
    """A mutating call was attempted through a read-only (dry-run) remote client."""


class ReadOnlyRemoteTrackerDB(RemoteTrackerDB):
    """``--dry-run`` client: reads go to the Sync API, every mutating call is rejected locally.

    No POST, PUT or DELETE is ever sent, so a dry run cannot change cloud state.
    """

    read_only = True

    @staticmethod
    def _reject(what: str) -> DryRunWriteError:
        return DryRunWriteError(f"dry-run: {what} is not allowed on a read-only remote client")

    def update_status(self, *args: Any, **kwargs: Any) -> bool:
        raise self._reject("update_status")

    def save_ready_to_submit(self, *args: Any, **kwargs: Any) -> None:
        raise self._reject("save_ready_to_submit")

    def save_enrichment(self, *args: Any, **kwargs: Any) -> None:
        raise self._reject("save_enrichment")

    def insert_manual_job(self, *args: Any, **kwargs: Any) -> Optional[int]:
        """Dry-run clients never create applications."""
        raise self._reject("insert_manual_job")

    def set_state(self, *args: Any, **kwargs: Any) -> None:
        raise self._reject("set_state")

    def heartbeat(self) -> None:
        raise self._reject("heartbeat")


class ReadOnlyFileSync(FileSync):
    """``--dry-run`` artifact client: downloads work, uploads are rejected."""

    read_only = True

    def upload(self, path: Union[str, Path]) -> str:
        raise DryRunWriteError("dry-run: upload is not allowed on a read-only file client")
