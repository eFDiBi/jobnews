"""Interactive Playwright helpers (manual login session). Playwright is imported lazily."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from jobnews import config as config_module
from jobnews import roles

logger = logging.getLogger(__name__)

LOGIN_URL = "https://www.linkedin.com/login"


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
