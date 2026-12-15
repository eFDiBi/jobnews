"""Unit tests for the Sync API.
Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6
"""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from jobnews import sync_api  # noqa: E402
from jobnews.db import TrackerDB  # noqa: E402
from jobnews.models import ScoutEvaluation  # noqa: E402

TOKEN = "s3cret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class RecordingNotifier(sync_api.Notifier):
    def __init__(self):
        self.ready, self.texts = [], []

    async def ready_to_submit(self, item):
        self.ready.append(item["id"])

    async def status_report(self, text):
        self.texts.append(text)


def _eval(score=80):
    return ScoutEvaluation(
        score=score, detected_language="en", location_modality_details="Remote",
        job_key_extract="x", match_reasons=["a", "b", "c"], red_flags=[], decision="found",
    )


@pytest.fixture
def env(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    out = tmp_path / "out"
    out.mkdir()
    notifier = RecordingNotifier()
    client = TestClient(sync_api.create_app(db, TOKEN, output_dir=out, notifier=notifier))
    return db, out, client, notifier


def _add(db, pending=False, n=1):
    return db.insert_scouted_job(
        "Co", f"Role{n}", f"http://x/{n}", "rss", "desc", _eval(),
        enrichment_state="pending" if pending else None,
    )


def test_auth_required(env):
    _, _, client, _ = env
    assert client.get("/applications?status=found").status_code == 401
    assert client.get("/applications?status=found", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/applications?status=found", headers={"Authorization": TOKEN}).status_code == 401
    assert client.get("/applications?status=found", headers=AUTH).status_code == 200


def test_empty_token_rejected(tmp_path):
    with pytest.raises(ValueError):
        sync_api.create_app(TrackerDB(tmp_path / "t.db"), "")


def test_list_and_get(env):
    db, _, client, _ = env
    app_id = _add(db)
    rows = client.get("/applications?status=found&limit=5", headers=AUTH).json()
    assert [r["id"] for r in rows] == [app_id]
    assert client.get(f"/applications/{app_id}", headers=AUTH).json()["company"] == "Co"
    assert client.get("/applications/999", headers=AUTH).status_code == 404
    assert client.get("/applications?status=bogus", headers=AUTH).status_code == 422


def test_transition_ok_stale_illegal(env):
    db, _, client, _ = env
    app_id = _add(db)
    url = f"/applications/{app_id}/transition"
    ok = client.post(url, headers=AUTH, json={"from_status": "found", "to_status": "drafted"})
    assert ok.status_code == 200 and db.get_by_id(app_id)["status"] == "drafted"
    stale = client.post(url, headers=AUTH, json={"from_status": "found", "to_status": "discarded"})
    assert stale.status_code == 409
    illegal = client.post(url, headers=AUTH, json={"from_status": "drafted", "to_status": "applied"})
    assert illegal.status_code == 422
    assert client.post(url, headers=AUTH, json={"from_status": "drafted", "to_status": "nope"}).status_code == 422
    assert client.post("/applications/999/transition", headers=AUTH,
                       json={"from_status": "found", "to_status": "drafted"}).status_code == 404
    assert db.get_by_id(app_id)["status"] == "drafted"


def test_pending_and_enrichment(env):
    db, _, client, _ = env
    pending = _add(db, pending=True, n=1)
    _add(db, pending=False, n=2)
    assert [r["id"] for r in client.get("/enrichment/pending", headers=AUTH).json()] == [pending]
    body = {"description": "d", "hiring_team": [{"name": "A"}], "new_score": 90}
    assert client.post(f"/applications/{pending}/enrichment", headers=AUTH, json=body).status_code == 200
    assert db.get_by_id(pending)["enrichment_state"] == "done"
    assert client.post(f"/applications/{pending}/enrichment", headers=AUTH, json=body).status_code == 409
    bad = dict(body, new_score=101)
    assert client.post(f"/applications/{pending}/enrichment", headers=AUTH, json=bad).status_code == 422


def test_ready(env):
    db, _, client, _ = env
    app_id = _add(db)
    url = f"/applications/{app_id}/ready"
    body = {"screenshot_path": "shot.png", "note": "filled"}
    assert client.post(url, headers=AUTH, json=body).status_code == 409  # still 'found'
    db.update_status(app_id, "drafted")
    db.update_status(app_id, "approved")
    assert client.post(url, headers=AUTH, json=body).status_code == 200
    row = db.get_by_id(app_id)
    assert row["status"] == "ready_to_submit" and row["screenshot_path"] == "shot.png"
    assert client.post(url, headers=AUTH, json=body).status_code == 409


def test_files_round_trip_and_validation(env):
    _, out, client, _ = env
    data = bytes(range(256)) * 10
    assert client.put("/files/cv_1.pdf", headers=AUTH, content=data).status_code == 200
    assert (out / "cv_1.pdf").read_bytes() == data
    assert client.get("/files/cv_1.pdf", headers=AUTH).content == data
    assert client.get("/files/missing.pdf", headers=AUTH).status_code == 404
    for bad in ("a%2Fb", "a%5Cb", "a b", "x" * 201, "%2E%2E%2Fetc"):
        assert client.put(f"/files/{bad}", headers=AUTH, content=b"x").status_code == 422, bad
        assert client.get(f"/files/{bad}", headers=AUTH).status_code == 422, bad
    assert sorted(p.name for p in out.iterdir()) == ["cv_1.pdf"]
    assert client.put("/files/cv_1.pdf", content=b"x").status_code == 401


def test_upload_size_cap(env, monkeypatch):
    _, out, client, _ = env
    monkeypatch.setattr(sync_api, "MAX_UPLOAD_BYTES", 100)
    assert client.put("/files/ok.bin", headers=AUTH, content=b"x" * 100).status_code == 200
    assert client.put("/files/big.bin", headers=AUTH, content=b"x" * 101).status_code == 413
    assert not (out / "big.bin").exists()
    assert not [p for p in out.iterdir() if p.name.startswith(".upload-")]


def test_heartbeat_and_state_allow_list(env):
    db, _, client, _ = env
    assert client.post("/heartbeat", headers=AUTH).status_code == 200
    assert db.get_state("worker_last_sync")
    assert client.put("/state/worker_last_apply", headers=AUTH, json={"value": "1"}).status_code == 200
    assert client.get("/state/worker_last_apply", headers=AUTH).json()["value"] == "1"
    assert client.get("/state/last_scout_gmail_epoch", headers=AUTH).status_code == 403
    assert client.put("/state/other", headers=AUTH, json={"value": "1"}).status_code == 403


def test_notify(env):
    db, _, client, notifier = env
    app_id = _add(db)
    assert client.post("/notify", headers=AUTH, json={"kind": "ready_to_submit", "ids": [app_id, 999]}).json() == {"sent": 1}
    assert notifier.ready == [app_id]
    assert client.post("/notify", headers=AUTH, json={"kind": "text", "text": "hi"}).status_code == 200
    assert client.post("/notify", headers=AUTH, json={"kind": "login_needed"}).status_code == 200
    assert len(notifier.texts) == 2 and notifier.texts[0] == "hi"
    assert client.post("/notify", headers=AUTH, json={"kind": "text"}).status_code == 422
    assert client.post("/notify", headers=AUTH, json={"kind": "ready_to_submit"}).status_code == 422


@pytest.mark.parametrize("value,expected", [
    ("100.64.0.1", ("100.64.0.1", 8765)),
    ("100.64.0.1:9000", ("100.64.0.1", 9000)),
    ("[fd7a::1]:9000", ("fd7a::1", 9000)),
])
def test_parse_bind(value, expected):
    assert sync_api.parse_bind(value) == expected


def test_dot_names_rejected():
    assert not sync_api.valid_file_name("..") and not sync_api.valid_file_name(".")
    assert sync_api.valid_file_name("a.b-c_1") and not sync_api.valid_file_name("")


def test_start_requires_bind_and_token(tmp_path):
    db = TrackerDB(tmp_path / "t.db")
    assert sync_api.start_sync_api(db, environ={}) is None
    assert sync_api.start_sync_api(db, environ={"SYNC_BIND": "127.0.0.1"}) is None


def test_server_starts_as_task_and_stops(tmp_path):
    import asyncio
    asyncio.run(_server_roundtrip(tmp_path))


async def _server_roundtrip(tmp_path):
    import asyncio
    import socket
    import httpx

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    db = TrackerDB(tmp_path / "t.db")
    handle = sync_api.start_sync_api(db, environ={"SYNC_BIND": f"127.0.0.1:{port}", "SYNC_TOKEN": TOKEN})
    assert handle is not None
    try:
        async with httpx.AsyncClient() as http:
            for _ in range(50):
                try:
                    r = await http.get(f"http://127.0.0.1:{port}/applications?status=found", headers=AUTH)
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.1)
            assert r.status_code == 200
    finally:
        await handle.stop()
    assert handle.task.done()
