"""Factory that returns the configured AI provider.

Automatically falls back to `MockProvider` if the chosen backend cannot be
initialised (missing key / SDK). This keeps CI + offline dev frictionless
while still honouring the user's explicit choice when possible.
"""

from __future__ import annotations

from src.ai.providers.base import IAIProvider
from src.ai.providers.mock_provider import MockProvider
from src.config import Settings, get_settings
from src.core.errors import AIProviderError
from src.core.logger import get_logger


_log = get_logger(__name__)


def get_provider(settings: Settings | None = None) -> IAIProvider:
    settings = settings or get_settings()

    if settings.ai_provider == "mock":
        _log.info("AI provider: mock (explicit)")
        return MockProvider()

    if settings.ai_provider == "claude":
        try:
            from src.ai.providers.claude_provider import ClaudeProvider
            return ClaudeProvider(settings=settings)
        except AIProviderError as exc:
            _log.warning(f"Claude unavailable, falling back to mock: {exc}")
            return MockProvider()

    _log.warning(
        f"Unknown AI_PROVIDER='{settings.ai_provider}', falling back to mock"
    )
    return MockProvider()
