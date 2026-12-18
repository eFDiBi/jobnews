"""Unit tests for the headless identity override in jobnews.browser and its use in the enricher."""
import asyncio
import json

from jobnews import browser
from jobnews.agents import scout

GREASE = {"brand": "Not)A;Brand", "version": "99"}
CHROMIUM = {"brand": "Chromium", "version": "160"}
HEADLESS = {"brand": "HeadlessChrome", "version": "160"}
HEADLESS_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) HeadlessChrome/160.0.8195.19 Safari/537.36"
)


def test_headed_brands_matches_observed_chromium_160_order():
    # Observed: headless 160 -> [Chromium, HeadlessChrome, GREASE]; headed 160 -> [GREASE, Chromium].
    assert browser._headed_brands([CHROMIUM, HEADLESS, GREASE], 160) == [GREASE, CHROMIUM]


def test_headed_brands_odd_major_swaps_order():
    assert browser._headed_brands([CHROMIUM, GREASE], 161) == [CHROMIUM, GREASE]


def test_headed_brands_empty():
    assert browser._headed_brands([HEADLESS], 160) == []


def test_profile_languages(tmp_path):
    (tmp_path / "Default").mkdir()
    prefs = tmp_path / "Default" / "Preferences"
    prefs.write_text(json.dumps({"intl": {"selected_languages": "es-419,es"}}), encoding="utf-8")
    assert browser._profile_languages(tmp_path) == "es-419,es"
    prefs.write_text("not json", encoding="utf-8")
    assert browser._profile_languages(tmp_path) is None
    assert browser._profile_languages(tmp_path / "missing") is None


class _Cdp:
    def __init__(self, user_agent=HEADLESS_UA, fail_override=False):
        self.user_agent = user_agent
        self.fail_override = fail_override
        self.sent = []

    async def send(self, method, params=None):
        self.sent.append((method, params))
        if method == "Browser.getVersion":
            return {"product": self.user_agent.split(" ")[-2], "userAgent": self.user_agent}
        if method == "Network.setUserAgentOverride" and self.fail_override:
            raise RuntimeError("cdp down")
        return {}


class _Page:
    def __init__(self, hints):
        self.hints = hints
        self.visited = []

    async def route(self, url, handler):
        pass

    async def unroute(self, url):
        pass

    async def goto(self, url, **kw):
        self.visited.append(url)

    async def evaluate(self, script):
        return "MacIntel" if script == "navigator.platform" else self.hints


class _Context:
    def __init__(self, cdp):
        self.cdp = cdp
        self.closed = False

    async def new_cdp_session(self, page):
        return self.cdp

    async def close(self):
        self.closed = True


HINTS = {
    "brands": [CHROMIUM, HEADLESS, GREASE],
    "fullVersionList": [
        {"brand": "Chromium", "version": "160.0.8195.19"},
        {"brand": "HeadlessChrome", "version": "160.0.8195.19"},
        {"brand": "Not)A;Brand", "version": "99.0.0.0"},
    ],
    "platform": "macOS", "platformVersion": "27.2.1", "architecture": "arm",
    "bitness": "64", "model": "", "mobile": False,
}


def test_apply_headed_identity_sends_headed_override(tmp_path):
    (tmp_path / "Default").mkdir()
    (tmp_path / "Default" / "Preferences").write_text(
        json.dumps({"intl": {"selected_languages": "es-419,es"}}), encoding="utf-8")
    cdp = _Cdp()
    page = _Page(HINTS)
    assert asyncio.run(browser.apply_headed_identity(_Context(cdp), page, tmp_path)) is True
    override = dict(cdp.sent)["Network.setUserAgentOverride"]
    assert "Headless" not in override["userAgent"]
    assert "Chrome/160.0.0.0 " in override["userAgent"]
    assert override["acceptLanguage"] == "es-419,es"
    assert override["platform"] == "MacIntel"
    meta = override["userAgentMetadata"]
    assert meta["brands"] == [GREASE, CHROMIUM]
    assert all(b["brand"] != "HeadlessChrome" for b in meta["fullVersionList"])
    assert meta["platform"] == "macOS"
    assert page.visited[-1] == "about:blank"


def test_apply_headed_identity_noop_when_not_headless(tmp_path):
    cdp = _Cdp(user_agent=HEADLESS_UA.replace("HeadlessChrome/160.0.8195.19", "Chrome/160.0.0.0"))
    assert asyncio.run(browser.apply_headed_identity(_Context(cdp), _Page(HINTS), tmp_path)) is True
    assert [m for m, _ in cdp.sent] == ["Browser.getVersion"]


def test_apply_headed_identity_failure_returns_false(tmp_path):
    cdp = _Cdp(fail_override=True)
    assert asyncio.run(browser.apply_headed_identity(_Context(cdp), _Page(HINTS), tmp_path)) is False


def test_enricher_skips_run_when_identity_cannot_be_masked(monkeypatch):
    ctx = _Context(_Cdp())
    page = _Page(HINTS)
    ctx.pages = [page]

    class _Chromium:
        async def launch_persistent_context(self, **kw):
            # Full Chromium hidden via --headless=new, so cookies stay readable by the headed login.
            assert kw["headless"] is False
            assert "--headless=new" in kw["args"]
            return ctx

    class _PW:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    async def _fail(*a, **kw):
        return False

    monkeypatch.setattr(scout.roles, "browser_allowed", lambda: True)
    monkeypatch.setattr(scout, "PLAYWRIGHT_AVAILABLE", True)
    monkeypatch.setattr(scout, "async_playwright", lambda: _PW())
    monkeypatch.setattr(scout, "apply_headed_identity", _fail)
    jobs = [{"url": "https://www.linkedin.com/jobs/view/1/", "company": "c", "role_title": "r"}]
    out = asyncio.run(scout.enrich_jobs_with_playwright(jobs, max_to_visit=5))
    assert out == jobs and "enriched" not in out[0]
    assert page.visited == []  # never navigated to LinkedIn
    assert ctx.closed
