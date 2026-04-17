"""Reusable pytest fixtures imported by `tests/conftest.py`.

Kept here (rather than in conftest.py directly) so the same fixtures can be
composed from any test subtree -- manual, generated or hybrid.
"""

from __future__ import annotations

from collections.abc import Iterator

import allure
import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from src.config import get_settings
from src.core.logger import get_logger, init_logging


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_logging() -> None:
    init_logging()


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture(scope="session")
def playwright_instance() -> Iterator[Playwright]:
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_instance: Playwright, settings) -> Iterator[Browser]:
    launcher = getattr(playwright_instance, settings.browser)
    log = get_logger("src.framework.fixtures")
    log.info(f"Launching {settings.browser} (headless={settings.headless})")
    browser = launcher.launch(headless=settings.headless)
    yield browser
    browser.close()


@pytest.fixture()
def context(browser: Browser, settings) -> Iterator[BrowserContext]:
    ctx = browser.new_context(
        viewport={
            "width": settings.viewport_width,
            "height": settings.viewport_height,
        },
        record_video_dir=None,
    )
    ctx.set_default_timeout(settings.default_timeout_ms)
    yield ctx
    ctx.close()


@pytest.fixture()
def page(context: BrowserContext, request: pytest.FixtureRequest) -> Iterator[Page]:
    p = context.new_page()
    yield p

    # On failure, attach a final screenshot + HTML snapshot to Allure.
    if request.node.rep_call.failed if hasattr(request.node, "rep_call") else False:
        try:
            allure.attach(
                p.screenshot(full_page=True),
                name="failure_screenshot",
                attachment_type=allure.attachment_type.PNG,
            )
            allure.attach(
                p.content(),
                name="failure_dom.html",
                attachment_type=allure.attachment_type.HTML,
            )
        except Exception:  # noqa: BLE001
            pass
    p.close()


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):  # pragma: no cover -- pytest plumbing
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)
