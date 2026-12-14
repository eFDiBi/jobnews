"""Integration tests for ApplyAgent with a fake Playwright (no browser/network)."""
import asyncio
import json
from pathlib import Path

import pytest

import jobnews.agents.apply as apply_mod
from jobnews.agents.apply import ApplyAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"


class _FakeLocator:
    first = None

    def __init__(self):
        self.first = self

    async def count(self):
        return 0

    async def set_input_files(self, _path):
        pass


class _FakePage:
    def __init__(self, inputs, body="Apply for this job"):
        self.inputs = inputs
        self.body = body
        self.filled = []
        self.clicked = []

    async def goto(self, *a, **k):
        pass

    async def wait_for_timeout(self, *_a):
        pass

    async def inner_text(self, _sel):
        return self.body

    async def evaluate(self, _js):
        return self.inputs

    async def fill(self, selector, value):
        self.filled.append((selector, value))

    async def click(self, selector, *a, **k):
        self.clicked.append(selector)

    def locator(self, _sel):
        return _FakeLocator()

    async def screenshot(self, path, **_k):
        Path(path).write_bytes(b"png")


class _FakeContext:
    def __init__(self, page):
        self.pages = [page]

    async def new_page(self):
        return self.pages[0]

    async def close(self):
        pass


class _FakeChromium:
    def __init__(self, page):
        self.page = page

    async def launch_persistent_context(self, **_k):
        return _FakeContext(self.page)


class _FakePlaywrightCM:
    def __init__(self, page):
        self.chromium = _FakeChromium(page)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _make_env(tmp_path, monkeypatch, inputs):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(apply_mod, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(apply_mod, "BROWSER_PROFILE_DIR", tmp_path / "profile")
    page = _FakePage(inputs)
    monkeypatch.setattr(apply_mod, "_load_async_playwright", lambda: (lambda: _FakePlaywrightCM(page)))

    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
    db = TrackerDB(tmp_path / "tracker.db")
    cv_master = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    app_id = db.insert_scouted_job(
        company="Acme",
        role_title="Engineering Manager",
        url="https://jobs.acme.test/apply/1",
        source="test",
        raw_description="Lead teams.",
        evaluation=ScoutEvaluation(
            score=85,
            detected_language="en",
            location_modality_details="Remote",
            job_key_extract="EM role",
            match_reasons=["a", "b", "c"],
            red_flags=[],
            decision="found",
        ),
    )
    db.update_status(app_id, "drafted")
    db.update_status(app_id, "approved")
    agent = ApplyAgent(db, StubGeminiBrain(config), cv_master, config)
    return agent, db, app_id, page


def _run(agent):
    return asyncio.run(agent.run())


@pytest.mark.parametrize(
    "label", ["DNI", "Passport number", "CBU", "Salary expectation"]
)
def test_sensitive_field_sends_to_needs_human(tmp_path, monkeypatch, label):
    inputs = [
        {"selector": "#full_name", "label": "Full Name", "required": True},
        {"selector": "#sensitive", "label": label, "required": True},
    ]
    agent, db, app_id, page = _make_env(tmp_path, monkeypatch, inputs)

    results = _run(agent)

    assert results == {"ready": [], "blocked": [app_id]}
    assert db.get_by_id(app_id)["status"] == "needs_human"
    assert page.filled == []
    assert page.clicked == []


def test_normal_form_ready_to_submit_without_submitting(tmp_path, monkeypatch):
    inputs = [
        {"selector": "#full_name", "label": "Full Name", "required": True},
        {"selector": "#email", "label": "Email", "required": True},
        {"selector": "#linkedin", "label": "LinkedIn URL", "required": False},
    ]
    agent, db, app_id, page = _make_env(tmp_path, monkeypatch, inputs)

    results = _run(agent)

    assert results == {"ready": [app_id], "blocked": []}
    assert db.get_by_id(app_id)["status"] == "ready_to_submit"
    assert page.filled
    assert page.clicked == []
