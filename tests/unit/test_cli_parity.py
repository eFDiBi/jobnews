"""CLI parity with the legacy script: login, --max-emails, --enrich-top, report, once order."""
import asyncio
import json
import logging
from types import SimpleNamespace

import pytest

from jobnews import backtest as backtest_module
from jobnews import browser, cli, config as config_module
from jobnews.db import TrackerDB
from jobnews.logging_setup import configure_logging

JOBS = [
    {"company": "Acme", "role_title": "Engineering Manager", "url": "https://a/1",
     "source": "t", "raw_description": "lead squads"},
    {"company": "Globex Corporation", "role_title": "React Developer", "url": "https://a/2",
     "source": "t", "raw_description": "react"},
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = tmp_path / "tracker.db"
    TrackerDB(db)
    out = tmp_path / "real_output"
    out.mkdir()
    monkeypatch.setattr(config_module, "DB_PATH", db)
    monkeypatch.setattr(config_module, "OUTPUT_DIR", out)
    monkeypatch.setattr(config_module, "GOOGLE_TOKEN_PATH", tmp_path / "token.json")
    monkeypatch.chdir(tmp_path)
    return SimpleNamespace(db=db, out=out, tmp=tmp_path)


# --- login ------------------------------------------------------------------
class FakePage:
    def __init__(self):
        self.visited = []

    async def goto(self, url):
        self.visited.append(url)

    async def wait_for_event(self, name, timeout=None):
        assert (name, timeout) == ("close", 0)


class FakeContext:
    def __init__(self):
        self.pages = []
        self.page = FakePage()
        self.closed = False

    async def new_page(self):
        return self.page

    async def close(self):
        self.closed = True


def fake_playwright(ctx, launched):
    class Chromium:
        async def launch_persistent_context(self, **kw):
            launched.update(kw)
            return ctx

    class CM:
        async def __aenter__(self):
            return SimpleNamespace(chromium=Chromium())

        async def __aexit__(self, *a):
            return False

    return lambda: CM()


def test_login_opens_persistent_profile(monkeypatch, tmp_path):
    ctx, launched = FakeContext(), {}
    monkeypatch.setattr(browser, "load_async_playwright", lambda: fake_playwright(ctx, launched))
    monkeypatch.setattr(config_module, "BROWSER_PROFILE_DIR", tmp_path / "prof")
    assert asyncio.run(browser.run_login_session()) is True
    assert launched["user_data_dir"] == str(tmp_path / "prof")
    assert launched["headless"] is False
    assert ctx.page.visited == [browser.LOGIN_URL]
    assert ctx.closed


def test_login_without_playwright_returns_false(monkeypatch):
    def boom():
        raise RuntimeError("no playwright")
    monkeypatch.setattr(browser, "load_async_playwright", boom)
    assert asyncio.run(browser.run_login_session()) is False


def test_login_mode_builds_nothing_and_needs_no_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(cli, "configure_logging", lambda *a, **k: None)
    called = []

    async def fake_login():
        called.append(1)
        return True

    def no_build(*a, **k):
        raise AssertionError("build_app must not be called for login")

    monkeypatch.setattr(browser, "run_login_session", fake_login)
    monkeypatch.setattr(cli, "build_app", no_build)
    assert cli.main(["--mode", "login"]) == 0
    assert called == [1]


def test_login_in_modes_and_human_logging(tmp_path, monkeypatch):
    assert "login" in cli.MODES
    monkeypatch.chdir(tmp_path)
    root = logging.getLogger()
    saved = list(root.handlers)
    try:
        configure_logging("login", file_logging=False)
        assert type(root.handlers[0].formatter) is logging.Formatter
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in saved:
            root.addHandler(h)


# --- backtest options -------------------------------------------------------
def test_defaults():
    args = cli.build_parser().parse_args([])
    assert args.max_emails == 25 and args.enrich_top == 0


def test_max_emails_passed_to_fetch(env, monkeypatch):
    seen = {}

    def fake_fetch(ws, brain, query, max_emails=10, db=None):
        seen["n"] = max_emails
        return JOBS

    monkeypatch.setattr(cli, "fetch_jobs_from_gmail_alerts", fake_fetch)
    app = cli.build_app(simulate=True, dry_run=True)
    app.config.agents["scout"].__pydantic_extra__["backtest_gmail_query"] = "from:x"
    try:
        asyncio.run(cli.run_backtest(app, max_emails=7))
    finally:
        app.close()
    assert seen["n"] == 7


def test_enrich_top_enriches_rescored_and_reports(env, monkeypatch, capsys):
    visited = {}

    async def fake_enrich(jobs, max_to_visit=10):
        visited["n"] = max_to_visit
        visited["urls"] = [j["url"] for j in jobs]
        for j in jobs:
            j["enriched"] = "true"
            j["web_status_note"] = "NOTE"
            j["hiring_team_json"] = json.dumps([{"name": "Ann Lee", "url": "https://l/in/ann"}])
        return jobs

    app = cli.build_app(simulate=True, dry_run=True)
    try:
        rows = asyncio.run(cli.run_backtest(
            app, jobs=JOBS, enrich_top=1, output_dir=env.out,
            write_report=True, enrich_fn=fake_enrich))
    finally:
        app.close()
    assert visited == {"n": 1, "urls": ["https://a/1"]}
    top = rows[0]
    assert top["company"] == "Acme" and top["web_enriched"] is True
    assert top["hiring_team"][0]["name"] == "Ann Lee"
    assert top["details"].startswith("NOTE")
    assert rows[1]["web_enriched"] is False
    report = next(env.out.glob("*_Reporte_Calibracion_Backtest.md"))
    text = report.read_text(encoding="utf-8")
    assert "[Web Leída]" in text and "[Ann Lee](https://l/in/ann)" in text
    assert str(report) in capsys.readouterr().out


def test_rescore_failure_keeps_initial_data(env):
    class BadBrain:
        def evaluate_jobs_batch(self, *a):
            raise RuntimeError("llm down")

    async def fake_enrich(jobs, max_to_visit=10):
        for j in jobs:
            j["is_closed"] = "true"
        return jobs

    rows = [{"company": "A", "role_title": "R", "url": "u", "raw_description": "d", "score": 90,
             "decision": "found", "details": "x", "reasons": [], "red_flags": [],
             "hiring_team": [], "web_enriched": False, "is_closed": False}]
    out = asyncio.run(backtest_module.enrich_and_rescore(BadBrain(), {}, rows, 1, 70, fake_enrich))
    assert out[0]["score"] == 90 and out[0]["is_closed"] is True


# --- report file ------------------------------------------------------------
def _dispatch_backtest(monkeypatch, extra_args):
    real = cli.run_backtest

    async def patched(app, jobs=None, **kw):
        return await real(app, jobs=JOBS, **kw)

    monkeypatch.setattr(cli, "run_backtest", patched)
    args = cli.build_parser().parse_args(["--mode", "backtest", "--simulate", *extra_args])
    return asyncio.run(cli._dispatch(args))


def test_backtest_writes_report_to_real_output_dir(env, monkeypatch, capsys):
    assert _dispatch_backtest(monkeypatch, []) == 0
    files = list(env.out.glob("*_Reporte_Calibracion_Backtest.md"))
    assert len(files) == 1
    assert str(files[0]) in capsys.readouterr().out
    assert "MATCH" in files[0].read_text(encoding="utf-8")
    assert config_module.OUTPUT_DIR == env.out  # patches restored


def test_backtest_dry_run_skips_report(env, monkeypatch, capsys):
    assert _dispatch_backtest(monkeypatch, ["--dry-run"]) == 0
    assert list(env.out.iterdir()) == []
    assert "Acme" in capsys.readouterr().out


# --- once -------------------------------------------------------------------
def test_once_order_and_status_report(env, monkeypatch, capsys):
    calls = []

    class Stub:
        def __init__(self, name, ret=None):
            self.name, self.ret = name, ret

        async def run_safe(self):
            calls.append(self.name)
            return self.ret

    app = SimpleNamespace(agents={n: Stub(n, "STATUS-REPORT" if n == "status" else None)
                                  for n in cli.AGENT_ORDER})
    args = cli.build_parser().parse_args(["--mode", "once"])
    assert asyncio.run(cli._run_mode(app, args)) == 0
    assert calls == ["scout", "tailor", "apply", "inbox", "prep", "status"]
    assert "STATUS-REPORT" in capsys.readouterr().out
