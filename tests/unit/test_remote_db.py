"""Unit tests for the remote client.
Requirements: 3.1, 3.3, 3.4, 3.5, 3.7
"""
import asyncio

import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from jobnews import sync_api  # noqa: E402
from jobnews.db import StaleStatusError, TrackerDB  # noqa: E402
from jobnews.models import ScoutEvaluation, StateTransitionError  # noqa: E402
from jobnews.remote_db import FileSync, RemoteNotifier, RemoteTrackerDB, SyncUnavailableError  # noqa: E402

TOKEN = "s3cret-token"


class RecNotifier(sync_api.Notifier):
    def __init__(self):
        self.ready, self.texts = [], []

    async def ready_to_submit(self, item):
        self.ready.append(item["id"])

    async def status_report(self, text):
        self.texts.append(text)


def _eval():
    return ScoutEvaluation(
        score=80, detected_language="en", location_modality_details="Remote",
        job_key_extract="x", match_reasons=["a", "b", "c"], red_flags=[], decision="found",
    )


@pytest.fixture
def env(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    out = tmp_path / "out"
    out.mkdir()
    notifier = RecNotifier()
    api = TestClient(sync_api.create_app(db, TOKEN, output_dir=out, notifier=notifier), base_url="http://sync")
    return db, out, api, notifier, tmp_path


def test_db_roundtrip_and_errors(env):
    db, _, api, _, _ = env
    remote = RemoteTrackerDB("http://sync", TOKEN, api)
    app_id = db.insert_scouted_job("Co", "R", "http://x/1", "rss", "d", _eval())
    assert remote.get_by_id(app_id) == db.get_by_id(app_id)
    assert remote.get_by_id(9999) is None
    assert [r["id"] for r in remote.get_by_status("found")] == [app_id]
    assert remote.update_status(app_id, "drafted", "n", expected_status="found") is True
    assert db.get_by_id(app_id)["status"] == "drafted"
    with pytest.raises(StaleStatusError) as stale:
        remote.update_status(app_id, "approved", expected_status="found")
    assert stale.value.actual == "drafted"
    with pytest.raises(StateTransitionError):
        remote.update_status(app_id, "applied", expected_status="drafted")
    assert remote.update_status(424242, "drafted") is False
    remote.set_state("worker_last_sync", "x")
    assert remote.get_state("worker_last_sync") == "x"
    remote.heartbeat()
    assert db.get_state("worker_last_sync") != "x"


def test_ready_and_enrichment(env):
    db, _, api, _, _ = env
    remote = RemoteTrackerDB("http://sync", TOKEN, api)
    a = db.insert_scouted_job("Co", "R", "http://x/2", "rss", "d", _eval(), enrichment_state="pending")
    assert [r["id"] for r in remote.get_pending_enrichment(5)] == [a]
    remote.save_enrichment(a, {"description": "full"}, 77)
    assert db.get_by_id(a)["enrichment_state"] == "done"
    with pytest.raises(StaleStatusError):
        remote.save_enrichment(a, {"description": "again"}, 70)
    b = db.insert_scouted_job("Co", "R2", "http://x/3", "rss", "d", _eval())
    db.update_status(b, "drafted")
    db.update_status(b, "approved")
    remote.save_ready_to_submit(b, "/mac/path/shot.png", "ok")
    assert db.get_by_id(b)["status"] == "ready_to_submit"
    with pytest.raises(StaleStatusError):
        remote.save_ready_to_submit(b, "/mac/path/shot.png", "ok")


def test_file_sync_roundtrip(env):
    _, out, api, _, tmp = env
    cache = tmp / "cache"
    fs = FileSync("http://sync", TOKEN, cache, api)
    src = tmp / "shot.png"
    src.write_bytes(b"\x00\x01data")
    assert fs.upload(src) == "shot.png"
    assert (out / "shot.png").read_bytes() == b"\x00\x01data"
    got = fs.download("/Users/mac/whatever/shot.png")
    assert got == cache / "shot.png" and got.read_bytes() == b"\x00\x01data"
    with pytest.raises(FileNotFoundError):
        fs.download("missing.pdf")


def test_notifier(env):
    db, _, api, notifier, _ = env
    n = RemoteNotifier("http://sync", TOKEN, api)
    app_id = db.insert_scouted_job("Co", "R", "http://x/4", "rss", "d", _eval())
    asyncio.run(n.ready_to_submit({"id": app_id}))
    asyncio.run(n.status_report("hello"))
    assert notifier.ready == [app_id] and notifier.texts == ["hello"]


def test_retries_only_connection_errors():
    calls = []

    def handler(request):
        calls.append(request.method)
        raise httpx.ConnectError("down")

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://sync")
    sleeps = []
    remote = RemoteTrackerDB("http://sync", TOKEN, client, sleep=sleeps.append)
    with pytest.raises(SyncUnavailableError):
        remote.update_status(1, "drafted", expected_status="found")
    assert len(calls) == 4 and len(sleeps) == 3  # 1 try + 3 retries

    calls.clear()

    def read_fail(request):
        calls.append(request.method)
        raise httpx.ReadTimeout("slow")

    client = httpx.Client(transport=httpx.MockTransport(read_fail), base_url="http://sync")
    remote = RemoteTrackerDB("http://sync", TOKEN, client, sleep=sleeps.append)
    with pytest.raises(SyncUnavailableError):
        remote.update_status(1, "drafted", expected_status="found")
    assert calls == ["POST"]  # no retry once the request may have been delivered


def test_server_error_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://sync")
    remote = RemoteTrackerDB("http://sync", TOKEN, client, sleep=lambda s: None)
    with pytest.raises(SyncUnavailableError):
        remote.save_ready_to_submit(1, "p", "n")
    assert len(calls) == 1


def test_empty_token_rejected():
    with pytest.raises(ValueError):
        RemoteTrackerDB("http://sync", "")
