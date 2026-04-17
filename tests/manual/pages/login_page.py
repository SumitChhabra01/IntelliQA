"""Sample Page Object demonstrating the BasePage contract."""

from __future__ import annotations

from src.framework.base_page import BasePage


class LoginPage(BasePage):
    path = "/login"

    def open(self) -> "LoginPage":
        self.goto(self.path)
        return self

    def login_as(self, username: str, password: str) -> None:
        self.fill("login.username", username)
        self.fill("login.password", password)
        self.click("login.submit")

    def expect_error(self) -> None:
        self.expect_visible("login.error_banner")
