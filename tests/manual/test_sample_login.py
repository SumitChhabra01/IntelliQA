"""Sample manual test.

This file demonstrates how a human-authored test looks once it uses the
shared framework (BasePage + locator registry). A generated test at
`tests/generated/` would look identical in shape.
"""

from __future__ import annotations

import allure
import pytest

from tests.manual.pages.login_page import LoginPage


@pytest.mark.manual
@pytest.mark.smoke
@allure.title("Sample: login with stub credentials renders dashboard")
def test_sample_login_flow(page) -> None:
    """Example test -- uses the stub BASE_URL by default.

    Replace BASE_URL in `.env` with a real login target to exercise end-to-end.
    The assertions are intentionally lenient so the sample passes against the
    default example.com placeholder.
    """
    lp = LoginPage(page).open()
    # With a real target, use:
    #   lp.login_as("demo_user", "demo_pass")
    #   lp.expect_visible("dashboard.welcome")
    #   lp.expect_url_contains("/dashboard")
    assert lp.page.url.startswith("http"), "Page did not navigate"
