"""AI subsystem.

Public surface:
    * `IAIProvider` -- interface every AI backend must implement.
    * `get_provider()` -- factory returning the configured provider.
    * `PromptRegistry` -- loads reusable prompt templates from files.
    * `AICache` -- hash-based cache preventing duplicate model calls.
"""

from src.ai.cache.ai_cache import AICache
from src.ai.prompts.registry import PromptRegistry
from src.ai.providers.base import IAIProvider, StepPlan
from src.ai.providers.factory import get_provider

__all__ = [
    "AICache",
    "IAIProvider",
    "PromptRegistry",
    "StepPlan",
    "get_provider",
]
