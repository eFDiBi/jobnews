"""Unit tests for POST /applications/manual and RemoteTrackerDB.insert_manual_job.

**Validates: Requirements 7.1, 7.2**
"""
import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from jobnews import sync_api  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.manual_entry import DuplicateJobError, ManualEntryError  # noqa: E402
from jobnews.remote_db import (  # noqa: E402
    DryRunWriteError, ReadOnlyRemoteTrackerDB, RemoteTrackerDB, SyncUnavailableError,
)

TOKEN = "s3cret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {
    "company": "Acme", "role_title": "Engineer",
    "description": "Build things", "url": "https://acme.example/job/1",
}


@pytest.fixture
def env(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    out = tmp_path / "out"
    out.mkdir()
    api = TestClient(sync_api.create_app(db, TOKEN, output_dir=out), base_url="http://sync")
    return db, api


def test_post_manual_201_creates_found_application(env):
    db, api = env
    resp = api.post("/applications/manual", json=BODY, headers=AUTH)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "found"
    assert db.get_by_id(data["id"])["status"] == "found"


def test_post_manual_409_on_duplicate_returns_id_and_status(env):
    _, api = env
    first = api.post("/applications/manual", json=BODY, headers=AUTH).json()
    resp = api.post("/applications/manual", json=BODY, headers=AUTH)
    assert resp.status_code == 409
    assert resp.json()["detail"] == {"id": first["id"], "status": "found"}


def test_post_manual_422_on_invalid_input(env):
    _, api = env
    resp = api.post("/applications/manual", json={**BODY, "company": "  "}, headers=AUTH)
    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("company")


def test_post_manual_requires_token(env):
    _, api = env
    assert api.post("/applications/manual", json=BODY).status_code == 401


def test_remote_insert_manual_job_maps_statuses(env):
    db, api = env
    remote = RemoteTrackerDB("http://sync", TOKEN, api)
    new_id = remote.insert_manual_job("Acme", "Engineer", BODY["url"], "Build things")
    assert db.get_by_id(new_id)["status"] == "found"
    with pytest.raises(DuplicateJobError) as dup:
        remote.insert_manual_job("Acme", "Engineer", BODY["url"], "Build things")
    assert (dup.value.app_id, dup.value.status) == (new_id, "found")
    with pytest.raises(ManualEntryError):
        remote.insert_manual_job("", "Engineer", BODY["url"], "Build things")


def test_remote_insert_manual_job_connection_error_is_failure_not_success():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("refused")

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://sync")
    remote = RemoteTrackerDB("http://sync", TOKEN, client, sleep=lambda s: None)
    with pytest.raises(SyncUnavailableError):
        remote.insert_manual_job("Acme", "Engineer", BODY["url"], "Build things")
    assert calls  # the request was attempted


def test_read_only_remote_rejects_insert_manual_job():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(500)), base_url="http://sync"
    )
    ro = ReadOnlyRemoteTrackerDB("http://sync", TOKEN, client)
    with pytest.raises(DryRunWriteError):
        ro.insert_manual_job("Acme", "Engineer", BODY["url"], "Build things")
