"""BasePage: common Playwright actions with logging, Allure steps and
locator-registry awareness.

All Page Objects (manual or generated) inherit from this class so behaviour
is *identical* regardless of how the test was authored.
"""

from __future__ import annotations

from typing import Any

import allure
from playwright.sync_api import Page, TimeoutError as PWTimeoutError

from src.config import get_settings
from src.core.logger import get_logger
from src.locators.registry import LocatorRegistry, get_registry


class BasePage:
    """Minimal, composable foundation for Page Objects."""

    def __init__(
        self,
        page: Page,
        *,
        registry: LocatorRegistry | None = None,
    ) -> None:
        self.page = page
        self.settings = get_settings()
        self.log = get_logger(self.__class__.__module__)
        self.registry = registry or get_registry()

        self.page.set_default_timeout(self.settings.default_timeout_ms)
        self.page.set_default_navigation_timeout(self.settings.navigation_timeout_ms)

    # ---------- navigation ----------
    @allure.step("Navigate to {url}")
    def goto(self, url: str) -> None:
        absolute = url if url.startswith("http") else f"{self.settings.base_url.rstrip('/')}/{url.lstrip('/')}"
        self.log.info(f"goto: {absolute}")
        self.page.goto(absolute, wait_until="domcontentloaded")

    # ---------- locator resolution ----------
    def locator(self, key: str, **params: Any):
        """Resolve a key from the locator registry and return a Playwright Locator."""
        selector = self.registry.resolve(key, **params)
        self.log.debug(f"resolve locator {key!r} -> {selector!r}")
        return self.page.locator(selector)

    # ---------- actions ----------
    @allure.step("Click '{key}'")
    def click(self, key: str, **params: Any) -> None:
        self.locator(key, **params).click()

    @allure.step("Fill '{key}' with value")
    def fill(self, key: str, value: str, **params: Any) -> None:
        self.locator(key, **params).fill(value)

    @allure.step("Type '{key}'")
    def type_text(self, key: str, value: str, delay_ms: int = 0, **params: Any) -> None:
        self.locator(key, **params).type(value, delay=delay_ms)

    @allure.step("Select option on '{key}'")
    def select(self, key: str, value: str, **params: Any) -> None:
        self.locator(key, **params).select_option(value)

    # ---------- assertions ----------
    @allure.step("Assert '{key}' is visible")
    def expect_visible(self, key: str, **params: Any) -> None:
        try:
            self.locator(key, **params).wait_for(state="visible")
        except PWTimeoutError as exc:
            self._attach_screenshot(f"not_visible_{key}")
            raise AssertionError(f"Element '{key}' was not visible in time") from exc

    @allure.step("Assert '{key}' contains text '{expected}'")
    def expect_text(self, key: str, expected: str, **params: Any) -> None:
        actual = self.locator(key, **params).inner_text()
        if expected not in actual:
            self._attach_screenshot(f"text_mismatch_{key}")
            raise AssertionError(
                f"Expected '{expected}' to be contained in '{actual}' for element '{key}'"
            )

    @allure.step("Assert URL contains '{fragment}'")
    def expect_url_contains(self, fragment: str) -> None:
        current = self.page.url
        if fragment not in current:
            self._attach_screenshot("url_mismatch")
            raise AssertionError(f"Expected URL to contain '{fragment}', got '{current}'")

    # ---------- diagnostics ----------
    def _attach_screenshot(self, name: str) -> None:
        try:
            png = self.page.screenshot(full_page=True)
            allure.attach(
                png, name=name, attachment_type=allure.attachment_type.PNG
            )
        except Exception as exc:  # noqa: BLE001 -- diagnostics must never raise.
            self.log.warning(f"Failed to attach screenshot {name}: {exc}")
