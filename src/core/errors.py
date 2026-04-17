"""Domain-specific exception hierarchy.

Rule: every raised error must be *actionable*. Each exception carries a
short human-readable remediation hint to help both CI logs and developers
triage without reading source.
"""

from __future__ import annotations


class IntelliQAError(Exception):
    """Base class for every framework-raised exception."""

    hint: str = "See logs for details."

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        if hint:
            self.hint = hint

    def __str__(self) -> str:
        base = super().__str__()
        return f"{base} | hint: {self.hint}" if self.hint else base


class ConfigurationError(IntelliQAError):
    hint = "Check your .env file and src/config/settings.py for required variables."


class JiraClientError(IntelliQAError):
    hint = "Verify JIRA_BASE_URL, JIRA_EMAIL and JIRA_API_TOKEN, and that the issue exists."


class DSLValidationError(IntelliQAError):
    hint = "The JIRA ticket does not map cleanly to a test. Review its steps/ACs."


class AIProviderError(IntelliQAError):
    hint = "The AI provider failed. Check AI_PROVIDER/CLAUDE_API_KEY or switch to mock."


class GenerationError(IntelliQAError):
    hint = "Generation pipeline failed. Re-run with LOG_LEVEL=DEBUG for details."


class CacheError(IntelliQAError):
    hint = "Cache read/write failed. Try `python main.py cache clear`."


class LocatorNotFoundError(IntelliQAError):
    hint = "Register the selector in src/locators/registry.py."
