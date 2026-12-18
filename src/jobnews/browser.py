"""Playwright helpers: manual login session and headless identity masking. Playwright is imported lazily."""
from __future__ import annotations

import itertools
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from jobnews import config as config_module
from jobnews import roles

logger = logging.getLogger(__name__)

LOGIN_URL = "https://www.linkedin.com/login"

HEADLESS_BRAND = "HeadlessChrome"
# Throwaway secure origin served from memory: Client Hints are only exposed in secure contexts.
_PROBE_URL = "https://jobnews-probe.invalid/"
_PROBE_JS = """async () => {
    const d = navigator.userAgentData;
    if (!d) return null;
    return await d.getHighEntropyValues(
        ['architecture', 'bitness', 'model', 'platformVersion', 'fullVersionList']);
}"""


def _profile_languages(profile: Path) -> Optional[str]:
    """Languages the headed login browser saved in the profile (e.g. ``"es-419,es"``)."""
    try:
        prefs = json.loads((profile / "Default" / "Preferences").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    langs = (prefs.get("intl") or {}).get("selected_languages")
    return langs if isinstance(langs, str) and langs.strip() else None


def _headed_brands(brands: List[Dict[str, str]], major: int) -> List[Dict[str, str]]:
    """Drop ``HeadlessChrome`` and reorder the rest the way headed Chromium would.

    Chromium builds the list as [GREASE, Chromium, ...] and shuffles it with the major
    version as seed: ``shuffled[order[i]] = input[i]``, with ``order`` the
    ``seed % n!``-th permutation of ``range(n)`` in lexicographic order. Removing a brand
    changes ``n`` and thus the order, so the remaining brands are reshuffled.
    """
    kept = [b for b in brands if b.get("brand") != HEADLESS_BRAND]
    grease = [b for b in kept if "Brand" in b.get("brand", "")]
    rest = [b for b in kept if b not in grease]
    rest.sort(key=lambda b: b.get("brand") != "Chromium")
    ordered_input = grease + rest
    orders = list(itertools.permutations(range(len(ordered_input))))
    if not orders:
        return []
    order = orders[major % len(orders)]
    shuffled: List[Dict[str, str]] = [{}] * len(ordered_input)
    for i, brand in enumerate(ordered_input):
        shuffled[order[i]] = brand
    return shuffled


async def apply_headed_identity(context: Any, page: Any, profile_dir: Optional[Path] = None) -> bool:
    """Make a headless Chromium page present itself like the headed login browser.

    Headless Chromium reports ``HeadlessChrome`` in the User-Agent and in Client Hints
    (``navigator.userAgentData``, ``Sec-CH-UA``) and defaults to ``en-US``. LinkedIn
    invalidates sessions used that way, so this overrides all of them via CDP to match
    what the headed browser of ``--mode login`` sends. Applies to ``page`` only. Returns
    True when the page presents a headed identity (override applied, or the browser is not
    headless); False on failure, which is logged and leaves the page unchanged.
    """
    profile = Path(profile_dir) if profile_dir is not None else config_module.BROWSER_PROFILE_DIR
    try:
        cdp = await context.new_cdp_session(page)
        version = await cdp.send("Browser.getVersion")
        user_agent = version.get("userAgent", "")
        if HEADLESS_BRAND not in user_agent:
            return True
        major = int(version["product"].split("/", 1)[1].split(".", 1)[0])
        # Headed Chrome sends the reduced UA: major version only, the rest zeroed.
        headed_ua = re.sub(rf"{HEADLESS_BRAND}/[\d.]+", f"Chrome/{major}.0.0.0", user_agent)

        await page.route(_PROBE_URL, lambda route: route.fulfill(
            status=200, content_type="text/html", body="<!doctype html><title>probe</title>"))
        try:
            await page.goto(_PROBE_URL)
            hints = await page.evaluate(_PROBE_JS) or {}
            platform = await page.evaluate("navigator.platform")
        finally:
            await page.unroute(_PROBE_URL)
        brands = _headed_brands(hints.get("brands") or [], major)
        full_list = _headed_brands(hints.get("fullVersionList") or [], major)
        if not brands or not full_list:
            raise RuntimeError("Client Hints unavailable")

        override: Dict[str, Any] = {
            "userAgent": headed_ua,
            "platform": platform,
            "userAgentMetadata": {
                "brands": brands,
                "fullVersionList": full_list,
                "platform": hints.get("platform", ""),
                "platformVersion": hints.get("platformVersion", ""),
                "architecture": hints.get("architecture", ""),
                "bitness": hints.get("bitness", ""),
                "model": hints.get("model", ""),
                "mobile": bool(hints.get("mobile", False)),
            },
        }
        langs = _profile_languages(profile)
        if langs:
            override["acceptLanguage"] = langs  # Chromium adds the q-values itself
        await cdp.send("Network.setUserAgentOverride", override)
        await page.goto("about:blank")
        return True
    except Exception as exc:
        logger.warning("Headless identity override failed; using default headless identity: %s", exc)
        return False


def load_async_playwright() -> Any:
    """Import and return ``async_playwright``; raises RuntimeError if not installed."""
    try:
        from playwright.async_api import async_playwright  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install playwright && playwright install chromium"
        ) from exc
    return async_playwright


async def run_login_session(profile_dir: Optional[Path] = None) -> bool:
    """Open headed Chromium on the persistent profile so the user can log in manually.

    Returns True once the window was closed and the context saved, False if
    Playwright is unavailable.
    """
    profile = Path(profile_dir) if profile_dir is not None else config_module.BROWSER_PROFILE_DIR
    if not roles.browser_allowed():
        logger.error("Login mode is not available in the cloud role; run it on the Mac (worker/standalone).")
        return False
    try:
        async_playwright = load_async_playwright()
    except RuntimeError as exc:
        logger.error("%s", exc)
        return False
    logger.info("Opening persistent browser profile at: %s", profile)
    logger.info(
        "Log in to LinkedIn (and Get on Board / Indeed if you use them), then close the browser window."
    )
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            headless=False,
            viewport={"width": 1280, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(LOGIN_URL)
        try:
            await page.wait_for_event("close", timeout=0)
        except Exception:
            pass  # window closed / context torn down by the user
        await context.close()
    logger.info("Session saved in %s", profile)
    return True
